"""Serve a read-only homelab status page for the Echo Spot."""

import argparse
import base64
import csv
import hashlib
import json
import os
import ssl
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from math import isfinite
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener

PAGE = Path(__file__).with_name("index.html")
DEMO_PVE = [
    dict(type="node", node="atlas", status="online", cpu=0.18, mem=38, maxmem=64),
    dict(type="node", node="prometheus", status="online", cpu=0.29, mem=88, maxmem=128),
    *[dict(type="qemu", status="running") for _ in range(6)],
    *[dict(type="lxc", status="running") for _ in range(15)],
    dict(type="qemu", status="stopped"),
]
DEMO_PBS = [{"store": "mneme", "used": 62, "total": 100}]
DEMO_TRUENAS = [
    {"name": "gaia", "status": "ONLINE", "healthy": True, "allocated": 71, "size": 100},
]
DEMO_GPU = "NVIDIA GeForce RTX 5050, 12, 64, 18, 2048, 8192"
GPU_QUERY = (
    "nvidia-smi --query-gpu=name,utilization.gpu,utilization.encoder,"
    "utilization.decoder,memory.used,memory.total --format=csv,noheader,nounits"
)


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


def summarize_pbs(datastores, demo):
    stores = []
    for row in datastores:
        used = percent(row.get("used"), row.get("total"))
        state = "Error" if row.get("error") else "Unknown" if used is None else "Ready"
        stores.append({"name": row["store"], "state": state, "used": used})
    return {"demo": demo, "storage": sorted(stores, key=lambda item: item["name"])}


def summarize_truenas(pools, demo):
    storage = []
    for row in pools:
        state = (row.get("status") or "Unknown").capitalize()
        if state == "Online" and row.get("healthy") is False:
            state = "Warning"
        storage.append({
            "name": row["name"],
            "state": state,
            "used": percent(row.get("allocated"), row.get("size")),
        })
    return {"demo": demo, "storage": sorted(storage, key=lambda item: item["name"])}


def summarize_gpu(output, demo):
    devices = []
    for row in csv.reader(output.splitlines(), skipinitialspace=True):
        name, *values = [field.strip() for field in row]
        gpu, encode, decode, used, total = [
            int(value) if value.isdecimal() else None for value in values
        ]
        devices.append({
            "name": name,
            "gpu": percent(gpu, 100),
            "encode": percent(encode, 100),
            "decode": percent(decode, 100),
            "memory": percent(used, total),
        })
    return {"demo": demo, "devices": devices}


def ssh_read(destination, command):
    config = os.environ.get("SPOT_DASHBOARD_SSH_CONFIG")
    config_args = ["-F", config] if config else []
    result = subprocess.run(
        ["ssh", *config_args, "-T", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
         "-o", "ClearAllForwardings=yes", "-o", "ForwardAgent=no",
         "-o", "ForwardX11=no", "-o", "ConnectTimeout=4",
         "--", destination, command],
        capture_output=True, check=True, timeout=8,
    )
    return result.stdout


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Proxmox:
    def __init__(self, origins, authorization, ca_file, path, summarize_data):
        self.origins = origins
        self.authorization = authorization
        self.path = path
        self.summarize_data = summarize_data
        self.http = build_opener(
            NoRedirect(), HTTPSHandler(context=ssl.create_default_context(cafile=ca_file))
        )

    def get(self, origin, path):
        request = Request(origin + path, headers={
            "Authorization": self.authorization,
            "Accept": "application/json",
        })
        with self.http.open(request, timeout=4) as response:
            return json.load(response)["data"]

    def read(self):
        for origin in self.origins:
            try:
                return self.summarize_data(self.get(origin, self.path), demo=False)
            except (OSError, URLError, ValueError, KeyError, TypeError) as error:
                print(f"Proxmox request failed for {origin}: {type(error).__name__}", flush=True)
        return None


def read_pbs(client, datastore):
    data = client.read()
    if data is None or not datastore:
        return data
    data["storage"] = [store for store in data["storage"] if store["name"] == datastore]
    data["active_backups"] = None
    if not data["storage"]:
        return data

    origin = client.origins[0]
    tasks_acl = "/system/tasks"
    try:
        access = client.get(origin, "/api2/json/access/permissions?" + urlencode({"path": tasks_acl}))
        if "Sys.Audit" in access.get(tasks_acl, {}):
            params = {"store": datastore, "typefilter": "backup", "running": "true", "limit": 0}
            tasks = client.get(origin, "/api2/json/nodes/localhost/tasks?" + urlencode(params))
            data["active_backups"] = sum(task["worker_type"] == "backup" for task in tasks)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        print(f"PBS backup activity request failed: {type(error).__name__}", flush=True)
    return data


