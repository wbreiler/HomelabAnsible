"""Allowlisted Proxmox HTTPS inventory and reviewed guest operations."""
import hashlib
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlencode

import requests


def api(cfg, path, method="GET", data=None, *, with_total=False):
    for host in cfg["PVE_HOSTS"]:
        try:
            response = requests.request(
                method, f"https://{host}:8006/api2/json{path}",
                headers={"Authorization": "PVEAPIToken=" + cfg["PVE_TOKEN"]},
                verify=cfg["CA"], data=data, allow_redirects=False, timeout=(3, 25))
            response.raise_for_status()
            payload = response.json()
            return (payload["data"], int(payload["total"])) if with_total else payload["data"]
        except requests.RequestException:
            # Never retry a write that might have reached the first node.
            if method != "GET" or host == cfg["PVE_HOSTS"][-1]:
                raise


def live_guest(cfg, body):
    vmid = body.get("id")
    if type(vmid) is not int or vmid in cfg["PROTECTED"]:
        raise ValueError("Protected or invalid guest")
    matches = [g for g in api(cfg, "/cluster/resources?type=vm") if g["vmid"] == vmid]
    if len(matches) != 1:
        raise ValueError("The guest changed. Refresh before retrying.")
    guest = matches[0]
    if guest.get("template") or guest["type"] not in ("lxc", "qemu") or (
        guest["name"], guest["node"], guest["type"]
    ) != (body.get("name"), body.get("host"), body.get("kind")):
        raise ValueError("The guest changed. Refresh before retrying.")
    if "MANAGED_GUESTS" in cfg and not managed(cfg, guest):
        raise ValueError("This guest is outside the managed guest list.")
    return guest


def check_access(cfg, spec, payload):
    vmid = spec.get("id")
    if vmid in cfg.get("ACCESS_SERVICES", []):
        identity = cfg["MANAGED_GUESTS"].get(str(vmid))
        if not identity or identity != [spec.get("kind"), spec.get("name")] or payload.get("accessConfirmation") != identity[1]:
            raise ValueError("Confirm the risk of losing dashboard access for this guest.")


def pick(row, fields):
    return {key: row[key] for key in fields.split() if key in row}


def task_ref(upid):
    return hashlib.sha256(upid.encode()).hexdigest()


private_line = re.compile(
    r"UPID:|password|passwd|secret|token|credential|authorization|api[_-]?key|private key|"
    r"bearer\s|://[^/\s]+@|[A-Za-z0-9+/=_-]{80,}", re.I)


def activity(rows):
    result = []
    for row in rows:
        task = pick(row, "node type id status starttime endtime")
        if private_line.search(task.get("status") or ""):
            task["status"] = "[sensitive status hidden]"
        result.append(dict(task, ref=task_ref(row["upid"])))
    return result


def user_snapshot(name):
    return (isinstance(name, str) and name not in ("current", "pending", "vzdump")
            and bool(re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,39}", name)))


def network_fields(value):
    options = dict(pair.split("=", 1) for pair in value.split(",") if "=" in pair)
    fields = pick(options, "name hwaddr type bridge tag trunks ip ip6 gw gw6 firewall mtu queues rate link_down host-managed")
    for model in ("virtio", "e1000", "e1000-82540em", "e1000-82544gc", "e1000-82545em",
                  "i82551", "i82557b", "i82559er", "ne2k_isa", "ne2k_pci", "pcnet", "rtl8139", "vmxnet3"):
        if model in options:
            fields.update(type=model, hwaddr=options[model])
            break
    return fields


def disk_id(source):
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]*:(?:vm|subvol|base)-[0-9]{1,9}-disk-[0-9]+(?:\.(?:raw|qcow2|vmdk))?", source):
        return source


def disk_check(cfg, spec, device, target):
    guest = live_guest(cfg, spec)
    vmid, node, kind = guest["vmid"], guest["node"], guest["type"]
    ct = kind == "lxc"
    if not re.fullmatch(r"rootfs|mp[0-9]+" if ct else r"(?:virtio|ide|scsi|sata)[0-9]+", device):
        raise ValueError("Unsupported device")
    base = f"/nodes/{node}/{kind}/{vmid}"
    conf = api(cfg, base + "/config?current=1")
    source, *flags = conf.get(device, "").split(",")
    volume = disk_id(source.removeprefix("file=").removeprefix("volume="))
    if not volume or "media=cdrom" in flags or volume.split(":")[0] == target:
        raise ValueError("Expected an attached disk and a different storage pool")
    stores = [s for s in api(cfg, f"/nodes/{node}/storage") if s["storage"] == target]
    if len(stores) != 1:
        raise ValueError("Destination unavailable")
    pool = stores[0]
    blockers, notes = [], []
    if guest["status"] not in ("running", "stopped") or conf.get("lock") or guest.get("lock"):
        blockers.append("Guest locked or in transition.")
    if ct and guest["status"] != "stopped":
        blockers.append("Stop the container before moving its volume.")
    if ct and conf.get("protection"):
        blockers.append("Container protection prevents volume moves.")
    if any(r["key"] == device and ("pending" in r or r.get("delete")) for r in api(cfg, base + "/pending")):
        blockers.append("Resolve the pending device change.")
    if not pool.get("enabled") or not pool.get("active"):
        blockers.append("Destination disabled or inactive.")
    if ("rootdir" if ct else "images") not in pool.get("content", "").split(","):
        blockers.append("Destination does not support this guest disk type.")
    size = re.fullmatch(r"size=(\d+(?:\.\d+)?)([KMGT]?)", next((f for f in flags if f.startswith("size=")), ""))
    required = float(size[1]) * 1024 ** " KMGT".index(size[2]) if size else None
    free = pool.get("avail")
    if not required or type(free) is not int or free < 0:
        blockers.append("Cannot verify capacity.")
    elif required > free:
        blockers.append("Insufficient space for a full copy.")
    if "backup=0" in flags:
        notes.append("This disk is excluded from guest backups.")
    if any(str(j["guest"]) == str(vmid) for j in api(cfg, "/cluster/replication")):
        notes.append("Review replication jobs and destination support, including disabled jobs.")
    sid = ("ct:" if ct else "vm:") + str(vmid)
    if any(r["sid"] == sid for r in api(cfg, "/cluster/ha/resources")):
        notes.append("Check HA placement and service state before moving storage.")
    if any(s["name"] != "current" for s in api(cfg, base + "/snapshot")):
        notes.append("Guest has snapshots. Review disk references before moving storage.")
    notes.append("Keep the original volume. Check backups and reconcile the Terraform declaration separately.")
    return dict(volume=volume, device=device, target=target, required=required, free=free,
                blockers=blockers, notes=notes)


def config(guest, data, options, *, inventory=False):
    node, vmid = guest["node"], guest["vmid"]
    for key, value in options.items():
        if not isinstance(value, str):
            continue
        if re.fullmatch(r"net\d+", key):
            network = network_fields(value)
            cloud = options.get("ipconfig" + key[3:])
            if isinstance(cloud, str):
                network.update(pick(network_fields(cloud), "ip ip6 gw gw6"))
            data["networks"].append(dict(vmid=vmid, node=node, interface=key, **network))
        if re.fullmatch(r"rootfs|(?:virtio|ide|sata|scsi|mp|efidisk|tpmstate|unused)\d+", key):
            volume, *flags = value.split(",")
            unused = key.startswith("unused")
            optical = "media=cdrom" in flags
            if (unused or optical) and not inventory:
                continue
            size = next((x[5:] for x in flags if x.startswith("size=")), None)
            source = volume.removeprefix("file=").removeprefix("volume=")
            if not inventory:
                data["volumes"].append(dict(vmid=vmid, node=node, device=key, size=size,
                                            storage=source.split(":")[0] if ":" in source else "Bind mount"))
                continue
            store, sep, file = source.partition(":")
            managed_source = sep and re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_.-]*", store)
            if not managed_source:
                store = "Empty" if source == "none" else "Host device" if optical else "Bind mount"
            row = dict(vmid=vmid, node=node, device=key, size=size, storage=store)
            if not optical and disk_id(source):
                row["volume"] = source
            if unused:
                row["role"] = "Unused disk"
            elif optical:
                row["role"] = "CD-ROM"
                if re.fullmatch(r"iso/[^/\\,\x00-\x1f]+[.]iso", file, re.I) and managed_source:
                    row["iso"] = source
                elif "cloudinit" in file:
                    row["role"] = "Cloud-Init"
            data["volumes"].append(row)


