"""Nash Cloud application, behind the trusted TLS proxy."""
import json
import os
import re
import secrets
import threading
import time
from urllib.parse import quote
from datetime import timedelta
from pathlib import Path

import requests
from authlib.integrations.flask_client import OAuth
from flask import Flask, abort, jsonify, redirect, request, session, send_from_directory

from collect import activity, api, collect, power, review, task_ref

private = Path(os.environ["CREDENTIALS_DIRECTORY"])
cfg = json.loads((private / "cloud.json").read_text())
cfg["CA"] = "/opt/nash-cloud/ca.pem"
origin = cfg["ORIGIN"]
app = Flask(__name__, static_folder=None)
app.config.update(SECRET_KEY=cfg["SECRET_KEY"], SESSION_COOKIE_NAME="__Host-nash",
                  SESSION_COOKIE_SECURE=True, SESSION_COOKIE_HTTPONLY=True,
                  SESSION_COOKIE_SAMESITE="Lax", SESSION_REFRESH_EACH_REQUEST=False,
                  PERMANENT_SESSION_LIFETIME=timedelta(hours=4), MAX_CONTENT_LENGTH=2048)
oidc = OAuth(app).register(
    "pocket", client_id=cfg["CLIENT_ID"],
    server_metadata_url=cfg["ISSUER"] + "/.well-known/openid-configuration",
    client_kwargs={"scope": "openid", "code_challenge_method": "S256",
                   "token_endpoint_auth_method": "none"})
state = {"loading": False}
lock = threading.Lock()


def refresh():
    if not lock.acquire(False):
        return
    state["loading"] = True
    try:
        data = collect(cfg)
        if not data["nodes"]:
            raise ValueError
        state.update(data=data, error=None)
    except Exception as exc:
        app.logger.error("Inventory failed (%s)", type(exc).__name__)
        state["error"] = "Inventory unavailable. Check the Proxmox connection."
    finally:
        state["loading"] = False
        lock.release()


@app.before_request
def authorize():
    if request.remote_addr != cfg["PROXY"] or "https://" + request.host != origin:
        abort(403)
    if request.method == "POST" and request.headers.get("Origin") != origin:
        abort(403)
    if request.endpoint == "callback":
        return
    if session.get("sub") != cfg["SUBJECT"]:
        if request.path == "/" and request.method == "GET":
            session.clear()
            return oidc.authorize_redirect(origin + "/callback")
        abort(401)


@app.after_request
def secure(response):
    response.headers.update({
        "Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
        "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY",
        "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; font-src 'self' data:; "
                                   "style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'"
    })
    return response


@app.get("/callback")
def callback():
    try:
        claims = oidc.authorize_access_token()["userinfo"]
    except Exception:
        session.clear()
        abort(403, "Sign-in failed. Return to the console home page and sign in again.")
    session.clear()
    if claims.get("iss") != cfg["ISSUER"] or claims.get("sub") != cfg["SUBJECT"]:
        abort(403)
    session.permanent = True
    session["sub"] = claims["sub"]
    return redirect("/")


@app.post("/logout")
def logout():
    session.clear()
    return 'Signed out of Nash Cloud. <a href="/">Sign in again</a>'


@app.get("/")
def home():
    return send_from_directory("dist", "index.html")


@app.get("/assets/<path:name>")
def asset(name):
    return send_from_directory("dist/assets", name)


@app.get("/api")
def inventory():
    if not state.get("data") and not state["loading"] and not state.get("error"):
        refresh()
    return jsonify(state.copy())


@app.post("/refresh")
def update():
    refresh()
    return "", 204


# Only PVE can supply the task ID and host. Retain recent tasks as the cluster list rotates.
log_tasks = {}
log_lock = threading.Lock()
private_line = re.compile(
    r"password|passwd|secret|token|credential|authorization|api[_-]?key|private key|"
    r"bearer\s|://[^/\s]+@|[A-Za-z0-9+/=_-]{80,}", re.I)


@app.get("/activity")
def recent_tasks():
    try:
        records = api(cfg, "/cluster/tasks")
        rows = activity(records)
        with log_lock:
            for row, record in zip(rows, records):
                log_tasks.pop(row["ref"], None)
                log_tasks[row["ref"]] = (row["node"], record["upid"])
            while len(log_tasks) > 512:
                log_tasks.pop(next(iter(log_tasks)))
        return jsonify(rows)
    except (requests.RequestException, KeyError, ValueError):
        return jsonify(error="Could not refresh cluster tasks."), 502


@app.get("/activity/<ref>")
def task_log(ref):
    start = request.args.get("start", "0")
    if not re.fullmatch(r"[0-9]{1,9}", start):
        abort(400)
    with log_lock:
        entry = log_tasks.get(ref)
    if not entry:
        return jsonify(error="Task is outside the recent activity list."), 404
    node, upid = entry
    if not re.fullmatch(r"[\w.-]+", node) or not upid.startswith(f"UPID:{node}:"):
        abort(400)
    base = f"/nodes/{node}/tasks/{quote(upid, safe='')}"
    try:
        status = api(cfg, base + "/status")
        chunk = api(cfg, base + f"/log?start={int(start)}&limit=200")
        lines = [{"n": line["n"], "text": "[sensitive line hidden]" if private_line.search(line["t"])
                  else line["t"][:4096]} for line in chunk]
        return jsonify(lines=lines, more=len(chunk) == 200, running=status["status"] == "running")
    except (requests.RequestException, KeyError, TypeError, ValueError):
        return jsonify(error="Cannot read this task log from Proxmox."), 502


