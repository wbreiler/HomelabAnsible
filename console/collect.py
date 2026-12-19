"""Allowlisted Proxmox HTTPS inventory and guest power operations."""
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests


def api(cfg, path, method="GET"):
    for host in cfg["PVE_HOSTS"]:
        try:
            response = requests.request(
                method, f"https://{host}:8006/api2/json{path}",
                headers={"Authorization": "PVEAPIToken=" + cfg["PVE_TOKEN"]},
                verify=cfg["CA"], allow_redirects=False, timeout=(3, 25))
            response.raise_for_status()
            return response.json()["data"]
        except requests.RequestException:
            # Never retry a write that might have reached the first node.
            if method != "GET" or host == cfg["PVE_HOSTS"][-1]:
                raise


def power(cfg, body):
    vmid = body.get("id")
    action = body.get("action")
    if type(vmid) is not int or vmid in cfg["PROTECTED"]:
        raise ValueError("Protected or invalid guest")
    guest = next((g for g in api(cfg, "/cluster/resources?type=vm") if g["vmid"] == vmid), None)
    if not guest or guest.get("template") or guest["type"] not in ("lxc", "qemu") or (
        guest["name"], guest["node"], guest["type"]
    ) != (body.get("name"), body.get("host"), body.get("kind")):
        raise ValueError("The guest changed. Refresh before retrying.")
    actions = {"running": ("shutdown", "reboot"), "stopped": ("start",)}
    if action not in actions.get(guest["status"], ()):
        raise ValueError("Invalid action for the current state. Refresh the inventory.")
    return api(cfg, f"/nodes/{guest['node']}/{guest['type']}/{vmid}/status/{action}", "POST")


def pick(row, fields):
    return {key: row[key] for key in fields.split() if key in row}


def config(guest, data, options):
    node, vmid = guest["node"], guest["vmid"]
    for key, value in options.items():
        if not isinstance(value, str):
            continue
        if re.fullmatch(r"net\d+", key):
            network = dict(pair.split("=", 1) for pair in value.split(",") if "=" in pair)
            data["networks"].append(dict(vmid=vmid, node=node, interface=key,
                                         **pick(network, "bridge tag ip ip6 firewall")))
        if re.fullmatch(r"rootfs|(?:virtio|ide|sata|scsi|mp|efidisk|tpmstate)\d+", key):
            volume, *options = value.split(",")
            if "media=cdrom" in options:
                continue
            size = next((x[5:] for x in options if x.startswith("size=")), None)
            data["volumes"].append(dict(vmid=vmid, node=node, device=key, size=size,
                                        storage=volume.split(":")[0] if ":" in volume else "Bind mount"))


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
        return guest, query(path + "/config") or {}, query(path + "/snapshot") or []


    resources = query("/cluster/resources")
    data = dict(guests=[], nodes=[], storage=[], volumes=[], networks=[], snapshots=[],
                images=[], backups=[], history={}, errors=errors)
    for row in resources or []:
        kind = row["type"]
        if kind in ("lxc", "qemu"):
            guest = pick(row, "name vmid node type status cpu maxcpu mem maxmem maxdisk uptime hastate template tags")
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
            config(guest, data, options)
            for snap in snapshots:
                if snap["name"] != "current":
                    data["snapshots"].append(dict(name=snap["name"], vmid=guest["vmid"], node=guest["node"]))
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
    for page, path, fields in [
        ("activity", "tasks", "node type id status starttime endtime"),
        ("groups", "firewall/groups", "group"),
        ("ha", "ha/resources", "sid state group max_restart max_relocate"),
        ("jobs", "backup", "id enabled schedule storage mode node"),
        ("replication", "replication", "id target guest schedule disable"),
    ]:
        data[page] = [pick(row, fields) for row in query("/cluster/" + path) or []]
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
                                        volid=f"{store}/{kind}/{vmid}/{stamp}"))
    except (requests.RequestException, ValueError, KeyError):
        errors.append("PBS backup inventory")
    data.update(json.loads(Path("files.json").read_text()))
    data["protected"] = cfg["PROTECTED"]
    data["timestamp"] = int(time.time())
    return data
