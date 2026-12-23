"""Single-owner, serialized Nash Cloud jobs. Web and SSH clients share one approval queue."""
import base64
import hashlib
import json
import os
import pwd
from pathlib import Path
import re
import shutil
import socket
import socketserver
import struct
import subprocess
import threading
import time
import uuid

import requests

ROOT = Path("/opt/nash-runner")
STATE = Path("/var/lib/nash-runner")
SOCKET = Path("/run/nash-runner/control")
HISTORY = STATE / "jobs.json"
PLAY = {k: k.replace("_", "-") + "-guests.yml"
        for k in ("librespeed", "show_dashboard", "spot_dashboard", "shlink")}
lock = threading.RLock()
jobs = []
catalog = {}
watchers = {}
RESIZE_ENABLED = ROOT / "resize-enabled"
PENDING = ("queued", "approved")
ACTIVE = ("review", "checking", "applying", *PENDING)


class Refused(Exception):
    pass


def require(condition, reason="Invalid automation request"):
    if not condition:
        raise Refused(reason)


def save():
    tmp = HISTORY.with_suffix(".tmp")
    tmp.write_text(json.dumps(jobs))
    tmp.replace(HISTORY)


def event(job, line, status=None):
    with lock:
        job["events"] = job["events"][-59:] + [line[:140]]
        job["updated"] = int(time.time())
        if status:
            job["status"] = status
            if status in ("discarded", "expired", "interrupted") and "digest" in job:
                (STATE / job["spec"]["slot"] / "terraform/proxmox/saved.tfplan").unlink(missing_ok=True)
        save()


def controller(action, body, last):
    """Dispatch already authorized controller actions."""
    global catalog
    if action == "publish":
        entries = body["workflows"]
        require(isinstance(entries, dict) and len(entries) <= 50)
        for name, tool in entries.items():
            require(re.fullmatch("[a-z][a-z0-9_-]{1,59}", name) and tool in ("terraform", "ansible"))
        path = STATE / "workflows.json"
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(entries))
        tmp.replace(path)
        catalog = entries
        return b'{"ok":true}'
    require(last and last["spec"].get("workflow") and body["id"] == last["id"], "Unknown controller job")
    if action == "claim":
        require(last["status"] in PENDING and body["phase"] == last["status"], "Job already claimed")
        phase = "checking" if last["status"] == "queued" else "applying"
        event(last, "Controller started " + phase, phase)
        return json.dumps({"job": last}).encode()
    if action == "progress":
        require(resize(last["spec"]) and last["status"] in ("checking", "applying"))
        require(body["phase"] == last["status"] and body["step"] in (
            "Checking guest and pending settings", "Generating Terraform plan", "Checking saved plan",
            "Verifying pre-change PBS backup", "Applying reviewed change",
            "Verifying post-change PBS backup", "Verifying guest configuration"))
        if body["step"] not in last["events"]:
            event(last, body["step"])
        return b'{"ok":true}'
    status = body["status"]
    valid = {"checking": ("review", "failed", "completed"), "applying": ("completed", "failed")}
    require(status in valid.get(last["status"], ()), "Invalid controller transition")
    lines = body["events"]
    require(isinstance(lines, list) and len(lines) <= 24 and all(isinstance(x, str) for x in lines))
    for line in lines:
        event(last, line)
    event(last, "Review expires in 15 minutes" if status == "review" else "Controller " + status, status)
    return b'{"ok":true}'


RESIZE_FIELDS = ("cores", "memory", "disk")


def resize(spec):
    return spec.get("workflow") == "guest-edit" and spec.get("field") in RESIZE_FIELDS


TAG_FIELDS = ("tag-add", "tag-remove")
TAG = re.compile(r"[a-z0-9_][a-z0-9_.+-]{0,63}")
IP_TAG = re.compile(r"\d+(?:\.\d+)*")

FIELDS = {"onboot": (0, 1), "cores": (1, 64), "memory": (128, 524288), "disk": (1, 16384),
          "max_restart": (0, 10), "max_relocate": (0, 10)}


