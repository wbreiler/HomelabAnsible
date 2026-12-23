"""One durable host job for the single Nash Cloud web process."""
import hashlib
import json
import re
import secrets
import threading
import time
from pathlib import Path
from urllib.parse import quote

import collect

from flask import abort, jsonify, request

CLAIMS = {"queued": ("review", "checking"), "approved": ("install", "installing"),
          "reboot-approved": ("reboot", "rebooting")}
RUNNING = {status: action for action, status in CLAIMS.values()}
DRAIN = {"planning", "draining", "submitting", "moving", "between"}
BUSY = CLAIMS.keys() | RUNNING.keys() | DRAIN
ERRORS = {
    "occupied": "Guests remain on this host. Review evacuation again.",
    "reboot": "Updates installed. Reboot could not start. Check the host before taking further action.",
    "blocked": "Updates installed. Check for remaining guests, active tasks and cluster health before confirming again.",
    "cluster": "Check quorum and both nodes before retrying.",
    "refresh": "Package index refresh failed. Check the host repositories.",
    "unsafe": "Broken packages, removals, downgrades or untrusted packages require manual review.",
    "changed": "The reviewed plan expired or changed. Review again.",
    "install": "Installation failed or was interrupted. Check the host package state before retrying.",
    "check": "Cannot inspect packages. Check the host APT lock and package state.",
}


def residents(cfg, host):
    rows = collect.api(cfg, "/cluster/resources?type=vm")
    if len({r["vmid"] for r in rows}) != len(rows):
        raise ValueError("Duplicate guest identity.")
    active = [r for r in rows if r["node"] == host and r["status"] != "stopped"]
    access = cfg.get("ACCESS_SERVICES", [])
    return sorted(active, key=lambda r: (r["vmid"] in access, r["name"] == "nash-cloud", r["vmid"]))


def move_spec(row, target):
    return dict(action="migrate", id=row["vmid"], name=row["name"], kind=row["type"],
                state=row["status"], host=row["node"], target=target)


def fingerprint(plan):
    return hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()


def evacuation(cfg, host, target):
    moves, totals = [], {}
    for row in residents(cfg, host):
        spec = move_spec(row, target)
        move = dict(spec=spec, access=spec["id"] in cfg.get("ACCESS_SERVICES", []))
        moves.append(move)
        if not collect.managed(cfg, row):
            move.update(block="Outside dashboard management. Resolve placement in Proxmox.")
            continue
        capacity = []
        try:
            plan = collect.review(cfg, spec, capacity=capacity)
        except ValueError as exc:
            if type(exc) not in (ValueError, collect.OfflineRequired):
                raise
            move.update(block=str(exc))
            continue
        if spec["state"] != "running" or not any(r["resource"] == "RAM" and "devices" not in r for r in capacity):
            raise ValueError("Unverified guest resources.")
        move.update(digest=fingerprint(plan), notes=plan[3], mode="Live" if plan[1].get("online") else "Restart")
        for resource in capacity:
            if resource.get("shared"):
                continue
            key = ("Storage · " if "devices" in resource else "") + resource["resource"]
            total = totals.setdefault(key, dict(resource=key, required=0, free=resource["free"]))
            total["required"] += resource["required"]
            total["free"] = min(total["free"], resource["free"])
    return moves, list(totals.values())


def verified(cfg, spec, task):
    parts = task.split(":")
    if len(parts) < 3 or parts[0] != "UPID" or parts[1] not in (spec["host"], spec["target"]):
        raise ValueError("Invalid task reference.")
    status = collect.api(cfg, f"/nodes/{parts[1]}/tasks/{quote(task, safe='')}/status")
    if status["status"] == "running":
        return False
    if status["status"] != "stopped" or status.get("exitstatus") != "OK" or status.get("upid") != task:
        raise ValueError("Migration did not complete cleanly.")
    matches = [r for r in collect.api(cfg, "/cluster/resources?type=vm") if r["vmid"] == spec["id"]]
    if len(matches) != 1 or matches[0].get("template"):
        raise ValueError("Guest identity changed.")
    row = matches[0]
    if (row["name"], row["type"]) != (spec["name"], spec["kind"]):
        raise ValueError("Guest identity changed.")
    if row["node"] != spec["target"] or row["status"] != "running":
        return False
    try:
        collect.verify_placement(cfg, row)
    except ValueError:
        return False
    return True


