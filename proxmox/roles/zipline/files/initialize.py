import ipaddress
import json
import os
import secrets
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path


def initialize(base, path, request, owner_row, preflight=False):
    try:
        first = request(base + "/api/setup")["firstSetup"]
    except urllib.error.HTTPError as error:
        if error.code != 403:
            raise
        first = False
        error.close()
    except urllib.error.URLError as error:
        if preflight and isinstance(error.reason, ConnectionRefusedError):
            return
        raise
    if preflight and first:
        return

    anchor = path.with_name("verified-owner")
    if first and anchor.exists():
        raise RuntimeError("Zipline database requires setup despite the existing verified owner")
    if first and not path.exists():
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as output:
            json.dump({"username": "wbreiler", "password": secrets.token_urlsafe(32)}, output)
    credentials = json.loads(path.read_text())
    if credentials["username"] != "wbreiler":
        raise RuntimeError("Unexpected bootstrap administrator")
    if first:
        response = request(base + "/api/setup", credentials)
        if response.get("firstSetup") is not False:
            raise RuntimeError("Zipline setup did not finish")

    # Pin the authenticated account ID so password rotation and MFA keep working.
    owner = owner_row()
    if not owner:
        raise RuntimeError("Expected Zipline superadministrator is missing")
    if anchor.exists():
        if anchor.read_text() != owner:
            raise RuntimeError("Zipline owner ID changed")
    else:
        login = request(base + "/api/auth/login", credentials)
        if login.get("totp") is not True and login.get("user", {}).get("id") != owner:
            raise RuntimeError("Zipline did not authenticate the expected owner")
        with anchor.open("x") as output:
            output.write(owner)
        print("created verified owner record")


def api(url, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=15) as response:
        return json.load(response)


def database_owner():
    result = subprocess.run(["docker", "compose", "--project-directory", "/opt/zipline",
                             "exec", "-T", "postgresql", "psql", "-XqAt", "-v", "ON_ERROR_STOP=1",
                             "-U", "zipline", "-d", "zipline"], check=True, capture_output=True, text=True,
                            input="""SELECT id FROM "User" WHERE username='wbreiler' AND role='SUPERADMIN'
                                     AND EXISTS (SELECT 1 FROM "Zipline" WHERE NOT "firstSetup");""")
    return result.stdout.strip()


if __name__ == "__main__":
    os.umask(0o077)
    preflight = "--preflight" in sys.argv
    container = subprocess.check_output(["docker", "ps", "-q", "--filter", "label=com.docker.compose.project=zipline",
                                         "--filter", "label=com.docker.compose.service=zipline"], text=True).strip()
    if not container and preflight:
        sys.exit(0)
    info = json.loads(subprocess.check_output(["docker", "inspect", container]))[0]
    address = ipaddress.IPv4Address(info["NetworkSettings"]["Networks"]["zipline_default"]["IPAddress"])
    initialize(f"http://{address}:3000", Path("/opt/zipline/admin.json"), api, database_owner, preflight)