def validate_edit(spec):
    require(set(spec) == {"tool", "workflow", "id", "kind", "name", "host", "field", "value"}
            and spec["workflow"] == "guest-edit" and spec["tool"] == "terraform"
            and type(spec["id"]) is int and 100 <= spec["id"] <= 999999999
            and spec["kind"] in ("lxc", "qemu")
            and all(isinstance(spec[k], str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,126}", spec[k])
                    for k in ("name", "host", "field")), "Invalid guest change")
    if spec["field"] == "boot_order":
        devices = spec["value"]
        require(spec["kind"] == "qemu" and isinstance(devices, list) and 2 <= len(devices) <= 128
                and all(isinstance(d, str) and re.fullmatch(r"(?:ide|scsi|sata|virtio|net|hostpci|usb)[0-9]{1,3}", d)
                        for d in devices) and len(set(devices)) == len(devices),
                "Provide an ordered list of distinct VM boot devices")
        return
    if spec["field"] in TAG_FIELDS:
        tag = spec["value"]
        require(isinstance(tag, str) and TAG.fullmatch(tag) and not IP_TAG.fullmatch(tag),
                "Choose one lowercase user tag. IP tags are maintained automatically.")
        return
    require(spec["field"] in FIELDS and type(spec["value"]) is int, "Invalid guest change")
    low, high = FIELDS[spec["field"]]
    require(low <= spec["value"] <= high, f"Choose a value from {low} to {high}")


def validate_copy(spec):
    require(set(spec) == {"tool", "workflow", "id", "kind", "name", "host", "operation", "target", "storage", "time"}
            and spec["workflow"] == "guest-copy" and spec["tool"] == "terraform"
            and type(spec["id"]) is int and 100 <= spec["id"] <= 999999999
            and spec["kind"] in ("lxc", "qemu")
            and all(isinstance(spec[k], str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,126}", spec[k])
                    for k in ("name", "host", "target", "storage"))
            and type(spec["time"]) is int and (
                (spec["operation"] == "clone" and spec["time"] == 0)
                or (spec["operation"] == "restore" and 0 < spec["time"] <= time.time())),
            "Expected one full copy or one exact PBS restore point")


def validate(spec, cfg):
    require(isinstance(spec, dict))
    if spec.get("workflow") == "guest-copy":
        require(catalog.get("guest-copy") == "terraform", "Update the Mac controller catalog first")
        validate_copy(spec)
        return
    if spec.get("workflow") == "guest-edit":
        require(catalog.get("guest-edit") == "terraform", "Update the Mac controller catalog first")
        validate_edit(spec)
        return
    if "workflow" in spec:
        require(set(spec) == {"tool", "workflow"} and spec["workflow"] in catalog
                and catalog[spec["workflow"]] == spec["tool"], "Unknown controller workflow")
        return
    if spec.get("tool") == "ansible":
        require(set(spec) == {"tool", "target", "tag"} and spec["target"] in PLAY
                and spec["target"] in cfg["targets"] and spec["tag"] in ("services", "all"))
        return
    require(set(spec) == {"tool", "kind", "slot", "name", "cores", "memory", "disk", "key"})
    require(spec["tool"] == "terraform" and spec["kind"] in ("vm", "lxc")
            and spec["slot"] in cfg["slots"]
            and re.fullmatch("nc-[a-z][a-z0-9-]{0,36}[a-z0-9]", spec["name"]),
            "Use an available slot and a name like nc-web01")
    require(all(type(spec[k]) is int for k in ("cores", "memory", "disk"))
            and 1 <= spec["cores"] <= 4 and spec["memory"] in (2048, 4096, 8192)
            and (24 if spec["kind"] == "vm" else 8) <= spec["disk"] <= 64,
            "Choose 1–4 cores, 2/4/8 GiB RAM and up to 64 GiB disk (VM minimum 24, LXC 8)")
    if spec["kind"] == "vm":
        require(spec["key"] == "")
    else:
        match = re.fullmatch(r"ssh-ed25519 ([A-Za-z0-9+/]{68})(?: [^\r\n]*)?", spec["key"])
        require(match and base64.b64decode(match[1]).startswith(
            b"\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20"), "Supply an Ed25519 public key")
        spec["key"] = "ssh-ed25519 " + match[1]


def review(plan, spec):
    address = "proxmox_virtual_environment_" + ("container" if spec["kind"] == "lxc" else "vm") + ".guest[0]"
    changes = [r for r in plan["resource_changes"] if r["mode"] == "managed"]
    require(len(changes) == 1 and changes[0]["address"] == address
            and changes[0]["change"]["actions"] == ["create"]
            and changes[0]["change"]["after"]["vm_id"] == int(spec["slot"])
            and not plan.get("resource_drift") and not plan.get("deferred_changes")
            and plan.get("complete", True) and plan["applyable"],
            "Blocked a plan outside the single new guest")


