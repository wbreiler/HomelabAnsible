"""Dedicated controller. Standby until both ends explicitly enable ownership."""
import json
import os
from pathlib import Path
import subprocess
import time

import controller
import runner


class StaleReport(Exception):
    pass


def rpc(**body):
    result = subprocess.run(["ssh", "-T", "-F", "/dev/null", "-oBatchMode=yes", "-oIdentitiesOnly=yes",
                             "-oStrictHostKeyChecking=yes", "-oUserKnownHostsFile=/etc/nash-resize/known_hosts",
                             "-i", str(Path(os.environ["CREDENTIALS_DIRECTORY"]) / "queue"),
                             "nash-resize@" + os.environ["NASH_QUEUE"]],
                            input=json.dumps(body) + "\n", text=True, capture_output=True, timeout=15, check=True)
    data = json.loads(result.stdout)
    if "error" in data:
        if body["action"] == "report" and data["error"] in (
                "Unknown controller job", "Invalid controller transition", "Resize controller only"):
            raise StaleReport()
        raise ValueError("Queue refused request")
    return data


def deliver(path):
    result = json.loads(path.read_text())
    # Only terminal reports cross this retry boundary, never claims or writes.
    try:
        rpc(action="report", id=result["id"], status=result["status"], events=result["events"])
    except StaleReport:
        pass  # Already received, expired, or superseded by a newer job.
    path.unlink()


def queue_request(**body):
    action = body["action"]
    if action not in ("claim", "report"):
        return rpc(**body)
    path = controller.LOCAL / "undelivered.json"
    if action == "claim":
        message = ("Controller interrupted during apply. Verify state, hardware and PBS before retrying."
                   if body["phase"] == "approved" else "Preview interrupted. Request a new review.")
        result = dict(id=body["id"], status="failed", events=[message])
    else:
        result = body
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(result))
    temp.replace(path)
    if action == "claim":
        return rpc(**body)
    deliver(path)


def tick():
    data = rpc(action="poll", scope="resize")
    if not data["enabled"] or os.environ.get("NASH_GUEST_APPLY") != "1":
        return "standby"
    pending = controller.LOCAL / "undelivered.json"
    if pending.exists():
        deliver(pending)
        return "ready"
    for job in data["jobs"]:
        runner.validate_edit(job["spec"])
        if not runner.resize(job["spec"]):
            raise ValueError("Unexpected workflow")
        controller.work(queue_request, data)
    return "ready"


if __name__ == "__main__":
    previous = None
    while True:
        try:
            status = tick()
        except Exception as exc:
            status = "unavailable " + type(exc).__name__
        if previous != status:
            print(status, flush=True)
            previous = status
        time.sleep(5)