@app.post("/power")
def change():
    body = request.get_json()
    if not isinstance(body, dict):
        abort(400)
    try:
        task = power(cfg, body)
    except ValueError as exc:
        return jsonify(error=str(exc)), 409
    except requests.RequestException:
        return jsonify(error="Could not confirm acceptance. Check Proxmox tasks before retrying."), 502
    app.logger.warning("Accepted %s for guest %s", body["action"], body["id"])
    return jsonify(task=task, log=task_ref(task)), 202


@app.route("/automation", methods=["GET", "POST"])
def automation():
    import socket
    body = request.get_json() if request.method == "POST" else {}
    if not isinstance(body, dict) or (request.method == "POST" and not body):
        abort(400)
    try:
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(4)
            client.connect("/run/nash-runner/control")
            client.sendall(json.dumps(body, ensure_ascii=False).encode() + b"\n")
            with client.makefile("rb") as stream:
                result = json.loads(stream.readline(1048576))
        return jsonify(result), 400 if "error" in result else 200
    except (OSError, ValueError):
        return jsonify(error="Automation worker unavailable. Refresh before retrying."), 503


# The service runs one threaded worker. A restart invalidates pending reviews.
reviews = {}
tasks = {}
operations = threading.Lock()


@app.post("/guest/<phase>")
def guest_action(phase):
    body = request.get_json()
    if phase not in ("review", "confirm") or not isinstance(body, dict):
        abort(400)
    key = body.get("review")
    if phase == "confirm" and (not isinstance(key, str) or set(body) - {"review", "confirmation"}):
        abort(400)
    if not operations.acquire(False):
        return jsonify(error="Another guest request is in progress. Review again."), 409
    try:
        now = time.monotonic()
        for cache in (reviews, tasks):
            for token in list(cache):
                if cache[token][0] <= now:
                    del cache[token]
        if phase == "review":
            plan = review(cfg, body)
            key = secrets.token_urlsafe()
            if len(reviews) >= 64:
                reviews.pop(next(iter(reviews)))
            reviews[key] = (now + 120, body, plan)
            return jsonify(review=key, notes=plan[3])
        pending = reviews.pop(key, None)
        if not pending:
            raise ValueError("Review expired or already used. Review again.")
        expires, spec, plan = pending
        if spec["action"] in ("stop", "delete-snapshot"):
            expected = spec["name"] if spec["action"] == "stop" else spec["snapshot"]
            if body.get("confirmation") != expected:
                return jsonify(error="Confirmation did not match. Review again."), 409
        elif "confirmation" in body:
            abort(400)
        if review(cfg, spec) != plan or expires <= time.monotonic():
            raise ValueError("The plan changed or expired. Review again.")
        for token, (_, other, _) in list(reviews.items()):
            if other["id"] == spec["id"]:
                del reviews[token]
        method = "DELETE" if spec["action"] == "delete-snapshot" else "POST"
        task = api(cfg, plan[0], method, data=plan[1])
        app.logger.warning("Accepted %s for guest %s on %s, target %s",
                           spec["action"], spec["id"], spec["host"], plan[1].get("target", "-"))
        if not isinstance(task, str) or not task.startswith("UPID:"):
            return jsonify(error="Check the Activity log before retrying. No task ID returned."), 502
        ref = secrets.token_urlsafe()
        tasks[ref] = (now + 86400, spec, task)
        return jsonify(task=ref, log=task_ref(task)), 202
    except ValueError as exc:
        return jsonify(error=str(exc) if type(exc) is ValueError else "Invalid Proxmox response."), 409
    except (requests.RequestException, KeyError):
        return jsonify(error="Proxmox did not confirm the request. Check Activity log before retrying."), 502
    finally:
        operations.release()


@app.get("/guest/task/<ref>")
def task_status(ref):
    entry = tasks.get(ref)
    if not entry or entry[0] <= time.monotonic():
        return jsonify(error="Task tracking expired. Check Activity log."), 404
    _, spec, task = entry
    try:
        path = f"/nodes/{spec['host']}/tasks/{quote(task, safe='')}/status"
        status = api(cfg, path)
        if status.get("status") == "running":
            return jsonify(status="running")
        if status.get("exitstatus") != "OK":
            return jsonify(status="failed")
        if spec["action"] in ("migrate", "stop"):
            # HA can accept a move before the guest arrives.
            guests = api(cfg, "/cluster/resources?type=vm")
            moving = spec["action"] == "migrate"
            node, desired = (spec["target"], spec["state"]) if moving else (spec["host"], "stopped")
            if not any((g.get("vmid"), g.get("name"), g.get("type"), g.get("node"), g.get("status")) ==
                       (spec["id"], spec["name"], spec["kind"], node, desired) for g in guests):
                return jsonify(status="placement" if moving else "stopping")
        if spec["action"] == "delete-snapshot":
            snapshots = api(cfg, "/nodes/{host}/{kind}/{id}/snapshot".format(**spec))
            if any(s["name"] == spec["snapshot"] for s in snapshots):
                return jsonify(status="failed")
        return jsonify(status="completed")
    except (requests.RequestException, ValueError, KeyError):
        return jsonify(error="Could not read task status. Check Activity log."), 502


@app.post("/guest/recovery")
def recovery_check():
    from collect import recovery
    body = request.get_json()
    if not isinstance(body, dict):
        abort(400)
    try:
        return jsonify(recovery(cfg, body))
    except (requests.RequestException, KeyError):
        return jsonify(error="Could not verify source or destination with Proxmox."), 502
    except ValueError as exc:
        return jsonify(error=str(exc) if type(exc) is ValueError else "Invalid response."), 409