def occupied(slot):
    work = STATE / slot / "terraform/proxmox"
    return (work / "claimed").exists() or (work / "terraform.tfstate").exists()


def inventory(token, path):
    try:
        response = requests.get(cfg["endpoint"] + "api2/json/" + path,
                                headers={"Authorization": "PVEAPIToken=" + token},
                                verify=str(ROOT / "ca.pem"), timeout=10, allow_redirects=False)
        response.raise_for_status()
        rows = response.json()["data"]
        require(response.status_code == 200 and isinstance(rows, list) and
                all(isinstance(row, dict) for row in rows), f"Invalid inventory for {path}")
        return rows
    except (requests.RequestException, KeyError, TypeError, ValueError):
        raise Refused(f"Cannot read {path} from Proxmox") from None


def dashboard_access(vmid, token):
    principal = cfg.get("dashboard_token_id", "")
    require(re.fullmatch(r"[A-Za-z0-9_.-]+@[A-Za-z0-9_.-]+![A-Za-z0-9_.-]+", principal),
            "Invalid dashboard token ID")
    grants = {(row["type"], row["ugid"]) for row in inventory(token, "access/acl")
              if row["path"] == f"/vms/{vmid}" and row["roleid"] == "NashCloudPower"}
    require({("token", principal), ("user", principal.split("!")[0])} <= grants,
            "Missing dashboard permissions on the reserved VMID. Check slot access.")


def publish_guests():
    guests = {}
    for slot in cfg["slots"]:
        directory = STATE / slot / "terraform/proxmox"
        receipt = directory / "dashboard.json"
        if receipt.is_file() and (directory / "claimed").is_file() and (directory / "terraform.tfstate").is_file():
            guests[slot] = json.loads(receipt.read_text())
    # Only the identity map is readable by the dashboard group. Keep Terraform state private.
    temp = SOCKET.with_name("managed.tmp")
    temp.write_text(json.dumps(guests))
    temp.chmod(0o640)
    temp.replace(SOCKET.with_name("managed.json"))


def enroll(guest, token, work):
    vmid = guest["id"]
    kind = "qemu" if guest["kind"] == "vm" else "lxc"
    # Cluster inventory can lag a successful create by a few seconds.
    for attempt in range(6):
        matches = [g for g in inventory(token, "cluster/resources?type=vm") if g.get("vmid") == vmid]
        if matches or attempt == 5:
            break
        time.sleep(2)
    require(len(matches) == 1 and not matches[0].get("template") and not matches[0].get("lock") and
            (matches[0].get("type"), matches[0].get("name"), matches[0].get("node")) ==
            (kind, guest["name"], guest["node"]) and (work / "terraform.tfstate").is_file(),
            "Guest created. Cannot verify its identity for dashboard management. Check the slot.")
    dashboard_access(vmid, token)
    temp = work / "dashboard.tmp"
    temp.write_text(json.dumps([kind, guest["name"]]))
    temp.replace(work / "dashboard.json")
    publish_guests()


