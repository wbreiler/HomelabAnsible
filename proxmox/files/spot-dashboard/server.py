"""Serve a read-only Proxmox status page for the Echo Spot."""

import argparse
import json
import os
import ssl
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from math import isfinite
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener

PAGE = Path(__file__).with_name("index.html")
DEMO = [
    dict(type="node", node="atlas", status="online", cpu=0.18, mem=38, maxmem=64),
    dict(type="node", node="prometheus", status="online", cpu=0.29, mem=88, maxmem=128),
    *[dict(type="qemu", status="running") for _ in range(6)],
    *[dict(type="lxc", status="running") for _ in range(15)],
    dict(type="qemu", status="stopped"),
]


def percent(value, capacity):
    if not all(type(v) in (int, float) and isfinite(v) for v in (value, capacity)):
        return None
    if value < 0 or capacity <= 0:
        return None
    return min(100, round(100 * value / capacity))


def summarize(resources, demo):
    nodes = []
    guests = {}
    for row in resources:
        if row["type"] == "node":
            online = row.get("status") == "online"
            nodes.append({
                "name": row["node"],
                "online": online,
                "cpu": percent(row.get("cpu"), 1) if online else None,
                "memory": percent(row.get("mem"), row.get("maxmem")) if online else None,
            })
        elif row["type"] in ("qemu", "lxc"):
            guests.setdefault(row["type"], []).append(row.get("status") == "running")
    if not nodes:
        raise ValueError("The API returned no visible nodes")
    return {
        "demo": demo,
        "nodes": sorted(nodes, key=lambda node: node["name"]),
        "guests": {
            kind: {"running": sum(guests.get(kind, [])), "total": len(guests.get(kind, []))}
            for kind in ("qemu", "lxc")
        },
    }


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Proxmox:
    def __init__(self, origins, token, ca_file):
        self.origins = origins
        self.token = token
        self.http = build_opener(
            NoRedirect(), HTTPSHandler(context=ssl.create_default_context(cafile=ca_file))
        )

    def read(self):
        for origin in self.origins:
            try:
                request = Request(f"{origin}/api2/json/cluster/resources", headers={
                    "Authorization": f"PVEAPIToken={self.token}",
                    "Accept": "application/json",
                })
                with self.http.open(request, timeout=4) as response:
                    resources = json.load(response)["data"]
                return summarize(resources, demo=False)
            except (OSError, URLError, ValueError, KeyError, TypeError) as error:
                print(f"Proxmox request failed for {origin}: {type(error).__name__}", flush=True)
        return None


class Dashboard(BaseHTTPRequestHandler):
    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/":
            self.send_content(200, "text/html; charset=utf-8", self.server.page)
        elif path == "/status":
            proxmox = self.server.proxmox
            data = proxmox.read() if proxmox else summarize(DEMO, demo=True)
            if data is None:
                self.send_content(503, "application/json", b'{"error":"Proxmox unavailable"}')
            else:
                self.send_content(200, "application/json", json.dumps(data).encode())
        else:
            self.send_error(404)

    def send_content(self, status, content_type, content):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(content)

    def log_request(self, code="-", size="-"):
        # The kiosk polls throughout the day. Log upstream failures only.
        return


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="Use sample data")
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()

    proxmox = None
    if not args.demo:
        origins = [
            url.strip().rstrip("/") for url in os.environ.get("PVE_URLS", "").split(",")
            if url.strip()
        ]
        token = os.environ.get("PVE_TOKEN", "")
        if not origins or not token:
            parser.error("Set PVE_URLS and PVE_TOKEN, or use --demo")
        for origin in origins:
            url = urlsplit(origin)
            if url.scheme != "https" or not url.hostname or url.username or url.path or url.query or url.fragment:
                parser.error("PVE_URLS must contain HTTPS origins with optional ports")
        proxmox = Proxmox(origins, token, os.environ.get("PVE_CA_FILE"))

    with ThreadingHTTPServer((args.bind, args.port), Dashboard) as server:
        server.page = PAGE.read_bytes()
        server.proxmox = proxmox
        print(f"Dashboard listening on {args.bind}:{server.server_port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
