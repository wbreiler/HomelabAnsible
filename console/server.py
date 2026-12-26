"""Nash Cloud application, behind the trusted TLS proxy."""
import json
import os
import re
import secrets
import ssl
import threading
import time
from urllib.parse import quote, urlencode
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from authlib.integrations.flask_client import OAuth
from flask import Flask, abort, jsonify, redirect, request, session, send_from_directory

import host_updates
from collect import restore_record, verify_placement, OfflineRequired, snapshot_impact, retention_preview, migration_check, disk_check, backup_members, startup_overview, private_line, activity, api, check_access, collect, disk_id, live_guest, managed, network_fields, pick, review, task_ref, user_snapshot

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
    if request.endpoint == "host_worker":
        return  # Direct worker route checks the source address and per-host credential.
    if request.remote_addr != cfg["PROXY"] or "https://" + request.host != origin:
        abort(403)
    if request.method == "POST" and request.headers.get("Origin") != origin:
        abort(403)
    if request.endpoint == "callback":
        return
    if session.get("sub") != cfg["SUBJECT"] or console_owner() in revoked:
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
    session["sid"] = secrets.token_urlsafe()
    return redirect("/")


@app.post("/logout")
def logout():
    with console_lock:
        revoked[console_owner()] = time.monotonic() + app.permanent_session_lifetime.total_seconds()
        for owner, stop in consoles.values():
            if owner == console_owner():
                stop.set()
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


def register_tasks(records):
    rows = activity(records)
    with log_lock:
        for row, record in zip(rows, records):
            log_tasks.pop(row["ref"], None)
            log_tasks[row["ref"]] = (row["node"], record["upid"])
        while len(log_tasks) > 512:
            log_tasks.pop(next(iter(log_tasks)))
    return rows


@app.get("/activity")
def recent_tasks():
    try:
        records = api(cfg, "/cluster/tasks")
        return jsonify(register_tasks(records))
    except (requests.RequestException, KeyError, ValueError):
        return jsonify(error="Could not refresh cluster tasks."), 502


def task_page(nodes, vmid, archive=None):
    page = request.args.get("page", "0")
    if not re.fullmatch(r"[0-9]{1,5}", page):
        abort(400)
    query = dict(source="archive" if archive is not None else "all", limit=51, start=int(page) * 50)
    if vmid:
        query["vmid"] = vmid
    if archive is not None:
        query.update(archive)
    records = []
    for node in nodes:
        name = node["node"]
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]*", name):
            abort(400)
        batch = api(cfg, f"/nodes/{name}/tasks?" + urlencode(query))
        if any(t["node"] != name or not t["upid"].startswith(f"UPID:{name}:")
               or (vmid and str(t.get("id")) != vmid) for t in batch):
            raise ValueError("Unexpected task scope")
        records.append(batch)
    rows = register_tasks([t for batch in records for t in batch[:50]])
    return jsonify(rows=sorted(rows, key=lambda t: t["starttime"], reverse=True),
                   more=any(len(batch) > 50 for batch in records))


@app.get("/activity/archive")
def archived_tasks():
    args = request.args
    if set(args) - {"page", "host", "vmid", "type", "status", "since", "until"}:
        abort(400)
    nodes = (state.get("data") or {}).get("nodes", [])
    if not nodes:
        return jsonify(error="Refresh host inventory before searching."), 503
    if args.get("host"):
        nodes = [n for n in nodes if n["node"] == args["host"]]
        if not nodes:
            abort(400)
    vmid = args.get("vmid", "")
    if vmid and not re.fullmatch(r"[1-9][0-9]{2,8}", vmid):
        abort(400)
    filters = {}
    if args.get("type"):
        if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,63}", args["type"]):
            abort(400)
        filters["typefilter"] = args["type"]
    if args.get("status"):
        if args["status"] not in ("ok", "error", "warning", "unknown"):
            abort(400)
        filters["statusfilter"] = args["status"]
    for key in ("since", "until"):
        if args.get(key):
            if not re.fullmatch(r"[0-9]{1,10}", args[key]):
                abort(400)
            filters[key] = int(args[key])
    if filters.get("since", 0) > filters.get("until", int(time.time())):
        abort(400)
    try:
        return task_page(nodes, vmid, filters)
    except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError):
        return jsonify(error="Could not read all selected task archives. Try one host."), 502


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
        lines = []
        for line in chunk:
            text = "[sensitive line hidden]" if private_line.search(line["t"]) else line["t"]
            lines.append(dict(n=line["n"], text=text[:4096]))
            if len(text) > 4096:
                lines[-1]["truncated"] = True
        if status["status"] not in ("running", "stopped"):
            raise ValueError("Unknown task state")
        result = None
        if status["status"] == "stopped":
            exit_status = status.get("exitstatus")
            if exit_status == "OK":
                result = "success"
            elif re.fullmatch(r"WARNINGS: [0-9]+", exit_status or ""):
                result = "warning"
            elif exit_status:
                result = "error"
        return jsonify(lines=lines, more=len(chunk) == 200, running=status["status"] == "running", result=result)
    except (requests.RequestException, KeyError, TypeError, ValueError):
        return jsonify(error="Cannot read this task log from Proxmox."), 502


@app.route("/automation", methods=["GET", "POST"])
def automation():
    import socket
    body = request.get_json() if request.method == "POST" else {}
    if not isinstance(body, dict) or (request.method == "POST" and not body):
        abort(400)
    if body.get("action") == "preview" and isinstance(body.get("spec"), dict):
        try:
            check_access(cfg, body["spec"], body)
        except ValueError as exc:
            return jsonify(error=str(exc)), 409
        body.pop("accessConfirmation", None)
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


def track_task(spec, task):
    # Caller holds operations. Keep native task IDs inside the server.
    parts = task.split(":", 2) if isinstance(task, str) else []
    if (len(parts) != 3 or parts[0] != "UPID" or not parts[2] or
            not re.fullmatch(r"[\w.-]+", parts[1]) or
            (parts[1] != spec["host"] and not any(n["node"] == parts[1] for n in (state.get("data") or {}).get("nodes", [])))):
        return jsonify(error="No valid task reference returned. Check Activity log before retrying."), 502
    now = time.monotonic()
    for token, entry in list(tasks.items()):
        if entry[0] <= now:
            del tasks[token]
    ref = secrets.token_urlsafe()
    tasks[ref] = (now + 86400, spec, task)
    return jsonify(task=ref, log=task_ref(task)), 202


@app.post("/guest/<phase>")
def guest_action(phase):
    body = request.get_json()
    if phase not in ("review", "confirm") or not isinstance(body, dict):
        abort(400)
    key = body.get("review")
    if phase == "confirm" and (not isinstance(key, str) or set(body) - {"review", "confirmation", "accessConfirmation"}):
        abort(400)
    if not operations.acquire(False):
        return jsonify(error="Another guest request is in progress. Review again."), 409
    try:
        now = time.monotonic()
        for token in list(reviews):
            if reviews[token][0] <= now:
                del reviews[token]
        if phase == "review":
            if body.get("action") == "delete-snapshot" and type(body.get("created")) is not int:
                raise ValueError("Refresh and select the exact snapshot before reviewing deletion.")
            # Capacity readings vary. Confirmation reruns the checks against fresh data.
            capacity = []
            plan = review(cfg, body, capacity=capacity)
            key = secrets.token_urlsafe()
            if len(reviews) >= 64:
                reviews.pop(next(iter(reviews)))
            reviews[key] = (now + 120, body, plan)
            return jsonify(review=key, notes=plan[3], capacity=capacity)
        pending = reviews.pop(key, None)
        if not pending:
            raise ValueError("Review expired or already used. Review again.")
        expires, spec, plan = pending
        check_access(cfg, spec, body)
        if spec["action"] in ("stop", "reset", "delete-snapshot"):
            expected = spec["name"] if spec["action"] != "delete-snapshot" else spec["snapshot"]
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
        return track_task(spec, task)
    except ValueError as exc:
        return jsonify(error=str(exc) if type(exc) in (ValueError, OfflineRequired) else "Invalid Proxmox response."), 409
    except (requests.RequestException, KeyError):
        return jsonify(error="Proxmox did not confirm the request. Check Activity log before retrying."), 502
    finally:
        operations.release()


