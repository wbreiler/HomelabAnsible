"""Dedicated controller. Standby until both ends explicitly enable ownership."""
import json
import os
from pathlib import Path
import subprocess
import time

import controller
import runner


def rpc(**body):
    result = subprocess.run(["ssh", "-T", "-F", "/dev/null", "-oBatchMode=yes", "-oIdentitiesOnly=yes",
                             "-oStrictHostKeyChecking=yes", "-oUserKnownHostsFile=/etc/nash-resize/known_hosts",
                             "-i", str(Path(os.environ["CREDENTIALS_DIRECTORY"]) / "queue"),
                             "nash-resize@" + os.environ["NASH_QUEUE"]],
                            input=json.dumps(body) + "\n", text=True, capture_output=True, timeout=15, check=True)
    data = json.loads(result.stdout)
    if "error" in data:
        raise ValueError("Queue refused request")
    return data


def tick():
    data = rpc(action="poll", scope="resize")
    if not data["enabled"] or os.environ.get("NASH_GUEST_APPLY") != "1":
        return "standby"
    if (controller.TF.parent / "pending.cms").exists():
        raise RuntimeError("Unconfirmed backup requires reconciliation")
    for job in data["jobs"]:
        runner.validate_edit(job["spec"])
        if not runner.resize(job["spec"]):
            raise ValueError("Unexpected workflow")
        controller.work(rpc, data)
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
