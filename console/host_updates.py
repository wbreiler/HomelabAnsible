"""One durable host job for the single Nash Cloud web process."""
import json
import re
import secrets
import threading
import time
from pathlib import Path

from flask import abort, jsonify, request

CLAIMS = {"queued": ("review", "checking"), "approved": ("install", "installing"),
          "reboot-approved": ("reboot", "rebooting")}
RUNNING = {status: action for action, status in CLAIMS.values()}
BUSY = CLAIMS.keys() | RUNNING.keys()
ERRORS = {
    "reboot": "Updates installed. Reboot could not start. Check the host before taking further action.",
    "blocked": "Updates installed. Check active Proxmox tasks, quorum and host health before confirming again.",
    "cluster": "Check quorum and both nodes before retrying.",
    "refresh": "Package index refresh failed. Check the host repositories.",
    "unsafe": "Broken packages, removals, downgrades or untrusted packages require manual review.",
    "changed": "The reviewed plan expired or changed. Review again.",
    "install": "Installation failed or was interrupted. Check the host package state before retrying.",
    "check": "Cannot inspect packages. Check the host APT lock and package state.",
}


def register(app, credentials, owner, state=Path("/var/lib/nash-updates/job.json")):
    config = credentials / "host-updates.json"
    hosts = json.loads(config.read_text()) if config.exists() else {}
    lock = threading.Lock()
    seen = {}

    def read():
        job = json.loads(state.read_text()) if hosts and state.exists() else {}
        # Never release a claimed install on timeout. Its outcome is unknown.
        if job.get("status") in ("queued", "approved", "checking", "review") and time.time() >= job["until"]:
            job.update(status="expired")
        if job.get("status") in ("confirm-reboot", "reboot-approved") and time.time() >= job["until"]:
            job.update(status="skipped")
        return job

    def save(job):
        temp = state.with_suffix(".tmp")
        temp.write_text(json.dumps(job))
        temp.replace(state)

    @app.route("/host-updates/<host>", methods=["GET", "POST"])
    def host_updates(host):
        if host not in hosts:
            abort(404)
        with lock:
            job = read()
            here = job.get("host") == host
            online = time.monotonic() - seen.get(host, float("-inf")) < 45
            if request.method == "GET":
                public = {k: job[k] for k in ("id", "status", "packages", "reboot", "until", "error") if here and k in job}
                if here and job["owner"] == owner() and job["status"] == "confirm-reboot":
                    public["challenge"] = job["challenge"]
                return jsonify(**public, online=online,
                    busy=job["host"] if job.get("status") in BUSY else None,
                    mine=here and job.get("owner") == owner())
            body = request.get_json()
            if not online or not owner() or job.get("status") in BUSY:
                abort(409)
            now = int(time.time())
            if body == {"action": "review"}:
                job = dict(host=host, id=secrets.token_hex(16), owner=owner(), status="queued", until=now + 60)
            elif not here or job["owner"] != owner():
                abort(409)
            elif job["status"] == "review" and body in (
                    {"action": "install", "id": job["id"], "confirm": host},
                    {"action": "install-reboot", "id": job["id"], "confirm": host}):
                job.update(status="approved", until=min(job["until"], now + 60),
                           prompt=body["action"] == "install-reboot")
            elif job["status"] == "confirm-reboot" and body == {"action": "skip", "id": job["id"]}:
                job.update(status="skipped")
                job.pop("error", None)
            elif job["status"] == "confirm-reboot" and body == {
                    "action": "reboot", "id": job["id"], "confirm": host, "challenge": job["challenge"]}:
                job.pop("challenge")
                job.pop("error", None)
                job.update(status="reboot-approved", expires=job["until"], until=min(job["until"], now + 45))
            else:
                abort(409)
            save(job)
            return "", 202

    @app.post("/host-worker/<host>")
    def host_worker(host):
        peer = hosts.get(host)
        if (not peer or request.remote_addr != peer["ip"] or
                not secrets.compare_digest(request.headers.get("Authorization", ""), "Bearer " + peer["token"])):
            abort(403)
        request.max_content_length = 256 * 1024
        body = request.get_json()
        if not isinstance(body, dict):
            abort(400)
        with lock:
            seen[host] = time.monotonic()
            job = read()
            if job.get("host") != host:
                return "", 204
            status = job["status"]
            if not body and status in CLAIMS:
                action, running = CLAIMS[status]
                job.update(status=running, until=int(time.time()) + 600)
                save(job)
                command = dict(id=job["id"], action=action)
                if action == "install" and job.get("prompt"):
                    command["prompt"] = True
                return jsonify(command)
            if (body.get("id") != job["id"] or status not in RUNNING
                    or body.get("action") != RUNNING[status]):
                return "", 204
            if status == "rebooting" and body.get("error") == "blocked":
                job.update(status="confirm-reboot", until=job["expires"], challenge=secrets.token_hex(16),
                           error=ERRORS["blocked"])
            elif body.get("error") in ERRORS:
                job.update(status="failed", error=ERRORS[body["error"]])
            elif type(body.get("reboot")) is not bool:
                abort(400)
            elif status == "checking":
                rows = body.get("packages")
                if not isinstance(rows, list) or any(
                    not isinstance(row, list) or len(row) != 3 or
                    any(not isinstance(v, str) or not re.fullmatch(r"[A-Za-z0-9.+:~_-]{1,200}", v) for v in row)
                    for row in rows
                ):
                    abort(400)
                job.update(status="review" if rows else "current", packages=rows,
                           reboot=body["reboot"], until=int(time.time()) + 600)
            elif status == "rebooting":
                if body.get("verified") is not True:
                    abort(400)
                job.update(status="rebooted", reboot=body["reboot"])
            elif job.get("prompt"):
                job.update(status="confirm-reboot", challenge=secrets.token_hex(16),
                           until=int(time.time()) + 600, reboot=body["reboot"])
            else:
                job.update(status="completed", reboot=body["reboot"])
            save(job)
            return "", 204