def backup_result(spec, task, status):
    vmid, host, kind = spec["id"], spec["host"], spec["kind"]
    prefix = "vm" if kind == "qemu" else "ct"
    if (status.get("upid") != task or status.get("node") != host or
            status.get("type") != "vzdump" or str(status.get("id")) != str(vmid)):
        return jsonify(status="unverified", reason="Backup task identity could not be confirmed.")

    path = f"/nodes/{host}/tasks/{quote(task, safe='')}/log"
    markers = []
    for offset in range(0, 4000, 200):
        page = api(cfg, f"{path}?start={offset}&limit=200")
        for number, line in enumerate(page, offset + 1):
            if line["n"] != number:
                return jsonify(status="unverified", reason="Backup output is incomplete.")
            text = line["t"]
            if text.startswith(("INFO: starting new backup job:", "INFO: Starting Backup of VM",
                                "INFO: creating Proxmox Backup Server archive", "INFO: Finished Backup of VM",
                                "ERROR: Backup of VM")):
                markers.append("" if private_line.search(text) else text)
        if len(page) < 200:
            break
    else:
        return jsonify(status="unverified", reason="Backup output exceeds the review limit.")

    if (len(markers) != 4 or not markers[0].startswith("INFO: starting new backup job: vzdump ") or
            re.findall(r" --storage (\S+)", markers[0]) != ["mnemosyne"] or
            markers[1] != f"INFO: Starting Backup of VM {vmid} ({kind})" or
            not re.fullmatch(rf"INFO: Finished Backup of VM {vmid} \(\d+:\d+:\d+\)", markers[3])):
        return jsonify(status="unverified", reason="Cannot confirm a single completed backup to Mnemosyne.")
    archive = re.fullmatch(rf"INFO: creating Proxmox Backup Server archive '{prefix}/{vmid}/([0-9TZ:-]{{20}})'", markers[2])
    if not archive:
        return jsonify(status="unverified", reason="Cannot identify the created archive.")
    date = archive[1]
    try:
        stamp = int(datetime.strptime(date, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp())
    except ValueError:
        return jsonify(status="unverified", reason="Invalid archive timestamp.")
    backups = api(cfg, f"/nodes/{host}/storage/mnemosyne/content?content=backup&vmid={vmid}")
    try:
        verified = restore_record(backups, f"mnemosyne:backup/{prefix}/{vmid}/{date}", stamp, kind)
    except ValueError as exc:
        return jsonify(status="unverified", reason=str(exc))
    return jsonify(status="completed", backup=f"{cfg['PBS_STORE']}/{prefix}/{vmid}/{stamp}", verified=verified == "ok")


def snapshot_result(spec, task, status):
    def unknown(reason):
        return jsonify(status="unverified", reason=reason)

    vmid, host, kind = spec["id"], spec["host"], spec["kind"]
    name = spec["snapshot"]
    deleting = spec["action"] == "delete-snapshot"
    verb = ("qm" if kind == "qemu" else "vz") + ("delsnapshot" if deleting else "snapshot")
    if (not user_snapshot(name) or status.get("upid") != task or status.get("node") != host or
            status.get("type") != verb or str(status.get("id")) != str(vmid)):
        return unknown("Snapshot task identity could not be confirmed.")
    guests = [g for g in api(cfg, "/cluster/resources?type=vm") if g["vmid"] == vmid]
    if len(guests) != 1 or guests[0].get("template") or (
            guests[0]["node"], guests[0]["type"], guests[0].get("name")) != (host, kind, spec["name"]):
        return unknown("Guest identity or placement changed.")
    path = f"/nodes/{host}/{kind}/{vmid}/snapshot"
    points = api(cfg, path)
    matches = [p for p in points if p["name"] == name]
    if sum(p["name"] == "current" for p in points) != 1:
        return unknown("Snapshot inventory is incomplete.")
    if deleting:
        if matches or any(p.get("parent") == name for p in points):
            return unknown("The snapshot name or a reference to it is still present.")
        return jsonify(status="completed", removed=name)
    if len(matches) != 1 or matches[0].get("snapstate"):
        return unknown("The snapshot is missing, busy or ambiguous.")
    point = matches[0]
    created = point.get("snaptime")
    start = status.get("starttime")
    if type(start) is not int or type(created) is not int or not 0 < start <= created:
        return unknown("Snapshot creation time does not match the task.")
    query = urlencode(dict(source="archive", vmid=vmid, typefilter=verb, since=start, limit=50))
    records = [r for r in api(cfg, f"/nodes/{host}/tasks?{query}") if r["upid"] == task]
    if (len(records) != 1 or records[0].get("starttime") != start or
            type(records[0].get("endtime")) is not int or records[0]["endtime"] < created):
        return unknown("Cannot tie this snapshot to the completed task in the archive.")
    saved = api(cfg, path + "/" + name + "/config")
    if (saved.get("snaptime") != created or saved.get("snapstate") or
            saved.get("name" if kind == "qemu" else "hostname") != spec["name"]):
        return unknown("Saved snapshot identity or creation time changed.")
    memory = spec.get("memory", False)
    marker = point.get("vmstate", 0 if kind == "lxc" else None)
    if marker not in (0, 1) or bool(marker) != memory or bool(saved.get("vmstate")) != memory:
        return unknown("Saved RAM metadata does not match the request. Check the snapshot contents.")
    return jsonify(status="completed", snapshot=name, created=created, memory=memory)


@app.get("/guest/task/<ref>")
def task_status(ref):
    entry = tasks.get(ref)
    if not entry or entry[0] <= time.monotonic():
        return jsonify(error="Task tracking expired. Check Activity log."), 404
    _, spec, task = entry
    try:
        node = task.split(":", 2)[1]
        path = f"/nodes/{node}/tasks/{quote(task, safe='')}/status"
        status = api(cfg, path)
        if status.get("status") == "running":
            return jsonify(status="running")
        if status.get("status") != "stopped":
            return jsonify(error="Cannot verify the task state. Check Activity log."), 502
        if re.fullmatch(r"WARNINGS: [0-9]+", status.get("exitstatus") or ""):
            return jsonify(status="warning")
        if status.get("exitstatus") != "OK":
            return jsonify(status="failed")
        if spec["action"] in ("pause", "resume"):
            current = api(cfg, f"/nodes/{spec['host']}/qemu/{spec['id']}/status/current")
            expected = "paused" if spec["action"] == "pause" else "running"
            if current.get("name") != spec["name"] or current.get("qmpstatus") != expected:
                return jsonify(status="failed")
        if spec["action"] in ("migrate", "stop", "start", "shutdown", "reboot"):
            # HA can accept a move before the guest arrives.
            guests = api(cfg, "/cluster/resources?type=vm")
            moving = spec["action"] == "migrate"
            node = spec["target"] if moving else spec["host"]
            desired = spec["state"] if moving else "stopped" if spec["action"] in ("stop", "shutdown") else "running"
            matches = [g for g in guests if g.get("vmid") == spec["id"]]
            current = matches[0] if len(matches) == 1 else {}
            if current and (current.get("template") or (current.get("name"), current.get("type")) != (spec["name"], spec["kind"])):
                return jsonify(error="Guest identity changed. Check Activity log."), 409
            observed = pick(current, "node status")
            if (current.get("node"), current.get("status")) != (node, desired):
                return jsonify(status="placement" if moving else "stopping" if desired == "stopped" else "starting", observed=observed,
                               target=node, desired=desired)
            if moving:
                try:
                    verify_placement(cfg, current)
                except ValueError as exc:
                    if type(exc) is not ValueError:
                        raise
                    return jsonify(status="placement", observed=observed, target=node, desired=desired, reason=str(exc))
            return jsonify(status="completed", observed=observed)
        if spec["action"] in ("snapshot", "delete-snapshot"):
            return snapshot_result(spec, task, status)
        if spec["action"] == "backup":
            return backup_result(spec, task, status)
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


RULE_FIELDS = "pos enable type action iface macro proto ipversion source sport dest dport log icmp-type"
ACL_FIELDS = "path type ugid roleid propagate"
CLUSTER_VIEWS = {
    "permissions": ("access/acl", ACL_FIELDS),
    "usage": ("cluster/resources?type=vm", "vmid name node type template status uptime cpu maxcpu mem maxmem "
              "disk maxdisk diskread diskwrite netin netout"),
    "quorum": ("cluster/status", "name type nodeid online quorate nodes version ip"),
    "hastatus": ("cluster/ha/status/current", "id type node state status request_state crm_state max_restart max_relocate "
                 "failback auto-rebalance maintenance-requested maintenance-request-queued"),
    "affinity": ("cluster/ha/rules", "rule type resources nodes strict affinity order disable"),
    "firewall": ("cluster/firewall/rules", RULE_FIELDS),
    "macros": ("cluster/firewall/macros", "macro descr"),
    "defaults": ("cluster/firewall/options", "enable policy_in policy_out policy_forward ebtables log_ratelimit"),
    "aliases": ("cluster/firewall/aliases", "name cidr"),
    "ipsets": ("cluster/firewall/ipset", "name"),
    "pci": ("cluster/mapping/pci", "id mdev live-migration-capable"),
    "usb": ("cluster/mapping/usb", "id"),
    "directories": ("cluster/mapping/dir", "id"),
    "zones": ("cluster/sdn/zones", "zone type bridge mtu nodes ipam"),
    "vnets": ("cluster/sdn/vnets", "vnet zone tag vlanaware isolate-ports"),
    "roles": ("access/roles", "roleid privs special"),
    "domains": ("access/domains", "realm type default"),
    "pools": ("pools", "poolid"),
    "stores": ("storage", "storage type content nodes shared disable"),
    "targets": ("cluster/notifications/targets", "name type disable origin"),
    "matchers": ("cluster/notifications/matchers", "name mode target match-severity disable"),
}


def firewall_members(path, group=False):
    name = request.args.get("name", "")
    if len(request.args.getlist("name")) != 1 or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{1,63}", name):
        abort(400)
    if group and len(name) > 18:
        abort(400)
    field = "group" if group else "name"
    if not any(row[field] == name for row in api(cfg, path)):
        abort(404)
    fields = RULE_FIELDS if group else "cidr nomatch"
    return jsonify([pick(row, fields) for row in api(cfg, path + "/" + name)])


def cluster_membership():
    result = {}
    for key, path, fields in (
        ("status", "status", CLUSTER_VIEWS["quorum"][1]),
        ("members", "config/nodes", "name nodeid quorum_votes " + " ".join(f"ring{i}_addr" for i in range(8))),
        ("transport", "config/totem", "cluster_name config_version ip_version link_mode secauth version"),
        ("device", "config/qdevice", "Algorithm Model State Tie-breaker"),
    ):
        try:
            data = api(cfg, "/cluster/" + path)
            if key in ("status", "members"):
                result[key] = [pick(r, fields) for r in data] if data else None
            else:
                result[key] = pick(data, fields) if isinstance(data, dict) else None
                if key == "device" and result[key] and "QNetd host" in data:
                    result[key]["QNetd host"] = data["QNetd host"]
        except (requests.RequestException, TypeError, ValueError, KeyError):
            result[key] = None
    return jsonify(**result, checked=int(time.time()))


def datacenter_options():
    data = api(cfg, "/cluster/options")
    rows = []
    for key, fields in (
        ("migration", "type network"), ("replication", "type network"),
        ("bwlimit", "default clone migration move restore"),
        ("ha", "shutdown_policy"), ("crs", "ha ha-rebalance-on-start ha-auto-rebalance "
         "ha-auto-rebalance-threshold ha-auto-rebalance-method ha-auto-rebalance-hold-duration ha-auto-rebalance-margin"),
        ("next-id", "lower upper"), ("general", "keyboard mac_prefix max_workers console language"),
    ):
        group = data if key == "general" else data.get(key, {})
        if key == "bwlimit" and isinstance(group, str):
            group = dict(p.split("=", 1) for p in group.split(",") if "=" in p)
        if not isinstance(group, dict):
            raise ValueError("Unexpected option format")
        rows.extend(dict(Group=key, Option=k, Value=group.get(k)) for k in fields.split())
    return jsonify(rows)


def schedule_preview():
    checked = int(time.time())
    end = checked + 86400
    failures = (requests.RequestException, ValueError, TypeError, KeyError, AttributeError)
    starts, jobs, warnings = {}, [], []
    for kind in ("backup", "replication"):
        try:
            entries = api(cfg, "/cluster/" + kind)
        except failures:
            warnings.append(f"Cannot read {kind} schedules.")
            continue
        for entry in entries:
            if not (entry.get("enabled") if kind == "backup" else not entry.get("disable")):
                continue
            job = entry["id"]
            schedule = entry.get("schedule")
            if not schedule:
                warnings.append(f"No explicit schedule for {job}.")
                continue
            if schedule not in starts:
                try:
                    query = urlencode(dict(schedule=schedule, iterations=100))
                    times = [r["timestamp"] for r in api(cfg, "/cluster/jobs/schedule-analyze?" + query)]
                    if not times or any(type(t) is not int for t in times):
                        raise ValueError
                    if times[-1] < end:
                        warnings.append(f"Only the first {len(times)} starts available for {schedule}.")
                    starts[schedule] = [t for t in times if checked <= t < end]
                except failures:
                    starts[schedule] = []
                    warnings.append(f"Cannot expand {schedule}.")
            guests = None
            try:
                if kind == "backup":
                    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", job):
                        raise ValueError
                    tree = api(cfg, "/cluster/backup/" + job + "/included_volumes")
                    guests = [m["vmid"] for m in backup_members(tree)]
                else:
                    guests = [int(entry["guest"])]
            except failures:
                warnings.append(f"Guest selection unknown for {job}.")
            jobs.append(dict(kind=kind, id=job, schedule=schedule, guests=guests))
    return jsonify(checked=checked, starts=starts, jobs=jobs, warnings=warnings)


def notification_rule(expr, fields, depth=0):
    unknown = {"op": "unknown"}
    if depth > 10 or not isinstance(expr, dict) or len(expr) != 1:
        return unknown
    op, item = next(iter(expr.items()))
    if op == "constant" and type(item) is bool:
        return {"op": op, "value": item}
    if op == "not":
        return {"op": op, "args": [notification_rule(item, fields, depth + 1)]}
    if op in ("all-of", "any-of", "one-of") and isinstance(item, list) and item:
        return {"op": op, "args": [notification_rule(child, fields, depth + 1) for child in item]}
    if op != "match" or not isinstance(item, dict):
        return unknown
    if item.get("type") == "calendar":
        return {"op": "calendar"}
    if item.get("type") == "field" and "regex" in item:
        return {"op": "regex"}
    if item.keys() == {"type", "severities"} and item["type"] == "severity":
        field, values = "severity", item["severities"]
    elif item.keys() == {"type", "field", "values"} and item["type"] == "field":
        field, values = item["field"], item["values"]
        if field == "severity":
            return unknown
    else:
        return unknown
    if isinstance(field, str) and isinstance(values, list) and values and all(v in fields.get(field, []) for v in values):
        return {"op": field, "values": values}
    return unknown


def notification_routes():
    base = "/cluster/notifications/"
    fields = {"severity": ["error", "warning", "notice", "info", "unknown"]}
    metadata = api(cfg, base + "matcher-field-values")
    for key in ("type", "hostname", "job-id"):
        fields[key] = sorted({r["value"] for r in metadata if r["field"] == key
                              and re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", r["value"])})
    targets = [pick(t, "name type disable origin") for t in api(cfg, base + "targets")]
    matchers = []
    for row in api(cfg, base + "matchers"):
        name = row["name"]
        if not isinstance(row["target"], list) or not all(isinstance(t, str) for t in row["target"]):
            raise ValueError
        matcher = pick(row, "name target disable")
        matcher["rule"] = {"op": "unknown"}
        matchers.append(matcher)
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}", name):
            continue
        try:
            detail = api(cfg, base + "matchers/" + name + "?migrate-to-expression=1")
            if detail["name"] == name and detail["target"] == row["target"] and detail.get("disable", 0) == row.get("disable", 0):
                matcher["rule"] = notification_rule(json.loads(detail["expression"]), fields)
        except (requests.RequestException, TypeError, ValueError, KeyError, RecursionError):
            continue
    return jsonify(fields=fields, targets=targets, matchers=matchers)


def mapping_checks(path, fields, entries):
    by_id = {e["id"]: e for e in entries}
    if len(by_id) != len(entries):
        raise ValueError("Duplicate mapping")
    hosts = [n["node"] for n in (state.get("data") or {}).get("nodes", [])]
    if not hosts or len(set(hosts)) != len(hosts) or any(not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]*", h) for h in hosts):
        raise ValueError("Invalid host inventory")
    rows, unavailable = [], []
    for host in hosts:
        try:
            data = api(cfg, "/" + path + "?" + urlencode({"check-node": host}))
            checked = {e["id"]: e for e in data}
            if len(checked) != len(data) or checked.keys() != by_id.keys() or any(
                    not e.get("digest") or checked[key].get("digest") != e["digest"] for key, e in by_id.items()):
                raise ValueError("Mapping inventory changed")
        except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError):
            unavailable.append(host)
            continue
        for key, entry in checked.items():
            issues = entry.get("errors" if path.endswith("/usb") else "checks")
            result = "Unknown"
            if isinstance(issues, list) and all(isinstance(v, dict) and v.get("severity") in ("error", "warning") for v in issues):
                if not issues:
                    result = "No issues reported"
                elif any(v["severity"] == "error" for v in issues):
                    result = "Error"
                elif len(issues) == 1 and issues[0].get("message") == f"No mapping for node {host}.":
                    result = "Not mapped"
                else:
                    result = "Warning"
            rows.append(dict(host=host, id=key, result=result))
    return jsonify(mappings=[pick(e, fields) for e in entries], checks=rows, unavailable=unavailable)


@app.get("/cluster/<view>")
def cluster_view(view):
    try:
        if view == "notifications":
            return notification_routes()
        if view == "schedules":
            return schedule_preview()
        if view == "membership":
            return cluster_membership()
        if view == "options":
            return datacenter_options()
        if view in ("users", "usergroups", "tokens"):
            if view == "usergroups":
                rows = [pick(g, "groupid users") for g in api(cfg, "/access/groups")]
            else:
                users = api(cfg, "/access/users?full=1")
                if view == "users":
                    rows = [pick(u, "userid enable expire groups realm-type") for u in users]
                else:
                    rows = [dict(owner=u["userid"], enabled=u.get("enable"), ownerExpiry=u.get("expire"),
                                 **pick(t, "tokenid expire privsep"))
                            for u in users for t in (u.get("tokens") or [])]
            try:
                assignments = [pick(a, ACL_FIELDS) for a in api(cfg, "/access/acl")]
            except (requests.RequestException, TypeError, ValueError, KeyError):
                assignments = None
            return jsonify(rows=rows, assignments=assignments, checked=int(time.time()))
        if view == "groups":
            return firewall_members("/cluster/firewall/groups", group=True)
        if view == "ipsets" and "name" in request.args:
            return firewall_members("/cluster/firewall/ipset")
        if view not in CLUSTER_VIEWS:
            abort(404)
        path, fields = CLUSTER_VIEWS[view]
        data = api(cfg, "/" + path)
        if view in ("pci", "usb", "directories") and request.args.get("checks") == "1":
            return mapping_checks(path, fields, data)
        return jsonify([pick(row, fields) for row in (data if isinstance(data, list) else [data])])
    except (requests.RequestException, TypeError, ValueError, KeyError):
        return jsonify(error="Cluster data unavailable."), 502


AGENT_READS = {"interfaces": "network-get-interfaces", "os": "get-osinfo", "filesystems": "get-fsinfo"}


def counters(values, fields):
    return {k: v for k, v in pick(values, fields).items() if type(v) is int and 0 <= v < 2**53}


def processor_report(row, base, nodes):
    vm = row["type"] == "qemu"
    current = api(cfg, base + "/config?current=1")
    if not row.get("name") or current.get("name" if vm else "hostname") != row["name"]:
        raise ValueError("Guest changed")
    keys = "cpu sockets cores vcpus cpulimit cpuunits memory balloon swap shares numa".split()
    settings = [setting_row(r) for r in api(cfg, base + "/pending") if r["key"] in keys]
    pins = {}
    def pin(label, value):
        if label in pins or not isinstance(value, str) or not re.fullmatch(
                r"[0-9]{1,6}(?:-[0-9]{1,6})?(?:,[0-9]{1,6}(?:-[0-9]{1,6})?)*", value):
            pins[label] = "Unverified"
        else:
            pins[label] = value

    if vm and "affinity" in current:
        pin("CPU affinity", current["affinity"])
    if not vm:
        for k, v in current.get("lxc", []):
            if re.fullmatch(r"lxc[.]cgroup2?[.]cpuset[.](cpus|mems)", k):
                pin("Logical CPUs" if k.endswith("cpus") else "NUMA memory nodes", v)
    reports = []
    for node in nodes:
        host = node["node"]
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]*", host):
            raise ValueError("Invalid host")
        report = dict(host=host)
        reports.append(report)
        try:
            status = api(cfg, f"/nodes/{host}/status")
            cpu = status["cpuinfo"]
            report.update(counters(cpu, "sockets cores cpus"), model=cpu.get("model"),
                          memory=counters(status.get("memory", {}), "total available"))
            flags = cpu.get("flags", "").split()
            if flags and all(re.fullmatch(r"[a-zA-Z0-9_.-]{1,64}", f) for f in flags):
                report["flags"] = sorted(set(flags))
        except (requests.RequestException, KeyError, TypeError, ValueError, AttributeError):
            pass
        if vm:
            try:
                models = api(cfg, f"/nodes/{host}/capabilities/qemu/cpu")
                report["models"] = [pick(m, "name vendor custom abstract") for m in models if m["name"]]
            except (requests.RequestException, KeyError, TypeError, ValueError):
                pass
    return jsonify(host=row["node"], settings=settings, pins=pins, hosts=reports)


