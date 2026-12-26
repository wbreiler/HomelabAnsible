"""Plan one literal setting in a private copy of the controller's Terraform root."""
import fcntl
import hashlib
import json
import os
import re
import shutil
import tempfile
import time
import subprocess

from controller import TF, changes, digest, guests, plan_failure, run
from runner import IP_TAG, TAG, TAG_FIELDS, validate_edit
from collect import api, boot_devices, live_guest

BOOT = {"lxc": "start_on_boot", "qemu": "on_boot"}
FIELDS = {"cores": ("cpu", "cores"), "memory": ("memory", "dedicated"), "disk": ("disk", "size")}
RUNTIME = {"memory": "runtime_memory_mb", "disk": "runtime_disk_gb", "onboot": "runtime_on_boot"}
RESOURCE = re.compile(r'^resource "([^"]+)" "([^"]+)" \{\n(.*?)^\}', re.M | re.S)


class Blocked(ValueError):
    pass


def check(condition, reason):
    if not condition:
        raise Blocked(reason)


def identity(spec):
    return ("ct:" if spec["kind"] == "lxc" else "vm:") + str(spec["id"])


def changed_tags(old, spec, live=None):
    check(isinstance(old, list) and all(isinstance(t, str) and TAG.fullmatch(t) for t in old)
          and len(set(old)) == len(old), "Expected a literal list of unique tags")
    if live is not None:
        check({t for t in old if not IP_TAG.fullmatch(t)} == {t for t in live if not IP_TAG.fullmatch(t)},
              "Declared user tags differ from Proxmox. Reconcile them first.")
        old = live
    tag = spec["value"]
    adding = spec["field"] == "tag-add"
    check((tag in old) != adding, "That tag is already present or no longer exists")
    return sorted(old + [tag] if adding else [t for t in old if t != tag])


def check_order(old, spec, live=None):
    check(isinstance(old, list) and all(isinstance(d, str) for d in old)
          and old != spec["value"] and sorted(old) == sorted(spec["value"]),
          "Reorder existing boot devices without adding or removing any")
    check(live is None or old == live, "Boot order differs from the live VM. Reconcile it first.")


