// The Magnitude service starts its native inference engine through this loopback
// proxy. All local clients therefore share the same admission point.
package main

import (
	"bufio"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"net/http/httputil"
	"net/url"
	"os"
	"os/exec"
	"strings"
	"sync"
	"syscall"
	"time"
)

const engine = "/opt/magnitude/inference/bin/magnitude-inference"
const dir = "/gpu-queue"

type gate struct {
	token   chan struct{}
	mu      sync.Mutex
	active  string
	waiting map[string]int
	origin  string
}

func (g *gate) publish() {
	g.mu.Lock()
	defer g.mu.Unlock()
	b, _ := json.Marshal(map[string]any{"active": g.active, "waiting": g.waiting, "sampled": time.Now().Unix()})
	tmp := dir + "/view/state.tmp"
	if err := os.WriteFile(tmp, b, 0644); err == nil {
		os.Chmod(tmp, 0644)
		os.Rename(tmp, dir+"/view/state.json")
	}
}

// The kernel lease survives a gate restart if a Whisper child still owns a copy.
func (g *gate) acquire(ctx context.Context, kind string) (*os.File, func(), error) {
	g.mu.Lock()
	g.waiting[kind]++
	g.mu.Unlock()
	g.publish()
	granted := false
	defer func() {
		g.mu.Lock()
		g.waiting[kind]--
		if granted {
			g.active = kind
		}
		g.mu.Unlock()
		g.publish()
	}()
	select {
	case g.token <- struct{}{}:
	case <-ctx.Done():
		return nil, nil, ctx.Err()
	}
	f, err := os.OpenFile(dir+"/device.lock", os.O_CREATE|os.O_RDWR, 0600)
	if err == nil {
		for {
			err = syscall.Flock(int(f.Fd()), syscall.LOCK_EX|syscall.LOCK_NB)
			if !errors.Is(err, syscall.EWOULDBLOCK) {
				break
			}
			select {
			case <-ctx.Done():
				err = ctx.Err()
			case <-time.After(100 * time.Millisecond):
			}
			if ctx.Err() != nil {
				break
			}
		}
	}
	if err != nil {
		if f != nil {
			f.Close()
		}
		<-g.token
		return nil, nil, err
	}
	granted = true
	return f, func() {
		f.Close()
		g.mu.Lock()
		g.active = ""
		g.mu.Unlock()
		g.publish()
		<-g.token
	}, nil
}
func (g *gate) control(method, path string, result any) error {
	req, err := http.NewRequest(method, g.origin+path, nil)
	if err != nil {
		return err
	}
	req.Header.Set("Authorization", "Bearer "+os.Getenv("MAGNITUDE_ICN_AUTH_TOKEN"))
	client := http.Client{Timeout: 2 * time.Minute}
	resp, err := client.Do(req)
	if err != nil {
		return err
	}
	defer resp.Body.Close()
	if resp.StatusCode/100 != 2 {
		return fmt.Errorf("native model control HTTP %d", resp.StatusCode)
	}
	if result != nil {
		return json.NewDecoder(resp.Body).Decode(result)
	}
	return nil
}

type instance struct {
	ID        string
	Lifecycle struct {
		Tag string `json:"_tag"`
	}
}