def guest_runtime(row, current):
    if (current.get("vmid") != row["vmid"] or current.get("name") != row["name"] or
            current.get("type", row["type"]) != row["type"]):
        raise ValueError("Guest identity changed")
    sample = pick(row, "vmid name type node")
    sample["time"] = int(time.time())
    sample.update(counters(current, "uptime cpus mem maxmem swap maxswap disk maxdisk netin netout diskread diskwrite"))
    for key, value in pick(current, "status qmpstatus running-machine running-qemu").items():
        if isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9.+_-]{1,128}", value):
            sample[key] = value
    if "status" not in sample:
        raise ValueError("Missing guest state")
    if type(current.get("cpu")) in (float, int) and 0 <= current["cpu"] <= 1:
        sample["cpu"] = current["cpu"]
    for key, value in pick(current, "pressurecpusome pressurecpufull pressureiosome pressureiofull "
                                   "pressurememorysome pressurememoryfull").items():
        if re.fullmatch(r"[0-9]{1,3}(?:[.][0-9]+)?", str(value)) and float(value) <= 100:
            sample[key] = float(value)
    if row["type"] == "qemu":
        sample.update(counters(current, "memhost balloon balloon_min"))
        info = current.get("ballooninfo")
        if isinstance(info, dict):
            sample["ballooninfo"] = counters(info, "total_mem free_mem last_update major_page_faults minor_page_faults "
                                                   "mem_swapped_in mem_swapped_out")
    return sample


