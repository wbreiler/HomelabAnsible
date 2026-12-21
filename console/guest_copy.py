"""Single-use PBS recovery jobs. The Mac owns the plan, SSH session and local receipt."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import time

from collect import api, copy_layout, copy_stores, live_guest, review, restore_record
from controller import TF, digest, guests, run
from guest_edit import Blocked, check, enabled
from runner import validate_copy

PRIVATE = TF / "artifacts/deploy/nash-cloud/private"
SCRIPT = Path(__file__).resolve()


def pve(method, path, **options):
    # No command strings, paths or unvalidated options come from the queue.
    args = ["pvesh", method, path, "--output-format", "json"]
    for k, v in options.items():
        args.extend(["--" + k, str(v)])
    ssh = guests.ssh_args()
    cmd = ["ssh", "-o", "StrictHostKeyChecking=yes", "-o", "ForwardAgent=no",
           "-o", "ControlMaster=auto", "-o", "ControlPersist=12h",
           "-o", "ControlPath=~/.ssh/sockets/%r@%h:%p", *ssh[1:], shlex.join(args)]
    result = subprocess.check_output(cmd, timeout=3000 if method == "create" else 60,
                                     stderr=subprocess.DEVNULL, text=True)
    if method == "get":
        return json.loads(result)
    # pvesh can run synchronously or return a worker ID when proxying.
    task = re.search(r'UPID:([\w.-]+):[^"\s]+', result)
    if task:
        for _ in range(900):
            status = pve("get", f"/nodes/{task[1]}/tasks/{task[0]}/status")
            if status.get("status") == "stopped":
                check(status.get("exitstatus") == "OK", "Recovery task failed. Check Proxmox tasks.")
                return
            time.sleep(3)
        raise Blocked("Timed out. Inspect Proxmox before retrying.")


def allocation(cfg):
    reserved = guests.reserved_vmids() | set(cfg["PROTECTED"])
    reserved.update(g["vmid"] for g in api(cfg, "/cluster/resources?type=vm"))
    for acl in pve("get", "/access/acl"):
        m = re.fullmatch(r"/vms/(\d+)", acl["path"])
        if m:
            reserved.add(int(m[1]))
    reserved.update(int(x["sid"].split(":")[1]) for x in api(cfg, "/cluster/ha/resources"))
    reserved.update(int(x["guest"]) for x in api(cfg, "/cluster/replication"))
    state = json.loads(subprocess.check_output([os.environ["TF_BIN"], "state", "pull"], cwd=TF,
                                               env=dict(os.environ, TF_DATA_DIR=str(TF / ".terraform")),
                                               stderr=subprocess.DEVNULL, timeout=90))
    for resource in state["resources"]:
        if resource["type"] in ("proxmox_virtual_environment_container", "proxmox_virtual_environment_vm"):
            reserved.update(int(i["attributes"]["id"]) for i in resource["instances"])
    return next(i for i in range(100, 1000000) if i not in reserved)


def source_config(raw):
    conf = {}
    for line in raw.splitlines():
        if not line or line.startswith("#"):
            continue
        k, sep, v = line.partition(":")
        check(sep and re.fullmatch(r"[\w.-]+", k) and k not in conf, "Unexpected archive configuration")
        conf[k] = v.strip()
    return conf


def archive_identity(current, saved, *, fresh=False):
    def uid(conf):
        meta = conf.get("meta", "")
        check(isinstance(meta, str), "Invalid guest metadata. Check the source in Proxmox.")
        ids = [part.partition("=")[2] for part in meta.split(",") if part.partition("=")[0].strip() == "uid"]
        if not ids:
            return None
        check(len(ids) == 1 and re.fullmatch(r"[a-z2-7]{20}", ids[0]),
              "Invalid guest identity. Check the source in Proxmox.")
        return ids[0]

    live, archived = uid(current), uid(saved)
    if fresh:
        check(not live or archived, "New backup lacks the source guest identity. Inspect the backup in Proxmox.")
    if not live or not archived:
        return "Persistent guest identity unavailable. Check the original source before approving."
    check(live == archived, "Backup belongs to a different persistent guest identity. Review in Proxmox.")
    return "Persistent guest identity matches the current guest."


def layout(conf, spec):
    try:
        return copy_layout(conf, spec)
    except ValueError as exc:
        raise Blocked(str(exc)) from exc


def volumes(cfg, spec):
    return api(cfg, f"/nodes/{spec['target']}/storage/mnemosyne/content?vmid={spec['id']}")


def archive(cfg, spec, stamp):
    prefix = "ct" if spec["kind"] == "lxc" else "vm"
    when = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(stamp))
    volume = f"mnemosyne:backup/{prefix}/{spec['id']}/{when}"
    try:
        restore_record(volumes(cfg, spec), volume, stamp, spec["kind"])
    except ValueError as exc:
        raise Blocked(str(exc)) from exc
    raw = pve("get", f"/nodes/{spec['target']}/vzdump/extractconfig", volume=volume)
    return volume, source_config(raw), hashlib.sha256(raw.encode()).hexdigest()


def preview(cfg, spec):
    validate_copy(spec)
    g = live_guest(cfg, spec)
    rights = api(cfg, "/access/permissions").get(f"/vms/{spec['id']}", {})
    check("VM.Backup" in rights and not spec["name"].startswith("nc-recovery-"), "Source is outside the approved guest set")
    target = spec["target"]
    cluster = api(cfg, "/cluster/status")
    check(any(x.get("quorate") for x in cluster) and
          any(x.get("name") == target and x.get("online") for x in cluster), "Target offline or no quorum")
    new = allocation(cfg)
    name = f"nc-recovery-{new}"
    check(not any(x.get("name") == name for x in api(cfg, "/cluster/resources?type=vm")), "Copy name in use")
    conf = api(cfg, f"/nodes/{spec['host']}/{spec['kind']}/{spec['id']}/config")
    check(conf.get("digest") and not conf.get("lock"), "Guest is locked or unavailable")
    volume, fingerprint = None, None
    identity = "The controller will compare guest identities after the new backup."
    if spec["operation"] == "restore":
        volume, data, fingerprint = archive(cfg, spec, spec["time"])
        identity = archive_identity(conf, data)
    else:
        review(cfg, dict(spec, state=g["status"], action="backup"))
        data = conf
    size, nets = layout(data, spec)
    stores = copy_stores(api(cfg, f"/nodes/{target}/storage"), spec["kind"])
    check(any(s["name"] == spec["storage"] and s["free"] >= size for s in stores),
          "Insufficient space or incompatible storage")
    return dict(spec=spec, newid=new, name=name, size=size, nets=nets, volume=volume, fingerprint=fingerprint,
                digest=conf["digest"], status=g["status"], identity=identity)


def restore_args(plan, volume):
    ct = plan["spec"]["kind"] == "lxc"
    args = dict(vmid=plan["newid"], storage=plan["spec"]["storage"], start=0, onboot=0, unique=1, force=0)
    if ct:
        args.update(ostemplate=volume, restore=1, unprivileged=1, hostname=plan["name"])
    else:
        args.update(archive=volume, name=plan["name"])
    for key in plan["nets"]:
        args[key] = f"name=eth{key[3:]},link_down=1" if ct else "virtio,link_down=1"
    return args


def execute(cfg, plan):
    spec = plan["spec"]
    check(plan == preview(cfg, spec), "Source, backup or destination changed")
    target, kind = spec["target"], spec["kind"]
    volume = plan["volume"]
    if spec["operation"] == "clone":
        marker = "nash-copy-" + os.urandom(16).hex()
        pve("create", f"/nodes/{spec['host']}/vzdump", vmid=spec["id"], storage="mnemosyne",
            mode="snapshot", remove=0, **{"notes-template": marker})
        records = [x for x in volumes(cfg, spec) if x.get("notes") == marker]
        check(len(records) == 1, "Could not uniquely identify the new backup")
        volume, conf, _ = archive(cfg, spec, records[0]["ctime"])
        live = api(cfg, f"/nodes/{spec['host']}/{kind}/{spec['id']}/config")
        check(live.get("digest") == plan["digest"], "Source changed during backup")
        archive_identity(live, conf, fresh=True)
        check(layout(conf, spec) == (plan["size"], plan["nets"]), "Backup disk or NIC layout changed")
        check(plan == preview(cfg, spec), "Source or destination changed during backup")
    check(int(pve("get", "/cluster/nextid", vmid=plan["newid"])) == plan["newid"], "Destination is occupied")
    path = f"/nodes/{target}/{kind}"
    pve("create", path, **restore_args(plan, volume))
    dest = f"{path}/{plan['newid']}"
    result = api(cfg, dest + "/config")
    check(api(cfg, dest + "/status/current")["status"] == "stopped" and not result.get("onboot")
          and not result.get("lock") and result.get("hostname" if kind == "lxc" else "name") == plan["name"]
          and (kind != "lxc" or result.get("unprivileged") == 1)
          and all("link_down=1" in v.split(",") and "bridge=" not in v
                  for k, v in result.items() if re.fullmatch(r"net\d+", k)),
          "Copy isolation could not be confirmed. Inspect the new VMID immediately.")


def config():
    cfg = json.loads((PRIVATE / "cloud.json").read_text())
    cfg["CA"] = str(PRIVATE / "ca.pem")
    return cfg


def copy_job(spec, directory, apply):
    validate_copy(spec)
    previous = dict(os.environ)
    try:
        with (TF / "artifacts/deploy.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            guests.load_environment()
            return locked_copy(spec, directory, apply)
    except Blocked as exc:
        return "failed", [str(exc)]
    finally:
        os.environ.clear()
        os.environ.update(previous)


def locked_copy(spec, directory, apply):
    plan = preview(config(), spec)
    work = directory / "recovery"
    tf = os.environ["TF_BIN"]
    env = dict(os.environ, TF_DATA_DIR=str(directory / "tf-data"), CHECKPOINT_DISABLE="1")
    saved, seal = directory / "copy.tfplan", directory / "digest"
    source = SCRIPT.with_name("recovery.tf")
    inputs = work / "copy.auto.tfvars.json"
    if not apply:
        work.mkdir(mode=0o700)
        shutil.copyfile(source, work / "main.tf")
        inputs.write_text(json.dumps({"copy": plan, "worker": [sys.executable, str(SCRIPT)]}))
        run([tf, "init", "-input=false"], work, directory, "init", env)
        run([tf, "plan", "-input=false", "-out=" + str(saved)], work, directory, "plan", env)
    data = json.loads(subprocess.check_output([tf, "show", "-json", str(saved)], cwd=work, env=env,
                                             stderr=subprocess.DEVNULL, timeout=90))
    entries = data["resource_changes"]
    check(data.get("applyable") and data.get("complete") and not data.get("resource_drift")
          and not data.get("deferred_changes") and len(entries) == 1
          and entries[0]["address"] == "terraform_data.isolated_copy"
          and entries[0]["change"]["actions"] == ["create"]
          and entries[0]["change"]["after"]["input"] == plan, "Copy plan differs. Review again.")
    stamp = digest([saved, source, SCRIPT, SCRIPT.with_name("runner.py"), SCRIPT.with_name("collect.py"),
                    SCRIPT.with_name("guest_edit.py"), *work.iterdir()])
    if not apply:
        events = [f"{spec['operation']} {spec['kind']} {spec['id']} on {spec['host']} → {plan['name']} (ID {plan['newid']})",
                  f"{spec['target']} · {spec['storage']} · {plan['size'] / (1 << 30):.2f} GiB provisioned",
                  plan["volume"] or "Take and retain a new PBS backup first. This may briefly suspend the source.",
                  plan["identity"],
                  "New stopped guest only. No automatic start. NICs disconnected. No existing guest overwritten.",
                  "Verify the source and copy identity. Review the isolated guest before any manual startup."]
        if not enabled():
            return "completed", events + ["Preview only"]
        seal.write_text(stamp)
        return "review", events
    check(enabled() and seal.is_file() and seal.read_text() == stamp and 0 <= time.time() - seal.stat().st_mtime < 900,
          "Copy review changed or expired")
    seal.unlink()
    with (work / "approved").open("x") as file:
        file.write(hashlib.sha256(inputs.read_bytes()).hexdigest())
    try:
        run([tf, "apply", "-input=false", str(saved)], work, directory, "apply", env)
    except (OSError, subprocess.SubprocessError):
        return "failed", [f"Check VMID {plan['newid']} and PBS tasks before retrying. No automatic cleanup."]
    finally:
        (work / "approved").unlink(missing_ok=True)
    return "completed", [f"Verified {plan['name']} stopped and isolated on {spec['target']}."]


if __name__ == "__main__":
    # The fixed Terraform provisioner consumes one local approval before any PVE write.
    work = Path.cwd()
    approval = work / "approved"
    check(sys.argv[1:] == ["create"] and work.parent.parent == TF / "artifacts/nash"
          and work.name == "recovery", "Unknown recovery directory")
    raw = (work / "copy.auto.tfvars.json").read_bytes()
    check(approval.read_text() == hashlib.sha256(raw).hexdigest(), "Unapproved inputs")
    approval.unlink()
    execute(config(), json.loads(raw)["copy"])
