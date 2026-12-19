"""Build a filename-only catalog from the controller checkout."""
import json
import subprocess
from pathlib import Path

files = subprocess.check_output(["git", "ls-files"], cwd=Path(__file__).resolve().parents[1],
                                text=True).splitlines()
print(json.dumps({
    "terraform": [p for p in files if p.startswith("terraform/proxmox/") and p.endswith(".tf")],
    "ansible": [p for p in files if p.endswith(".yml") and
                (p.count("/") == 1 or "/playbooks/" in p or p == "minecraft/ansible/site.yml")
                and not p.startswith((".", "terraform/"))]
}))