def config_change(root, spec, live_tags=None, live_order=None):
    field, value = spec["field"], spec["value"]
    sid = identity(spec)
    boot = field == "onboot"
    tags = field in TAG_FIELDS
    order = field == "boot_order"
    ha = not (boot or tags or order) and field not in FIELDS
    if boot:
        value = bool(value)
    kind = "proxmox_haresource" if ha else "proxmox_virtual_environment_" + (
        "vm" if spec["kind"] == "qemu" else "container")
    label = sid.replace(":", "_") if ha else "guest_" + str(spec["id"])
    matches = []
    installation = root / "iso-install.auto.tfvars.json"
    if spec["kind"] == "lxc" and (field in RUNTIME or tags):
        for module, hostname in (("pilot", "terraform-pilot"), ("mc_router", "mc-router")):
            path = root / (module.replace("_", "-") + ".auto.tfvars.json")
            if not path.is_file():
                continue
            raw = json.loads(path.read_text())
            guest = raw.get(module)
            if guest and guest.get("vm_id") == spec["id"]:
                check(hostname == spec["name"], "Container module identity differs")
                if tags:
                    defaults = ["pilot" if module == "pilot" else "minecraft", "terraform"]
                    guest["runtime_tags"] = changed_tags(guest.get("runtime_tags", defaults), spec, live_tags)
                else:
                    guest[RUNTIME[field]] = value
                matches.append((path, f"{kind}.{module}[0]", json.dumps(raw, indent=2) + "\n"))
    if spec["kind"] == "qemu" and (order or boot or tags or field == "disk") and installation.is_file():
        raw = json.loads(installation.read_text())
        for name, vm in raw.get("iso_installations", {}).items():
            if vm.get("vm_id") != spec["id"]:
                continue
            check(name == spec["name"], "Installer VM identity differs")
            method = vm.get("boot_method", "iso")
            check(method in ("iso", "pxe"), "Unknown installation method")
            default = ["scsi0", "net0" if method == "pxe" else "ide2"]
            if order:
                check_order(vm.get("runtime_boot_order", default), spec, live_order)
                vm["runtime_boot_order"] = value
            elif tags:
                defaults = ["terraform", "iso-install"]
                vm["runtime_tags"] = changed_tags(vm.get("runtime_tags", defaults), spec, live_tags)
            else:
                vm[RUNTIME[field]] = value
            matches.append((installation, guests.address(spec), json.dumps(raw, indent=2) + "\n"))
    if not ha:
        block, key = FIELDS.get(field, (None, field))
        if tags:
            key = "tags"
        elif boot:
            key = BOOT[spec["kind"]]
        for path in root.glob("application-*.local.tf.json"):
            raw = json.loads(path.read_text())
            for name, resource in raw["resource"].get(kind, {}).items():
                if resource.get("vm_id") != spec["id"]:
                    continue
                obj = resource if block is None else resource.get(block)
                if order:
                    check_order(obj.get(key), spec, live_order)
                if tags:
                    ignored = resource.get("lifecycle", {}).get("ignore_changes")
                    check(isinstance(ignored, list) and ignored.count("tags") == 1, "Expected an iptag lifecycle rule")
                    obj[key] = changed_tags(obj.get(key), spec, live_tags)
                    if live_tags is not None:
                        ignored.remove("tags")
                else:
                    check(isinstance(obj, dict) and type(obj.get(key)) is type(value), "No editable guest setting")
                    obj[key] = value
                matches.append((path, kind + "." + name, json.dumps(raw, indent=2) + "\n"))
    for path in root.glob("*.local.tf"):
        text = path.read_text()
        for match in RESOURCE.finditer(text):
            if match[1] != kind:
                continue
            body = match[3]
            if ha:
                if not re.search(r'^  resource_id\s*=\s*"' + re.escape(sid) + '"$', body, re.M):
                    continue
                key = field
            elif match[2] != label and (match[2] != "offsite_observer" or not re.search(r"^  vm_id += +" + str(spec["id"]) + "$", body, re.M)):
                continue
            if tags:
                literal = re.findall(r"^  tags += +(\[.*\])$", body, re.M)
                ignores = re.findall(r"^    ignore_changes += \[([a-z_, ]+)\]$", body, re.M)
                check(len(literal) == len(ignores) == 1, "Expected literal tags and an iptag lifecycle rule")
                try:
                    original = json.loads(literal[0])
                except ValueError:
                    raise Blocked("Tags must be a literal list")
                ignored = [v.strip() for v in ignores[0].split(",")]
                check(ignored.count("tags") == 1, "Expected an iptag lifecycle rule")
                value = changed_tags(original, spec, live_tags)
                part = body
                if live_tags is not None:
                    ignored.remove("tags")
                    part = re.sub(r"^(    ignore_changes += )\[.*\]$", r"\g<1>[" + ", ".join(ignored) + "]", body, flags=re.M)
            elif order:
                literal = re.findall(r"^  boot_order += +(\[.*\])$", body, re.M)
                check(len(literal) == 1, "Expected a single literal VM boot order")
                try:
                    check_order(json.loads(literal[0]), spec, live_order)
                except json.JSONDecodeError:
                    raise Blocked("Boot order must be a literal list")
                part = body
            elif ha or boot:
                part = body
            else:
                blocks = re.findall(r"^  " + block + r" \{\n.*?^  \}", body, re.M | re.S)
                check(len(blocks) <= 1, "Multiple disks or hardware blocks need a manual plan")
                part = blocks[0] if blocks else ""
            if part or boot:
                pattern = r"^(  " + key + r" += +)(?:true|false)$" if boot else r"^( +" + key + r" += +)(?:null|[0-9]+)$"
                if tags or order:
                    pattern = r"^(  " + key + r" += +)\[.*\]$"
                new, count = re.subn(pattern, lambda m: m[1] + json.dumps(value), part, flags=re.M)
                check(count == 1, "This field is not a single literal in Terraform")
                updated = new if tags else body.replace(part, new, 1)
            else:
                check(block != "disk", "No declared root disk")
                updated = body + f"  {block} {{\n    {key} = {value}\n  }}\n"
            matches.append((path, kind + "." + match[2], text[:match.start(3)] + updated + text[match.end(3):]))
    check(len(matches) == 1, "No unique editable declaration. Check HA registration or the guest's provisioning module.")
    return matches[0]