def drain(cfg, job, save):
    host, target = job["host"], job["target"]
    if job["status"] == "planning":
        moves, totals = evacuation(cfg, host, target)
        blocked = any("block" in m for m in moves) or any(r["required"] > r["free"] for r in totals)
        job.update(status="blocked" if blocked else "evacuation", moves=moves, totals=totals,
                   challenge=secrets.token_hex(16), moved=0)
        save(job)
        return
    moves = job["moves"]
    if job["status"] == "draining":
        live, totals = evacuation(cfg, host, target)
        if live != moves or any(r["required"] > r["free"] for r in totals):
            raise ValueError("Evacuation changed.")
    while job["moved"] < len(moves):
        index = job["moved"]
        move = moves[index]
        spec = move["spec"]
        if "task" not in job:
            if time.time() >= job["deadline"]:
                raise ValueError("Evacuation expired.")
            if [move_spec(r, target) for r in residents(cfg, host)] != [m["spec"] for m in moves[index:]]:
                raise ValueError("Source guests changed.")
            if (move["access"] != (spec["id"] in cfg.get("ACCESS_SERVICES", [])) or
                    not collect.managed(cfg, dict(vmid=spec["id"], name=spec["name"], type=spec["kind"]))):
                raise ValueError("Guest management changed.")
            plan = collect.review(cfg, spec)
            if fingerprint(plan) != move["digest"]:
                raise ValueError("Migration changed.")
            # Persist the uncertain submission before POST. Never issue it twice.
            job.update(status="submitting")
            save(job)
            task = collect.api(cfg, plan[0], "POST", data=plan[1])
            job.update(status="moving", task=task)
            save(job)
        while not verified(cfg, spec, job["task"]):
            if time.time() >= job["deadline"]:
                raise ValueError("Placement timed out.")
            time.sleep(4)
        job.pop("task")
        job.update(moved=index + 1, status="between")
        save(job)
    if residents(cfg, host) or time.time() >= job["deadline"]:
        raise ValueError("Cannot confirm evacuation.")
    job.update(status="queued", recheck=True, until=int(time.time()) + 60)
    save(job)


def register(app, credentials, owner, state=Path("/var/lib/nash-updates/job.json"), *, cfg):
    config = credentials / "host-updates.json"
    hosts = json.loads(config.read_text()) if config.exists() else {}
    lock = threading.RLock()
    worker = None
    seen = {}

    def read():
        job = json.loads(state.read_text()) if hosts and state.exists() else {}
        # Never release a claimed install on timeout. Its outcome is unknown.
        if job.get("status") == "approved" and job.get("prompt") and not job.get("recheck"):
            job.update(status="expired")
        if job.get("status") in ("queued", "approved", "checking", "review", "evacuation") and time.time() >= job["until"]:
            job.update(status="expired")
        if job.get("status") in ("confirm-reboot", "reboot-approved") and time.time() >= job["until"]:
            job.update(status="skipped")
        return job

    def save(job):
        with lock:
            temp = state.with_suffix(".tmp")
            temp.write_text(json.dumps(job))
            temp.replace(state)

    def advance(job):
        nonlocal worker
        if job["status"] not in DRAIN or (worker and worker.is_alive()):
            return

        def run():
            try:
                if job["status"] == "submitting":
                    raise ValueError("Unknown submission outcome.")
                drain(cfg, job, save)
            except Exception as exc:
                app.logger.error("Evacuation stopped on %s (%s)", job["host"], type(exc).__name__)
                job.update(status="failed", error="Evacuation stopped. Check guest placement and the activity log before starting a new review. No updates submitted.")
                save(job)

        worker = threading.Thread(target=run, daemon=True)
        worker.start()

    @app.route("/host-updates/<host>", methods=["GET", "POST"])
    def host_updates(host):
        if host not in hosts:
            abort(404)
        with lock:
            job = read()
            here = job.get("host") == host
            online = time.monotonic() - seen.get(host, float("-inf")) < 45
            if request.method == "GET":
                public = {k: job[k] for k in ("id", "status", "packages", "reboot", "until", "error", "target", "totals", "moved", "recheck") if here and k in job}
                if here and "moves" in job:
                    public["moves"] = [{k: v for k, v in m.items() if k != "digest"} for m in job["moves"]]
                if here and job["owner"] == owner() and job["status"] in ("confirm-reboot", "evacuation"):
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
                if body["action"] == "install-reboot":
                    target, = hosts.keys() - {host}
                    job.update(status="planning", target=target)
                else:
                    job.update(status="approved", until=min(job["until"], now + 60))
            elif job["status"] == "evacuation":
                access = [m["spec"]["name"] for m in job["moves"] if m["access"]]
                if body != dict(action="evacuate", id=job["id"], challenge=job["challenge"], access=access):
                    abort(409)
                for move in job["moves"]:
                    spec = move["spec"]
                    collect.check_access(cfg, spec, {"accessConfirmation": spec["name"] if spec["name"] in access else None})
                job.update(status="draining", prompt=True, deadline=now + 7200)
                job.pop("challenge")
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
            advance(job)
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
            if status in DRAIN:
                advance(job)
                return "", 204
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
                if job.get("recheck"):
                    if rows != job["packages"] or time.time() >= job["deadline"]:
                        job.update(status="failed", error=ERRORS["changed"])
                    else:
                        job.update(status="approved", until=int(time.time()) + 60)
                else:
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