func (g *gate) releaseModels() error {
	var data struct{ Instances []instance }
	if err := g.control("GET", "/api/v1/instances", &data); err != nil {
		return err
	}
	for _, item := range data.Instances {
		if item.Lifecycle.Tag == "Stopped" || item.Lifecycle.Tag == "Failed" {
			continue
		}
		if err := g.control("POST", "/api/v1/instances/"+url.PathEscape(item.ID)+"/stop", nil); err != nil {
			return err
		}
	}
	return nil
}
func (g *gate) whisper(conn *net.UnixConn) {
	defer conn.Close()
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	go func() { io.Copy(io.Discard, conn); cancel() }()
	lock, release, err := g.acquire(ctx, "Whisper")
	if err != nil {
		return
	}
	defer release()
	if err := g.releaseModels(); err != nil {
		log.Print("handoff: ", err)
		return
	}
	if _, _, err = conn.WriteMsgUnix([]byte("G"), syscall.UnixRights(int(lock.Fd())), nil); err != nil {
		return
	}
	<-ctx.Done()
}
func (g *gate) serve(origin *url.URL, listener net.Listener) error {
	g.origin = origin.String()
	path := dir + "/whisper.sock"
	os.Remove(path)
	socket, err := net.ListenUnix("unix", &net.UnixAddr{Name: path, Net: "unix"})
	if err != nil {
		return err
	}
	if err = os.Chmod(path, 0660); err != nil {
		return err
	}
	go func() {
		for {
			c, e := socket.AcceptUnix()
			if e != nil {
				return
			}
			go g.whisper(c)
		}
	}()
	go func() {
		for {
			g.publish()
			time.Sleep(5 * time.Second)
		}
	}()
	proxy := httputil.NewSingleHostReverseProxy(origin)
	proxy.FlushInterval = -1
	return http.Serve(listener, http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		// Catalog, health, and event streams must remain available during transcription.
		if r.Method != "GET" && r.Method != "HEAD" && (strings.HasPrefix(r.URL.Path, "/v1/") || strings.HasPrefix(r.URL.Path, "/anthropic/") || r.URL.Path == "/api/v1/instances") {
			_, release, e := g.acquire(r.Context(), "Qwen")
			if e != nil {
				http.Error(w, "GPU queue unavailable", 503)
				return
			}
			defer release()
		}
		r.Host = origin.Host
		proxy.ServeHTTP(w, r)
	}))
}
func run() error {
	args := os.Args[1:]
	if len(args) == 0 || args[0] != "serve" {
		return syscall.Exec(engine, append([]string{engine}, args...), os.Environ())
	}
	for i, arg := range args {
		if arg == "--installation" && i+1 < len(args) {
			args[i+1] = "/opt/magnitude/inference/installation.json"
		}
	}
	cmd := exec.Command(engine, args...)
	cmd.Stdin = os.Stdin
	cmd.Stderr = os.Stderr
	cmd.SysProcAttr = &syscall.SysProcAttr{Pdeathsig: syscall.SIGTERM, Setpgid: true}
	out, err := cmd.StdoutPipe()
	if err != nil {
		return err
	}
	if err = cmd.Start(); err != nil {
		return err
	}
	defer cmd.Process.Kill()
	scanner := bufio.NewScanner(out)
	scanner.Buffer(make([]byte, 4096), 1024*1024)
	for scanner.Scan() {
		line := scanner.Text()
		const prefix = "MAGNITUDE_ICN_READY "
		if !strings.HasPrefix(line, prefix) {
			fmt.Println(line)
			continue
		}
		var record map[string]any
		if err = json.Unmarshal([]byte(line[len(prefix):]), &record); err != nil {
			return err
		}
		addr, _ := record["origin"].(string)
		target, err := url.Parse(addr)
		if err != nil || !net.ParseIP(target.Hostname()).IsLoopback() {
			return errors.New("invalid native loopback origin")
		}
		listener, err := net.Listen("tcp4", "127.0.0.1:0")
		if err != nil {
			return err
		}
		g := gate{token: make(chan struct{}, 1), waiting: map[string]int{}}
		go func() { log.Fatal(g.serve(target, listener)) }()
		record["pid"] = os.Getpid()
		record["origin"] = "http://" + listener.Addr().String()
		b, _ := json.Marshal(record)
		fmt.Println(prefix + string(b))
	}
	if err = scanner.Err(); err != nil {
		return err
	}
	return cmd.Wait()
}
func main() {
	if err := run(); err != nil {
		log.Fatal(err)
	}
}