def stage_tag_rules(stage, address):
    # Overrides can reinstate the tag ignore even after editing the base resource.
    resource = address.partition("[")[0]
    for path in stage.glob("*.tf"):
        if path.name.endswith(".local.tf"):
            continue
        text = path.read_text()
        for match in RESOURCE.finditer(text):
            if f"{match[1]}.{match[2]}" != resource:
                continue
            body, count = re.subn(
                r"^(    ignore_changes += )\[tags(?:, (operating_system\[0\]\.template_file_id))?\]$",
                r"\g<1>[\g<2>]", match[3], flags=re.M)
            check(count == 1, "Unrecognized module tag lifecycle. Review the Terraform definition.")
            path.write_text(text[:match.start(3)] + body + text[match.end(3):])
            break


def unknown(value):
    if isinstance(value, dict):
        return any(unknown(v) for v in value.values())
    if isinstance(value, list):
        return any(unknown(v) for v in value)
    return value is True


def inspect_plan(plan, spec, address):
    entries, _ = changes(plan)
    check(not plan.get("resource_drift"), "Terraform detected drift. Reconcile state before reviewing this change.")
    check(plan.get("applyable") and not plan.get("action_invocations")
          and not any(r.get("previous_address") or r["change"].get("importing")
                      for r in plan["resource_changes"]), "Plan contains imports, moves or no applicable change")
    check(len(entries) == 1 and entries[0]["address"] == address and
          entries[0]["change"]["actions"] == ["update"], "Expected one in-place update only")
    change = entries[0]["change"]
    check(not unknown(change.get("after_unknown")), "Cannot confirm all planned values")
    before, after = change["before"], change["after"]
    field = spec["field"]
    expected = json.loads(json.dumps(before))
    if field in TAG_FIELDS:
        check(before["id"] == str(spec["id"]) and before["node_name"] == spec["host"],
              "The planned guest identity or placement differs")
        if "[" in address:
            prefix = address.partition("[")[0] + "["
            check(all(not r["address"].startswith(prefix) or r["address"] == address
                      for r in plan["resource_changes"]), "Shared lifecycle covers multiple guests. Review manually.")
        old = before.get("tags") or []
        expected["tags"] = changed_tags(old, spec)
        check(expected == after, "The plan must change exactly one user tag")
        return sorted(old)
    if field == "boot_order":
        check(before["id"] == str(spec["id"]) and before["node_name"] == spec["host"],
              "The planned VM identity or placement differs")
        check_order(before.get(field), spec)
        setting, key = expected, field
    elif field == "onboot":
        key = BOOT[spec["kind"]]
        check(before["id"] == str(spec["id"]) and before["node_name"] == spec["host"],
              "The planned guest identity or placement differs")
        check(type(before.get(key)) is bool and after.get(key) is bool(spec["value"])
              and before[key] != after[key], "Expected one boot flag change")
        setting = expected
    elif field in FIELDS:
        block, key = FIELDS[field]
        check(before["id"] == str(spec["id"]) and before["node_name"] == spec["host"],
              "The planned guest identity or placement differs")
        check(len(before.get(block) or []) == 1, "Missing or ambiguous hardware block")
        setting = expected[block][0]
    else:
        check(before["resource_id"] == identity(spec), "Different HA resource")
        setting, key = expected, field
    old = setting.get(key)
    if field == "disk":
        check(type(old) is int and old < spec["value"], "Disks can only grow")
    setting[key] = bool(spec["value"]) if field == "onboot" else spec["value"]
    check(expected == after, "The provider would change more than the requested field")
    return old


