package main

import (
	"net/http"
	"net/http/httptest"
	"testing"
)

func TestWhisperHandoffChecksStopResult(t *testing.T) {
	for _, status := range []int{http.StatusNoContent, http.StatusConflict} {
		stopped := false
		backend := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			switch r.Method + " " + r.URL.Path {
			case "GET /api/v1/instances":
				w.Write([]byte(`{"instances":[{"id":"live","lifecycle":{"_tag":"Ready"}},{"id":"old","lifecycle":{"_tag":"Stopped"}}]}`))
			case "POST /api/v1/instances/live/stop":
				stopped = true
				w.WriteHeader(status)
			default:
				t.Errorf("unexpected %s %s", r.Method, r.URL.Path)
				w.WriteHeader(404)
			}
		}))
		g := gate{origin: backend.URL}
		err := g.releaseModels()
		backend.Close()
		if !stopped || (err == nil) != (status == http.StatusNoContent) {
			t.Fatalf("stop status %d, stopped %v, error %v", status, stopped, err)
		}
	}
}