def guest_io(row, base):
    if not managed(cfg, row) or row.get("template"):
        abort(404)
    current = api(cfg, base + "/status/current")
    if (current.get("vmid") != row["vmid"] or current.get("name") != row["name"] or
            current.get("status") != "running" or current.get("qmpstatus", "running") != "running"):
        return jsonify(error="Guest changed or stopped. Refresh the instance inventory."), 409

    sample = pick(row, "vmid name type node")
    sample.update(counters(current, "uptime diskread diskwrite netin netout"), disks={}, adapters={})
    if row["type"] == "qemu":
        for key, values in (current.get("blockstat") or {}).items():
            if re.fullmatch(r"(?:scsi|virtio|sata|ide|efidisk|pflash|tpmstate)\d{1,3}", key):
                fields = "rd_bytes wr_bytes rd_operations wr_operations rd_total_time_ns wr_total_time_ns"
                if values.get("account_failed") is True:
                    fields += " failed_rd_operations failed_wr_operations"
                sample["disks"][key] = counters(values, fields)
        for key, values in (current.get("nics") or {}).items():
            match = re.fullmatch(r"tap" + str(row["vmid"]) + r"i(\d{1,3})", key)
            if match:
                sample["adapters"]["net" + match[1]] = counters(values, "netin netout")
    return jsonify(sample)


def agent_rows(row, base, view):
    guest = live_guest(cfg, dict(id=row["vmid"], kind=row["type"], host=row["node"], name=row["name"]))
    if guest["status"] != "running" or not managed(cfg, guest):
        raise ValueError("VM unavailable")
    data = api(cfg, base + "/agent/" + AGENT_READS[view])["result"]
    if view == "os":
        return [pick(data, "pretty-name name version kernel-release machine")]
    if view == "filesystems":
        return [pick(fs, "mountpoint type total-bytes used-bytes") for fs in data]
    return interface_rows(data)


def interface_rows(data):
    if not isinstance(data, list):
        raise ValueError("No interface data")
    rows = []
    for nic in data:
        base = pick(nic, "name hardware-address")
        if "hardware-address" not in base and "hwaddr" in nic:
            base["hardware-address"] = nic["hwaddr"]
        if not nic.get("ip-addresses"):
            rows.append({**base, **pick(nic, "inet inet6")})
        else:
            rows.extend({**base, **pick(ip, "ip-address ip-address-type prefix")} for ip in nic["ip-addresses"])
    return rows


def firewall_flag(value):
    return {"1": "Enabled", "0": "Disabled"}.get(str(value), "Not set" if value is None else "Unknown")


def network_rows(entries):
    rows = []
    for entry in entries:
        key = entry["key"]
        if not re.fullmatch(r"(?:net|ipconfig)\d+", key):
            continue
        for field, label in (("value", "Current"), ("pending", "Pending")):
            if entry.get(field):
                rows.append(dict(Setting=key, State=label, **network_fields(entry[field])))
        if entry.get("delete"):
            rows.append(dict(Setting=key, State="Pending removal"))
    return rows


def disk_rows(entries):
    rows = []
    for entry in entries:
        key = entry["key"]
        if not re.fullmatch(r"rootfs|(?:virtio|ide|sata|scsi|mp|efidisk|tpmstate|unused)\d+", key):
            continue
        for field in ("value", "pending"):
            if not entry.get(field):
                continue
            source, *settings = entry[field].split(",")
            source = source.removeprefix("file=").removeprefix("volume=")
            storage = source.partition(":")[0]
            if ":" not in source or not re.fullmatch(r"[a-zA-Z][\w.-]*", storage):
                storage = "Empty" if source == "none" else "Host path"
            flags = dict(part.split("=", 1) for part in settings if "=" in part)
            details = pick(flags, "size media cache discard ssd iothread aio backup replicate ro shared acl quota efitype pre-enrolled-keys "
                           "mbps mbps_rd mbps_wr iops iops_rd iops_wr mbps_max mbps_rd_max mbps_wr_max "
                           "iops_max iops_rd_max iops_wr_max iops_max_length iops_rd_max_length iops_wr_max_length")
            for name in ("bps", "bps_rd", "bps_wr", "bps_max_length", "bps_rd_max_length", "bps_wr_max_length",
                         "bps_rd_length", "bps_wr_length", "iops_rd_length", "iops_wr_length", "queues"):
                if re.fullmatch(r"[0-9]+", flags.get(name, "")):
                    details[name] = flags[name]
            for name, allowed in (("rerror", ("ignore", "report", "stop")),
                                  ("werror", ("ignore", "report", "stop", "enospc")),
                                  ("detect_zeroes", ("0", "1")), ("scsiblock", ("0", "1")),
                                  ("snapshot", ("0", "1"))):
                if flags.get(name) in allowed:
                    details[name] = flags[name]
            if flags.get("media") != "cdrom" and disk_id(source):
                details["Volume"] = source
            rows.append({"Device": key, "State": "Current" if field == "value" else "Pending",
                         "Storage": storage, **details})
        if entry.get("delete"):
            rows.append({"Device": key, "State": "Pending removal"})
    return rows