def dashboard_config():
    if os.environ.get("NASH_RESIZE_ROOT"):
        cfg = json.loads((TF.parent / "management.json").read_text())
        return dict(cfg, PVE_HOSTS=[os.environ["NASH_HOST"]], CA=os.environ["SSL_CERT_FILE"],
                    PVE_TOKEN=os.environ["PROXMOX_VE_API_TOKEN"])
    private = TF / "artifacts/deploy/nash-cloud/private"
    cfg = json.loads((private / "cloud.json").read_text())
    cfg["CA"] = str(private / "ca.pem")
    return cfg


def require_privileges(cfg, path, privileges):
    allowed = api(cfg, "/access/permissions?path=" + path).get(path, {})
    for privilege in privileges:
        # Zero grants the privilege at this path without propagation.
        check(privilege in allowed, f"Resize blocked. Controller needs {privilege} on {path}.")


def check_disk_permissions(cfg, spec, store):
    # The LXC resize handler also runs the generic container option check.
    required = ["VM.Config.Disk"]
    if spec["kind"] == "lxc":
        required.append("VM.Config.Options")
    require_privileges(cfg, f"/vms/{spec['id']}", required)
    require_privileges(cfg, "/storage/" + store, ["Datastore.AllocateSpace"])


def denied_permission(log):
    match = re.search(r"Permission check failed \((/(?:vms|storage)/[A-Za-z0-9_.-]+), (VM\.Config\.(?:CPU|Memory|Disk|Options)|Datastore\.AllocateSpace)\)", log)
    if match:
        return f"Proxmox denied {match[2]} on {match[1]}. Check live hardware and state before retrying."


def disk_size(value):
    size = re.search(r"(?:^|,)size=(\d+)([GT])(?:,|$)", value)
    return int(size[1]) * (1024 if size[2] == "T" else 1) if size else None


def verify_live(spec):
    cfg = dashboard_config()
    guest = live_guest(cfg, spec)
    base = f"/nodes/{spec['host']}/{spec['kind']}/{spec['id']}"
    conf = api(cfg, base + "/config")
    check(not conf.get("lock") and conf.get("digest"), "Guest locked or unavailable")
    check(guest["status"] in ("running", "stopped"), "Unsupported guest state")
    field = spec["field"]
    if field in FIELDS:
        related = {"cores": {"cores", "sockets", "vcpus", "cpulimit"},
                   "memory": {"memory", "balloon", "swap"}}
        disk_pattern = r"rootfs" if spec["kind"] == "lxc" else r"(?:scsi|virtio|sata|ide)\d+"
        for row in api(cfg, base + "/pending"):
            if "pending" in row or row.get("delete"):
                conflict = re.fullmatch(disk_pattern, row["key"]) if field == "disk" else row["key"] in related[field]
                check(not conflict, "Resolve pending hardware changes before editing this setting")
    if field in ("memory", "cores"):
        if os.getenv("NASH_RESIZE_ROOT"):
            privilege = "VM.Config.CPU" if field == "cores" else "VM.Config.Memory"
            require_privileges(cfg, f"/vms/{spec['id']}", [privilege])
        current = str(conf.get(field))
        check(current.isdecimal() and int(current) != spec["value"], "Choose a different explicit hardware value")
        node = api(cfg, f"/nodes/{spec['host']}/status")
        if spec["field"] == "memory":
            allocated = guest["maxmem"] if guest["status"] == "running" else 0
            check(spec["value"] % 128 == 0 and spec["value"] * 2**20 <= node["memory"]["free"] + allocated,
                  "Choose a multiple of 128 MiB within host capacity")
        else:
            check(spec["value"] * int(conf.get("sockets", 1)) <= node["cpuinfo"]["cpus"], "Too many cores for this host")
        return [conf["digest"], guest["status"], int(current)]
    if field == "disk":
        disks = [v for k, v in conf.items() if re.fullmatch(disk_pattern, k) and "media=cdrom" not in v]
        check(len(disks) == 1, "Select a single-disk guest")
        size = disk_size(disks[0])
        check(size and spec["value"] > size, "Enter a larger final disk size in GiB")
        if os.getenv("NASH_RESIZE_ROOT"):
            check_disk_permissions(cfg, spec, disks[0].split(":")[0])
        stores = api(cfg, f"/nodes/{spec['host']}/storage")
        growth = (spec["value"] - size) * 2**30
        check(any(s["storage"] == disks[0].split(":")[0] and s.get("active") and
                  s.get("avail", 0) >= growth for s in stores), "Insufficient free storage")
        backups = api(cfg, f"/nodes/{spec['host']}/storage/mnemosyne/content?vmid={spec['id']}")
        check(any(b.get("subtype") == spec["kind"] and 0 <= time.time() - b.get("ctime", 0) <= 86400
                  and (b.get("verification") or {}).get("state") != "failed" for b in backups),
              "Take a current PBS backup before disk growth")
        check("backup=0" not in disks[0], "This disk is excluded from PBS")
        return [conf["digest"], guest["status"], size]
    # HA policy has its own digest independent of the guest config.
    policy = None
    if spec["field"] == "boot_order":
        devices = boot_devices(conf)
        check_order(devices, spec)
        pending = api(cfg, base + "/pending")
        check(not any(r["key"] in ["boot", *devices] and ("pending" in r or r.get("delete")) for r in pending),
              "Resolve pending boot or device changes first")
        return [conf["digest"], guest["status"], devices]
    if spec["field"] in TAG_FIELDS:
        tags = sorted(t for t in (conf.get("tags") or "").split(";") if t)
        changed_tags(tags, spec)
        return [conf["digest"], guest["status"], tags]
    if spec["field"] not in FIELDS:
        policy = next((r for r in api(cfg, "/cluster/ha/resources") if r["sid"] == identity(spec)), None)
        if spec["field"] == "onboot":
            check(policy is None and not guest.get("hastate"), "HA manages this guest. Boot flag changes are unavailable.")
            check(conf.get("onboot", 0) in (0, 1) and conf.get("onboot", 0) != spec["value"],
                  "Boot setting already matches or cannot be verified")
        else:
            check(policy and policy.get("digest"), "HA registration missing or stale")
    return [conf["digest"], guest["status"], policy]