PBS_FILES = {
    "qemu-server.conf.blob": "VM configuration", "pct.conf.blob": "Container configuration",
    "root.pxar.didx": "Container filesystem", "root.mpxar.didx": "Filesystem metadata",
    "root.ppxar.didx": "Filesystem payload", "catalog.pcat1.didx": "File catalog",
    "fw.conf.blob": "Firewall configuration", "index.json.blob": "Manifest", "client.log.blob": "Backup log",
}


def archive_files(files):
    if not isinstance(files, list):
        return None
    rows = []
    for f in files:
        if not isinstance(f, dict) or not isinstance(f.get("filename"), str):
            return None
        name = f["filename"]
        drive = re.fullmatch(r"drive-((?:scsi|sata|virtio|ide|efidisk|tpmstate)\d{1,3})(?:-backup)?\.img\.fidx", name)
        label = drive[1] if drive else PBS_FILES.get(name, "Other file")
        size, mode = f.get("size"), f.get("crypt-mode")
        rows.append(dict(part=label, size=size if type(size) is int and 0 <= size < 2**53 else None,
                         mode=mode if mode in ("none", "encrypt", "sign-only") else None))
    return rows


def backup_members(tree):
    members = []
    for guest in tree["children"]:
        vmid, kind = guest["id"], guest["type"]
        if type(vmid) is not int or kind not in ("lxc", "qemu", "unknown"):
            raise ValueError("Invalid backup member")
        disks = []
        for disk in guest.get("children", []):
            prefix, _, device = disk["id"].partition(":")
            if prefix != str(vmid) or not re.fullmatch(r"rootfs|(?:mp|virtio|scsi|sata|ide|efidisk|tpmstate)\d+", device):
                raise ValueError("Invalid backup device")
            if disk["included"] not in (0, 1):
                raise ValueError("Invalid backup flag")
            reason = disk.get("reason")
            if reason not in ("rootfs", "not a volume", "enabled", "disabled", "efidisk but no OVMF BIOS"):
                reason = None
            disks.append(dict(device=device, included=bool(disk["included"]), reason=reason))
        members.append(dict(vmid=vmid, type=kind, disks=disks))
    return members


def job_members(cfg, job):
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", job["id"]):
        raise ValueError("Invalid job ID")
    return backup_members(api(cfg, "/cluster/backup/" + job["id"] + "/included_volumes"))


def snapshot_impact(cfg, spec, name, created):
    """Read the selected snapshot and the current guest without invoking rollback."""
    if not user_snapshot(name) or type(created) is not int or created <= 0:
        raise ValueError("Invalid snapshot")
    guest = live_guest(cfg, spec)
    if not managed(cfg, guest):
        raise ValueError("Unmanaged guest")
    vmid, kind, host = guest["vmid"], guest["type"], guest["node"]
    base = f"/nodes/{host}/{kind}/{vmid}"
    points = api(cfg, base + "/snapshot")
    selected = [s for s in points if s["name"] == name]
    if len(selected) != 1 or selected[0].get("snaptime") != created or selected[0].get("snapstate"):
        raise ValueError("Snapshot changed")
    saved = api(cfg, base + "/snapshot/" + name + "/config")
    if saved.get("snaptime") != created or saved.get("snapstate"):
        raise ValueError("Snapshot configuration changed")
    current = api(cfg, base + "/config?current=1")
    pending = api(cfg, base + "/pending")

    def attachments(options):
        data = dict(volumes=[], networks=[])
        config(guest, data, options, inventory=True)
        return ({d["device"]: d for d in data["volumes"] if not d.get("role")},
                {n["interface"]: n for n in data["networks"]})

    def label(disk):
        if not disk:
            return "Absent"
        return disk.get("volume") or disk["storage"] + " (identity hidden)"

    def host_rows(endpoint):
        try:
            rows = api(cfg, f"/nodes/{host}/" + endpoint)
            if isinstance(rows, list) and all(isinstance(r, dict) for r in rows):
                return rows
        except (requests.RequestException, ValueError):
            pass
        return None

    def size(disk):
        value = disk and disk.get("size")
        return value if value and re.fullmatch(r"[0-9]+(?:[.][0-9]+)?[KMGT]?", value) else None

    def storage_check(disk):
        if not disk:
            return "No saved attachment"
        if not disk.get("volume"):
            return "Verify source manually"
        if stores is None:
            return "Storage inventory unavailable"
        matches = [s for s in stores if s.get("storage") == disk["storage"]]
        if len(matches) != 1:
            return "No unique storage match"
        store = matches[0]
        if store.get("active") != 1 or store.get("enabled") != 1:
            return "Active storage unconfirmed"
        content = "images" if kind == "qemu" else "rootdir"
        if content not in str(store.get("content", "")).split(","):
            return "Content type unconfirmed"
        return "Storage active"

    before, current_nets = attachments(current)
    after, saved_nets = attachments(saved)
    stores = host_rows("storage") if after else None
    interfaces = host_rows("network") if saved_nets else None
    networks = []
    for device in sorted(current_nets.keys() | saved_nets.keys()):
        old, new = current_nets.get(device), saved_nets.get(device)
        if not new:
            check = "No saved adapter"
        elif interfaces is None:
            check = "Network inventory unavailable"
        elif not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", new.get("bridge", "")):
            check = "Verify bridge manually"
        else:
            try:
                check = migration_network(new, interfaces, host)
            except ValueError as exc:
                check = str(exc)
            except (KeyError, AttributeError, TypeError):
                check = "Bridge settings unavailable"
        changes = sorted(k for k in old.keys() | new.keys() if old.get(k) != new.get(k)) if old and new else []
        change = ("Current only" if not new else "Snapshot only" if not old else
                  ", ".join(changes) or "Same displayed settings")
        networks.append(dict(device=device, change=change, check=check))

    disks = []
    for device in sorted(before.keys() | after.keys()):
        old, new = before.get(device), after.get(device)
        if not old or not new:
            change = "Snapshot only" if new else "Current only"
        elif not old.get("volume") or not new.get("volume"):
            change = "Identity unavailable"
        else:
            change = "Same volume ID" if old["volume"] == new["volume"] else "Different volume ID"
        disks.append(dict(device=device, current=label(old), snapshot=label(new), change=change,
                          currentSize=size(old), snapshotSize=size(new), check=storage_check(new)))
    newer = []
    prefix = "vm" if kind == "qemu" else "ct"
    for b in api(cfg, f"/nodes/{host}/storage/mnemosyne/content?content=backup&vmid={vmid}"):
        if b["subtype"] != kind:
            continue
        stamp = b["ctime"]
        if type(stamp) is not int or not 0 < stamp <= time.time() + 86400:
            raise ValueError("Invalid backup time")
        date = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(stamp))
        if b["volid"] != f"mnemosyne:backup/{prefix}/{vmid}/{date}":
            raise ValueError("Backup group changed")
        if stamp > created:
            newer.append((stamp, (b.get("verification") or {}).get("state") == "ok"))
    if len({t for t, _ in newer}) != len(newer):
        raise ValueError("Ambiguous backup")
    return dict(id=vmid, kind=kind, host=host, name=guest["name"], snapshot=name, created=created,
                status=guest["status"], locked=bool(current.get("lock")), ha=guest.get("hastate"),
                memory=bool(selected[0].get("vmstate")), disks=disks, networks=networks, newer=len(newer),
                verified=max((t for t, ok in newer if ok), default=None),
                pending=sum(1 for r in pending if r.get("delete") or r.get("pending") is not None))