PERIPHERALS = {
    "dev": "Device passthrough", "hostpci": "PCI passthrough", "usb": "USB",
    "serial": "Serial port", "parallel": "Parallel port", "rng": "Random number generator",
    "virtiofs": "Directory sharing", "audio": "Audio", "vga": "Display", "watchdog": "Watchdog",
}


def hardware_rows(entries, raw):
    rows = []
    for entry in entries:
        key = entry["key"]
        kind = key.rstrip("0123456789")
        if kind not in PERIPHERALS and key != "boot":
            continue
        for field, state_name in (("value", "Current"), ("pending", "Pending")):
            if field not in entry or entry[field] is None:
                continue
            value = str(entry[field])
            if key == "boot":
                order = value.removeprefix("order=").split(";")
                if value.startswith("order=") and all(re.fullmatch(r"(?:ide|scsi|sata|virtio|net|hostpci|usb)\d+", d) for d in order):
                    for index, device in enumerate(order, 1):
                        rows.append(dict(Device=device, State=state_name, Role=f"Boot priority {index}"))
                    continue
                role = "Legacy or unrecognized boot order"
            else:
                role = PERIPHERALS[kind]
                source = value.split(",")[0].removeprefix("path=")
                if kind == "dev" and source == "/dev/net/tun":
                    role = "TUN passthrough"
                elif kind == "serial" and source == "socket":
                    role = "Serial socket"
            rows.append(dict(Device=key, State=state_name, Role=role))
        if entry.get("delete"):
            rows.append(dict(Device=key, State="Pending removal", Role=PERIPHERALS.get(kind, "Boot order")))
    for key, value in raw:
        if key == "lxc.mount.entry":
            role = "TUN mount" if value.split()[:1] == ["/dev/net/tun"] else "Custom mount"
        elif key in ("lxc.cgroup2.devices.allow", "lxc.cgroup.devices.allow"):
            role = "Device access rule"
        else:
            continue
        rows.append(dict(Device=key, State="Current", Role=role))
    return rows


def cloudinit_rows(entries):
    rows = []
    for entry in entries:
        key = entry["key"]
        hidden = key in ("cipassword", "sshkeys", "cicustom", "ciuser")
        if not hidden and key not in ("citype", "ciupgrade", "nameserver", "searchdomain") and not re.fullmatch(r"ipconfig\d+", key):
            continue
        row = {"Setting": key}
        for field, label in (("value", "Image"), ("pending", "Pending")):
            if field in entry and entry[field] is not None:
                row[label] = "Configured (hidden)" if hidden else entry[field]
        if entry.get("delete"):
            row["Pending"] = "Removal"
        rows.append(row)
    return rows


SETTINGS = set(("cores sockets cpu cpulimit cpuunits memory balloon swap numa onboot startup "
                "ostype arch machine bios boot scsihw agent hotplug protection unprivileged "
                "features nameserver searchdomain citype ciupgrade keyboard tablet acpi kvm "
                "name hostname tags timezone template console cmode tty shares vcpus").split())


def visible_setting(key):
    return key in SETTINGS or key == "lock" or re.fullmatch(r"(?:net|ipconfig)\d+", key)


def setting_row(entry):
    row = pick(entry, "key value pending delete")
    if row["key"] not in SETTINGS and row["key"] != "lock":
        for field in ("value", "pending"):
            if row.get(field) is not None:
                row[field] = network_summary(row[field])
    return row


def network_summary(value):
    return ", ".join(f"{k}={v}" for k, v in sorted(network_fields(value).items())) or "Hidden"


def comparable(options):
    values = {k: v for k, v in options.items() if k in SETTINGS}
    for key, value in options.items():
        if re.fullmatch(r"(?:net|ipconfig)\d+", key):
            values[key] = network_summary(value)
    for disk in disk_rows({"key": k, "value": v} for k, v in options.items()):
        device = disk.pop("Device")
        disk.pop("State")
        values[device] = ", ".join(f"{k}={v}" for k, v in sorted(disk.items()))
    return values


def pending_changes(entries, include_current=False):
    changes = []
    for entry in entries:
        removing = bool(entry.get("delete"))
        unchanged = not removing and entry.get("pending") is None
        if unchanged and not include_current:
            continue
        key = entry["key"]
        current = entry.get("value")
        change = "None" if unchanged else "Remove" if removing else "Add" if current is None else "Modify"
        if key in SETTINGS:
            setting = key
            before, after = current, entry.get("pending")
        else:
            details = network_rows([entry]) or disk_rows([entry]) or hardware_rows([entry], [])
            if unchanged and not details:
                continue
            setting = key if details else "Other setting"
            values = {"Current": [], "Pending": []}
            for detail in details:
                state_name = detail["State"]
                if state_name not in values:
                    continue
                fields = [f"{k}={v}" for k, v in detail.items() if k not in ("State", "Setting")
                          and not (k == "Device" and v == key)]
                values[state_name].append(", ".join(fields))
            before, after = (" · ".join(parts) or "Hidden" for parts in values.values())
        changes.append(dict(Setting=setting, Change=change, Current=before if current is not None else None,
                            Pending=None if removing or unchanged else after))
    return changes


def firewall_page(row, base):
    if not managed(cfg, row):
        abort(404)
    live_guest(cfg, dict(id=row["vmid"], kind=row["type"], host=row["node"], name=row["name"]))
    return event_page(base + "/firewall/log", str(row["vmid"]) + " ")


@app.get("/replication/<job>/log")
def replication_log(job):
    inventory = state.get("data", {})
    if not re.fullmatch(r"[1-9][0-9]{2,8}-[0-9]{1,3}", job):
        abort(404)
    vmid = int(job.split("-")[0])
    row = next((r for r in inventory.get("guests", []) if r["vmid"] == vmid), None)
    saved = next((r for r in inventory.get("replication", []) if r["id"] == job and str(r["guest"]) == str(vmid)), None)
    if not row or not saved or not managed(cfg, row) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]*", row["node"]):
        abort(404)
    try:
        live_guest(cfg, dict(id=vmid, kind=row["type"], host=row["node"], name=row["name"]))
        base = "/nodes/" + row["node"] + "/replication"
        matches = [r for r in api(cfg, base) if r["id"] == job]
        if len(matches) != 1 or any(matches[0].get(k) != v for k, v in (
                ("source", row["node"]), ("target", saved["target"]), ("vmtype", row["type"]),
                ("guest", saved["guest"]))):
            return jsonify(error="Replication identity or placement changed. Refresh inventory."), 409
        return event_page(base + "/" + job + "/log", "")
    except (requests.RequestException, ValueError, KeyError, TypeError):
        return jsonify(error="Cannot verify replication or read its log. Refresh inventory."), 502


def event_page(path, prefix):
    end = request.args.get("end", "latest")
    if end != "latest" and not re.fullmatch(r"[1-9][0-9]{0,8}", end):
        abort(400)

    def read(start, limit):
        return api(cfg, f"{path}?start={start}&limit={limit}", with_total=True)

    if end == "latest":
        lines, total = read(0, 200)
        start = max(0, total - 200)
        if start:
            lines, total = read(start, 200)
    else:
        start = max(0, int(end) - 200)
        lines, total = read(start, int(end) - start)
    # PVE inserts a synthetic row when the log is empty.
    if len(lines) == 1 and lines[0]["t"] == "no content":
        lines, total = [], 0
    if (end != "latest" and int(end) > total) or start > total:
        return jsonify(error="The log changed or rotated. Return to the latest events."), 409
    def clean(text):
        if private_line.search(text) or (not prefix and re.search(r"\b(?:ssh|scp|rsync|command)\b|/(?:etc|root|usr)/", text, re.I)):
            return "[sensitive line hidden]"
        return text[:1024]

    events = [{"Line": line["n"], "Event": clean(line["t"])} for line in lines if line["t"].startswith(prefix)]
    if "end" not in request.args:
        return jsonify(events)
    return jsonify(rows=events, start=start, end=start + len(lines), total=total)


