#!/usr/bin/python3
"""Recover the known cold-boot races after TrueNAS sends system.ready."""
import json
from pathlib import Path
import re
import subprocess
import time


def link_up():
    routes = json.loads(subprocess.check_output(["ip", "-j", "-4", "route", "show", "default"]))
    if not routes or not routes[0].get("dev"):
        return False
    return (Path("/sys/class/net") / routes[0]["dev"] / "operstate").read_text().strip() == "up"


def inspect(ids, template):
    return subprocess.check_output(["docker", "inspect", "--format", template, *ids], text=True).splitlines()


def recover(client):
    """Return wait, start-deluge, or done for the boot supervisor."""
    status = client.call("docker.status")
    if status["status"] in {"PENDING", "INITIALIZING"}:
        return "wait"
    if status["status"] == "FAILED":
        if not re.search(r"Default interface '[^']+' is not in active state|Unable to determine default interface",
                         status["description"]):
            raise RuntimeError(status["description"])
        if link_up():
            print("Retrying TrueNAS Apps after the default link recovered", flush=True)
            client.call("docker.state.start_service", True, timeout=1200)
        return "wait"
    if status["status"] != "RUNNING":
        return "done"

    apps = client.call("app.query", [["name", "=", "deluge"]])
    if not apps or apps[0]["state"] in {"STOPPING", "STOPPED"}:
        return "done"
    app = apps[0]
    containers = {c["service_name"]: c for c in app["active_workloads"]["container_details"]}
    if app["state"] == "RUNNING" and all(containers.get(n, {}).get("state") == "running"
                                         for n in ("gluetun", "deluge", "port-sync")):
        return "done"
    if app["state"] == "DEPLOYING":
        return "wait"
    vpn = containers.get("gluetun", {})
    if vpn.get("state") != "running":
        raise RuntimeError("Deluge did not recover; check its VPN and application logs")
    failed = [c["id"] for n, c in containers.items() if n in ("deluge", "port-sync") and c["state"] != "running"]
    if not failed or not any("cannot join network namespace of a non running container" in error
                             for error in inspect(failed, "{{.State.Error}}")):
        raise RuntimeError("Unexpected Deluge startup failure")
    if inspect([vpn["id"]], "{{.State.Health.Status}}") != ["healthy"]:
        return "wait"
    return "start-deluge"


def supervise(client):
    retried = False
    while True:
        action = recover(client)
        if action == "done":
            return
        if action == "start-deluge":
            if retried:
                raise RuntimeError("Deluge still has a failed VPN dependency after one retry")
            print("Starting Deluge after its VPN became healthy", flush=True)
            client.call("app.start", "deluge", job=True, timeout=300)
            retried = True
        time.sleep(15)


def main():
    from truenas_api_client import Client

    with Client() as client:
        supervise(client)


if __name__ == "__main__":
    main()