def enabled():
    flag = TF / "artifacts/nash/enable-reviewed-guests"
    return os.environ.get("NASH_GUEST_APPLY", "1" if flag.is_file() else "0") == "1"


def recorded_value(spec):
    state = json.loads((TF.parent / "terraform.tfstate").read_text())
    kind = "proxmox_virtual_environment_" + ("container" if spec["kind"] == "lxc" else "vm")
    rows = [i["attributes"] for r in state["resources"] if r["mode"] == "managed" and r["type"] == kind
            for i in r["instances"] if str(i["attributes"].get("id")) == str(spec["id"])]
    check(len(rows) == 1 and rows[0].get("node_name") == spec["host"], "Cannot identify guest in Terraform state")
    block, key = FIELDS[spec["field"]]
    values = rows[0][block]
    check(len(values) == 1 and type(values[0].get(key)) is int, "Ambiguous hardware in Terraform state")
    return values[0][key]


def verify_result(spec):
    cfg = dashboard_config()
    live_guest(cfg, spec)
    base = f"/nodes/{spec['host']}/{spec['kind']}/{spec['id']}"
    pending = api(cfg, base + "/pending") if os.getenv("NASH_RESIZE_ROOT") else []
    conf = api(cfg, base + "/config?current=1")
    field = spec["field"]
    if field == "disk":
        pattern = r"rootfs" if spec["kind"] == "lxc" else r"(?:scsi|virtio|sata|ide)\d+"
        disks = [v for k, v in conf.items() if re.fullmatch(pattern, k) and "media=cdrom" not in v]
        current = disk_size(disks[0]) if len(disks) == 1 else None
    else:
        raw = str(conf.get(field))
        current = int(raw) if raw.isdecimal() else None
    check(current is not None and not conf.get("lock"), "Cannot verify current hardware. Check Proxmox before retrying.")
    evidence = f"{field} · requested {spec['value']} · Proxmox {current}"
    if os.getenv("NASH_RESIZE_ROOT"):
        recorded = recorded_value(spec)
        evidence += f" · Terraform {recorded}"
        check(current == recorded, evidence + ". Reconcile state before retrying.")
    check(current == spec["value"], evidence + ". Check pending changes before retrying.")
    lines = [evidence]
    if any(("pending" in row or row.get("delete")) and
           (re.fullmatch(pattern, row["key"]) if field == "disk" else row["key"] == field) for row in pending):
        lines.append("Proxmox still lists pending settings for this device. Review them before restarting or resizing again.")
    return lines