DRIVE_FIELDS = "devpath model type transport size health wearout used rpm"
DRIVE_PATH = re.compile(r"/dev/(?:sd[a-z]+|vd[a-z]+|nvme\d+n\d+|hd[a-z]+)")
SMART_TEXT = re.compile(
    r"(Current Drive Temperature|Drive Trip Temperature|Accumulated power on time, hours:minutes|"
    r"Accumulated start-stop cycles|Accumulated load-unload cycles|Elements in grown defect list|"
    r"Non-medium error count|Temperature|Available Spare|Percentage Used|Power On Hours|"
    r"Power Cycles|Unsafe Shutdowns|Media and Data Integrity Errors):?\s+([0-9,]+(?::\d\d| C| Celsius|%)?)")


def drive_ref(base, disk):
    if DRIVE_PATH.fullmatch(disk["devpath"]) and (disk.get("wwn") or disk.get("serial")):
        return task_ref(json.dumps([base, disk["devpath"], disk.get("wwn"), disk.get("serial")]))


def smart_report(base, disks, ref):
    if not re.fullmatch("[0-9a-f]{64}", ref):
        abort(400)
    matches = [d for d in disks if drive_ref(base, d) == ref]
    if len(matches) != 1:
        abort(409)
    disk = matches[0]["devpath"]
    report = api(cfg, base + "/disks/smart?" + urlencode({"disk": disk}))
    rows = []
    for attr in report.get("attributes") or []:
        raw = str(attr.get("raw", ""))
        rows.append(dict(Attribute=attr["name"], ID=str(attr["id"]).strip(),
                         Raw=raw if re.fullmatch(r"[0-9 .,():+-]{1,80}", raw) else None,
                         **pick(attr, "normalized worst threshold fail")))
    for line in (report.get("text") or "").splitlines():
        match = SMART_TEXT.fullmatch(line.strip())
        if match:
            rows.append(dict(Attribute=match[1], Raw=match[2]))
    return jsonify(device=disk, health=report.get("health"), rows=rows)


def zfs_report(base, pools, name):
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9._-]*", name):
        abort(400)
    if sum(p["name"] == name for p in pools) != 1:
        abort(404)
    pool = api(cfg, base + "/disks/zfs/" + name)
    if pool["name"] != name:
        abort(409)
    try:
        disks = api(cfg, base + "/disks/list")
    except requests.RequestException:
        disks = []

    def member(label):
        alias = re.sub(r"-part[0-9]+$", "", label.rsplit("/", 1)[-1])
        matches = []
        for disk in disks:
            path = disk["devpath"]
            if not DRIVE_PATH.fullmatch(path):
                continue
            serial = disk.get("serial")
            if not alias:
                continue
            if (alias == (disk.get("by_id_link") or "").rsplit("/", 1)[-1] or
                    re.fullmatch(re.escape(path[5:]) + r"(?:p?\d+)?", alias) or
                    (alias.startswith("ata-") and serial and alias.endswith("_" + serial))):
                matches.append(path)
        return matches[0] if len(matches) == 1 else "Unresolved device"

    rows = []

    def visit(node, position):
        label = node["name"]
        if label != name and not re.fullmatch(r"(?:mirror|raidz\d*|logs|special|spares|cache|replacing)(?:-\d+)?", label):
            label = member(label)
        rows.append(dict(Position=position, Member=label, State=node.get("state"),
                         Read=node.get("read"), Write=node.get("write"), Checksum=node.get("cksum"),
                         Message="Check Proxmox" if node.get("msg") else None))
        for i, child in enumerate(node.get("children") or [], 1):
            visit(child, position + "." + str(i))

    for i, child in enumerate(pool.get("children") or [], 1):
        visit(child, str(i))
    scan = pool.get("scan") or ""
    status = pool.get("status") or ""
    return jsonify(name=name, state=pool.get("state"), rows=rows,
                   scan=scan if re.fullmatch(r"(?:scrub|resilver) [a-zA-Z0-9 :.,%+-]{1,140}", scan) else None,
                   errors="No known data errors" if pool.get("errors") == "No known data errors" else None,
                   notice="Some supported features are disabled." if status.startswith("Some supported and requested features are not enabled")
                   else "Check the pool status in Proxmox." if status or pool.get("action") else None)


def repository_report(base):
    data = api(cfg, base + "/apt/repositories")
    rows = []
    for file in data["files"]:
        for index, repo in enumerate(file["repositories"]):
            notes = [i for i in data["infos"] if i["path"] == file["path"] and i["index"] == index]
            origin = next((i["message"] for i in notes if i["kind"] == "origin"), None)
            rows.append(dict(Origin=origin if origin in ("Debian", "Proxmox") else "Other" if origin else "Unknown",
                             Enabled=repo.get("Enabled"), Types=repo["Types"], Suites=repo["Suites"],
                             Components=repo["Components"], Format=file["file-type"],
                             Warnings=sum(i["kind"] == "warning" for i in notes)))
    channels = [pick(r, "handle status") for r in data["standard-repos"]]
    try:
        status = api(cfg, base + "/subscription").get("status")
    except (requests.RequestException, ValueError, AttributeError):
        status = None
    return jsonify(rows=rows, channels=channels, errors=len(data["errors"]),
                   warnings=sum(i["kind"] == "warning" for i in data["infos"]),
                   subscription=status if status in ("active", "notfound", "new", "invalid", "expired", "suspended") else None)