def retention_preview(cfg, spec, job_id):
    guest = live_guest(cfg, spec)
    vmid, kind, node = guest["vmid"], guest["type"], guest["node"]
    if not managed(cfg, guest) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*", node):
        raise ValueError("Unmanaged guest")
    jobs = [j for j in api(cfg, "/cluster/backup") if j["id"] == job_id]
    if len(jobs) != 1 or jobs[0].get("enabled") != 1 or jobs[0].get("storage") != "mnemosyne":
        raise ValueError("Schedule unavailable")
    job = jobs[0]
    if [m["type"] for m in job_members(cfg, job) if m["vmid"] == vmid] != [kind]:
        raise ValueError("Backup membership changed")
    policy = job.get("prune-backups", {})
    if not isinstance(policy, dict) or any(
            k not in {"keep-all", "keep-last", "keep-hourly", "keep-daily", "keep-weekly", "keep-monthly", "keep-yearly"}
            or not re.fullmatch(r"[0-9]+", str(v)) for k, v in policy.items()):
        raise ValueError("Unexpected retention policy")
    params = dict(vmid=vmid, type=kind)
    if policy:
        params["prune-backups"] = ",".join(f"{k}={v}" for k, v in sorted(policy.items()))
    base = f"/nodes/{node}/storage/mnemosyne/"
    # Only GET is a dry run. PBS can return partial results on a group error.
    marks = api(cfg, base + "prunebackups?" + urlencode(params))
    records = api(cfg, base + f"content?content=backup&vmid={vmid}")
    group = "vm" if kind == "qemu" else "ct"
    expected = {}
    for record in records:
        if record["subtype"] != kind:
            continue
        if record["volid"] in expected or record.get("protected", 0) not in (0, 1):
            raise ValueError("Ambiguous backup")
        expected[record["volid"]] = record
    rows = []
    for entry in marks:
        record = expected.pop(entry["volid"], None)
        stamp, mark = entry["ctime"], entry["mark"]
        if (not record or entry["type"] != kind or str(entry["vmid"]) != str(vmid)
                or type(stamp) is not int or not 0 < stamp <= time.time() + 86400
                or record["ctime"] != stamp or mark not in ("keep", "remove", "protected")
                or bool(record.get("protected")) != (mark == "protected")):
            raise ValueError("Inconsistent retention result")
        date = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(stamp))
        if entry["volid"] != f"mnemosyne:backup/{group}/{vmid}/{date}":
            raise ValueError("Wrong backup group")
        rows.append(dict(ctime=stamp, mark=mark))
    if expected:
        raise ValueError("Incomplete retention result")
    return dict(id=vmid, kind=kind, host=node, name=guest["name"], job=job_id,
                policy=params.get("prune-backups", "Storage default"), checked=int(time.time()),
                rows=sorted(rows, key=lambda r: r["ctime"], reverse=True))


def backup_selection(cfg, guest, options):
    """Use native job reports as context, never as a manual backup manifest."""
    devices = {"volumes": [], "networks": []}
    config(guest, devices, options)
    attached = {d["device"] for d in devices["volumes"]}
    unknown = ["Scheduled disk selection unavailable. Check the backup log for actual device coverage."]
    try:
        reports = []
        for job in api(cfg, "/cluster/backup"):
            if job.get("enabled") != 1:
                continue
            matches = [m for m in job_members(cfg, job) if m["vmid"] == guest["vmid"]]
            if not matches:
                continue
            if len(matches) != 1 or matches[0]["type"] != guest["type"]:
                return unknown
            disks = matches[0]["disks"]
            if not disks or len({d["device"] for d in disks}) != len(disks):
                return unknown
            reports.append({d["device"]: d["included"] for d in disks})
    except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError):
        return unknown
    if not reports:
        return ["No enabled schedule reported this guest. Check the backup log for actual device coverage."]
    if any(report != reports[0] for report in reports):
        return ["Enabled schedules disagree on disk selection. Check the backup log for actual device coverage."]
    report = reports[0]
    if report.keys() - attached:
        return unknown
    notes = []
    for label, keys in [("Excluded by schedule", [k for k in report if not report[k]]),
                        ("Missing from schedule report", attached - report.keys()),
                        ("Included by schedule", [k for k in report if report[k]])]:
        if keys:
            notes.append(label + " · " + ", ".join(sorted(keys)))
    return notes + ["Check this manual backup’s log for actual device coverage."]


def boot_devices(config):
    boot = config.get("boot") or ""
    devices = boot[6:].split(";") if boot.startswith("order=") else []
    if (2 <= len(devices) <= 128 and len(set(devices)) == len(devices)
            and all(re.fullmatch(r"(?:ide|scsi|sata|virtio|net|hostpci|usb)[0-9]{1,3}", d)
                    and config.get(d) for d in devices)):
        return devices
    return []


def startup_settings(config, kind):
    if config.get("onboot", 0) not in (0, 1) or not config.get("digest"):
        raise ValueError("Missing startup configuration")
    settings = dict(onboot=bool(config.get("onboot")), up=3 if kind == "qemu" else 0, down=180)
    for part in config.get("startup", "").split(","):
        if not part.strip():
            continue
        match = re.fullmatch(r"(?:(order|up|down)=)?([0-9]+)", part)
        if not match or int(match[2]) > 2**53 - 1:
            raise ValueError("Invalid startup configuration")
        settings[match[1] or "order"] = int(match[2])
    return settings


def startup_overview(cfg, node):
    resources = api(cfg, "/cluster/resources?type=vm")
    guests = [g for g in resources if g["node"] == node and not g.get("template")]
    services = {r["sid"]: r.get("state", "started") for r in api(cfg, "/cluster/ha/resources")}
    manager = api(cfg, "/cluster/ha/status/manager_status")["manager_status"]
    if not isinstance(manager, dict) or not manager.get("timestamp"):
        raise ValueError("HA status unavailable")
    ignored = (manager.get("disarm") or {}).get("mode") == "ignore"
    delay = api(cfg, f"/nodes/{node}/config").get("startall-onboot-delay", 0)
    if type(delay) is not int or not 0 <= delay <= 300:
        raise ValueError("Invalid host delay")

    def read(guest):
        vmid, kind = guest["vmid"], guest["type"]
        if type(vmid) is not int or kind not in ("lxc", "qemu"):
            raise ValueError("Invalid guest")
        service = services.get(f"ct:{vmid}" if kind == "lxc" else f"vm:{vmid}")
        row = pick(guest, "vmid name type status")
        row["managed"] = managed(cfg, guest)
        row["access"] = vmid in cfg.get("ACCESS_SERVICES", [])
        row["ha"] = None if ignored or service == "ignored" else service
        row["ignored"] = service is not None and not row["ha"]
        try:
            config = api(cfg, f"/nodes/{node}/{kind}/{vmid}/config?current=1")
            row.update(startup_settings(config, kind))
        except (requests.RequestException, ValueError, TypeError, KeyError, AttributeError):
            row["unavailable"] = True
        return row

    with ThreadPoolExecutor(max_workers=3) as pool:
        return dict(delay=delay, disarmed=ignored, guests=list(pool.map(read, guests)))


def guest_dates(options):
    # PVE stores creation in seconds and cluster registration in milliseconds.
    meta = options.get("meta")
    dates = {}
    if isinstance(meta, str):
        for field, label, scale in (("ctime", "created", 1), ("rtime", "registered", 1000)):
            values = [part.split("=", 1)[1] for part in meta.split(",") if part.startswith(field + "=")]
            if len(values) == 1 and re.fullmatch(r"[1-9][0-9]{0,12}", values[0]):
                stamp = int(values[0]) // scale
                if 0 < stamp <= time.time():
                    dates[label] = stamp
    return dates