def launch_checks(guest, token, report):
    def read(path):
        return inventory(token, path)

    require(guest["name"] != "nc-controller" and not guest["name"].startswith("nc-recovery-"),
            "Reserved infrastructure or recovery name")
    dashboard_access(guest["id"], token)
    report("Dashboard permissions verified · Automatic enrollment after creation")

    def one(rows, field, value):
        matches = [row for row in rows if row.get(field) == value]
        require(len(matches) == 1, f"Cannot verify {value} on {node}")
        return matches[0]

    node = guest["node"]
    require(one(read("cluster/status"), "type", "cluster").get("quorate") == 1,
            "Cluster quorum unavailable")
    for row in read("cluster/resources?type=vm"):
        require(type(row.get("vmid")) is int, "Cannot verify guest IDs")
        require(row["vmid"] != guest["id"] and row.get("name") != guest["name"],
                "Guest ID or name already in use")
    host = one(read("cluster/resources?type=node"), "node", node)
    require(host.get("status") == "online", f"{node} is offline")
    total, used = host.get("maxmem"), host.get("mem")
    require(type(total) is int and type(used) is int and 0 <= used <= total,
            "Cannot verify host RAM")
    free = (total - used) // 2**20
    report(f"{node} · Quorum OK · Guest ID and name available · {free} MiB RAM free")
    require(free >= guest["memory"], "Insufficient host RAM")

    vm = guest["kind"] == "vm"
    disk, media = ("images", "iso") if vm else ("rootdir", "vztmpl")
    stores = read(f"nodes/{node}/storage")
    source = guest["media"].split(":")[0]

    def storage(name, content):
        store = one(stores, "storage", name)
        require(store.get("enabled") == store.get("active") == 1 and
                content in store.get("content", "").split(","), f"{name} unavailable for {content}")
        return store

    storage(source, media)
    space = storage(guest["storage"], disk).get("avail")
    require(type(space) is int and space >= guest["disk"] * 2**30 + (4 * 2**20 if vm else 0),
            "Insufficient or unknown disk space")
    files = read(f"nodes/{node}/storage/{source}/content?content={media}")
    image = one(files, "volid", guest["media"])
    require(image.get("content") == media and image.get("size", 0) > 0, "Invalid installation media")
    report(f"{guest['storage']} · {space // 2**30} GiB available · Verified {guest['media']}")

    bridge = one(read(f"nodes/{node}/network"), "iface", guest["bridge"])
    require(bridge.get("type") == "bridge" and bridge.get("active") == bridge.get("bridge_vlan_aware") == 1,
            "Launch requires an active VLAN-aware bridge")
    allowed = False
    for entry in re.split(r"[ ,]+", str(bridge.get("bridge_vids", "")).strip()):
        match = re.fullmatch(r"([0-9]{1,4})(?:-([0-9]{1,4}))?", entry)
        require(match, "Cannot verify bridge VLANs")
        low, high = int(match[1]), int(match[2] or match[1])
        require(1 <= low <= high <= 4094, "Invalid bridge VLAN range")
        allowed |= low <= guest["vlan"] <= high
    require(allowed, "Launch VLAN unavailable on bridge")
    report(f"{guest['bridge']} · VLAN {guest['vlan']} allowed")


def terraform(job, apply):
    spec = job["spec"]
    slot = spec["slot"]
    work = STATE / slot / "terraform/proxmox"
    work.mkdir(parents=True, exist_ok=True)
    marker = work / "claimed"
    require(not occupied(slot),
            "Slot occupied or awaiting manual reconciliation")
    token = (creds / "provision").read_text().strip()
    inputs = {k: cfg[k] for k in ("node", "storage", "bridge", "vlan", "gateway", "dns")}
    inputs.update({k: spec[k] for k in ("kind", "name", "cores", "memory", "disk", "key")})
    inputs.update(id=int(slot), address=cfg["slots"][slot], media=cfg[spec["kind"]])
    launch_checks(inputs, token, lambda line: event(job, line))
    env = dict(os.environ, PROXMOX_VE_API_TOKEN=token, PROXMOX_VE_ENDPOINT=cfg["endpoint"],
               SSL_CERT_FILE=str(ROOT / "ca.pem"), CHECKPOINT_DISABLE="1", TF_IN_AUTOMATION="1")

    def run(command, *args):
        event(job, "terraform " + command)
        result = subprocess.run([ROOT / "bin/terraform", command, *args], cwd=work,
                                env=env, capture_output=True, timeout=1200)
        if result.returncode:
            # Only emit known diagnostic categories. Provider messages may include secrets.
            for hint in (b"Permission check failed", b"certificate", b"Unsupported argument",
                         b"Failed to install provider", b"Invalid", b"connection refused"):
                if hint.lower() in result.stderr.lower():
                    event(job, hint.decode())
            raise Refused("Terraform " + command + " failed")
        return result.stdout

    plan = work / "saved.tfplan"
    if apply:
        require(hashlib.sha256(plan.read_bytes()).hexdigest() == job["digest"], "Plan changed")
        require(json.loads((work / "terraform.tfvars.json").read_text()) == {"guest": inputs},
                "Launch settings changed. Preview again.")
        marker.touch(exist_ok=False)
        run("apply", "-input=false", "-no-color", plan.name)
        plan.unlink()
        event(job, "Guest created · Verifying dashboard enrollment")
        enroll(inputs, token, work)
        event(job, "Dashboard management enabled")
        return
    for name in ("main.tf", ".terraform.lock.hcl", "guest.tf"):
        shutil.copyfile(ROOT / "terraform/proxmox" / name, work / name)
    (work / "terraform.tfvars.json").write_text(json.dumps({"guest": inputs}))
    run("init", "-input=false", "-lockfile=readonly", "-no-color")
    run("plan", "-input=false", "-no-color", "-out=" + plan.name)
    review(json.loads(run("show", "-json", plan.name)), spec)
    with lock:
        job["digest"] = hashlib.sha256(plan.read_bytes()).hexdigest()
    event(job, "1 to add · 0 to change · 0 to destroy")
    event(job, f'{inputs["node"]} · {inputs["storage"]} · {inputs["address"]} · VLAN {inputs["vlan"]}')
    event(job, inputs["media"])
    if spec["key"]:
        event(job, "SHA256:" + base64.b64encode(hashlib.sha256(
            base64.b64decode(spec["key"].split()[1])).digest()).decode().rstrip("="))


