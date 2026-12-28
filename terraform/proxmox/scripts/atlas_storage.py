"""Check guest disks without writing the sensitive Terraform plan JSON to disk."""
import json
from pathlib import Path
import sys

import yaml


def check(module, servers):
    for child in module.get("child_modules", []):
        check(child, servers)
    for resource in module.get("resources", []):
        if resource["mode"] != "managed" or resource["type"] not in (
            "proxmox_virtual_environment_container", "proxmox_virtual_environment_vm"
        ):
            continue
        guest = resource["values"]
        vmid = str(guest.get("vm_id") or guest.get("id"))
        name = guest.get("name") or (guest.get("initialization") or [{}])[0].get("hostname")
        for field in ("disk", "efi_disk", "tpm_state"):
            for disk in guest.get(field, []):
                store = disk.get("datastore_id")
                if store == "helios" and (vmid, name) in servers:
                    continue
                if store != "erebus-shared":
                    raise ValueError(f"{resource['address']} {field} must use erebus-shared")


if __name__ == "__main__":
    inventory = Path(__file__).resolve().parents[3] / "minecraft/ansible/servers.yml"
    servers = yaml.safe_load(inventory.read_text())["servers"]
    check(json.load(sys.stdin)["planned_values"]["root_module"],
          {(str(s["vmid"]), s["hostname"]) for s in servers})
