"""Forward the Minecraft router's Debian downloads to the local APT cache."""

import argparse
import http.client
import re
import shutil
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


SEGMENT = r"[A-Za-z0-9](?:[A-Za-z0-9._+~:-]|%(?:2[Bb]|3[Aa]|7[Ee]))*"
DEBIAN_URL = re.compile(
    rf"http://(?P<host>deb\.debian\.org/debian|security\.debian\.org(?:/debian-security)?)"
    rf"/(?:dists|pool)(?:/{SEGMENT})+"
)


class DebianProxy(BaseHTTPRequestHandler):
    timeout = 15
    server_version = "DebianAPTProxy"

    def do_CONNECT(self):
        self.send_error(403)

    def do_GET(self):
        self.forward()

    def do_HEAD(self):
        self.forward()

    def forward(self):
        match = DEBIAN_URL.fullmatch(self.path)
        if not match:
            self.send_error(403)
            return

        headers = {"Host": match["host"].split("/")[0]}
        for name in ("If-Modified-Since", "If-None-Match", "Range", "If-Range"):
            value = self.headers.get(name)
            if value and value.isascii() and all(" " <= char <= "~" for char in value):
                headers[name] = value

        connection = http.client.HTTPConnection("127.0.0.1", 3142, timeout=30)
        try:
            connection.request(self.command, self.path, headers=headers)
            response = connection.getresponse()
        except (OSError, http.client.HTTPException) as error:
            connection.close()
            self.log_error("Cache request failed: %s", error)
            self.send_error(502)
            return

        try:
            if response.status not in (200, 206, 304, 404, 416):
                self.log_error("Cache returned HTTP %d", response.status)
                self.send_error(502)
                return
            self.send_response(response.status)
            for name in ("Content-Length", "Content-Range", "Content-Type", "ETag", "Last-Modified"):
                value = response.getheader(name)
                if value is not None:
                    self.send_header(name, value)
            self.end_headers()
            if self.command == "GET":
                shutil.copyfileobj(response, self.wfile, length=65536)
        except (OSError, http.client.HTTPException) as error:
            self.log_error("Cache transfer failed: %s", error)
        finally:
            connection.close()


class DebianProxyServer(ThreadingHTTPServer):
    def __init__(self, listen_ip, client_ip):
        self.client_ip = client_ip
        super().__init__((listen_ip, 3143), DebianProxy)

    def verify_request(self, request, client_address):
        return client_address[0] == self.client_ip


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("listen_ip")
    parser.add_argument("client_ip")
    args = parser.parse_args()
    with DebianProxyServer(args.listen_ip, args.client_ip) as server:
        server.serve_forever()