def ansible(job, apply):
    spec = job["spec"]
    key = spec["target"]
    target = cfg["targets"][key]
    host = "root@" + target["address"]
    path = str(STATE / (key + ".sock"))
    args = ["-o", "StrictHostKeyChecking=yes", "-o", "UserKnownHostsFile=" + str(ROOT / "known_hosts"),
            "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes", "-i", str(creds / key)]
    def ssh(*opts, check=True):
        return subprocess.run(["ssh", *args, *opts], check=check, capture_output=True, timeout=20)
    ssh("-G", host)
    if ssh("-S", path, "-O", "check", host, check=False).returncode:
        ssh("-MNf", "-S", path, "-o", "ControlMaster=auto", "-o", "ControlPersist=12h",
            "-o", "ServerAliveInterval=30", "-o", "ServerAliveCountMax=4", host)
    ssh("-S", path, "-o", "IdentityAgent=none", "-o", "PreferredAuthentications=none", host, "true")
    inventory = STATE / "inventory.yml"
    variables = dict(ansible_host=target["address"], ansible_user="root",
                     terraform_guest_name=target["name"], ansible_python_interpreter="/usr/bin/python3")
    inventory.write_text(json.dumps({key + "_guests": {"hosts": {target["name"]: variables}}}))
    command = ["timeout", "1200", "ansible-playbook", "-i", inventory, PLAY[key],
               "--limit", target["name"], "--tags", spec["tag"]]
    if key in ("shlink", "spot_dashboard"):
        command.extend(["--extra-vars", "@" + str(creds / (key + ".json"))])
    if not apply:
        command.append("--check")
    env = dict(os.environ, ANSIBLE_SSH_ARGS=" ".join(args + ["-o", "ControlPath=" + path]),
               ANSIBLE_NOCOLOR="1", PYTHONUNBUFFERED="1")
    recap = False
    with subprocess.Popen(command, cwd=ROOT / "proxmox", env=env, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True) as process:
        for line in process.stdout:
            if re.match(r"^(RUNNING HANDLER|TASK) \[[\w :.-]+\]", line):
                event(job, line.split("]")[0] + "]")
            elif re.match(r"^(ok|changed|skipping|fatal|failed):", line):
                event(job, line.split(":")[0])
            elif line.startswith(target["name"] + " "):
                counts = dict(re.findall(r"(ok|changed|unreachable|failed)=(\d+)", line))
                if len(counts) == 4:
                    event(job, " · ".join(f"{k}={v}" for k, v in counts.items()))
                    recap = int(counts["ok"]) > 0 and counts["failed"] == counts["unreachable"] == "0"
        require(process.wait() == 0 and recap, "Ansible did not complete successfully")


def execute(job, apply):
    try:
        (terraform if job["spec"]["tool"] == "terraform" else ansible)(job, apply)
        if apply:
            event(job, "Apply complete", "completed")
        else:
            event(job, "Review expires in 15 minutes", "review")
    except Refused as exc:
        event(job, str(exc), "failed")
    except Exception as exc:
        event(job, "Execution stopped · " + type(exc).__name__, "failed")


