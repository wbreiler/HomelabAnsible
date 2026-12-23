"""Provision worker credentials on the console. Pipe exports directly to one host."""
import io
import ipaddress
import json
import secrets
import sys
import tarfile
from pathlib import Path

path = Path("/etc/nash-cloud/host-updates.json")
if sys.argv[1] == "init":
    hosts = {}
    for pair in sys.argv[2:]:
        name, ip = pair.split("=")
        hosts[name] = dict(ip=str(ipaddress.ip_address(ip)), token=secrets.token_hex(32))
    if len(hosts) != 2 or len({peer["ip"] for peer in hosts.values()}) != 2:
        sys.exit("Supply two different host names and addresses")
    with path.open("x") as output:
        path.chmod(0o600)
        json.dump(hosts, output)
elif sys.argv[1] == "export" and not sys.stdout.isatty():
    host, address = sys.argv[2:]
    data = dict(host=host, address=str(ipaddress.ip_address(address)), token=json.loads(path.read_text())[host]["token"])
    payload = json.dumps(data).encode()
    with tarfile.open(fileobj=sys.stdout.buffer, mode="w|") as archive:
        info = tarfile.TarInfo("worker.json")
        info.mode = 0o600
        info.size = len(payload)
        archive.addfile(info, io.BytesIO(payload))
        archive.add("/opt/nash-cloud/tls.crt", arcname="tls.crt")
else:
    sys.exit("Use init or pipe export to the target host")
