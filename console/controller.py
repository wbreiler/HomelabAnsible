"""Fixed controller workflows. No commands or paths are accepted from RPC."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
TF = ROOT / "terraform/proxmox"
PVE = ROOT / "proxmox"
LOCAL = TF / "artifacts/nash"
sys.path.insert(0, str(TF / "scripts"))
import deploy_guest as guests


def workflows():
    result = {"hcp-proxmox": ("terraform", None)}
    for name in ("spot-dashboard", "shlink"):
        profile = TF / (name + ".profile.json")
        if profile.exists():
            result[name] = ("ansible", profile)
    for profile in sorted(TF.glob("*.profile.json")):
        name = profile.name.removesuffix(".profile.json")
        if not re.fullmatch("[a-z][a-z0-9_-]{1,45}", name):
            continue
        data = json.loads(profile.read_text())
        if not re.fullmatch("[a-z][a-z0-9-]+", data.get("name", "")):
            continue
        if type(data.get("vm_id")) is int and not (TF / "artifacts/deploy" / data["name"] / "profile.json").exists():
            result["deploy-" + name] = ("terraform", profile)
    return result


def catalog():
    return {name: item[0] for name, item in workflows().items()}


def digest(paths):
    h = hashlib.sha256()
    for p in sorted(paths):
        if p.is_file():
            h.update(str(p).encode() + b"\0" + hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()


def run(args, cwd, directory, label, env=None):
    with (directory / (label + ".log")).open("wb") as log:
        subprocess.run(args, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=log,
                       stderr=subprocess.STDOUT, check=True, timeout=3600)


def changes(plan):
    if plan.get("errored") or plan.get("deferred_changes") or not plan.get("complete", True):
        raise ValueError("Incomplete plan")
    entries = [r for r in plan.get("resource_changes", [])
               if r["mode"] == "managed" and r["change"]["actions"] != ["no-op"]]
    lines = []
    for entry in entries:
        address = entry["address"]
        if not re.fullmatch(r'[a-zA-Z0-9_.\[\]"-]{1,108}', address):
            raise ValueError("Unrecognized resource address")
        lines.append("/".join(entry["change"]["actions"]) + " " + address)
    return entries, lines


def plan_failure(log):
    summary = re.search(r"^Plan: (\d+) to add, (\d+) to change, (\d+) to destroy\.", log, re.M)
    if not summary or "Error: Instance cannot be destroyed" not in log:
        return ["Terraform plan failed. Inspect the protected controller log."]
    blocked = re.findall(r"^  # ([a-zA-Z0-9_.\[\]\"-]{1,108}) must be replaced$", log, re.M)
    nodes = len(re.findall(r"^ +~ node_name +.*# forces replacement$", log, re.M))
    return ["Blocked by prevent_destroy", "%s to add · %s to change · %s to destroy" % summary.groups(),
            f"Node placement would replace {nodes} guests", *blocked[:18]]


def hcp(directory, apply):
    previous = dict(os.environ)
    try:
        guests.load_environment()
        env = dict(os.environ)
    finally:
        os.environ.clear()
        os.environ.update(previous)
    tf = env["TF_BIN"]
    plan = directory / "review.tfplan"
    seal = directory / "digest"
    with (TF / "artifacts/deploy.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if apply:
            if not seal.exists() or digest([plan]) != seal.read_text():
                raise ValueError("Unreviewed plan")
            seal.unlink()
            run([tf, "apply", "-input=false", "-parallelism=2", str(plan)], TF, directory, "apply", env)
            return "completed", ["Applied saved HCP plan"]
        try:
            run([tf, "plan", "-input=false", "-no-color", "-out=" + str(plan)], TF, directory, "plan", env)
        except subprocess.CalledProcessError:
            return "failed", plan_failure((directory / "plan.log").read_text())
        data = json.loads(subprocess.check_output([tf, "show", "-json", str(plan)], cwd=TF,
                                                 stderr=subprocess.DEVNULL, timeout=180, env=env))
        entries, lines = changes(data)
        if not entries:
            return "completed", ["No managed resource changes"]
        # Existing HCP objects remain protected. Guest creation must use deploy_guest.
        if len(lines) > 18 or any(r["change"]["actions"] != ["create"] or
                                  r["type"] in ("proxmox_virtual_environment_container",
                                                "proxmox_virtual_environment_vm") for r in entries):
            return "failed", ["Review only. Blocked existing changes, guest creates or large plan.", *lines[:18]]
        if any(r["type"] == "terraform_data" for r in entries):
            return "failed", ["Provisioners require the guarded deployment helper"]
        if not data.get("applyable") or data.get("resource_drift"):
            return "failed", ["Review only. Plan has drift or cannot apply."]
        seal.write_text(digest([plan]))
        return "review", lines


def profile_job(profile, tool, directory, apply):
    raw = json.loads(profile.read_text())
    for key in ("app_vars_file", "ssh_public_key_file"):
        if key in raw:
            raw[key] = str(TF / Path(raw[key]).expanduser())
    p = guests.validate(raw)
    app = p["app"]
    play, group = guests.APPS[app]
    target = p["name"]
    inv = TF / "artifacts/deploy" / target / "inventory.yml"
    inputs = [profile, TF / "scripts/deploy_guest.py", PVE / play, PVE / "ansible.cfg",
              *(PVE / "roles" / app).rglob("*"), *(PVE / "files" / app.replace("_", "-")).rglob("*")]
    extra = []
    if p.get("app_vars_file"):
        inputs.append(Path(p["app_vars_file"]))
        extra = ["-e", "@" + p["app_vars_file"]]
    if tool == "ansible":
        inputs.append(inv)
        hosts = json.loads(inv.read_text())["all"]["children"][group]["hosts"]
        if len(hosts) != 1 or next(iter(hosts.values()))["terraform_guest_name"] != target:
            raise ValueError("Inventory mismatch")
    else:
        inputs.extend(TF.glob("*.tf*"))
    seal = directory / "digest"
    inputs.append(Path(p["ssh_public_key_file"]))
    signature = digest(inputs)
    if apply:
        if signature != seal.read_text():
            raise ValueError("Inputs changed")
        seal.unlink()
    lines = [play + " · " + target]
    if tool == "ansible":
        guests.socket_directory(inv.parent)
        args = ["ansible-playbook", "-i", str(inv), play, "--limit", next(iter(hosts)), *extra]
        env = dict(os.environ, ANSIBLE_NOCOLOR="1", ANSIBLE_STDOUT_CALLBACK="default",
                   ANSIBLE_SSH_ARGS="-o ControlMaster=auto -o ControlPersist=12h -o ServerAliveInterval=30 -o ServerAliveCountMax=4")
        run(args + ([] if apply else ["--check"]), PVE, directory, "ansible", env)
        recap = re.findall(r"ok=(\d+)\s+changed=(\d+)\s+unreachable=(\d+)\s+failed=(\d+)",
                           (directory / "ansible.log").read_text())
        if len(recap) != 1 or recap[0][0] == "0" or recap[0][2:] != ("0", "0"):
            raise ValueError("Missing recap")
        lines.append("ok=%s changed=%s unreachable=%s failed=%s" % recap[0])
    else:
        if "vm_id" not in p:
            raise ValueError("Controller profiles require explicit VMID")
        args = [sys.executable, "scripts/deploy_guest.py", str(profile)]
        run(args + ([] if apply else ["--plan-only"]), TF, directory, "deploy")
        lines.extend([f'{p["kind"]} {p["vm_id"]} · {p["node_name"]} · {p["ipv4_address"]}',
                      f'{p["cores"]} cores · {p["memory_mb"]} MiB · {p["disk_gb"]} GiB',
                      "Guest helper rechecks its creation guard before provisioning and configuration"])
    if not apply:
        seal.write_text(signature)
    return ("completed" if apply else "review"), lines


def work(request, data):
    if not data["jobs"]:
        return
    j = data["jobs"][0]
    if j["status"] not in ("queued", "approved"):
        return
    name = j["spec"]["workflow"]
    tool, path = workflows()[name]
    if j["spec"]["tool"] != tool or not re.fullmatch("[0-9a-f]{32}", j["id"]):
        raise ValueError("Unrecognized job")
    apply = j["status"] == "approved"
    directory = LOCAL / j["id"]
    os.umask(0o077)
    if apply and not directory.is_dir():
        raise ValueError("Review belongs to another controller")
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    claimed = request(action="claim", id=j["id"], phase=j["status"])["job"]
    if claimed["spec"] != j["spec"] or claimed["id"] != j["id"]:
        raise ValueError("Controller claim changed")
    try:
        status, events = hcp(directory, apply) if path is None else profile_job(path, tool, directory, apply)
    except Exception as exc:
        status, events = "failed", ["Controller stopped · " + type(exc).__name__, "Inspect protected Mac logs for job " + j["id"]]
    request(action="report", id=j["id"], status=status, events=events)
