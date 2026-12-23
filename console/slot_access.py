"""Prepare the dashboard role on one explicitly reserved, unused runner slot."""
import argparse
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / "terraform/proxmox/artifacts/deploy/nash-cloud/private"


def prepare(slot, token, grant):
    def read(*args):
        return json.loads(subprocess.check_output([*args, "--output-format", "json"]))

    if not re.fullmatch(r"[1-9][0-9]{2,8}", slot) or not re.fullmatch(r"[\w.-]+@[\w.-]+![\w.-]+", token):
        raise SystemExit("Invalid slot or dashboard token ID")
    path = "/vms/" + slot
    if any(str(g["vmid"]) == slot for g in read("pvesh", "get", "/cluster/resources", "--type", "vm")):
        raise SystemExit("Guest already exists. Review its identity separately.")
    role = "NashCloudPower"
    expected = set("VM.Audit VM.Backup VM.Console VM.Migrate VM.PowerMgmt VM.Snapshot".split())
    if [set(r["privs"].split(",")) for r in read("pveum", "role", "list") if r["roleid"] == role] != [expected]:
        raise SystemExit("Unexpected dashboard role")
    user = token.split("!")[0]
    pair = {("user", user), ("token", token)}
    acl = read("pveum", "acl", "list")
    existing = [r for r in acl if r["path"] == path]
    provision = {(r["type"], r["ugid"]) for r in existing if r["roleid"] == "TerraformGuest"}
    if not any(kind == "token" and ("user", name.split("!")[0]) in provision for kind, name in provision) or len(provision) != 2:
        raise SystemExit("Reserve this VMID for the provisioning user and token first.")
    if provision & pair or any(r["roleid"] != "TerraformGuest" and
                               (r["roleid"] != role or (r["type"], r["ugid"]) not in pair) for r in existing):
        raise SystemExit("Unexpected permission on this slot")
    if {r["ugid"] for r in acl if r["roleid"] == role and r["type"] == "token"} != {token}:
        raise SystemExit("Dashboard identity changed")
    if grant:
        subprocess.run(["pveum", "acl", "modify", path, "--users", user, "--tokens", token,
                        "--roles", role, "--propagate", "0"], check=True, capture_output=True)
        acl = read("pveum", "acl", "list")
    assigned = {(r["type"], r["ugid"]) for r in acl if r["path"] == path and r["roleid"] == role}
    if assigned != pair:
        raise SystemExit("Dashboard permissions missing. Use --grant on the approved reservation.")
    print("Dashboard role verified on", path)


if __name__ == "__main__":
    import inspect
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("slot")
    parser.add_argument("--grant", action="store_true")
    args = parser.parse_args()
    runner = json.loads((PRIVATE / "runner.json").read_text())
    cloud = json.loads((PRIVATE / "cloud.json").read_text())
    if (args.slot not in runner["slots"] or args.slot in cloud["MANAGED_GUESTS"]
            or int(args.slot) in cloud["PROTECTED"] + cloud["ACCESS_SERVICES"]
            or runner["dashboard_token_id"] != cloud["PVE_TOKEN"].split("=", 1)[0]):
        parser.error("Choose an unassigned dashboard slot and verify its configuration")
    code = "import json, re, subprocess\n" + inspect.getsource(prepare)
    code += f"\nprepare({args.slot!r}, {runner['dashboard_token_id']!r}, {args.grant!r})\n"
    subprocess.run([ROOT / "proxmox/codex-ssh", "admin", runner["node"], "python3 -"],
                   input=code, text=True, check=True)
