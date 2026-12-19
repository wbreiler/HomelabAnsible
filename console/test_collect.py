from unittest.mock import patch
from collect import config

guest = {"node": "test", "type": "lxc", "vmid": 1}
data = {"snapshots": [], "networks": [], "volumes": []}
with patch("pathlib.Path.read_text", return_value="""rootfs: local:disk,size=8G
mp0: /private/example,mp=/mnt
net0: name=eth0,bridge=vmbr0,tag=1,ip=dhcp
cipassword: secret
[PENDING]
net1: bridge=pending
[before]
rootfs: old:disk,size=1G
"""):
    config(guest, data)
assert len(data["volumes"]) == 2
assert len(data["networks"]) == 1
assert data["networks"][0]["ip"] == "dhcp"
assert [s["name"] for s in data["snapshots"]] == ["before"]
assert all(s not in str(data) for s in ["secret", "/private/example", "old:disk", "pending"])