def dispatch(body, actor="Pocket ID owner"):
    with lock:
        last = jobs[0] if jobs else None
        if last and last["status"] in ("review", "approved") and time.time() - last["updated"] >= 900:
            event(last, "Approval expired", "expired")
        if (last and "workflow" in last["spec"] and last["status"] in ("checking", "applying")
                and time.time() - last["updated"] > 4200):
            event(last, "Controller timed out. Check local evidence before retrying.", "interrupted")
        enabled = RESIZE_ENABLED.is_file()
        routed = bool(enabled and last and resize(last["spec"]))
        if actor == "resize":
            require(isinstance(body, dict))
            if body == {"action": "poll", "scope": "resize"}:
                watchers["resize"] = time.monotonic()
                return json.dumps(dict(enabled=enabled, jobs=[last] if routed and last["status"] in PENDING else [])).encode()
            require(routed and body.get("action") in ("claim", "progress", "report"), "Resize controller only")
            return controller(body["action"], body, last)
        if isinstance(body, dict) and body.get("action") == "poll":
            require(actor == "SSH administrator", "Controller access required")
            require(set(body) == {"action", "scope"} and body["scope"] in ("all", "guests"))
            watchers[body["scope"]] = time.monotonic()
        elif body:
            require(isinstance(body, dict))
            action = body.get("action")
            if action in ("publish", "claim", "report", "progress"):
                require(actor == "SSH administrator", "Controller access required")
                require(not routed or action == "publish", "The resize controller handles this job automatically")
                return controller(action, body, last)
            if action == "preview":
                require(set(body) == {"action", "spec"})
                validate(body.get("spec"), cfg)
                spec = body["spec"]
                if enabled and spec.get("workflow") and spec["tool"] == "terraform":
                    require(resize(spec) or spec["workflow"] == "guest-copy",
                            "This workflow is paused while Terraform moves to the controller.")
                if last and last["status"] in ACTIVE:
                    if resize(last["spec"]) and last["spec"] == body["spec"]:
                        # A retry is a read. Do not restart work or extend the approval window.
                        return dispatch({})
                    current = last["spec"]
                    label = (f'{current["name"]} ({current["id"]}) · {current["field"]} → {current["value"]}'
                             if resize(current) else current.get("workflow", current["tool"]))
                    raise Refused(f'{label} is in {last["status"]}. Open the current job before starting a different request.')
                if "slot" in body["spec"]:
                    require(not occupied(body["spec"]["slot"]), "Slot occupied or awaiting manual reconciliation")
                last = dict(id=uuid.uuid4().hex, spec=body["spec"], events=[], actor=actor,
                            created=int(time.time()))
                jobs.insert(0, last)
                del jobs[30:]
                if "workflow" in last["spec"]:
                    event(last, "Waiting for controller", "queued")
                else:
                    event(last, "Preview started", "checking")
            else:
                require(action in ("apply", "discard") and set(body) == {"action", "id"}
                        and last and last["id"] == body["id"]
                        and (last["status"] == "review" or action == "discard" and last["status"] in PENDING),
                        "No matching review")
                if action == "discard":
                    event(last, f"Discarded by {actor}", "discarded")
                else:
                    event(last, f"Approved by {actor}", "approved" if "workflow" in last["spec"] else "applying")
            if action != "discard" and "workflow" not in last["spec"]:
                threading.Thread(target=execute, args=(last, action == "apply"), daemon=True).start()
        public = [dict(j, spec={k: v for k, v in j["spec"].items() if k != "key"}) for j in jobs]
        now = time.monotonic()
        recent = [scope for scope, stamp in watchers.items() if now - stamp < 30]
        return json.dumps(dict(jobs=public, resizeEnabled=enabled, watchers=recent, workflows=catalog, slots=cfg["slots"], targets=cfg["targets"],
                               occupied=[slot for slot in cfg["slots"] if occupied(slot)],
                               placement={k: cfg[k] for k in ("storage", "bridge", "vlan", "vm", "lxc") if k in cfg},
                               node=cfg["node"], gateway=cfg["gateway"])).encode()


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(3)
        try:
            # The kernel supplies the UID. Never trust an actor from the request.
            peer = self.connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
            _, uid, _ = struct.unpack("iII", peer)
            result = dispatch(json.loads(self.rfile.readline(4096)),
                              "SSH administrator" if uid == 0 else
                              "resize" if pwd.getpwuid(uid).pw_name == "nash-resize" else "Pocket ID owner")
        except Refused as exc:
            result = json.dumps({"error": str(exc)}).encode()
        except (TypeError, ValueError, KeyError):
            result = b'{"error":"Invalid request"}'
        self.wfile.write(result + b"\n")


if __name__ == "__main__":
    cfg = json.loads((ROOT / "runner.json").read_text())
    creds = Path(os.environ["CREDENTIALS_DIRECTORY"])
    if (STATE / "workflows.json").exists():
        catalog = json.loads((STATE / "workflows.json").read_text())
    if HISTORY.exists():
        jobs = json.loads(HISTORY.read_text())
        if jobs and jobs[0]["status"] in ("checking", "review", "applying", "approved"):
            event(jobs[0], "Runner restarted. Verify state before retrying.", "interrupted")
    publish_guests()
    SOCKET.unlink(missing_ok=True)
    with socketserver.UnixStreamServer(str(SOCKET), Handler) as server:
        SOCKET.chmod(0o660)
        server.serve_forever()