def collect(cfg):
    errors = []

    def query(path):
        try:
            return api(cfg, path)
        except (requests.RequestException, ValueError, KeyError):
            errors.append(path)
            return None

    def details(guest):
        path = f"/nodes/{guest['node']}/{guest['type']}/{guest['vmid']}"
        options = query(path + "/config") or {}
        if managed(cfg, guest):
            guest.update(guest_dates(options))
            if options.get("digest") and options.get("onboot", 0) in (0, 1):
                guest["onboot"] = bool(options.get("onboot", 0))
            if guest["vmid"] in cfg.get("ACCESS_SERVICES", []):
                guest["access_service"] = True
            if guest["type"] == "qemu":
                guest["boot_order"] = boot_devices(options)
            if guest["type"] == "qemu" and guest["status"] == "running":
                guest["qmp"] = (query(path + "/status/current") or {}).get("qmpstatus")
            feature = query(path + "/feature?feature=snapshot") or {}
            if "hasFeature" in feature:
                guest["snapshot_capable"] = bool(feature["hasFeature"])
            if options.get("lock"):
                guest["lock"] = options["lock"]
            if guest["type"] == "qemu" and options.get("cpu", "").split(",")[0] in ("host", "cputype=host"):
                guest["host_cpu"] = True
            if needs_mount_review(cfg, guest, options):
                guest["custom_mounts"] = not approved_mounts(cfg, guest, options)
        return guest, options, query(path + "/snapshot") or []


    resources = query("/cluster/resources")
    data = dict(guests=[], nodes=[], storage=[], volumes=[], networks=[], snapshots=[],
                images=[], backups=[], history={}, errors=errors)
    for row in resources or []:
        kind = row["type"]
        if kind in ("lxc", "qemu"):
            guest = pick(row, "name vmid node type status cpu maxcpu mem maxmem maxdisk uptime hastate template tags pool")
            data["guests"].append(guest)
        elif kind == "node":
            node = row["node"]
            data["nodes"].append(pick(row, "node status cpu maxcpu mem maxmem uptime"))
            if row["status"] == "online":
                data["history"][node] = [pick(point, "time cpu memused memtotal")
                    for point in query(f"/nodes/{node}/rrddata?timeframe=hour") or []]
        elif kind == "storage":
            data["storage"].append(pick(row, "storage node status plugintype disk maxdisk shared content"))
    with ThreadPoolExecutor(max_workers=4) as pool:
        for guest, options, snapshots in pool.map(details, data["guests"]):
            config(guest, data, options, inventory=True)
            for snap in snapshots:
                if user_snapshot(snap["name"]):
                    data["snapshots"].append(dict(name=snap["name"], vmid=guest["vmid"], node=guest["node"],
                                                  created=snap.get("snaptime"), state=snap.get("snapstate"),
                                                  memory=bool(snap.get("vmstate"))))
    seen = set()
    for store in data["storage"]:
        node, name = store["node"], store["storage"]
        key = (name, None if store.get("shared") else node)
        if store["status"] != "available" or key in seen:
            continue
        seen.add(key)
        types = set(store.get("content", "").split(",")) & {"iso", "vztmpl"}
        if not types:
            continue
        for item in query(f"/nodes/{node}/storage/{name}/content") or []:
            if item["content"] not in types:
                continue
            data["images"].append(dict(storage=name, node="Shared" if key[1] is None else node,
                                     **pick(item, "volid content size ctime vmid format")))
    data["activity"] = activity(query("/cluster/tasks") or [])
    for page, path, fields in [
        ("groups", "firewall/groups", "group"),
        ("ha", "ha/resources", "sid state group max_restart max_relocate"),
        ("jobs", "backup", "id enabled schedule storage mode node next-run compress all vmid exclude pool prune-backups"),
        ("replication", "replication", "id target guest schedule disable"),
    ]:
        data[page] = [pick(row, fields) for row in query("/cluster/" + path) or []]
    for job in data["jobs"]:
        try:
            job["members"] = job_members(cfg, job)
        except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError):
            errors.append("Backup membership for " + job.get("id", "unknown job"))
    try:
        store = cfg["PBS_STORE"]
        response = requests.get(
            f"https://{cfg['PBS_HOST']}:8007/api2/json/admin/datastore/{store}/snapshots", params={"ns": cfg["PBS_NS"]},
            headers={"Authorization": "PBSAPIToken=" + cfg["PBS_TOKEN"]},
            verify="pbs.pem", timeout=15, allow_redirects=False)
        response.raise_for_status()
        for item in response.json()["data"]:
            kind = item["backup-type"]
            if kind not in ("vm", "ct"):
                continue
            vmid, stamp = int(item["backup-id"]), item["backup-time"]
            data["backups"].append(dict(storage=store, vmid=vmid, format="pbs-" + kind,
                                        ctime=stamp, size=item.get("size"),
                                        protected=item.get("protected"), files=archive_files(item.get("files")),
                                        verification=(item.get("verification") or {}).get("state"),
                                        volid=f"{store}/{kind}/{vmid}/{stamp}"))
    except (requests.RequestException, ValueError, KeyError):
        errors.append("PBS backup inventory")
    data.update(json.loads(Path("files.json").read_text()))
    data["protected"] = cfg["PROTECTED"]
    data["managed"] = [g["vmid"] for g in data["guests"] if managed(cfg, g)]
    data["management"] = cfg["PVE_HOSTS"]
    data["timestamp"] = int(time.time())
    return data


RUNNER_GUESTS = Path("/run/nash-runner/managed.json")


def runner_guests(cfg):
    if not cfg.get("RUNNER_ENROLLMENT"):
        return {}
    try:
        records = json.loads(RUNNER_GUESTS.read_text())
    except (OSError, ValueError):
        return {}
    if not isinstance(records, dict):
        return {}
    return {slot: value for slot, value in records.items()
            if slot.isdecimal() and isinstance(value, list) and len(value) == 2 and value[0] in ("qemu", "lxc")
            and isinstance(value[1], str) and re.fullmatch(r"nc-[a-z][a-z0-9-]{0,36}[a-z0-9]", value[1])
            and value[1] != "nc-controller" and not value[1].startswith("nc-recovery-")
            and int(slot) not in cfg.get("ACCESS_SERVICES", [])}


def managed(cfg, guest):
    slot = str(guest["vmid"])
    identity = cfg.get("MANAGED_GUESTS", {}).get(slot)
    if identity is None and not guest.get("template"):
        identity = runner_guests(cfg).get(slot)
    return identity == [guest["type"], guest.get("name")] and guest["vmid"] not in cfg["PROTECTED"]


def verified_device(cfg, guest, options, target):
    profile = cfg.get("MIGRATION_DEVICES", {}).get(str(guest["vmid"]))
    if not profile:
        return None
    devices = {k: v for k, v in options.items() if re.fullmatch(r"(dev|mp)\d+", k)}
    if (guest["type"] != "lxc" or options.get("unprivileged") != 1 or "lxc" in options
            or profile["name"] != guest["name"] or set(profile["nodes"]) != {guest["node"], target}
            or devices != profile["devices"]):
        raise ValueError("Device settings or hosts changed. Verify both hosts before migration.")
    if devices == {"dev0": "/dev/net/tun"}:
        return "dev0"
    if set(devices) == {"mp0"}:
        path, *flags = devices["mp0"].split(",")
        if path.startswith("/") and {"shared=1", "ro=1", "replicate=0"} <= set(flags):
            return "mp0"
    raise ValueError("Unsupported device profile.")


def has_custom_mounts(options):
    return any(isinstance(row, list) and row and row[0] == "lxc.mount.entry"
               for row in options.get("lxc") or [])


def needs_mount_review(cfg, guest, options):
    return has_custom_mounts(options) or any(
        str(guest["vmid"]) in cfg.get(key, {}) for key in ("MIGRATION_PRIVILEGED", "MIGRATION_ROUTER"))


def approved_mounts(cfg, guest, options, target=None):
    vmid = str(guest["vmid"])
    router = vmid in cfg.get("MIGRATION_ROUTER", {})
    profile = cfg.get("MIGRATION_ROUTER" if router else "MIGRATION_PRIVILEGED", {}).get(vmid, {})
    if router:
        if (guest["vmid"] not in cfg.get("ACCESS_SERVICES", []) or options.get("unprivileged") != 1
                or any(re.fullmatch(r"(dev|mp)\d+", key) for key in options)
                or options.get("lxc") != [
                    ["lxc.cgroup2.devices.allow", "c 10:200 rwm"],
                    ["lxc.mount.entry", "/dev/net/tun dev/net/tun none bind,create=file"]]):
            return False
    elif options.get("unprivileged"):
        return False
    nodes = set(profile.get("nodes", []))
    return (guest["type"] == "lxc" and managed(cfg, guest) and guest["name"] == profile.get("name")
            and len(nodes) == 2 and guest["node"] in nodes and (target is None or target in nodes)
            and has_custom_mounts(options)
            and bool(options.get("digest")) and options["digest"] == profile.get("digest")
            and options["lxc"] == profile.get("lxc"))