@app.get("/inspect/<kind>/<resource>/<view>")
def inspect_resource(kind, resource, view):
    inventory = state.get("data", {})
    guest = kind == "guest"
    if guest:
        row = next((g for g in inventory.get("guests", []) if str(g["vmid"]) == resource), None)
        if not row or row["type"] not in ("qemu", "lxc") or not resource.isdecimal():
            abort(404)
        if view in ("processors", "disks", "network", "interfaces", "snapshots", "snapshot-disks") and "node" in request.args:
            if request.args.getlist("node") != [row["node"]]:
                abort(409)
        base = "/nodes/{node}/{type}/{vmid}".format(**row)
    elif kind == "storage":
        if view not in ("runtime", "history", "permissions", "effective", "templates", "backups") or not re.fullmatch(r"[A-Za-z][A-Za-z0-9._-]*", resource):
            abort(404)
        node = request.args.get("node")
        row = next((r for r in inventory.get("storage", []) if r["storage"] == resource and r["node"] == node), None)
        if not row:
            abort(404)
        base = f"/nodes/{node}/storage/{resource}"
    elif kind == "host":
        row = next((n for n in inventory.get("nodes", []) if n["node"] == resource), None)
        if not row:
            abort(404)
        base = "/nodes/" + row["node"]
    else:
        abort(404)
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]*", row["node"]):
        abort(400)
    fields = {
        "rules": ("firewall/rules", RULE_FIELDS),
        "policy": ("firewall/options", "enable policy_in policy_out dhcp ipfilter macfilter ndp radv log_level_in log_level_out"),
        "replication": ("replication", "id guest vmtype source target schedule rate last_sync next_sync last_try duration fail_count"),
    }
    if guest:
        fields.update({
            "snapshots": ("snapshot", "name parent snaptime snapstate vmstate running"),
            "aliases": ("firewall/aliases", "name cidr"),
            "ipsets": ("firewall/ipset", "name"),
        })
    else:
        fields.update({
            "runtime": ("status", "uptime pveversion kversion loadavg wait cpu"),
            "pci": ("hardware/pci?pci-class-blacklist=", "id class vendor device vendor_name device_name "
                    "subsystem_vendor subsystem_device subsystem_device_name iommugroup"),
            "network": ("network", "iface type active autostart method method6 cidr gateway cidr6 gateway6 mtu "
                        "bridge_ports bridge_vlan_aware bridge_vids bridge_stp bridge_fd vlan-id vlan-raw-device "
                        "slaves bond_mode bond-primary bond_miimon bond_xmit_hash_policy ovs_ports ovs_bonds ovs_bridge tag"),
            "stores": ("storage", "storage type content enabled active shared total used avail"),
            "dns": ("dns", "search dns1 dns2 dns3"),
            "clock": ("time", "timezone time"),
            "drives": ("disks/list", DRIVE_FIELDS),
            "zfs": ("disks/zfs", "name health size alloc free frag dedup"),
            "services": ("services", "name desc state active-state unit-state"),
            "updates": ("apt/update", "Package OldVersion Version Origin Priority Arch Section"),
            "versions": ("apt/versions", "Package OldVersion Version CurrentState RunningKernel Arch"),
            "certificates": ("certificates/info", "filename issuer subject notbefore notafter fingerprint"),
        })
    try:
        if kind == "host" and view == "mdev":
            address = request.args.get("address", "")
            if (set(request.args) != {"address"} or len(request.args.getlist("address")) != 1 or
                    not re.fullmatch(r"[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]", address)):
                abort(400)
            devices = [r for r in api(cfg, base + "/" + fields["pci"][0]) if r["id"] == address]
            if len(devices) != 1:
                abort(409)
            types = api(cfg, base + "/hardware/pci/" + address + "/mdev")
            return jsonify(device=pick(devices[0], "id vendor device subsystem_vendor subsystem_device"),
                           types=[pick(t, "type name available") for t in types])
        if guest and view == "retention":
            if set(request.args) != {"job"} or len(request.args.getlist("job")) != 1:
                abort(400)
            if not managed(cfg, row):
                abort(404)
            spec = dict(id=row["vmid"], host=row["node"], name=row["name"], kind=row["type"])
            return jsonify(retention_preview(cfg, spec, request.args["job"]))
        if guest and view == "disk-check":
            keys = {"node", "device", "target", "volume"}
            if set(request.args) != keys or any(len(request.args.getlist(k)) != 1 for k in keys):
                abort(400)
            if not managed(cfg, row) or request.args["node"] != row["node"]:
                abort(404)
            spec = dict(id=row["vmid"], host=row["node"], name=row["name"], kind=row["type"])
            report = disk_check(cfg, spec, request.args["device"], request.args["target"])
            if report["volume"] != request.args["volume"]:
                return jsonify(error="Attachment changed. Refresh inventory."), 409
            return jsonify(report)
        if kind == "storage" and view == "backups":
            if (row.get("plugintype") != "pbs" or "backup" not in row.get("content", "").split(",")
                    or len(request.args.getlist("node")) != 1):
                abort(404)
            records = []
            for entry in api(cfg, base + "/content?content=backup"):
                if entry["content"] != "backup" or not re.fullmatch(
                        re.escape(resource) + r":backup/(ct|vm)/[0-9]+/[0-9T:Z-]+", entry["volid"]):
                    raise ValueError("Unexpected backup volume")
                verification = (entry.get("verification") or {}).get("state")
                records.append(dict(pick(entry, "vmid format ctime size volid"),
                                    protected=bool(entry.get("protected")),
                                    verification=verification if verification in ("ok", "failed") else None))
            return jsonify(sorted(records, key=lambda r: r["ctime"], reverse=True))
        if kind == "storage" and view == "templates":
            if "vztmpl" not in row.get("content", "").split(",") or len(request.args.getlist("node")) != 1:
                abort(404)
            result = {}
            for key, path in (("catalog", f"/nodes/{node}/aplinfo"), ("stored", base + "/content?content=vztmpl")):
                try:
                    records = api(cfg, path)
                    if key == "catalog":
                        result[key] = [pick(r, "template package version os architecture section headline")
                                       for r in records if r["type"] == "lxc"]
                    else:
                        result[key] = [pick(r, "volid size ctime") for r in records if r["content"] == "vztmpl"]
                    for r in result[key]:
                        name = r["template"] if key == "catalog" else r["volid"].removeprefix(resource + ":vztmpl/")
                        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.+_~-]{0,254}", name) or (
                                key == "stored" and r["volid"] != resource + ":vztmpl/" + name):
                            raise ValueError("Invalid template")
                except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError):
                    result[key] = None
            return jsonify(result)
        if kind == "host" and view == "repositories":
            return repository_report(base)
        if kind == "host" and view in ("drives", "zfs"):
            path, keys = fields[view]
            report = api(cfg, base + "/" + path)
            if request.args:
                if set(request.args) != {"detail"} or len(request.args.getlist("detail")) != 1:
                    abort(400)
                handler = smart_report if view == "drives" else zfs_report
                return handler(base, report, request.args["detail"])
            if view == "drives":
                return jsonify([dict(pick(d, keys), ref=drive_ref(base, d)) for d in report])
            return jsonify([pick(p, keys) for p in report])
        if kind == "host" and view == "startup":
            return jsonify(startup_overview(cfg, row["node"]))
        if guest and view == "runtime":
            return jsonify([guest_runtime(row, api(cfg, base + "/status/current"))])
        if guest and view == "io":
            return guest_io(row, base)
        if guest and view == "power-check":
            if set(request.args) != {"action"} or len(request.args.getlist("action")) != 1:
                abort(400)
            action = request.args["action"]
            if action not in ("start", "shutdown"):
                abort(400)
            if not managed(cfg, row) or row.get("template"):
                abort(404)
            spec = dict(id=row["vmid"], kind=row["type"], host=row["node"], name=row["name"],
                        state="stopped" if action == "start" else "running", action=action)
            try:
                notes = review(cfg, spec)[3]
            except ValueError as exc:
                if type(exc) is not ValueError:
                    raise
                return jsonify(spec=spec, result="Blocked", notes=[str(exc)])
            return jsonify(spec=spec, result="Passed", notes=notes)
        if guest and view == "migration":
            target = request.args.get("target")
            if target == row["node"] or not any(n["node"] == target for n in inventory["nodes"]):
                abort(400)
            if not managed(cfg, row) or row.get("template"):
                abort(404)
            return jsonify(migration_check(cfg, row, target))
        if kind == "storage" and view == "runtime":
            data = api(cfg, base + "/status")
            return jsonify([pick(data, "type active enabled shared content used avail total")])
        if guest and row["type"] == "lxc" and view == "interfaces":
            if row.get("status") != "running":
                abort(404)
            return jsonify(interface_rows(api(cfg, base + "/interfaces")))
        if guest and row["type"] == "qemu" and view in AGENT_READS:
            if row.get("status") != "running" or not managed(cfg, row):
                abort(404)
            try:
                return jsonify(agent_rows(row, base, view))
            except (requests.RequestException, KeyError, TypeError, ValueError):
                return jsonify(error="Cannot read the guest agent. Check VM placement, agent service and VM.GuestAgent.Audit."), 502
        if view in ("permissions", "effective"):
            parent = {"guest": "/vms", "host": "/nodes", "storage": "/storage"}[kind]
            path = parent + "/" + resource
            if view == "effective":
                rights = api(cfg, "/access/permissions?path=" + quote(path, safe="/"))
                if not isinstance(rights, dict) or not isinstance(rights.get(path), dict):
                    return jsonify(error="Proxmox did not report privileges for this path."), 502
                # A zero means granted here without propagation.
                if not all(re.fullmatch(r"[A-Za-z][A-Za-z0-9.]*", key) and value in (0, 1)
                           for key, value in rights[path].items()):
                    raise ValueError("Invalid privilege response")
                return jsonify([dict(Path=path, Privilege=key, Propagates="Yes" if value else "No")
                                for key, value in sorted(rights[path].items())])
            return jsonify([pick(acl, ACL_FIELDS) for acl in api(cfg, "/access/acl")
                            if acl["path"] == path or (acl["path"] in ("/", parent) and acl.get("propagate") == 1)])
        if guest and view == "ipsets" and "name" in request.args:
            return firewall_members(base + "/firewall/ipset")
        if guest and view in ("network", "firewall"):
            adapters = network_rows(api(cfg, base + "/pending"))
            if view == "network":
                return jsonify(adapters)
            rows = []
            for label, root in (("Datacenter", "/cluster"), ("Guest", base)):
                options = api(cfg, root + "/firewall/options")
                rows.append(dict(Scope=label, Firewall=firewall_flag(options.get("enable")),
                                 Inbound=options.get("policy_in"), Outbound=options.get("policy_out")))
            for adapter in adapters:
                if adapter["Setting"].startswith("net"):
                    rows.append(dict(Scope=adapter["Setting"], State=adapter["State"],
                                     Firewall=firewall_flag(adapter.get("firewall")),
                                     Bridge=adapter.get("bridge"), VLAN=adapter.get("tag")))
            return jsonify(rows)
        if guest and view == "hardware":
            entries = api(cfg, base + "/pending")
            raw = api(cfg, base + "/config?current=1").get("lxc", []) if row["type"] == "lxc" else []
            return jsonify(hardware_rows(entries, raw))
        if guest and row["type"] == "qemu" and view == "cloudinit":
            return jsonify(cloudinit_rows(api(cfg, base + "/cloudinit")))
        if guest and view == "disks":
            return jsonify(disk_rows(api(cfg, base + "/pending")))
        if view == "tasks":
            return task_page(inventory["nodes"] if guest else [row], resource if guest else "")
        if view == "history":
            period = request.args.get("period", "hour")
            statistic = request.args.get("cf", "AVERAGE")
            if statistic not in ("AVERAGE", "MAX") or period not in ("hour", "day", "week", "month", "year"):
                abort(400)
            fields[view] = (f"rrddata?timeframe={period}&cf={statistic}",
                            "time used total" if kind == "storage" else
                            "time cpu mem maxmem memused memtotal diskread diskwrite netin netout iowait "
                            "disk maxdisk memhost arcsize loadavg rootused roottotal swapused swaptotal "
                            "pressurecpusome pressurecpufull pressureiosome pressureiofull pressurememorysome pressurememoryfull")
        if guest and view in ("components", "pending"):
            if (view == "components" and request.args.getlist("node") != [row["node"]]) or sum(
                    g["vmid"] == row["vmid"] for g in inventory["guests"]) != 1:
                abort(409)
            entries = api(cfg, base + "/pending")
            name = "name" if row["type"] == "qemu" else "hostname"
            if (len({r["key"] for r in entries}) != len(entries) or
                    [r.get("value") for r in entries if r["key"] == name] != [row["name"]]):
                return jsonify(error="Guest identity or configuration changed. Refresh inventory."), 409
            identity = dict(id=row["vmid"], host=row["node"], kind=row["type"], name=row["name"])
            if view == "pending":
                return jsonify(**identity, changes=pending_changes(entries))
            return jsonify(**identity, locked=any(r["key"] == "lock" and r.get("value") for r in entries),
                           components=pending_changes(entries, include_current=True), disks=disk_rows(entries))
        if guest and view == "processors":
            return processor_report(row, base, inventory["nodes"])
        if guest and view == "settings":
            return jsonify([setting_row(r) for r in api(cfg, base + "/pending")
                            if visible_setting(r["key"])])
        if guest and view in ("compare", "snapshot-disks", "snapshot-impact"):
            args = request.args
            pair = view == "compare" and "against" in args
            fields = {"snapshot", "created"} | ({"against", "at"} if pair else set())
            if view == "snapshot-disks":
                fields.add("node")
            if set(args) != fields or any(len(args.getlist(k)) != 1 for k in fields):
                abort(400)
            if pair and args["against"] == args["snapshot"]:
                abort(400)

            def resolve(name, stamp):
                matches = [s for s in inventory.get("snapshots", []) if s["vmid"] == row["vmid"]
                           and s["name"] == name and s["node"] == row["node"]]
                if not user_snapshot(name) or len(matches) != 1:
                    abort(404)
                snap = matches[0]
                if (snap.get("state") or type(snap.get("created")) is not int or
                        snap["created"] <= 0 or str(snap["created"]) != stamp):
                    abort(409)
                return snap

            def read(snap):
                config = api(cfg, base + "/snapshot/" + snap["name"] + "/config")
                if config.get("snaptime") != snap["created"] or config.get("snapstate"):
                    abort(409)
                if view == "snapshot-disks":
                    return disk_rows({"key": k, "value": v} for k, v in config.items())
                return comparable(config)

            left = resolve(args["snapshot"], args["created"])
            if view == "snapshot-impact":
                if not managed(cfg, row):
                    abort(404)
                spec = dict(id=row["vmid"], host=row["node"], name=row["name"], kind=row["type"])
                return jsonify(snapshot_impact(cfg, spec, left["name"], left["created"]))
            right = resolve(args["against"], args["at"]) if pair else None
            saved = read(left)
            if view == "snapshot-disks":
                return jsonify(saved)
            target = read(right) if right else comparable(api(cfg, base + "/config?current=1"))
            label = "Target" if pair else "Current"
            return jsonify([{"Setting": k, "Snapshot": saved.get(k), label: target.get(k),
                             "Change": "Added" if k not in saved else "Removed" if k not in target else
                             "Changed" if saved[k] != target[k] else "Unchanged"}
                            for k in sorted(saved.keys() | target.keys(), key=lambda k: (saved.get(k) == target.get(k), k))])
        if guest and view == "firewall-log":
            return firewall_page(row, base)
        if view not in fields:
            abort(404)
        path, keys = fields[view]
        if guest and view == "replication":
            base = "/nodes/" + row["node"]
        data = api(cfg, base + "/" + path)
        if kind == "host" and view == "runtime":
            sections = {"cpuinfo": "model sockets cores cpus mhz", "boot-info": "mode secureboot",
                        "current-kernel": "machine release", "memory": "used total free available",
                        "swap": "used total", "rootfs": "used total avail", "ksm": "shared"}
            return jsonify([{**pick(data, keys), **{k: pick(data.get(k) or {}, fields)
                                                    for k, fields in sections.items()}}])
        if guest and view == "replication":
            data = [r for r in data if str(r["guest"]) == resource and r.get("vmtype") == row["type"]]
        if view == "replication":
            return jsonify([dict(pick(r, keys), running=bool(r.get("pid")), disabled=bool(r.get("disable")),
                                 failed=bool(r.get("error") or r.get("fail_count"))) for r in data])
        return jsonify([pick(r, keys) for r in (data if isinstance(data, list) else [data])])
    except (requests.RequestException, KeyError, TypeError, ValueError):
        return jsonify(error="Proxmox could not return this view. Check placement and permissions."), 502


