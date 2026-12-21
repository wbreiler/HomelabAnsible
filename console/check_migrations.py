"""Exercise the installed review logic for every guest and peer. Never submit a move."""
from collections import Counter
import json
from pathlib import Path
import sys

import collect


def audit(cfg):
    guests = collect.api(cfg, "/cluster/resources?type=vm")
    nodes = {n["name"] for n in collect.api(cfg, "/cluster/status") if n["type"] == "node"}
    if not guests or len(nodes) < 2 or any(g["node"] not in nodes for g in guests):
        raise ValueError("Incomplete cluster inventory")
    for guest in sorted(guests, key=lambda g: g["vmid"]):
        for target in sorted(nodes - {guest["node"]}):
            vmid = guest["vmid"]
            spec = dict(id=vmid, host=guest["node"], kind=guest["type"], state=guest["status"],
                        name=guest.get("name"), target=target, action="migrate")
            try:
                plan = collect.review(cfg, spec)
                if vmid in cfg["PROTECTED"] or guest.get("template"):
                    yield spec, "ERROR", "Protected guest or template passed review"
                elif plan != collect.review(cfg, spec):
                    yield spec, "ERROR", "Review changed on recheck"
                else:
                    yield spec, "PASS", ""
            except ValueError as exc:
                if type(exc) not in (ValueError, collect.OfflineRequired):
                    yield spec, "ERROR", type(exc).__name__
                elif vmid in cfg["PROTECTED"] and str(exc) == "Protected or invalid guest":
                    yield spec, "PROTECTED", str(exc)
                else:
                    yield spec, "BLOCKED", str(exc)
            except (collect.requests.RequestException, KeyError, TypeError) as exc:
                yield spec, "ERROR", type(exc).__name__


if __name__ == "__main__":
    cfg = json.loads(Path("/etc/nash-cloud/cloud.json").read_text())
    cfg["CA"] = "/opt/nash-cloud/ca.pem"
    # A write must fail locally even if the review implementation changes.
    get = collect.api
    collect.api = lambda cfg, path: get(cfg, path)
    counts = Counter()
    for spec, status, reason in audit(cfg):
        counts[status] += 1
        print(spec["id"], spec["name"], spec["host"], "->", spec["target"], status, reason)
    print(dict(counts))
    sys.exit(int(bool(counts["ERROR"] or counts["BLOCKED"])))
