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
INSTALLED = ROOT / "installed.json"
BOOT = Path("/proc/sys/kernel/random/boot_id")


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
            if job.get("prompt") and not empty(host):
                return dict(error="occupied")
            REVIEW.unlink()
            error = "install"
            if not cache.commit(allow_unauthenticated=False):
                return dict(error=error)
            if job.get("prompt") is True:
                save(INSTALLED, dict(id=job["id"], boot=BOOT.read_text(), until=time.time() + 600))
            return dict(reboot=Path("/run/reboot-required").exists())
    except Exception as exc:
        print(error, type(exc).__name__, file=sys.stderr)
        return dict(error=error)


def empty(host):
    for kind in ("lxc", "qemu"):
        guests = json.loads(subprocess.check_output(
            ["pvesh", "get", f"/nodes/{host}/{kind}", "--output-format", "json"], timeout=15))
        if not isinstance(guests, list) or any(g.get("status") != "stopped" or g.get("lock") for g in guests):
            return False
    return True


def idle():
    nodes = json.loads(Path("/etc/pve/.members").read_text())["nodelist"]
    return all(json.loads(subprocess.check_output(
        ["pvesh", "get", "/nodes/" + node + "/tasks", "--source", "active", "--output-format", "json"],
        timeout=10)) == [] for node in nodes)


def reboot(host, job):
    if not INSTALLED.exists():
        return dict(error="reboot")
    installed = json.loads(INSTALLED.read_text())
    if (installed["id"] != job["id"] or installed["boot"] != BOOT.read_text()
            or time.time() >= installed["until"]):
        return dict(error="reboot")
    try:
        if not healthy(host) or not idle() or not empty(host) or not healthy(host):
            return dict(error="blocked")
    except (OSError, KeyError, ValueError, subprocess.SubprocessError):
        return dict(error="blocked")
    if time.time() >= installed["until"]:
        return dict(error="reboot")
    # Persist the original boot before shutdown. Subsequent polls only verify recovery.
    INSTALLED.unlink()
    save(RESULT, dict(id=job["id"], action="reboot", boot=installed["boot"]))
    if subprocess.run(["systemctl", "reboot"]).returncode:
        return dict(error="reboot")
    return None


def recovered(host, result):
    if result["boot"] == BOOT.read_text() or not healthy(host):
        return False
    return all(subprocess.run(["systemctl", "is-active", "--quiet", unit]).returncode == 0
               for unit in ("pve-cluster", "corosync", "pvedaemon", "pveproxy"))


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
        fallback = {"review": "check", "install": "install", "reboot": "reboot"}[job["action"]]
        save(RESULT, dict(id=job["id"], action=job["action"], error=fallback))
        result = reboot(host, job) if job["action"] == "reboot" else execute(host, job)
        if result is None:
            return
        save(RESULT, dict(id=job["id"], action=job["action"], **result))
        print(job["action"], job["id"], result.get("error", "ok"), len(result.get("packages", [])))
    report = json.loads(RESULT.read_text())
    if "boot" in report:
        if not recovered(host, report):
            return
        del report["boot"]
        report.update(verified=True, reboot=Path("/run/reboot-required").exists())
    if send(report).status != 204:
        raise RuntimeError("Result delivery failed")
    RESULT.unlink()


if __name__ == "__main__":
    main()