class TrueNAS:
    def __init__(self, destination):
        self.destination = destination

    def read(self):
        try:
            output = ssh_read(self.destination, "midclt call pool.query")
            return summarize_truenas(json.loads(output), demo=False)
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as error:
            print(f"TrueNAS request failed: {type(error).__name__}", flush=True)
            return None


def read_gpu(destination):
    try:
        output = ssh_read(destination, GPU_QUERY).decode("utf-8")
        return summarize_gpu(output, demo=False)
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        print(f"GPU request failed: {type(error).__name__}", flush=True)
        return None


PUBLIC_FIELDS = {
    "/status": ("demo", "nodes", "guests"),
    "/status/pbs": ("demo", "storage", "active_backups", "configured"),
    "/status/truenas": ("demo", "storage", "configured"),
    "/status/gpu": ("demo", "devices", "configured"),
}


def page_policy(page):
    def digest(tag):
        # Each standalone dashboard has one static script and one stylesheet.
        _, body = page.split(b"<" + tag + b">")
        block, _ = body.split(b"</" + tag + b">")
        return base64.b64encode(hashlib.sha256(block).digest()).decode("ascii")

    return ("default-src 'none'; base-uri 'none'; frame-ancestors 'none'; "
            "form-action 'none'; connect-src 'self'; "
            f"script-src 'sha256-{digest(b'script')}'; style-src 'sha256-{digest(b'style')}'")


class Dashboard(BaseHTTPRequestHandler):
    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/":
            self.send_content(200, "text/html; charset=utf-8", self.server.page)
        elif path in PUBLIC_FIELDS and path in self.server.status:
            data = self.server.status[path]()
            if data is None:
                self.send_content(503, "application/json", b'{"error":"Source unavailable"}')
            else:
                public = {key: data[key] for key in PUBLIC_FIELDS[path] if key in data}
                self.send_content(200, "application/json", json.dumps(public).encode())
        else:
            self.send_error(404)

    def send_content(self, status, content_type, content):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", self.server.policy)
        self.end_headers()
        self.wfile.write(content)

    def log_request(self, code="-", size="-"):
        # The kiosk polls throughout the day. Log upstream failures only.
        return


def https_origins(value, parser):
    origins = [part.strip().rstrip("/") for part in value.split(",") if part.strip()]
    for origin in origins:
        url = urlsplit(origin)
        if (url.scheme != "https" or not url.hostname or url.username is not None
                or url.path or url.query or url.fragment):
            parser.error("Use HTTPS origins with optional ports")
    return origins


def configure_sources(args, parser):
    if args.demo:
        return {
            "/status": lambda: summarize(DEMO_PVE, demo=True),
            "/status/pbs": lambda: {**summarize_pbs(DEMO_PBS, demo=True), "active_backups": 2},
            "/status/truenas": lambda: summarize_truenas(DEMO_TRUENAS, demo=True),
            "/status/gpu": lambda: summarize_gpu(DEMO_GPU, demo=True),
        }
    origins = https_origins(os.environ.get("PVE_URLS", ""), parser)
    token = os.environ.get("PVE_TOKEN")
    if not origins or not token:
        parser.error("Set PVE_URLS and PVE_TOKEN, or use --demo")
    pve = Proxmox(origins, f"PVEAPIToken={token}", os.environ.get("PVE_CA_FILE"),
                  "/api2/json/cluster/resources", summarize)

    pbs = None
    pbs_token = os.environ.get("PBS_TOKEN")
    pbs_datastore = os.environ.get("PBS_DATASTORE", "").strip()
    pbs_origins = https_origins(os.environ.get("PBS_URL", ""), parser)
    if bool(pbs_origins) != bool(pbs_token) or len(pbs_origins) > 1:
        parser.error("Set one PBS_URL and PBS_TOKEN together")
    if pbs_origins:
        pbs = Proxmox(pbs_origins, f"PBSAPIToken={pbs_token}", os.environ.get("PBS_CA_FILE"),
                      "/api2/json/status/datastore-usage", summarize_pbs)

    ssh = os.environ.get("TRUENAS_SSH", "").strip()
    truenas = TrueNAS(ssh) if ssh else None
    gpu_ssh = os.environ.get("GPU_SSH", "").strip()
    return {
        "/status": pve.read,
        "/status/pbs": lambda: read_pbs(pbs, pbs_datastore) if pbs else {"configured": False},
        "/status/truenas": truenas.read if truenas else lambda: {"configured": False},
        "/status/gpu": lambda: read_gpu(gpu_ssh) if gpu_ssh else {"configured": False},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="Use sample data")
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()

    sources = configure_sources(args, parser)
    with ThreadingHTTPServer((args.bind, args.port), Dashboard) as server:
        server.page = PAGE.read_text(encoding="utf-8").encode()
        server.policy = page_policy(server.page)
        server.status = sources
        print(f"Dashboard listening on {args.bind}:{server.server_port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
