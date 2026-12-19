"""Run over SSH on one PVE node. Return only the fields used by the console."""
import json
import re
import subprocess
import time
from pathlib import Path

errors = []


def query(path, *args):
    try:
        return json.loads(subprocess.check_output(
            ["pvesh", "get", path, "--output-format", "json", *args],
            stderr=subprocess.DEVNULL, timeout=20))
    except (subprocess.SubprocessError, ValueError, OSError):
        errors.append(path)
        return []


def pick(row, fields):
    return {key: row[key] for key in fields.split() if key in row}


def config(guest, data):
    node, kind, vmid = guest["node"], guest["type"], guest["vmid"]
    directory = "lxc" if kind == "lxc" else "qemu-server"
    path = Path(f"/etc/pve/nodes/{node}/{directory}/{vmid}.conf")
    try:
        lines = path.read_text().splitlines()
    except OSError:
        errors.append(f"guest {vmid} configuration")
        return
    section = None
    for line in lines:
        if line.startswith("["):
            section = line.strip("[]")
            if section not in ("PENDING", "special:cloudinit"):
                data["snapshots"].append(dict(name=section, vmid=vmid, node=node))
            continue
        key, _, value = line.partition(": ")
        if section:
            continue
        if re.fullmatch(r"net\d+", key):
            options = dict(pair.split("=", 1) for pair in value.split(",") if "=" in pair)
            data["networks"].append(dict(vmid=vmid, node=node, interface=key,
                                         **pick(options, "bridge tag ip ip6 firewall")))
        if re.fullmatch(r"rootfs|(?:virtio|ide|sata|scsi|mp|efidisk|tpmstate)\d+", key):
            volume, *options = value.split(",")
            if "media=cdrom" in options:
                continue
            size = next((x[5:] for x in options if x.startswith("size=")), None)
            data["volumes"].append(dict(vmid=vmid, node=node, device=key, size=size,
                                        storage=volume.split(":")[0] if ":" in volume else "Bind mount"))


def collect():
    resources = query("/cluster/resources")
    data = dict(guests=[], nodes=[], storage=[], volumes=[], networks=[], snapshots=[],
                images=[], backups=[], history={}, errors=errors)
    for row in resources:
        kind = row["type"]
        if kind in ("lxc", "qemu"):
            guest = pick(row, "name vmid node type status cpu maxcpu mem maxmem maxdisk uptime hastate template tags")
            data["guests"].append(guest)
            config(guest, data)
        elif kind == "node":
            node = row["node"]
            data["nodes"].append(pick(row, "node status cpu maxcpu mem maxmem uptime"))
            if row["status"] == "online":
                data["history"][node] = [pick(point, "time cpu memused memtotal")
                    for point in query(f"/nodes/{node}/rrddata", "--timeframe", "hour")]
        elif kind == "storage":
            data["storage"].append(pick(row, "storage node status plugintype disk maxdisk shared content"))
    seen = set()
    for store in data["storage"]:
        node, name = store["node"], store["storage"]
        key = (name, None if store.get("shared") else node)
        if store["status"] != "available" or key in seen:
            continue
        seen.add(key)
        types = set(store.get("content", "").split(",")) & {"iso", "vztmpl", "backup"}
        if not types:
            continue
        for item in query(f"/nodes/{node}/storage/{name}/content"):
            if item["content"] not in types:
                continue
            bucket = "backups" if item["content"] == "backup" else "images"
            data[bucket].append(dict(storage=name, node="Shared" if key[1] is None else node,
                                     **pick(item, "volid content size ctime vmid format")))
    for page, path, fields in [
        ("activity", "tasks", "node type id status starttime endtime"),
        ("groups", "firewall/groups", "group"),
        ("ha", "ha/resources", "sid state group max_restart max_relocate"),
        ("jobs", "backup", "id enabled schedule storage mode node"),
        ("replication", "replication", "id target guest schedule disable"),
    ]:
        data[page] = [pick(row, fields) for row in query("/cluster/" + path)]
    data["timestamp"] = int(time.time())
    return data


if __name__ == "__main__":
    print(json.dumps(collect()))
