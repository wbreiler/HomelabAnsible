"""Local Proxmox worker. Never accept a command or package selection over HTTP."""
import json
import socket
import sys
import subprocess
import time
from pathlib import Path

ROOT = Path("/var/lib/nash-host-updates")
CONFIG = Path("/etc/nash-host-updates")
REVIEW = ROOT / "review.json"
RESULT = ROOT / "result.json"


def save(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data))
    temp.replace(path)


def healthy(host):
    members = json.loads(Path("/etc/pve/.members").read_text())
    nodes = members["nodelist"]
    return (members["nodename"] == host and host in nodes and members["cluster"]["quorate"] == 1 and
            len(nodes) == 2 and all(n["online"] == 1 for n in nodes.values()))


def plan(cache):
    cache.upgrade(dist_upgrade=True)
    changes = cache.get_changes()
    if cache.broken_count or any(
        p.marked_delete or p.marked_downgrade or not (p.marked_install or p.marked_upgrade)
        or not p.candidate or not any(o.trusted for o in p.candidate.origins)
        for p in changes
    ):
        raise ValueError
    return sorted([p.fullname, p.installed.version if p.installed else "-", p.candidate.version]
                  for p in changes)


def execute(host, job):
    import apt
    import apt_pkg

    error = "cluster"
    try:
        if not healthy(host):
            return dict(error=error)
        if job["action"] == "review":
            error = "refresh"
            subprocess.run(["apt-get", "--error-on=any", "update"], check=True, timeout=300)
        error = "check"
        apt_pkg.init()
        apt_pkg.config.set("Dpkg::Options::", "--force-confdef")
        apt_pkg.config.set("Dpkg::Options::", "--force-confold")
        with apt_pkg.SystemLock():
            cache = apt.Cache()
            if cache.broken_count or cache.dpkg_journal_dirty:
                return dict(error="unsafe")
            error = "unsafe"
            rows = plan(cache)
            if job["action"] == "review":
                if len(json.dumps(rows)) > 240000:
                    return dict(error="check")
                save(REVIEW, dict(id=job["id"], packages=rows, until=time.time() + 600))
                return dict(packages=rows, reboot=Path("/run/reboot-required").exists())
            error = "changed"
            review = json.loads(REVIEW.read_text())
            if (job["action"] != "install" or not rows or job["id"] != review["id"]
                    or rows != review["packages"] or time.time() >= review["until"]):
                return dict(error=error)
            if not healthy(host):
                return dict(error="cluster")
            REVIEW.unlink()
            error = "install"
            if not cache.commit(allow_unauthenticated=False):
                return dict(error=error)
            return dict(reboot=Path("/run/reboot-required").exists())
    except Exception as exc:
        print(error, type(exc).__name__, file=sys.stderr)
        return dict(error=error)


def main():
    import urllib3

    host = socket.gethostname().split(".")[0]
    config = json.loads((CONFIG / "worker.json").read_text())
    if host != config["host"]:
        raise RuntimeError("Wrong host")
    pool = urllib3.HTTPSConnectionPool(config["address"], 8765, cert_reqs="CERT_REQUIRED",
        ca_certs=str(CONFIG / "tls.crt"), assert_hostname="nash-cloud", retries=False, timeout=10)

    def send(body):
        return pool.request("POST", "/host-worker/" + host, json=body, redirect=False,
                            headers={"Authorization": "Bearer " + config["token"]})

    if not RESULT.exists():
        response = send({})
        if response.status == 204:
            return
        if response.status != 200:
            raise RuntimeError("Worker poll failed")
        job = response.json()
        if job["action"] not in ("review", "install"):
            raise ValueError
        # A crash after claiming a job must never replay the install.
        fallback = "install" if job["action"] == "install" else "check"
        save(RESULT, dict(id=job["id"], action=job["action"], error=fallback))
        result = execute(host, job)
        save(RESULT, dict(id=job["id"], action=job["action"], **result))
        print(job["action"], job["id"], result.get("error", "ok"), len(result.get("packages", [])))
    if send(json.loads(RESULT.read_text())).status != 204:
        raise RuntimeError("Result delivery failed")
    RESULT.unlink()


if __name__ == "__main__":
    main()
