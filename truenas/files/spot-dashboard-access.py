"""Provision the two SSH commands that the Spot dashboard can read."""

from ipaddress import IPv4Address
import json
from pathlib import Path
import re
import sys

POOL_ROOT = Path("/mnt")
USERNAME = "spot_dashboard"
POOL_QUERY = "/usr/bin/midclt call pool.query"
GPU_QUERY = (
    "/usr/bin/nvidia-smi --query-gpu=name,utilization.gpu,utilization.encoder,"
    "utilization.decoder,memory.used,memory.total --format=csv,noheader,nounits"
)


def key_entry(address, key, command):
    match = re.fullmatch(r"(ssh-ed25519 [A-Za-z0-9+/]+={0,2})(?: [^\r\n]+)?", key.strip())
    if not match:
        raise ValueError("Expected a single Ed25519 public key")
    return f'from="{address}",restrict,command="{command}" {match[1]}'


def converge(client, spec):
    address = IPv4Address(spec["source"])
    parent = Path(spec["home_parent"]).resolve(strict=True)
    if POOL_ROOT not in parent.parents or not parent.is_dir():
        raise ValueError("Select an existing pool path for the account home")
    home = parent / USERNAME
    keys = [
        key_entry(address, spec["pool_key"], "/usr/bin/sudo -n " + POOL_QUERY),
        key_entry(address, spec["gpu_key"], GPU_QUERY),
    ]
    if keys[0].split()[-1] == keys[1].split()[-1]:
        raise ValueError("Use separate keys for pool and GPU status")

    expected = {
        "shell": "/usr/bin/sh",
        "password_disabled": True,
        "ssh_password_enabled": False,
        "smb": False,
        "locked": False,
        "groups": [],
        "sudo_commands": [],
        "sudo_commands_nopasswd": [POOL_QUERY],
        "sshpubkey": "\n".join(keys),
    }
    users = client.call("user.query", [["username", "=", USERNAME]])
    if users:
        user = users[0]
        if (len(users) != 1 or user["home"] != str(home) or user.get("builtin")
                or user["uid"] == 0 or user.get("roles")
                or any(user.get(field) != value for field, value in expected.items())):
            raise ValueError("Existing account differs from the dedicated monitoring account")
        return False

    if home.exists() or home.is_symlink():
        raise ValueError("The new monitoring account home already exists")
    if not spec["check"]:
        client.call("user.create", {
            **expected,
            "username": USERNAME,
            "full_name": "Spot Dashboard",
            "group_create": True,
            "home": str(parent),
            "home_create": True,
            "home_mode": "700",
        })
    return True


if __name__ == "__main__":
    from truenas_api_client import Client

    spec = json.load(sys.stdin)
    with Client() as client:
        changed = converge(client, spec)
    print(json.dumps({"changed": changed}))
