"""Build a private review directory. Never upload it or touch Terraform state."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SUPPORT = (".terraform.lock.hcl", "scripts/iso_install.py", "scripts/pxe_install.py",
           "debian-preseed.cfg.example")
CREDENTIAL = re.compile(
    r'-----BEGIN [^-]*PRIVATE KEY|PVEAPIToken=|://[^/\s]+:[^/\s]+@|'
    r'(?im:^\s*["\']?(?:[\w-]*_)?(?:password|secret|token|private_key|access_key|api_key)["\']?\s*[:=]\s*(?!\s*var\.pbs_storage_password\s*$)\S)')


def read(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 2_000_000:
        raise ValueError(f"Unexpected input: {path.name}")
    return path.read_text()


def portable(value, files):
    if isinstance(value, list):
        return [portable(v, files) for v in value]
    if not isinstance(value, dict):
        return value
    out = {}
    for key, item in value.items():
        if key == "ssh_public_key_file":
            path = Path(item).expanduser()
            if not path.is_absolute() or path.suffix != ".pub":
                raise ValueError("Expected a local public key path")
            public = read(path).strip()
            if not re.fullmatch(r"(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp\d+) [A-Za-z0-9+/]+=*( [^\r\n]*)?", public):
                raise ValueError("Invalid SSH public key")
            name = "keys/" + hashlib.sha256(public.encode()).hexdigest()[:20] + ".pub"
            files[name] = public + "\n"
            out[key] = name
        else:
            out[key] = portable(item, files)
    return out


def collect(root):
    files = {}
    if (root / "scripts").is_symlink():
        raise ValueError("Unexpected scripts symlink")
    for name in SUPPORT:
        files[name] = read(root / name)
    for path in sorted(root.iterdir()):
        name = path.name
        if name == "cloud.local.tf" or not name.endswith((".tf", ".tf.json", ".auto.tfvars.json", ".auto.tfvars",
                                                          "terraform.tfvars", "terraform.tfvars.json")):
            continue
        if not re.fullmatch(r"[a-zA-Z0-9][\w.-]+", name):
            raise ValueError("Unexpected Terraform filename")
        content = read(path)
        if re.search(r'(?m)^\s*(cloud|backend)\s+|^\s*cloud\s*\{', content):
            raise ValueError(f"Unexpected backend in {name}")
        if name.endswith(".json"):
            value = json.loads(content)
            if "terraform" in value:
                raise ValueError("Unexpected JSON settings")
            content = json.dumps(portable(value, files), indent=2) + "\n"
        files[name] = content
    for name, content in files.items():
        if CREDENTIAL.search(content) or re.search(r"/Users/|~/|/private/tmp/", content):
            raise ValueError(f"Review possible credentials or local paths in {name}")
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reviewed", help="Build only if the reviewed file hashes still match")
    args = parser.parse_args()
    files = collect(ROOT)
    hashes = {k: hashlib.sha256(v.encode()).hexdigest() for k, v in sorted(files.items())}
    manifest = json.dumps(hashes, sort_keys=True, indent=2) + "\n"
    digest = hashlib.sha256(manifest.encode()).hexdigest()
    if not args.reviewed:
        print(manifest, digest)
        return
    if digest != args.reviewed:
        parser.error("Inputs changed. Review a new manifest.")
    os.umask(0o077)
    stage = ROOT / "artifacts/agent-stage"
    stage.mkdir(parents=True, exist_ok=True)
    target = Path(tempfile.mkdtemp(dir=stage, prefix="review-"))
    (target / "sha256.json").write_text(manifest)
    for name, content in files.items():
        path = target / "config" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    print(target)


if __name__ == "__main__":
    main()
