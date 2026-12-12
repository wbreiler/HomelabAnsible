"""Exercise the guest policy with a loopback-only, credential-free nginx fixture."""
from http.client import HTTPConnection
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import time
import unittest


@unittest.skipUnless(shutil.which("nginx"), "requires nginx on PATH")
class Ingress(unittest.TestCase):
    def test_guest_policy(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "logs").mkdir()
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            config = (Path(__file__).resolve().parents[1] / "roles/zipline/files/access.conf").read_text()
            # Replace only the listener, temporary paths and application upstream.
            config = config.replace("/tmp/", f"{root}/").replace("listen 8080;", f"listen 127.0.0.1:{port};")
            backend = f"unix:{root}/backend.sock"
            config = config.replace("http {", "http { server { listen " + backend + "; "
                                    "location /raw/handled { add_header Content-Security-Policy sandbox; "
                                    "add_header X-Content-Type-Options nosniff; return 204; } "
                                    "location / { return 204; } }")
            config = config.replace("set $backend zipline:3000;", f"set $backend {backend};")
            (root / "test.conf").write_text(config)
            proc = subprocess.Popen(["nginx", "-p", directory + "/", "-c", "test.conf",
                                     "-g", "daemon off; master_process off;"])
            try:
                for _ in range(100):
                    try:
                        with socket.create_connection(("127.0.0.1", port), timeout=1):
                            break
                    except ConnectionRefusedError:
                        if proc.poll() is not None:
                            self.fail((root / "logs/error.log").read_text())
                        time.sleep(0.02)

                def status(path, method="GET"):
                    conn = HTTPConnection("127.0.0.1", port, timeout=2)
                    try:
                        conn.request(method, path)
                        response = conn.getresponse()
                        self.assertEqual(response.getheader("X-Content-Type-Options"), "nosniff")
                        expected = "sandbox" if path.startswith("/raw/") else None
                        self.assertEqual(response.getheader("Content-Security-Policy"), expected)
                        return response.status
                    finally:
                        conn.close()

                for path in ("/.env", "/app/.env.local", "/.git/config", "/dir/.GIT"):
                    self.assertEqual(status(path), 404, path)
                self.assertEqual(status("/.well-known/acme-challenge/sample"), 204)
                self.assertEqual(status("/api/setup"), 404)
                self.assertEqual(status("/api/setup/", "POST"), 404)
                for _ in range(6):
                    self.assertEqual(status("/api/auth/login", "POST"), 204)
                self.assertEqual(status("/api/auth/login/", "POST"), 429)
                self.assertEqual(status("/image.png"), 204)
                self.assertEqual(status("/raw/sample.mp4"), 204)
                self.assertEqual(status("/raw/handled"), 204)
                self.assertEqual(status("/dashboard"), 204)
            finally:
                proc.terminate()
                proc.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()
