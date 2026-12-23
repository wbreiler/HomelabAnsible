"""Run on Debian with Flask. No live package manager or network access."""
import json
import sys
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
    host_updates.register(app, root, lambda: user, root / "job.json")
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
print("PASS host queue, authentication, review, expiry, serialization, drift and simulated install")