def edit(spec, directory, apply, progress=lambda step: None):
    validate_edit(spec)
    if apply and not enabled():
        return "failed", ["Controller is in preview-only mode"]
    try:
        with (TF / "artifacts/deploy.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return locked_edit(spec, directory, apply, progress)
    except BlockingIOError:
        return "failed", ["Terraform is busy. Check the active operation before submitting a new review."]
    except Blocked as exc:
        return "failed", [str(exc)]


def locked_edit(spec, directory, apply, progress):
    if os.getenv("NASH_RESIZE_ROOT"):
        check(not (TF.parent / "pending.cms").exists(), "Unconfirmed PBS backup. Reconcile the restore receipt before resizing.")
        if apply:
            check(all((directory / name).is_file() for name in ("review.tfplan", "digest")),
                  "Saved review unavailable. No apply attempted. Request a new preview.")
    progress("Checking guest and pending settings")
    live = verify_live(spec)
    inputs = [p for p in TF.iterdir() if p.name.endswith((".tf", ".tf.json", ".tfvars", ".tfvars.json", ".lock.hcl"))]
    if os.environ.get("NASH_RESIZE_ROOT"):
        manifest = json.loads((TF.parent / "sha256.json").read_text())
        inputs += [TF / name for name in manifest if TF / name not in inputs]
        check({str(p.relative_to(TF)) for p in inputs} == set(manifest) | {"backend.tf"}, "Unexpected controller inputs")
    check(all(p.is_file() and not p.is_symlink() for p in inputs), "Unexpected Terraform inputs")
    path, address, replacement = config_change(TF, spec, live_order=live[2] if spec["field"] == "boot_order" else None)
    # iptag retains ownership in the durable declaration. Only the reviewed plan
    # manages the selected guest's tag list, including its exact live IP tags.
    planned = config_change(TF, spec, live[2])[2] if spec["field"] in TAG_FIELDS else replacement
    stage = directory / "config"
    plan, seal = directory / "review.tfplan", directory / "digest"
    previous = dict(os.environ)
    try:
        guests.load_environment()
        env = dict(os.environ, TF_DATA_DIR=str(TF / ".terraform"))
    finally:
        os.environ.clear()
        os.environ.update(previous)
    tf = env["TF_BIN"]
    signature = digest(inputs)
    if not apply:
        stage.mkdir(mode=0o700)
        for src in inputs:
            dest = stage / src.relative_to(TF)
            dest.parent.mkdir(exist_ok=True)
            shutil.copyfile(src, dest)
        (stage / path.name).write_text(planned)
        if spec["field"] in TAG_FIELDS:
            stage_tag_rules(stage, address)
        progress("Generating Terraform plan")
        try:
            run([tf, "plan", "-input=false", "-no-color", "-out=" + str(plan)], stage, directory, "plan", env)
        except subprocess.CalledProcessError:
            return "failed", plan_failure((directory / "plan.log").read_text())
    progress("Checking saved plan")
    data = json.loads(subprocess.check_output([tf, "show", "-json", str(plan)], cwd=stage,
                                             stderr=subprocess.DEVNULL, timeout=180, env=env))
    old = inspect_plan(data, spec, address)
    if spec["field"] in FIELDS:
        check(old == live[2], "Live and planned hardware values differ. Review again.")
    check(signature == digest(inputs) and (stage / path.name).read_text() == planned,
          "Configuration changed. Review again")
    def fingerprint():
        files = [plan, *stage.rglob("*")]
        if os.getenv("NASH_RESIZE_ROOT"):
            files.append(TF.parent / "terraform.tfstate")
        return hashlib.sha256(json.dumps([signature, digest(files), spec, live], sort_keys=True).encode()).hexdigest()

    stamp = fingerprint()
    events = [address, f"{spec['field']} · {old if old is not None else 'provider default'} → {spec['value']}"]
    if spec["field"] in TAG_FIELDS:
        check(old == live[2], "Live and planned tags differ. Review again.")
        action = "Add" if spec["field"] == "tag-add" else "Remove"
        events = [address, action + " tag " + spec["value"], "All other tags stay unchanged. Automation may select guests by tag."]
    elif spec["field"] == "boot_order":
        check(old == live[2], "Live and planned boot order differ. Review again.")
        events = [address, "Current order · " + " → ".join(old), "New order · " + " → ".join(spec["value"]),
                  "A future reboot may start a network installer or leave the VM unbootable."]
    elif spec["field"] == "disk":
        events.append("Permanent disk growth in GiB. Guest partition and filesystem expansion may still be required.")
    elif spec["field"] == "onboot":
        events = [address, f"Start at boot · {old} → {bool(spec['value'])}",
                  "This changes startup on future host boots. Disabling it can leave the guest offline after a restart."]
    elif spec["field"] in FIELDS:
        events.append("CPU or RAM changes can interrupt services. Memory values are in MiB.")
    else:
        events.append("HA failure policy changes affect future recovery attempts.")
    if not apply:
        if not enabled():
            return "completed", events + ["Preview only. No configuration or infrastructure changed."]
        seal.write_text(stamp)
        return "review", events
    check(seal.is_file() and seal.read_text() == stamp and 0 <= time.time() - seal.stat().st_mtime < 900,
          "Review expired or inputs, plan or guest changed")
    remote = bool(os.environ.get("NASH_RESIZE_ROOT"))
    if remote:
        from resize_backup import archive
        progress("Verifying pre-change PBS backup")
        try:
            archive(TF.parent)
        except Exception:
            return "failed", ["PBS backup unconfirmed. No change attempted."]
        check(0 <= time.time() - seal.stat().st_mtime < 900, "Review expired during backup. Request a new plan.")
    check(verify_live(spec) == live, "Guest changed. Review again")
    progress("Applying reviewed change")
    check(fingerprint() == stamp and 0 <= time.time() - seal.stat().st_mtime < 900,
          "State, plan or review changed during preflight. No apply attempted.")
    seal.unlink()
    shutil.copyfile(path, directory / "original.tf.bak")
    with tempfile.NamedTemporaryFile(dir=TF, delete=False, mode="w") as tmp:
        tmp.write(replacement)
    try:
        check(signature == digest(inputs), "Terraform configuration changed")
        os.replace(tmp.name, path)
    finally:
        if os.path.exists(tmp.name):
            os.unlink(tmp.name)
    # Preserve the approved declaration on uncertain or partial applies.
    uncertain = False
    try:
        run([tf, "apply", "-input=false", "-parallelism=1", str(plan)], stage, directory, "apply", env)
    except (subprocess.SubprocessError, OSError):
        uncertain = True
    failures = []
    if remote:
        try:
            progress("Verifying post-change PBS backup")
        except Exception:
            pass  # Queue failures must never prevent a post-apply backup.
        try:
            archive(TF.parent)
        except Exception:
            failures.append("Post-apply PBS backup unconfirmed. Check recovery before retrying.")
    if uncertain:
        log = directory / "apply.log"
        try:
            denied = denied_permission(log.read_text(errors="replace"))
        except OSError:
            denied = None
        failures.append(denied or "Terraform apply did not finish cleanly. Verify the result before retrying.")
        failures.append("Approved configuration retained. Original file saved with the job.")
    if spec["field"] in FIELDS:
        try:
            progress("Verifying guest configuration")
        except Exception:
            pass  # Complete verification even when the progress connection drops.
        try:
            evidence = verify_result(spec)
        except Blocked as exc:
            return "failed", failures + [str(exc)]
        except Exception:
            return "failed", failures + ["Could not read current hardware and state. Verify before retrying."]
        return ("failed" if failures else "completed"), failures + evidence
    if failures:
        return "failed", failures
    return "completed", events + ["Applied the reviewed in-place update"]
