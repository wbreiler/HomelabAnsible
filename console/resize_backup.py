"""Envelope-encrypt the two Terraform roots. Atlas acknowledges restored ciphertext only."""
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import time


def write_archive(root, paths, tar):
    # The staging manifest selects inputs. Approved edits change their hashes.
    hashes = {}
    for name in paths:
        path = root / name
        if name.startswith("config/") and name != "config/backend.tf":
            content = path.read_bytes()
            hashes[name.removeprefix("config/")] = hashlib.sha256(content).hexdigest()
            info = tarfile.TarInfo(name)
            info.mode, info.size = 0o600, len(content)
            tar.addfile(info, io.BytesIO(content))
        else:
            tar.add(path, arcname=name, recursive=False)
    manifest = json.dumps(hashes, sort_keys=True, indent=2).encode() + b"\n"
    info = tarfile.TarInfo("sha256.json")
    info.mode, info.size = 0o600, len(manifest)
    tar.addfile(info, io.BytesIO(manifest))


def archive(root):
    paths = ["terraform.tfstate", "pbs/terraform.tfstate", "pbs/pbs.local.tf", "pbs/main.tf",
             "pbs/.terraform.lock.hcl", "config/backend.tf"]
    paths.extend("config/" + name for name in json.loads((root / "sha256.json").read_text()))
    for name in paths:
        path = root / name
        if (path.resolve() != path or not path.is_file() or path.name == ".env"
                or not path.name.endswith((".tfstate", ".tf", ".json", ".hcl", ".pub", ".example", ".py"))):
            raise ValueError("Invalid recovery input")
    pending = root / "pending.cms"
    if pending.exists():
        raise RuntimeError("Unconfirmed Terraform backup")
    temp = root / "backup.tmp"
    with temp.open("wb") as dest, subprocess.Popen([
        "openssl", "cms", "-encrypt", "-aes-256-gcm", "-binary", "-outform", "DER",
        "-recip", "/etc/nash-resize/recovery.pem", "-keyopt", "rsa_padding_mode:oaep",
        "-keyopt", "rsa_oaep_md:sha256"], stdin=subprocess.PIPE, stdout=dest) as process:
        with process.stdin, tarfile.open(fileobj=process.stdin, mode="w|gz") as tar:
            write_archive(root, paths, tar)
        if process.wait() != 0:
            raise RuntimeError("Recovery encryption failed")
        os.fsync(dest.fileno())
    digest = hashlib.sha256(temp.read_bytes()).hexdigest()
    temp.replace(pending)
    receipt = root / "receipt"
    for _ in range(90):
        if receipt.is_file() and receipt.read_text().split(" ")[0] == digest:
            pending.unlink()
            return receipt.read_text().strip()
        time.sleep(2)
    raise TimeoutError("PBS restore acknowledgment missing")
