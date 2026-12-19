"""Loopback-only console. The browser cannot specify commands or destinations."""
import json
import os
import subprocess
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PORT = int(os.getenv("PORT", "8765"))
lock = threading.Lock()
state = {"loading": False}


def reload_data():
    if not lock.acquire(False):
        return
    state["loading"] = True
    try:
        host = os.environ["PVE_HOST"]
        socket = os.getenv("PVE_SOCKET", f"{Path.home()}/.ssh/sockets/root@{host}:22")
        raw = subprocess.check_output([
            "ssh", "-S", socket, "-o", "ControlMaster=no", "-o", "BatchMode=yes",
            "-o", "IdentityAgent=none", "-o", "PreferredAuthentications=none",
            "-o", "ConnectTimeout=5", f"root@{host}", "python3 -"],
            input=(ROOT / "collect.py").read_bytes(), timeout=90)
        data = json.loads(raw)
        if not data["nodes"]:
            raise ValueError
        files = subprocess.check_output(["git", "ls-files"], cwd=ROOT.parent, text=True).splitlines()
        data["terraform"] = [p for p in files if p.startswith("terraform/proxmox/") and p.endswith(".tf")]
        data["ansible"] = [p for p in files if p.endswith(".yml") and
            (p.count("/") == 1 or "/playbooks/" in p or p == "minecraft/ansible/site.yml")
            and not p.startswith((".", "terraform/"))]
        state.update(data=data, error=None)
    except (OSError, ValueError, subprocess.SubprocessError, KeyError):
        state["error"] = "Refresh failed. Check the PVE SSH master, cluster access and local Git checkout."
    finally:
        state["loading"] = False
        lock.release()


class Handler(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; font-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
        super().end_headers()

    def allowed(self):
        return self.headers.get("Host") in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")

    def do_GET(self):
        if not self.allowed():
            return self.send_error(403)
        if self.path == "/api":
            body = json.dumps(state).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/" or self.path.startswith("/assets/"):
            super().do_GET()
        else:
            self.send_error(404)

    def do_POST(self):
        if not self.allowed() or self.path != "/refresh" or self.headers.get("Origin") != "http://" + self.headers["Host"]:
            return self.send_error(403)
        threading.Thread(target=reload_data, daemon=True).start()
        self.send_response(202)
        self.end_headers()


if __name__ == "__main__":
    if not os.getenv("PVE_HOST"):
        raise SystemExit("Set PVE_HOST to the PVE node with an active root SSH master.")
    os.chdir(ROOT / "dist")
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    threading.Thread(target=reload_data, daemon=True).start()
    server.serve_forever()
