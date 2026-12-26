"""Read-only review coverage for the deployed console. Run on the console guest."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys

import collect


def check_guest(cfg, guest):
    spec = dict(id=guest["vmid"], host=guest["node"], name=guest["name"],
                state=guest["status"], kind=guest["type"])
    allowed = collect.managed(cfg, guest)
    base = "/nodes/{host}/{kind}/{id}".format(**spec)
    snapshots = collect.api(cfg, base + "/snapshot")
    existing = {s["name"] for s in snapshots}
    name = "review-check"
    for index in range(1, len(existing) + 1):
        if name not in existing:
            break
        name = f"review-check-{index}"
    checks = [("snapshot", name), ("backup", None)]
    if spec["state"] == "running" or not allowed:
        checks.append(("stop", None))
    if allowed and spec["kind"] == "qemu" and spec["state"] == "running":
        runtime = collect.api(cfg, base + "/status/current")["qmpstatus"]
        if runtime == "running":
            checks.append(("reset", None))
        if not guest.get("hastate"):
            checks.append(("resume" if runtime == "paused" else "pause", None))
    checks.extend(("delete-snapshot", s["name"]) for s in snapshots if collect.user_snapshot(s["name"]))
    if not allowed:
        checks.append(("delete-snapshot", "review-check"))
    counts = Counter()
    for action, name in checks:
        request = dict(spec, action=action, snapshot=name)
        if allowed and action == "delete-snapshot":
            request["created"] = next(s["snaptime"] for s in snapshots if s["name"] == name)
        try:
            plan = collect.review(cfg, request)
            if not allowed or plan != collect.review(cfg, request):
                raise RuntimeError(f"Unexpected or unstable review for {spec['id']} {action}")
            counts[action] += 1
            if action == "snapshot" and spec["kind"] == "qemu" and spec["state"] == "running":
                ram = dict(request, memory=True)
                saved = collect.review(cfg, ram)
                if saved[1].get("vmstate") != 1 or saved != collect.review(cfg, ram):
                    raise RuntimeError("VM memory review changed")
                counts["RAM snapshot"] += 1
        except ValueError as error:
            if not allowed and str(error) in ("Protected or invalid guest", "The console lacks permission for this guest.",
                                              "This guest is outside the managed guest list."):
                counts["excluded"] += 1
            elif (allowed and action == "snapshot" and str(error) == "The guest storage or configuration does not support snapshots."
                  and collect.api(cfg, base + "/feature?feature=snapshot").get("hasFeature") == 0):
                counts["unsupported snapshot"] += 1
            else:
                print(spec["id"], action, str(error))
                counts["blocked"] += 1
    return counts


if __name__ == "__main__":
    cfg = json.loads(Path("/etc/nash-cloud/cloud.json").read_text())
    cfg["CA"] = "/opt/nash-cloud/ca.pem"
    get = collect.api
    collect.api = lambda cfg, path: get(cfg, path)
    guests = collect.api(cfg, "/cluster/resources?type=vm")
    actual = {str(g["vmid"]) for g in guests if collect.managed(cfg, g)}
    if not actual or actual != set(cfg["MANAGED_GUESTS"]) | set(collect.runner_guests(cfg)):
        sys.exit("Managed guest identities changed. Review the private configuration.")
    access = set(cfg.get("ACCESS_SERVICES", []))
    if not {str(i) for i in access} <= actual:
        sys.exit("Access services must match managed guest identities.")
    permissions = collect.api(cfg, "/access/permissions")
    required = {"VM.PowerMgmt", "VM.Console", "VM.Migrate", "VM.Backup", "VM.Snapshot"}
    for vmid in sorted(access):
        if not required <= permissions.get(f"/vms/{vmid}", {}).keys():
            sys.exit(f"Access service {vmid} is missing guest permissions.")
    print(len(access), "access services with verified identities and permissions")
    with ThreadPoolExecutor(max_workers=3) as pool:
        totals = sum(pool.map(lambda g: check_guest(cfg, g), guests), Counter())
    print(len(guests), "guests,", len(actual), "managed,", dict(totals))
    sys.exit(int(bool(totals["blocked"])))