def pinned_lxc(cfg, guest, options, target):
    profile = cfg.get("MIGRATION_CPUSETS", {}).get(str(guest["vmid"]), {})
    cpus, mems = profile.get("cpus"), profile.get("mems")
    if (guest["type"] != "lxc" or guest["name"] != profile.get("name")
            or not cpus or not mems or options.get("lxc") != [
                ["lxc.cgroup2.cpuset.cpus", cpus], ["lxc.cgroup2.cpuset.mems", mems]]):
        raise ValueError("Custom LXC settings require a verified CPU and NUMA profile or native review.")
    for node in (guest["node"], target):
        cpu = api(cfg, f"/nodes/{node}/status")["cpuinfo"]
        if pick(cpu, "model sockets cores cpus") != profile["nodes"].get(node):
            raise ValueError("Host CPU topology changed. Verify the CPU and NUMA pinning before migration.")
    return f"Preserve CPU pinning ({cpus}) and NUMA memory nodes ({mems}) on {target}."


class OfflineRequired(ValueError):
    def __init__(self, notes):
        super().__init__("Host CPU passthrough blocks live migration. Review shutdown, recheck the stopped VM, "
                         "then review the offline move and startup separately.")
        self.notes = notes


def migration_check(cfg, row, target):
    spec = dict(id=row["vmid"], name=row["name"], kind=row["type"], host=row["node"],
                state=row["status"], action="migrate", target=target)
    if not managed(cfg, row):
        return dict(spec=spec, result="Blocked", notes=["This guest is outside the managed guest list."])
    capacity = []
    try:
        _, args, _, notes = review(cfg, spec, capacity=capacity)
    except OfflineRequired as exc:
        return dict(spec=spec, result="Blocked", mode="Shutdown required", capacity=capacity,
                    notes=[str(exc), *exc.notes])
    except ValueError as exc:
        if type(exc) is not ValueError:
            raise
        return dict(spec=spec, result="Blocked", notes=[str(exc)])
    mode = "Live" if args.get("online") else "Restart" if args.get("restart") else "Offline"
    if row["vmid"] in cfg.get("ACCESS_SERVICES", []):
        notes = ["Moving this access service can interrupt dashboard access.", *notes]
    return dict(spec=spec, result="Passed", mode=mode, notes=notes, capacity=capacity)


def migration_network(adapter, interfaces, target):
    name, device = adapter.get("bridge"), adapter["interface"]
    if not name:
        raise ValueError(f"{device} has no configured bridge. Review the adapter in Proxmox.")
    bridges = [r for r in interfaces if r["iface"] == name]
    if len(bridges) != 1 or bridges[0].get("type") != "bridge" or bridges[0].get("active") != 1:
        raise ValueError(f"{device} needs one active Linux bridge named {name} on {target}.")
    bridge = bridges[0]
    tags = [adapter["tag"]] if "tag" in adapter else []
    if "trunks" in adapter:
        tags.extend(adapter["trunks"].split(";"))
    if tags:
        if bridge.get("bridge_vlan_aware") != 1:
            raise ValueError(f"{device} needs a VLAN-aware {name} on {target}. Verify the bridge in Proxmox.")
        ranges = []
        for entry in re.split(r"[ ,]+", str(bridge.get("bridge_vids", "")).strip()):
            match = re.fullmatch(r"([0-9]{1,4})(?:-([0-9]{1,4}))?", entry)
            if not match or not 1 <= int(match[1]) <= int(match[2] or match[1]) <= 4094:
                raise ValueError(f"Cannot verify the VLAN range of {name} on {target} for {device}.")
            ranges.append((int(match[1]), int(match[2] or match[1])))
        for tag in tags:
            if not re.fullmatch(r"[0-9]{1,4}", tag) or not 1 <= int(tag) <= 4094:
                raise ValueError(f"Check the VLAN tag and trunks on {device} in Proxmox.")
            if not any(low <= int(tag) <= high for low, high in ranges):
                raise ValueError(f"{device} needs VLAN {tag}, outside the configured range of {name} on {target}.")
    details = [device, name, "VLAN " + adapter["tag"] if "tag" in adapter else "Untagged"]
    if "trunks" in adapter:
        details.append("Trunks " + adapter["trunks"])
    if adapter.get("link_down") == "1":
        details.append("Disconnected")
    if bridge.get("bridge_ports") in (None, "", "none"):
        details.append("No bridge port reported")
    return " · ".join(details)


def service_placement(cfg, guest, sid, status):
    source = guest["node"]
    notes = []
    resources = [r for r in api(cfg, "/cluster/ha/resources") if r["sid"] == sid]
    services = [r for r in status if r["type"] == "service" and r.get("id") == "service:" + sid]
    if len(resources) > 1 or len(services) > 1 or ((services or guest.get("hastate")) and not resources):
        raise ValueError("HA registration is inconsistent. Refresh and check the service.")
    if resources and resources[0]["state"] == "ignored":
        notes.append("HA registration is ignored. Check the requested state before re-enabling HA.")
    elif resources:
        if len(services) != 1 or services[0].get("sid") != sid or services[0].get("node") != source:
            raise ValueError("HA placement differs from the guest or is unavailable. Check High availability.")
        live = services[0]
        expected = "started" if guest["status"] == "running" else "stopped"
        if any(v != expected for v in (live.get("request_state"), live.get("crm_state"), resources[0]["state"])):
            raise ValueError("HA requested, observed and guest power states disagree. Wait for a stable service.")
        def flag(key):
            return {0: "off", 1: "on"}.get(live.get(key), "unknown")
        notes.append(f"HA controls placement and may move this guest back. Failback {flag('failback')} · "
                     f"automatic rebalancing {flag('auto-rebalance')}.")
    return notes


def verify_placement(cfg, guest):
    """Verify a unique cluster row against the destination itself and HA."""
    base = "/nodes/{node}/{type}/{vmid}".format(**guest)
    options = api(cfg, base + "/config?current=1")
    runtime = api(cfg, base + "/status/current")
    vm = guest["type"] == "qemu"
    if options.get("name" if vm else "hostname") != guest["name"] or runtime.get("name") != guest["name"]:
        raise ValueError("Destination identity is not confirmed. Check the guest on the target host.")
    if not options.get("digest") or options.get("lock") or runtime.get("lock"):
        raise ValueError("Destination configuration is locked or unverified. Check the active tasks.")
    if runtime.get("status") != guest["status"] or (vm and runtime.get("qmpstatus") != guest["status"]):
        raise ValueError("Destination runtime has not reached the expected power state.")
    sid = ("vm:" if vm else "ct:") + str(guest["vmid"])
    service_placement(cfg, guest, sid, api(cfg, "/cluster/ha/status/current"))


