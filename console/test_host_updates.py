"""Run on Debian with Flask. No live package manager or network access."""
import json
import sys
import time
import tempfile
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock, patch

from flask import Flask

import host_updates
import host_worker as worker

with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 2048
    (root / "host-updates.json").write_text(json.dumps({
        h: dict(ip="127.0.0.1", token=h) for h in ("a", "b")
    }))
    user = "one"
    host_updates.register(app, root, lambda: user, root / "job.json", cfg=dict(MANAGED_GUESTS={"1": ["lxc", "login"]}, PROTECTED=[], ACCESS_SERVICES=[1]))
    client = app.test_client()

    def post(body, host="a"):
        return client.post("/host-updates/" + host, json=body).status_code

    def poll(body=None, host="a"):
        return client.post("/host-worker/" + host, json=body or {}, headers={"Authorization": "Bearer " + host})

    def status():
        return client.get("/host-updates/a").json

    review = dict(action="review")
    assert post(review) == 409
    assert client.post("/host-worker/a", json={}).status_code == 403
    assert client.post("/host-worker/a", json={}, headers={"Authorization": "Bearer a"},
                       environ_overrides={"REMOTE_ADDR": "192.0.2.1"}).status_code == 403
    assert poll().status_code == poll(host="b").status_code == 204
    assert post(review) == 202 and post(review, "b") == 409
    job = poll().json
    assert poll().status_code == 204
    rows = [["demo:amd64", "1", "2"]] * 120
    assert poll(dict(job, packages=[["/etc", "1", "2"]], reboot=False)).status_code == 400
    result = dict(job, packages=rows, reboot=False)
    assert poll(result).status_code == 204 and status()["packages"] == rows
    install = dict(action="install", id=job["id"], confirm="a")
    user = "other"
    assert post(install) == 409
    user = "one"
    assert post(dict(install, confirm="b")) == post(install, "b") == 409
    with patch("host_updates.time.time", return_value=status()["until"] + 1):
        assert post(install) == 409
    assert post(install) == 202 and post(install) == 409
    action = poll().json
    assert action == dict(action="install", id=job["id"])
    poll(result)
    with patch("host_updates.time.time", return_value=status()["until"] + 1):
        assert status()["status"] == "installing" and post(review, "b") == 409
    poll(dict(action, reboot=True))
    assert status()["status"] == "completed" and status()["reboot"] and post(install) == 409

    assert post(dict(install, action="reboot")) == 409
    def wait_for(state):
        for _ in range(200):
            if status().get("status") == state:
                return
            time.sleep(.01)
        raise AssertionError(status()["status"])

    guest = dict(vmid=1, name="login", node="a", type="lxc", status="running")
    def fake_plan(cfg, spec, capacity=None):
        if capacity is not None:
            capacity.append(dict(resource="RAM", required=1, free=2))
        return "/nodes/a/lxc/1/migrate", dict(target="b", restart=1), "digest", []

    def fake_api(cfg, path, method="GET", data=None):
        if method == "POST":
            assert guest["node"] == "a" and data == dict(target="b", restart=1)
            if outcome == "move-failed":
                raise ValueError("uncertain submission")
            guest["node"] = "b"
            return "UPID:a:1"
        if path.endswith("/status"):
            return dict(upid="UPID:a:1", status="stopped", exitstatus="OK")
        assert path == "/cluster/resources?type=vm"
        return [guest]

    first = dict(guest, vmid=2, name="ordinary")
    last = dict(guest, vmid=3, name="other")
    cfg = dict(PROTECTED=[], ACCESS_SERVICES=[1],
               MANAGED_GUESTS={str(g["vmid"]): ["lxc", g["name"]] for g in [first, guest, last]})
    with patch("collect.api", return_value=[guest, first, last, dict(guest, vmid=4, status="stopped")]), \
            patch("collect.review", fake_plan):
        plan = dict(host="a", target="b", status="planning")
        host_updates.drain(cfg, plan, Mock())
        assert plan["status"] == "blocked" and plan["totals"][0]["required"] == 3
        assert [m["spec"]["id"] for m in plan["moves"]] == [2, 3, 1]

    for outcome in ("skip", "failed", "reboot", "changed", "blocked", "move-failed"):
        guest["node"] = "a"
        guest["name"] = "excluded" if outcome == "blocked" else "login"
        assert post(review) == 202
        request = poll().json
        poll(dict(request, packages=rows, reboot=False))
        with patch("collect.api", fake_api), patch("collect.review", fake_plan), patch("collect.verify_placement") as verify:
            assert post(dict(install, action="install-reboot", id=request["id"])) == 202
            if outcome == "blocked":
                wait_for("blocked")
                assert guest["node"] == "a" and poll().status_code == 204
                continue
            wait_for("evacuation")
            approve = dict(action="evacuate", id=request["id"], challenge=status()["challenge"], access=[])
            assert post(approve) == 409 and guest["node"] == "a"
            approve["access"] = ["login"]
            assert post(approve) == 202 and post(approve) == 409
            if outcome == "move-failed":
                wait_for("failed")
                assert poll().status_code == 204 and "challenge" not in status()
                continue
            wait_for("queued")
            verify.assert_called_once()
            assert guest["node"] == "b"
        recheck = poll().json
        assert recheck["action"] == "review"
        poll(dict(recheck, packages=[] if outcome == "changed" else rows, reboot=False))
        if outcome == "changed":
            assert status()["status"] == "failed" and poll().status_code == 204
            continue
        command = poll().json
        assert command["prompt"] and command["action"] == "install"
        if outcome == "failed":
            poll(dict(command, error="install"))
            assert status()["status"] == "failed" and "challenge" not in status()
            continue
        poll(dict(command, reboot=False))
        assert poll().status_code == 204
        reboot = dict(action="reboot", id=request["id"], confirm="a", challenge=status()["challenge"])
        if outcome == "skip":
            assert post(dict(action="skip", id=request["id"])) == 202 and post(reboot) == 409
            continue
        user = "other"
        assert "challenge" not in status() and post(reboot) == 409
        user = "one"
        with patch("host_updates.time.time", return_value=status()["until"] + 1):
            assert post(reboot) == 409
        assert post(dict(reboot, confirm="b")) == post(dict(reboot, challenge="bad")) == 409
        assert post(reboot) == 202 and post(reboot) == 409
        restart = poll().json
        assert restart["action"] == "reboot"
        poll(dict(restart, error="blocked"))
        assert post(reboot) == 409
        assert post(dict(reboot, challenge=status()["challenge"])) == 202
        assert poll().json == restart and poll().status_code == 204
        assert poll(dict(restart, reboot=False)).status_code == 400
        assert post(review, "b") == 409
        poll(dict(restart, verified=True, reboot=False))
        assert status()["status"] == "rebooted" and post(reboot) == 409

    package = Mock(fullname="demo:amd64", marked_delete=False, marked_downgrade=False, marked_upgrade=True)
    package.installed.version = "1"
    package.candidate.version = "2"
    package.candidate.origins = [Mock(trusted=True)]
    cache = Mock(broken_count=0, dpkg_journal_dirty=False)
    cache.get_changes.return_value = [package]
    apt_pkg = Mock()
    apt_pkg.SystemLock.return_value = nullcontext()
    with patch.dict(sys.modules, apt=Mock(Cache=lambda: cache), apt_pkg=apt_pkg), \
            patch.object(worker, "REVIEW", root / "plan"), patch.object(worker, "healthy") as health, \
            patch.object(worker.subprocess, "run"):
        health.return_value = False
        assert worker.execute("a", job)["error"] == "cluster"
        health.return_value = True
        assert worker.execute("a", job)["packages"] == rows[:1]
        package.marked_delete = True
        assert worker.execute("a", action)["error"] == "unsafe"
        package.marked_delete = False
        package.candidate.version = "3"
        assert worker.execute("a", action)["error"] == "changed"
        cache.commit.assert_not_called()
        package.candidate.version = "2"
        assert "reboot" in worker.execute("a", action)
        assert worker.execute("a", action)["error"] == "changed"
        cache.commit.assert_called_once_with(allow_unauthenticated=False)
    with patch.object(worker, "INSTALLED", root / "installed"), patch.object(worker, "RESULT", root / "result"), \
            patch.object(worker, "BOOT", root / "boot"), patch.object(worker, "healthy") as health, \
            patch.object(worker, "empty", return_value=True) as empty, patch.object(worker, "idle") as idle, patch.object(worker.subprocess, "run") as run:
        worker.BOOT.write_text("before")
        assert worker.reboot("a", restart)["error"] == "reboot"
        worker.save(worker.INSTALLED, dict(id=restart["id"], boot="before", until=10**10))
        assert worker.reboot("a", dict(restart, id="other"))["error"] == "reboot"
        idle.return_value = False
        assert worker.reboot("a", restart)["error"] == "blocked"
        idle.return_value = True
        health.return_value = False
        assert worker.reboot("a", restart)["error"] == "blocked"
        health.return_value = True
        empty.return_value = False
        health.return_value = True
        assert worker.reboot("a", restart)["error"] == "blocked"
        empty.return_value = True
        run.assert_not_called()
        run.return_value.returncode = 0
        assert worker.reboot("a", restart) is None
        assert worker.reboot("a", restart)["error"] == "reboot"
        run.assert_called_once_with(["systemctl", "reboot"])
        marker = json.loads(worker.RESULT.read_text())
        assert not worker.recovered("a", marker)
        worker.BOOT.write_text("after")
        run.return_value.returncode = 1
        assert not worker.recovered("a", marker)
        run.return_value.returncode = 0
        assert worker.recovered("a", marker)
print("PASS simulated reboot, recovery, host queue, authentication, review, expiry, serialization, drift and simulated install")