console_lock = threading.Lock()
console_slots = threading.BoundedSemaphore(2)
consoles = {}
revoked = {}


class ConsoleClosed(app.response_class):
    def __call__(self, environ, start_response):
        # Gunicorn must close the upgraded socket without writing a second HTTP response.
        raise StopIteration()


def console_owner():
    cookie = request.cookies.get(app.config["SESSION_COOKIE_NAME"])
    return task_ref(cookie) if cookie else None


host_updates.register(app, private, console_owner, cfg=cfg)


def console_target(body):
    if not isinstance(body, dict) or set(body) - {"accessConfirmation"} != {"id", "host", "name", "kind"}:
        raise ValueError("Invalid console request")
    check_access(cfg, body, body)
    guest = live_guest(cfg, body)
    if not managed(cfg, guest) or guest["status"] != "running" or not re.fullmatch(
            r"[a-zA-Z0-9][a-zA-Z0-9.-]*", guest["node"]):
        raise ValueError("Guest unavailable")
    if "VM.Console" not in api(cfg, "/access/permissions").get(f"/vms/{guest['vmid']}", {}):
        raise ValueError("Console permission missing")
    base = "/nodes/{node}/{type}/{vmid}".format(**guest)
    current = api(cfg, base + "/status/current")
    if current.get("name") != guest["name"] or current.get("status") != "running" or current.get("lock"):
        raise ValueError("Guest changed or locked")
    return base


def relay_console(client, upstream, stop, deadline):
    def keyboard():
        try:
            while not stop.is_set():
                packet = client.receive(timeout=1)
                if packet is None:
                    continue
                if not isinstance(packet, bytes) or stop.is_set() or time.monotonic() >= deadline:
                    break
                upstream.send(packet)
        except Exception:
            pass
        finally:
            stop.set()

    sender = threading.Thread(target=keyboard, daemon=True)
    sender.start()
    try:
        while not stop.is_set() and time.monotonic() < deadline:
            try:
                frame = upstream.recv(timeout=1)
            except TimeoutError:
                continue
            if not isinstance(frame, bytes):
                break
            client.send(frame)
    finally:
        stop.set()
        sender.join(timeout=1.1)


def open_console(client, body, stop, deadline):
    from websockets.sync.client import connect

    base = console_target(body)
    if stop.is_set() or time.monotonic() >= deadline:
        return
    # Use the same verified PVE endpoint for ticket issue and redemption.
    host = cfg["PVE_HOSTS"][0]
    proxy = api(cfg, base + "/vncproxy", "POST", data={"websocket": 1})
    port = int(proxy["port"])
    if not 5900 <= port <= 5999 or not proxy.get("password") or not proxy.get("ticket"):
        raise ValueError("Invalid console response")
    query = urlencode({"port": port, "vncticket": proxy["ticket"]})
    url = f"wss://{host}:8006/api2/json{base}/vncwebsocket?{query}"
    with connect(url, ssl=ssl.create_default_context(cafile=cfg["CA"]), proxy=None,
                 additional_headers={"Authorization": "PVEAPIToken=" + cfg["PVE_TOKEN"]},
                 compression=None, ping_interval=None, open_timeout=8, close_timeout=2) as upstream:
        if stop.is_set() or time.monotonic() >= deadline:
            return
        client.send(json.dumps({"password": proxy["password"]}))
        app.logger.info("Opened guest console for %s", body["id"])
        relay_console(client, upstream, stop, deadline)


@app.route("/console", websocket=True)
def guest_console():
    from simple_websocket import Server

    if request.headers.get("Origin") != origin or request.args or not console_owner():
        abort(403)
    with console_lock:
        for key, expiry in list(revoked.items()):
            if expiry <= time.monotonic():
                del revoked[key]
    if not console_slots.acquire(False):
        abort(429)
    client = None
    stop = threading.Event()
    vmid = None
    try:
        _, signed = app.session_interface.get_signing_serializer(app).loads(
            request.cookies[app.config["SESSION_COOKIE_NAME"]], return_timestamp=True)
        remaining = signed.timestamp() + app.permanent_session_lifetime.total_seconds() - time.time()
        deadline = time.monotonic() + min(remaining, 1800)
        client = Server.accept(request.environ, max_message_size=1024 * 1024, ping_interval=25)
        payload = client.receive(timeout=5)
        if not isinstance(payload, str) or len(payload) > 1024:
            raise ValueError("Invalid request")
        body = json.loads(payload)
        if not isinstance(body, dict) or type(body.get("id")) is not int:
            raise ValueError("Invalid guest")
        with console_lock:
            if console_owner() in revoked or body["id"] in consoles:
                raise ValueError("Console already open")
            vmid = body["id"]
            consoles[vmid] = (console_owner(), stop)
        open_console(client, body, stop, deadline)
    except Exception as exc:
        # Upstream exception messages can contain the VNC ticket.
        app.logger.warning("Console ended for %s (%s)", vmid, type(exc).__name__)
    finally:
        stop.set()
        with console_lock:
            if vmid is not None:
                consoles.pop(vmid, None)
        console_slots.release()
        if client is not None:
            try:
                client.close()
            except Exception:
                pass
    return ConsoleClosed()