def migration_placement(cfg, guest, target, cluster):
    vmid, source = guest["vmid"], guest["node"]
    sid = ("vm:" if guest["type"] == "qemu" else "ct:") + str(vmid)
    status = api(cfg, "/cluster/ha/status/current")
    managers = [r for r in status if r["type"] == "lrm" and r.get("node") == target]
    if len(managers) != 1 or managers[0]["id"] != "lrm:" + target:
        raise ValueError("Cannot verify the destination HA manager. Check High availability.")
    for key in ("maintenance-requested", "maintenance-request-queued"):
        if managers[0].get(key) != 0:
            raise ValueError("Destination HA maintenance is requested, queued or unverified. Check High availability.")
    notes = service_placement(cfg, guest, sid, status)
    hosts = {r["name"] for r in cluster if r["type"] == "node"}
    for rule in api(cfg, "/cluster/ha/rules"):
        if rule.get("disable") or sid not in re.split(r"[,;\s]+", rule.get("resources", "")):
            continue
        if rule["type"] == "node-affinity":
            nodes = re.split(r"[,;\s]+", rule["nodes"])
            listed = {n.split(":")[0] for n in nodes}
            if rule.get("strict") and target not in listed:
                raise ValueError("A strict HA rule excludes this destination.")
            notes.append(("Strict" if rule.get("strict") else "Preferred") +
                         " HA placement · " + ", ".join(nodes) + ".")
            if listed - hosts:
                notes.append("HA rule references missing hosts · " + ", ".join(sorted(listed - hosts)) + ".")
    jobs = [j for j in api(cfg, "/cluster/replication") if str(j["guest"]) == str(vmid)]
    if jobs:
        reports = api(cfg, f"/nodes/{source}/replication")
        if any(str(r.get("guest")) == str(vmid) and r.get("vmtype") == guest["type"] and r.get("pid")
               for r in reports):
            raise ValueError("Replication is running. Wait for the sync to finish and review again.")
        for job in jobs:
            matches = [r for r in reports if r["id"] == job["id"] and str(r["guest"]) == str(vmid)
                       and r.get("vmtype") == guest["type"] and r.get("source") == source == job.get("source")
                       and r.get("target") == job.get("target") and bool(r.get("disable")) == bool(job.get("disable"))]
            prefix = f"Replication {job['id']}"
            if len(matches) != 1:
                state = "disabled" if job.get("disable") else "enabled"
                notes.append(f"{prefix} · {state} · Cannot verify direction or sync status. Check replication before moving.")
                continue
            live = matches[0]
            direction = f"{source} → {job['target']}"
            effect = ("disabled and may still block migration" if job.get("disable") else
                      "may reverse direction" if job["target"] == target else "check placement after migration")
            sync = "Previous error reported" if live.get("error") or live.get("fail_count") else "No reported error"
            if not live.get("last_sync"):
                sync += " · No successful sync reported"
            notes.append(f"{prefix} · {direction} · {effect}. {sync}.")
    return notes


def migration(cfg, guest, options, base, target, capacity=None):
    if not isinstance(target, str) or not re.fullmatch(r"[a-zA-Z0-9][\w.-]*", target) or target == guest["node"]:
        raise ValueError("Choose a different destination host.")
    status = api(cfg, "/cluster/status")
    if not any(x["type"] == "cluster" and x.get("quorate") for x in status):
        raise ValueError("The cluster has no quorum.")
    online = {x["name"] for x in status if x["type"] == "node" and x.get("online")}
    if not {target, guest["node"]} <= online:
        raise ValueError("Both hosts must be online.")
    check = api(cfg, base + "/migrate?target=" + target)
    if target not in (check.get("allowed_nodes") or check.get("allowed-nodes") or []):
        raise ValueError("Proxmox disallows this destination. Check HA rules and local resources.")
    if check.get("dependent-ha-resources") or check.get("local_resources") or check.get("mapped-resources"):
        raise ValueError("Dependent guests or host-specific devices require a native Proxmox review.")
    running = guest["status"] == "running"
    vm = guest["type"] == "qemu"
    if bool(check["running"]) != running:
        raise ValueError("Power state changed. Refresh the guest.")
    verified = verified_device(cfg, guest, options, target)
    for key, value in options.items():
        if key == verified:
            continue
        if vm and re.fullmatch(r"serial\d+", key) and value == "socket":
            continue
        if re.fullmatch(r"(?:hostpci|usb|dev|serial|unused)\d+|args|hookscript|lxc\..*", key):
            if value == "/dev/net/tun":
                raise ValueError("This container uses /dev/net/tun. Review device passthrough in Proxmox.")
            raise ValueError(f"Review the guest setting {key} in Proxmox before moving this guest.")
    nodes = api(cfg, "/cluster/resources?type=node")
    dest = next((n for n in nodes if n["node"] == target), {})
    if running:
        total, used, required = dest.get("maxmem"), dest.get("mem"), guest.get("maxmem")
        if any(type(n) is not int or n < 0 for n in (total, used, required)) or not required or used > total:
            raise ValueError("Cannot verify destination RAM or guest allocation.")
        free = total - used
        if free < required:
            raise ValueError(f"Destination RAM needs {required / 2**30:.2f} GiB but only {free / 2**30:.2f} GiB is free.")
        if capacity is not None:
            capacity.append(dict(resource="RAM", required=required, free=free))
    devices = {"volumes": [], "networks": []}
    config(guest, devices, options)
    for entry in api(cfg, base + "/pending"):
        if ("pending" in entry or entry.get("delete")) and re.fullmatch(
                r"rootfs|(?:net|virtio|ide|sata|scsi|mp|efidisk|tpmstate|unused)\d+", entry["key"]):
            raise ValueError(f"Resolve the pending {entry['key']} change in Proxmox before migration.")
    interfaces = api(cfg, f"/nodes/{target}/network")
    networks = sorted(migration_network(n, interfaces, target) for n in devices["networks"])
    stores = api(cfg, f"/nodes/{target}/storage")
    content = "images" if vm else "rootdir"
    attachments = {}
    local = False
    for disk in devices["volumes"]:
        name = disk["storage"]
        if name == "Bind mount":
            if disk["device"] == verified:
                continue
            raise ValueError(f"Verify the host path for {disk['device']} on both nodes. Use Proxmox for bind mounts.")
        attachments.setdefault(name, []).append(disk)
    for name, disks in attachments.items():
        ids = sorted(d["device"] for d in disks)
        matches = [s for s in stores if s["storage"] == name]
        if len(matches) != 1 or matches[0].get("active") != 1 or matches[0].get("enabled") != 1:
            raise ValueError(f"{name} is unavailable on {target} for {', '.join(ids)}. Check storage in Proxmox.")
        store = matches[0]
        if content not in store.get("content", "").split(","):
            raise ValueError(f"{name} on {target} needs {content} support for {', '.join(ids)}.")
        free = store.get("avail")
        size = None
        if not store.get("shared"):
            local = True
            size = 0
            for disk in disks:
                amount = re.fullmatch(r"(\d+(?:\.\d+)?)([KMGT]?)", disk["size"] or "")
                if not amount or not float(amount[1]):
                    raise ValueError(f"Cannot verify local disk capacity for {disk['device']}.")
                size += float(amount[1]) * 1024 ** " KMGT".index(amount[2])
            if type(free) is not int or free < 0:
                raise ValueError(f"Cannot verify free space on {name}.")
            if size > free:
                raise ValueError(f"{name} needs {size / 2**30:.2f} GiB for {', '.join(ids)} "
                                 f"but only {free / 2**30:.2f} GiB is free.")
        if capacity is not None:
            capacity.append(dict(resource=name, devices=ids, shared=size is None,
                                 required=size, free=free if type(free) is int and free >= 0 else None))
    if any(d.get("cdrom") for d in check.get("local_disks", [])):
        raise ValueError("Remove local installation media in Proxmox before migration.")
    args = {"target": target}
    notes = []
    if verified == "dev0":
        notes.append("Preserve /dev/net/tun. Check the guest tunnel after restart.")
    if verified == "mp0":
        notes.append("The read-only shared mount stays on NFS. Verify mount availability after restart.")
    if needs_mount_review(cfg, guest, options):
        if not approved_mounts(cfg, guest, options, target):
            raise ValueError("Custom LXC mounts require a destination device and mount review in Proxmox.")
        if options.get("unprivileged"):
            notes.append("This router uses /dev/net/tun. Restarting it interrupts Tailscale subnet access. "
                         "Use an independent LAN connection and verify routing after startup.")
        else:
            notes.append("Privileged container with broad device access. Optional USB paths may attach devices on the destination.")
            notes.append("Verify the guest's NFS media and download mounts after startup.")
    elif "lxc" in options:
        notes.append(pinned_lxc(cfg, guest, options, target))
    offline_only = vm and running and options.get("cpu", "").split(",")[0] in ("host", "cputype=host")
    if running and not offline_only:
        args["online" if vm else "restart"] = 1
        notes.append("Live VM migration may briefly pause I/O." if vm else
                     "Proxmox will stop and restart this LXC. Connections will drop.")
        if vm and check.get("local_disks"):
            args["with-local-disks"] = 1
    elif not running:
        notes.append("Offline migration. The guest stays stopped.")
    notes.extend(networks)
    if local:
        notes.append("Local disks use the same storage names on the target. Replicated disks may resync.")
    else:
        notes.append("Guest disks use shared storage.")
    notes.extend(migration_placement(cfg, guest, target, status))
    notes.append("Verify final placement and review Terraform drift before the next apply.")
    if offline_only:
        raise OfflineRequired(notes)
    return args, notes


def snapshot_notes(guest, options, points, pending):
    devices = {"volumes": [], "networks": []}
    config(guest, devices, options, inventory=True)
    parents = [p.get("parent") for p in points if p["name"] == "current"]
    parent = parents[0] if len(parents) == 1 else "?"
    notes = ["Current parent · " + (parent if user_snapshot(parent) else "None" if not parent else "Unknown")]
    for disk in sorted(devices["volumes"], key=lambda d: d["device"]):
        label = disk["device"] + " · "
        if disk.get("role"):
            notes.append(label + disk["role"] + " · media or detached data excluded")
        elif disk["storage"] in ("Bind mount", "Empty", "Host device"):
            notes.append(label + "External or empty attachment. Do not rely on snapshot coverage.")
        else:
            size = disk.get("size") or ""
            suffix = " · " + size if re.fullmatch(r"[0-9]+(?:[.][0-9]+)?[KMGT]?", size) else ""
            notes.append(label + "Attached on " + disk["storage"] + suffix)
    if has_custom_mounts(options):
        notes.append("Custom container mounts detected. Check their contents separately.")
    if any("pending" in row or row.get("delete") for row in pending):
        notes.append("Pending changes exist. This list shows the current attachments only.")
    notes.append("Guest-mounted network shares need separate protection. Listed sizes are disk capacities.")
    return notes


def ram_snapshot(cfg, guest, base, options):
    if guest["type"] != "qemu" or guest["status"] != "running" or not managed(cfg, guest):
        raise ValueError("Only a managed running VM can include memory.")
    current = api(cfg, base + "/status/current")
    if current.get("name") != guest["name"] or current.get("qmpstatus") != "running":
        raise ValueError("VM runtime changed. Refresh before retrying.")
    memory = str(options.get("memory", "")).split(",")[0].removeprefix("current=")
    if not memory.isdecimal() or not int(memory):
        raise ValueError("Cannot verify VM memory.")
    # PVE 9 QemuConfig allocates twice current RAM plus 500 MiB for device state.
    required = (2 * int(memory) + 500) * 2**20
    store = options.get("vmstatestorage")
    if not store:
        devices = {"volumes": [], "networks": []}
        config(guest, devices, options)
        stores = {d["storage"] for d in devices["volumes"]}
        if len(stores) != 1:
            raise ValueError("Cannot determine a single VM state storage. Use a disk-only snapshot.")
        store = stores.pop()
    storage = next((r for r in api(cfg, f"/nodes/{guest['node']}/storage") if r["storage"] == store), {})
    if not storage.get("active") or not {"images", "vm-state"}.intersection(storage.get("content", "").split(",")):
        raise ValueError("Cannot verify VM state storage. Use a disk-only snapshot.")
    if (storage.get("avail") or 0) < required:
        raise ValueError("Insufficient free space for VM memory. Use a disk-only snapshot.")
    return [f"Include RAM and device state. Estimated state allocation on {store} is {required / 2**30:.2f} GiB.",
            "Saved memory may contain passwords and keys. The VM may pause briefly. This snapshot is not a backup."]


def review(cfg, body, *, capacity=None):
    guest = live_guest(cfg, body)
    vmid, host, kind = guest["vmid"], guest["node"], guest["type"]
    base = f"/nodes/{host}/{kind}/{vmid}"
    action = body.get("action")
    rights = {"migrate": "VM.Migrate", "snapshot": "VM.Snapshot", "backup": "VM.Backup",
              "stop": "VM.PowerMgmt", "delete-snapshot": "VM.Snapshot"}
    vm_actions = {"pause": "suspend", "resume": "resume", "reset": "reset"}
    power_states = {"start": "stopped", "shutdown": "running", "reboot": "running"}
    rights.update(dict.fromkeys(vm_actions.keys() | power_states.keys(), "VM.PowerMgmt"))
    if not isinstance(action, str) or action not in rights:
        raise ValueError("Unknown guest action.")
    if (action in power_states or action in vm_actions or action in ("stop", "delete-snapshot")) and not managed(cfg, guest):
        raise ValueError("This guest is outside the managed guest list.")
    permissions = api(cfg, "/access/permissions")
    if rights[action] not in permissions.get(f"/vms/{vmid}", {}):
        raise ValueError("The console lacks permission for this guest.")
    options = api(cfg, base + ("/config?current=1" if action == "snapshot" else "/config"))
    if options.get("lock") == "backup":
        raise ValueError("A backup lock is active. Wait for the backup to finish and review again.")
    if guest["status"] not in ("running", "stopped"):
        raise ValueError("Guest power state is not ready. Check its current task and refresh before retrying.")
    if guest["status"] != body.get("state"):
        raise ValueError("Guest power state changed. Refresh before retrying.")
    if options.get("lock") or not options.get("digest"):
        raise ValueError("Guest is locked or its configuration cannot be verified.")
    path = base + "/" + action
    if action == "migrate":
        args, notes = migration(cfg, guest, options, base, body.get("target"), capacity)
    elif action in power_states:
        if guest["status"] != power_states[action]:
            raise ValueError("Invalid action for the current power state.")
        if kind == "qemu" and action != "start":
            current = api(cfg, base + "/status/current")
            if current.get("name") != guest["name"] or current.get("qmpstatus") != "running":
                raise ValueError("VM is paused or its runtime changed. Check VM status before retrying.")
        path, args = base + "/status/" + action, {}
        notes = ["Starting allocates host resources." if action == "start" else
                 "This interrupts running services and connections. Guest shutdown can time out."]
        pending = sum(1 for row in api(cfg, base + "/pending") if "pending" in row or row.get("delete"))
        if pending:
            notes.append(f"Pending configuration changes: {pending}. Check settings before the next start.")
        if guest.get("hastate") or any(r["sid"] == ("vm:" if kind == "qemu" else "ct:") + str(vmid)
                                       for r in api(cfg, "/cluster/ha/resources")):
            notes.append("HA manages this guest. Check the HA service state and final placement after the request.")
    elif action in vm_actions:
        if kind != "qemu" or guest["status"] != "running":
            raise ValueError("Select a running VM.")
        current = api(cfg, base + "/status/current")
        expected = "paused" if action == "resume" else "running"
        if current.get("qmpstatus") != expected or current.get("name") != guest["name"]:
            raise ValueError("VM runtime state changed. Refresh before retrying.")
        if action != "reset" and (guest.get("hastate") or any(
                r["sid"] == f"vm:{vmid}" for r in api(cfg, "/cluster/ha/resources"))):
            raise ValueError("Pause and resume are unavailable for HA guests.")
        path, args = base + "/status/" + vm_actions[action], {}
        notes = [{"pause": "Freeze the VM in RAM. Services stop responding and watchdogs may fire.",
                  "resume": "Resume execution of the paused VM. Check time and service health afterwards.",
                  "reset": "Hard reset without a clean shutdown. Unsaved data can be lost and disks can be corrupted."}[action]]
    elif action == "stop":
        if guest["status"] != "running":
            raise ValueError("Only a running guest can be force stopped.")
        path, args = base + "/status/stop", {}
        notes = ["Immediate power loss can corrupt data and disconnect users. Try Shut down first.",
                 "HA may process the stop asynchronously. Check the final power state."]
    elif action == "delete-snapshot":
        name = body.get("snapshot")
        if not user_snapshot(name):
            raise ValueError("Select an existing named snapshot.")
        points = api(cfg, base + "/snapshot")
        tree = {p["name"]: p for p in points}
        if len(tree) != len(points) or "current" not in tree or name not in tree:
            raise ValueError("Snapshot list changed or ambiguous. Refresh and review again.")
        snap = tree[name]
        created = snap.get("snaptime")
        if type(created) is not int or created <= 0 or created != body.get("created", created):
            raise ValueError("Snapshot creation time changed. Refresh and review again.")
        visited = set()
        for point in points:
            key = point["name"]
            branch = set()
            while key and key not in visited:
                if key in branch or key not in tree or tree[key].get("parent") == "current" or (
                        key != "current" and (not user_snapshot(key) or tree[key].get("snapstate"))):
                    raise ValueError("Snapshot ancestry is incomplete or busy. Refresh before deleting.")
                branch.add(key)
                key = tree[key].get("parent")
            visited.update(branch)
        path, args = base + "/snapshot/" + name, {}
        saved = api(cfg, path + "/config")
        if saved.get("snaptime") != created or saved.get("snapstate"):
            raise ValueError("Snapshot configuration changed. Refresh before deleting.")
        children = sorted(p["name"] for p in points if p.get("parent") == name and p["name"] != "current")
        notes = [f"Delete {name} permanently. This removes the local rollback point, including any saved RAM.",
                 time.strftime("Created %Y-%m-%d %H:%M:%S UTC", time.gmtime(created)),
                 "Parent snapshot · " + (snap.get("parent") or "None"),
                 "Direct child snapshots · " + (", ".join(children) or "None")]
        if tree["current"].get("parent") == name:
            notes.append("This snapshot is the immediate parent of the current state.")
        if snap.get("vmstate"):
            notes.append("This snapshot contains saved VM memory and device state.")
        if len(points) == 2:
            notes.append("This is the last named local snapshot.")
        notes.append("PBS backups are unaffected.")
    elif action == "snapshot":
        name = body.get("snapshot")
        if not user_snapshot(name):
            raise ValueError("Use a non-reserved name with 1–40 letters, digits, underscores or hyphens. Start with a letter.")
        if not api(cfg, base + "/feature?feature=snapshot").get("hasFeature"):
            raise ValueError("The guest storage or configuration does not support snapshots.")
        points = api(cfg, base + "/snapshot")
        if any(x["name"] == name for x in points):
            raise ValueError("This snapshot name already exists.")
        args = {"snapname": name}
        if type(body.get("memory", False)) is not bool:
            raise ValueError("Invalid memory option.")
        if body.get("memory"):
            notes = ram_snapshot(cfg, guest, base, options)
            args["vmstate"] = 1
        else:
            notes = ["Disk snapshot only. Memory is excluded. A snapshot uses guest storage and does not replace a backup."]
        notes.extend(snapshot_notes(guest, options, points, api(cfg, base + "/pending")))
    else:
        if "Datastore.AllocateSpace" not in permissions.get("/storage/mnemosyne", {}):
            raise ValueError("Backup storage permission is missing.")
        if not any(s["storage"] == "mnemosyne" and s["type"] == "pbs" and s.get("active")
                   for s in api(cfg, f"/nodes/{host}/storage")):
            raise ValueError("Mnemosyne is unavailable on this host.")
        path = f"/nodes/{host}/vzdump"
        args = {"vmid": vmid, "storage": "mnemosyne", "mode": "snapshot", "remove": 0}
        notes = ["One guest backup to Mnemosyne. Proxmox may pause the guest. Excluded disks and bind mounts stay excluded.",
                 "This is a local PBS backup. Offsite delivery is unverified."]
        notes.extend(backup_selection(cfg, guest, options))
        if kind == "lxc" and not api(cfg, base + "/feature?feature=snapshot").get("hasFeature"):
            notes.append("Storage lacks snapshot support. The backup may use a temporary copy and suspend the container.")
    return path, args, options["digest"], notes


def copy_layout(conf, spec):
    def check(condition, reason):
        if not condition:
            raise ValueError(reason)

    ct = spec["kind"] == "lxc"
    check(conf.get("hostname" if ct else "name") == spec["name"], "Source name differs from backup")
    if ct:
        check(str(conf.get("unprivileged")) == "1", "Privileged containers require manual recovery")
    check(str(conf.get("template", 0)) == "0", "Templates or unknown template flags require manual recovery")
    total, nets = 0, []
    for k, v in conf.items():
        check(not re.fullmatch(r"(mp|dev|hostpci|usb|unused|parallel)\d+|args|hookscript|lxc.*|cicustom|vmstate", k),
              "Custom LXC settings require manual recovery" if k.startswith("lxc") else
              f"Host-specific device, mount or hook ({k}) requires manual recovery")
        if re.fullmatch(r"serial\d+", k):
            check(v == "socket", "Physical serial port requires manual recovery")
        if re.fullmatch(r"net\d+", k):
            nets.append(k)
        if re.fullmatch(r"rootfs|(?:virtio|ide|sata|scsi|efidisk|tpmstate)\d+", k):
            if "media=cdrom" in v and v.startswith("none,"):
                continue
            size = re.search(r"(?:^|,)size=(\d+)([KMGT]?)(?:,|$)", v)
            check(size and ":" in v.split(",")[0] and "backup=0" not in v and "media=cdrom" not in v,
                  "Excluded, mounted or unmeasured disks require manual recovery")
            total += int(size[1]) * 1024 ** " KMGT".index(size[2])
    check(total > 0, "No restorable disk found")
    return total, sorted(nets)


def copy_stores(stores, kind):
    content = "rootdir" if kind == "lxc" else "images"
    return [dict(name=s["storage"], free=s["avail"]) for s in stores
            if s.get("active") == 1 and s.get("enabled") == 1 and content in s.get("content", "").split(",")
            and type(s.get("avail")) is int and s["avail"] > 0]


def restore_record(backups, volume, stamp, kind):
    matches = [b for b in backups if b.get("volid") == volume]
    if len(matches) != 1 or matches[0].get("ctime") != stamp or matches[0].get("subtype") != kind or matches[0].get("content") != "backup":
        raise ValueError("Cannot identify a unique restore point for this guest type.")
    verified = (matches[0].get("verification") or {}).get("state")
    if verified == "failed":
        raise ValueError("PBS verification failed. Select another restore point.")
    return verified


def recovery(cfg, body):
    """Read only. Archived configurations stay on the controller."""
    guest = live_guest(cfg, body)
    node, kind, vmid = guest["node"], guest["type"], guest["vmid"]
    action, target = body.get("action"), body.get("target")
    if not managed(cfg, guest) or guest["name"].startswith("nc-recovery-"):
        raise ValueError("Source is outside the approved guest set.")
    if "VM.Backup" not in api(cfg, "/access/permissions").get(f"/vms/{vmid}", {}):
        raise ValueError("Missing guest backup permission.")
    cluster = api(cfg, "/cluster/status")
    if not any(x.get("quorate") for x in cluster) or not any(
            x.get("type") == "node" and x.get("name") == target and x.get("online") for x in cluster):
        raise ValueError("Target offline or no quorum.")
    choices = copy_stores(api(cfg, f"/nodes/{target}/storage"), kind)
    if not choices:
        raise ValueError("No active destination storage for this guest type.")
    conf = api(cfg, f"/nodes/{node}/{kind}/{vmid}/config")
    if conf.get("lock") or not conf.get("digest"):
        raise ValueError("Guest is locked or unavailable.")
    size = None
    nets = None
    if action == "clone":
        size, nets = copy_layout(conf, body)
        _, _, digest, notes = review(cfg, dict(body, state=guest["status"], action="backup"))
        if digest != conf["digest"]:
            raise ValueError("Guest configuration changed. Check again.")
        notes = ["A new PBS backup supplies the full copy after approval.", *notes]
    elif action == "restore":
        stamp = body.get("time")
        prefix = "ct" if kind == "lxc" else "vm"
        if type(stamp) is not int or not 0 < stamp <= time.time():
            raise ValueError("Choose a restore point.")
        date = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(stamp))
        volume = f"mnemosyne:backup/{prefix}/{vmid}/{date}"
        backups = api(cfg, f"/nodes/{target}/storage/mnemosyne/content?vmid={vmid}")
        verified = restore_record(backups, volume, stamp, kind)
        notes = [volume, "PBS verification passed." if verified == "ok" else "No successful verification reported.",
                 "Check the original guest identity. Reused VMIDs may include older guests.",
                 "The controller checks archived disk sizes and network devices during review."]
        created = guest_dates(conf).get("created")
        if created and stamp < created:
            notes.insert(1, "This backup predates the recorded guest creation time. Verify the source before restoring.")
    else:
        raise ValueError("Choose clone or restore.")
    for store in choices:
        store["capacity"] = "Check during review" if size is None else "Insufficient" if store["free"] < size else "Fits"
    return dict(stores=choices, notes=notes, required=size, adapters=nets)
