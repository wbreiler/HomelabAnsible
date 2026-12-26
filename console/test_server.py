"""Test the service in process with a fake identity and no network connections."""
import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

origin = "https://console.example.org"
proxy = "192.0.2.10"
issuer = "https://identity.example.org"
with tempfile.TemporaryDirectory() as tmp:
    Path(tmp, "cloud.json").write_text(json.dumps(dict(
        SECRET_KEY="test-only", CLIENT_ID="test-console", ISSUER=issuer,
        PROXY=proxy, SUBJECT="owner", ORIGIN=origin)))
    with patch.dict(os.environ, CREDENTIALS_DIRECTORY=tmp):
        import server


def read_api(cfg, path, *, with_total=False):
    """Restrict read-only route mocks to GET paths and optional pagination."""


with patch.dict(server.cfg, PROTECTED=[101], ACCESS_SERVICES=[104],
                MANAGED_GUESTS={"101": ["lxc", "demo"], "104": ["lxc", "demo"]}), patch(
        "collect.api", return_value=[dict(vmid=n, name="demo", node="src", type="lxc", status="running")
                                     for n in (101, 104)]), patch.object(server, "api") as permission_api:
    for vmid, host, reason in [(101, "src", "Protected or invalid guest"), (104, "dst", "The guest changed")]:
        try:
            server.console_target(dict(id=vmid, name="demo", host=host, kind="lxc", accessConfirmation="demo"))
            raise AssertionError("Unexpected console access")
        except ValueError as error:
            assert str(error).startswith(reason)
    permission_api.assert_not_called()


client = server.app.test_client()
opts = dict(base_url=origin, environ_overrides={"REMOTE_ADDR": proxy})
assert client.get("/inspect/guest/104/retention?job=night", **opts).status_code == 401
assert client.get("/inspect/guest/104/settings", **opts).status_code == 401
assert client.get("/inspect/guest/104/processors", **opts).status_code == 401
assert client.get("/inspect/guest/104/snapshot-impact", **opts).status_code == 401
assert client.get("/inspect/guest/104/migration?target=dst", **opts).status_code == 401
assert client.get("/inspect/guest/104/power-check?action=start", **opts).status_code == 401
assert client.get("/automation", **opts).status_code == 401
assert client.get("/api", base_url=origin).status_code == 403
assert client.get("/api", **opts).status_code == 401
assert client.get("/replication/104-0/log", **opts).status_code == 401
assert client.get("/cluster/macros", **opts).status_code == 401
assert client.get("/cluster/notifications", **opts).status_code == 401
assert client.get("/cluster/usage", **opts).status_code == 401
assert client.get("/cluster/permissions", **opts).status_code == 401
assert client.get("/inspect/guest/104/effective", **opts).status_code == 401
assert client.get("/activity", **opts).status_code == 401
assert client.get("/activity/archive", **opts).status_code == 401
assert client.get("/activity/demo", **opts).status_code == 401
assert client.post("/guest/review", headers={"Origin": origin}, **opts).status_code == 401
assert client.get("/callback?code=invalid&state=invalid", **opts).status_code == 403
with patch.object(server.oidc, "authorize_access_token") as auth:
    for subject, provider in [("other", issuer), ("owner", "https://wrong.example.org")]:
        auth.return_value = {"userinfo": {"sub": subject, "iss": provider}}
        assert client.get("/callback", **opts).status_code == 403
    auth.return_value = {"userinfo": {"sub": "owner", "iss": issuer}}
    assert client.get("/callback", **opts).status_code == 302
with patch.dict(server.state, data={"guests": [dict(type="qemu", node="src", vmid=104)],
                                    "nodes": [{"node": "src"}]}), patch.object(server, "api", autospec=read_api) as api:
    for url in ("guest/104/config", "guest/104/interfaces", "guest/105/runtime", "host/dst/updates"):
        assert client.get("/inspect/" + url, **opts).status_code == 404
    assert client.get("/inspect/guest/104/history?period=all", **opts).status_code == 400
    api.assert_not_called()
    api.return_value = {"cpu": 0, "cpuinfo": dict(model="demo", flags="hidden"), "secret": "hidden",
                        "boot-info": dict(mode="efi", secureboot=0), "memory": dict(available=10, free=3)}
    status = client.get("/inspect/host/src/runtime", **opts).json[0]
    api.assert_called_once_with(server.cfg, "/nodes/src/status")
    assert status["cpuinfo"] == {"model": "demo"} and "secret" not in status
    assert status["boot-info"]["secureboot"] == status["cpu"] == 0 and status["memory"]["available"] == 10
    api.reset_mock()
    api.return_value = [dict(id="0000:11:00.1", iommugroup=0, serial="hidden", path="/private")]
    assert client.get("/inspect/host/src/pci", **opts).json == [{"id": "0000:11:00.1", "iommugroup": 0}]
    api.assert_called_once_with(server.cfg, "/nodes/src/hardware/pci?pci-class-blacklist=")
    api.reset_mock()
    mdev = "/inspect/host/src/mdev?address="
    for invalid in ("../bad", "mapping", "0000:11:00.8", "0000:11:00.1&address=0000:11:00.2"):
        assert client.get(mdev + invalid, **opts).status_code == 400
    api.assert_not_called()
    pci = dict(id="0000:11:00.1", vendor="0x1234", serial="private")
    api.side_effect = [[], [pci, pci], [pci], [dict(type="profile", available=0, description="private")]]
    for _ in range(2):
        assert client.get(mdev + pci["id"], **opts).status_code == 409
    assert client.get(mdev + pci["id"], **opts).json == dict(device=dict(id=pci["id"], vendor=pci["vendor"]),
                                                            types=[dict(type="profile", available=0)])
    api.assert_called_with(server.cfg, "/nodes/src/hardware/pci/0000:11:00.1/mdev")
    entry = dict(id="device", digest="private", map=["path=/private"], description="private")
    for view, path, key in [("pci", "pci", "checks"), ("usb", "usb", "errors"), ("directories", "dir", "checks")]:
        for issues, result in [([], "No issues reported"), (None, "Unknown"),
                ([dict(severity="warning", message="No mapping for node src.")], "Not mapped"),
                ([dict(severity="error", message="private")], "Error"),
                ([dict(severity="warning", message="private")], "Warning")]:
            api.side_effect = [[entry], [dict(entry, **{key: issues})]]
            response = client.get("/cluster/" + view + "?checks=1", **opts).json
            assert response == dict(mappings=[dict(id="device")], unavailable=[],
                                    checks=[dict(id="device", host="src", result=result)])
            api.assert_called_with(server.cfg, "/cluster/mapping/" + path + "?check-node=src")
    with patch.dict(server.state["data"], nodes=[dict(node="src"), dict(node="other")]):
        api.side_effect = [[entry], [dict(entry, checks=[])], [dict(entry, digest="changed")]]
        report = client.get("/cluster/pci?checks=1", **opts).json
        assert report["unavailable"] == ["other"] and len(report["checks"]) == 1
    api.side_effect = None
    api.reset_mock()
    runtime = "/inspect/guest/104/runtime"
    with patch.dict(server.state["data"]["guests"][0], name="demo"):
        api.return_value = dict(name="demo", vmid=104, status="running", cpu=0.05, mem=4, memhost=8, pid=123,
                                pressurecpusome="1.23", pressurecpufull=0, pressureiofull="bad", pressureiosome=101,
                                ballooninfo=dict(free_mem=0, minor_page_faults=5, total_mem=4, secret="hidden",
                                                 last_update=-1, major_page_faults=2**60), serial="hidden")
        sample = client.get(runtime, **opts).json[0]
        api.assert_called_once_with(server.cfg, "/nodes/src/qemu/104/status/current")
        assert sample["memhost"] == 8 and sample["cpu"] == .05 and sample["node"] == "src"
        assert sample["pressurecpusome"] == 1.23 and sample["pressurecpufull"] == 0
        assert not {"pressureiosome", "pressureiofull", "serial", "pid"} & sample.keys()
        assert sample["ballooninfo"] == dict(total_mem=4, free_mem=0, minor_page_faults=5)
        for wrong in (dict(name="other"), dict(type="lxc"), dict(vmid=105)):
            with patch.dict(api.return_value, **wrong):
                assert client.get(runtime, **opts).status_code == 502
        with patch.dict(server.state["data"]["guests"][0], type="lxc"):
            assert "ballooninfo" not in client.get(runtime, **opts).json[0]
    api.reset_mock()
    retention = "/inspect/guest/104/retention?job=night"
    assert client.get(retention, **opts).status_code == 404
    with patch.dict(server.cfg, PROTECTED=[], MANAGED_GUESTS={"104": ["qemu", "demo"]}), patch.dict(
            server.state["data"]["guests"][0], name="demo"), patch.object(server, "retention_preview") as read:
        assert client.get(retention + "&job=night", **opts).status_code == 400
        assert client.get(retention + "&keep-last=1", **opts).status_code == 400
        read.assert_not_called()
        read.return_value = dict(rows=[])
        assert client.get(retention, **opts).json == {"rows": []}
        read.assert_called_once_with(server.cfg, dict(id=104, host="src", name="demo", kind="qemu"), "night")
        read.side_effect = ValueError("private")
        error = client.get(retention, **opts)
        assert error.status_code == 502 and b"private" not in error.data
    url = "/inspect/guest/104/disk-check?node=src&device=scsi0&target=b&volume=a:vm-104-disk-0"
    with patch.dict(server.cfg, PROTECTED=[], MANAGED_GUESTS={"104": ["qemu", "demo"]}), patch.dict(
            server.state["data"]["guests"][0], name="demo"), patch.object(server, "disk_check") as check:
        assert client.get(url + "&target=c", **opts).status_code == 400
        assert client.get(url.replace("src", "dst"), **opts).status_code == 404
        check.assert_not_called()
        check.return_value = dict(volume="a:vm-104-disk-0")
        assert client.get(url, **opts).json == check.return_value
        assert client.get(url.replace("disk-0", "disk-1"), **opts).status_code == 409
    with patch.dict(server.state["data"], storage=[dict(storage="local-zfs", node="src")]):
        url = "/inspect/storage/local-zfs/"
        for path in ("runtime?node=dst", "tasks?node=src", "history?node=src&cf=bogus", "history"):
            assert client.get(url + path, **opts).status_code in (400, 404)
        api.assert_not_called()
        api.return_value = dict(avail=100, active=1, password="secret", path="/private")
        assert client.get(url + "runtime?node=src", **opts).json == [dict(avail=100, active=1)]
        api.assert_called_with(server.cfg, "/nodes/src/storage/local-zfs/status")
        api.return_value = [dict(time=1, total=100, used=30, mem=5, token="hidden")]
        assert client.get(url + "history?node=src&period=day&cf=MAX", **opts).json == [dict(time=1, total=100, used=30)]
        api.assert_called_with(server.cfg, "/nodes/src/storage/local-zfs/rrddata?timeframe=day&cf=MAX")
        assert client.get(url + "templates?node=src", **opts).status_code == 404
        assert client.get(url + "backups?node=src", **opts).status_code == 404
        server.state["data"]["storage"][0].update(content="backup", plugintype="pbs")
        assert client.get(url + "backups?node=src&node=dst", **opts).status_code == 404
        volume = "local-zfs:backup/ct/110/2026-01-01T00:00:00Z"
        api.return_value = [dict(volid=volume, content="backup", ctime=1, notes="hidden",
                                 verification=dict(state="ok", upid="hidden"))]
        assert client.get(url + "backups?node=src", **opts).json == [
            dict(volid=volume, ctime=1, verification="ok", protected=False)]
        api.assert_called_with(server.cfg, "/nodes/src/storage/local-zfs/content?content=backup")
        server.state["data"]["storage"][0]["content"] = "iso,vztmpl"
        assert client.get(url + "templates?node=dst", **opts).status_code == 404
        assert client.get(url + "templates?node=src&node=dst", **opts).status_code == 404
        catalog = [dict(type="lxc", template="test.tar.zst", location="private", maintainer="hidden")]
        files = [dict(content="vztmpl", volid="local-zfs:vztmpl/test.tar.zst", private="hidden")]
        api.side_effect = [catalog, files]
        assert client.get(url + "templates?node=src", **opts).json == dict(
            catalog=[dict(template="test.tar.zst")], stored=[dict(volid="local-zfs:vztmpl/test.tar.zst")])
        assert [c.args[1] for c in api.call_args_list[-2:]] == [
            "/nodes/src/aplinfo", "/nodes/src/storage/local-zfs/content?content=vztmpl"]
        api.side_effect = [server.requests.RequestException(), files,
                           catalog, [dict(content="vztmpl", volid="other:vztmpl/test.tar.zst")]]
        assert client.get(url + "templates?node=src", **opts).json["catalog"] is None
        assert client.get(url + "templates?node=src", **opts).json["stored"] is None
        api.side_effect = None
    api.return_value = [{"iface": "br0.20", "vlan-id": "20", "vlan-raw-device": "br0",
                         "mtu": 1500, "comments": "private", "options": ["hidden"]}]
    assert client.get("/inspect/host/src/network", **opts).json == [
        {"iface": "br0.20", "vlan-id": "20", "vlan-raw-device": "br0", "mtu": 1500}]
    api.assert_called_with(server.cfg, "/nodes/src/network")
    api.return_value = [dict(Package="pve-manager", OldVersion="1", Version="2", Description="private")]
    for view in ("versions", "updates"):
        assert client.get("/inspect/host/src/" + view, **opts).json == [
            dict(Package="pve-manager", OldVersion="1", Version="2")]
    repo = dict(Enabled=0, Types=["deb"], Suites=["stable"], Components=["main"], URIs=["private"], Options=["private"])
    sources = {"files": [{"path": "private", "file-type": "list", "repositories": [repo, repo]}],
               "infos": [dict(path="private", index=1, kind="warning", message="private"),
                         dict(path="private", index=0, kind="origin", message="private")],
               "errors": ["private"], "standard-repos": [dict(handle="enterprise", status=0, description="private")]}
    api.side_effect = [sources, dict(status="notfound", serverid="private", key="private"),
                       sources, server.requests.RequestException()]
    result = client.get("/inspect/host/src/repositories", **opts).json
    assert result["subscription"] == "notfound" and result["errors"] == result["warnings"] == 1
    assert [r["Warnings"] for r in result["rows"]] == [0, 1] and "private" not in str(result)
    assert result["channels"] == [dict(handle="enterprise", status=0)]
    assert client.get("/inspect/host/src/repositories", **opts).json["subscription"] is None
    api.side_effect = None
    disk = dict(devpath="/dev/sda", serial="hidden", by_id_link="/private/ata-hidden", used="ZFS")
    api.return_value = [disk]
    drives = "/inspect/host/src/drives"
    listed = client.get(drives, **opts).json
    assert "hidden" not in str(listed) and listed[0]["used"] == "ZFS"
    smart = drives + "?detail=" + listed[0]["ref"]
    assert client.get(drives + "?detail=/dev/sda", **opts).status_code == 400
    api.return_value = [disk | dict(serial="changed")]
    assert client.get(smart, **opts).status_code == 409
    api.side_effect = [[disk], dict(health="OK", text="Current Drive Temperature: 32 C\nSerial: hidden",
                                    attributes=[dict(name="Test", id=" 1", raw="hidden", normalized=0)])]
    report = client.get(smart, **opts).json
    assert report["rows"][1]["Raw"] == "32 C" and report["rows"][0]["normalized"] == 0
    assert "hidden" not in str(report)
    api.assert_called_with(server.cfg, "/nodes/src/disks/smart?disk=%2Fdev%2Fsda")
    zfs = "/inspect/host/src/zfs?detail="
    pools = [dict(name="pool", health="ONLINE")]
    details = dict(name="pool", state="ONLINE", action="hidden", scan="/private/file",
                   children=[dict(name="mirror-0", state="ONLINE", children=[
                       dict(name="ata-hidden-part3", read=0, write=1, cksum=2, msg="hidden"),
                       dict(name="/private/unknown")])])
    api.side_effect = [pools, pools, pools, details, [disk]]
    assert client.get(zfs + "../", **opts).status_code == 400
    assert client.get(zfs + "unknown", **opts).status_code == 404
    report = client.get(zfs + "pool", **opts).json
    assert [r["Member"] for r in report["rows"]] == ["mirror-0", "/dev/sda", "Unresolved device"]
    assert report["rows"][1]["Read"] == 0 and report["rows"][1]["Checksum"] == 2
    assert report["notice"] and not report["errors"] and "hidden" not in str(report) and "private" not in str(report)
    api.side_effect = None
    with patch.object(server, "startup_overview", return_value={"guests": []}) as overview:
        assert client.get("/inspect/host/dst/startup", **opts).status_code == 404
        assert client.get("/inspect/guest/104/startup", **opts).status_code == 404
        assert client.get("/inspect/host/src/startup", **opts).json == {"guests": []}
        overview.assert_called_once_with(server.cfg, "src")
    route = {"name": "test", "target": ["ops"], "comment": "private"}
    api.side_effect = [[{"field": "type", "value": "vzdump"}], [{"name": "ops", "url": "private"}],
                       [route, dict(route, name="../")], dict(route, expression=json.dumps({"all-of": [
                           {"match": {"type": "field", "field": "type", "values": ["vzdump"]}},
                           {"match": {"type": "field", "field": "type", "regex": "private"}},
                           {"match": {"type": "field", "field": "type", "values": ["private"]}}]}))]
    routes = client.get("/cluster/notifications", **opts).json
    assert "private" not in str(routes)
    assert [r["op"] for r in routes["matchers"][0]["rule"]["args"]] == ["type", "regex", "unknown"]
    assert routes["matchers"][1]["rule"]["op"] == "unknown"
    api.side_effect = None
    api.reset_mock()
    assert client.get("/cluster/unknown", **opts).status_code == 404
    for url in ("/cluster/ipsets?name=../", "/cluster/groups?name=bad%2Fpath",
                "/inspect/guest/104/ipsets?name=a1&name=b2", "/cluster/groups?name=" + "a" * 19):
        assert client.get(url, **opts).status_code == 400
    api.assert_not_called()
    now = int(server.time.time())
    api.side_effect = [[dict(id="daily", enabled=1, schedule="*/15", comment="hidden"),
                        dict(id="off", enabled=0, schedule="hourly")],
                       [dict(timestamp=now + 60), dict(timestamp=now + 90000)], ValueError(),
                       [dict(id="104-0", guest="104", schedule="*/15"), dict(id="105-0", disable=1)]]
    report = client.get("/cluster/schedules", **opts).json
    assert report["starts"] == {"*/15": [now + 60]} and api.call_count == 4
    assert report["warnings"] == ["Guest selection unknown for daily."]
    assert [j["guests"] for j in report["jobs"]] == [None, [104]] and "hidden" not in str(report)
    api.side_effect = [[{"id": "lrm:src", "maintenance-requested": 0, "maintenance-request-queued": 1,
                         "comment": "hidden", "digest": "private"}]]
    assert client.get("/cluster/hastatus", **opts).json == [
        {"id": "lrm:src", "maintenance-requested": 0, "maintenance-request-queued": 1}]
    api.side_effect = [[dict(macro="DNS", descr="Domain Name System", comment="hidden", digest="private")]]
    assert client.get("/cluster/macros", **opts).json == [dict(macro="DNS", descr="Domain Name System")]
    api.assert_called_with(server.cfg, "/cluster/firewall/macros")
    for url, path in (("/cluster/ipsets", "/cluster/firewall/ipset"),
                      ("/inspect/guest/104/ipsets", "/nodes/src/qemu/104/firewall/ipset")):
        api.side_effect = [[], [dict(name="allow_1")], [dict(cidr="192.0.2.1", nomatch=1, comment="secret")]]
        assert client.get(url + "?name=absent", **opts).status_code == 404
        api.assert_called_with(server.cfg, path)
        assert client.get(url + "?name=allow_1", **opts).json == [dict(cidr="192.0.2.1", nomatch=1)]
        api.assert_called_with(server.cfg, path + "/allow_1")
    api.side_effect = [[dict(group="web")], [dict(pos=0, type="in", action="ACCEPT", ipversion=4, digest="secret")]]
    assert client.get("/cluster/groups?name=web", **opts).json == [dict(pos=0, type="in", action="ACCEPT", ipversion=4)]
    api.assert_called_with(server.cfg, "/cluster/firewall/groups/web")
    api.side_effect = [[dict(key="net0", value="bridge=br0,firewall=0", pending="firewall=1"),
                        dict(key="ipconfig0", value="ip=dhcp"), dict(key="cipassword", value="secret")],
                       dict(enable=1, policy_in="DROP", secret="hidden"), {}]
    overview = client.get("/inspect/guest/104/firewall", **opts).json
    assert [row["Firewall"] for row in overview] == ["Enabled", "Not set", "Disabled", "Enabled"]
    assert overview[0]["Inbound"] == "DROP" and overview[3]["State"] == "Pending"
    assert "secret" not in str(overview)
    api.side_effect = None
    api.return_value = [dict(vmid=104, cpu=0, netin=23, tags="private", description="secret", uid="hidden")]
    assert client.get("/cluster/usage", **opts).json == [dict(vmid=104, cpu=0, netin=23)]
    api.assert_called_with(server.cfg, "/cluster/resources?type=vm")
    api.side_effect = [[dict(type="cluster", quorate=0, secret="hidden")],
                       [dict(nodeid="3", name="node", quorum_votes="0", ring0_addr="host", secret="hidden")],
                       server.requests.RequestException(), {"State": "Connected", "key": "hidden"}]
    membership = client.get("/cluster/membership", **opts).json
    assert membership["transport"] is None and membership["device"] == {"State": "Connected"}
    assert membership["status"][0]["quorate"] == 0 and membership["members"][0]["quorum_votes"] == "0"
    assert "hidden" not in str(membership)
    api.side_effect = None
    api.return_value = {"description": "hidden", "crs": {"ha-auto-rebalance": 0, "other": "hidden"},
                        "bwlimit": "migration=512,unknown=hidden"}
    settings = client.get("/cluster/options", **opts).json
    assert "hidden" not in str(settings)
    assert dict(Group="bwlimit", Option="migration", Value="512") in settings
    assert dict(Group="crs", Option="ha-auto-rebalance", Value=0) in settings
    assert dict(Group="migration", Option="network", Value=None) in settings
    users = [dict(userid="user@pam", enable=1, expire=0, email="private", comment="private",
                  tokens=[dict(tokenid="test", expire=0, privsep=0, value="private")]),
             dict(userid="other@pam", tokens=None)]
    api.side_effect = [users, [], users, [dict(type="token", ugid="user@pam!test", comment="private")],
                       [dict(groupid="ops", users="user@pam", comment="private")], server.requests.RequestException()]
    accounts = client.get("/cluster/users", **opts).json
    assert accounts["rows"][0] == dict(userid="user@pam", enable=1, expire=0)
    tokens = client.get("/cluster/tokens", **opts).json
    assert tokens["rows"] == [dict(owner="user@pam", enabled=1, ownerExpiry=0, tokenid="test", expire=0, privsep=0)]
    groups = client.get("/cluster/usergroups", **opts).json
    assert groups["assignments"] is None and groups["rows"] == [dict(groupid="ops", users="user@pam")]
    assert "private" not in str((accounts, tokens, groups))
    api.side_effect = None
    api.return_value = [dict(storage="store", tn_api_key="secret")]
    assert client.get("/cluster/stores", **opts).json == [dict(storage="store")]
    url = "/inspect/guest/104/processors"
    with patch.dict(server.state["data"]["guests"][0], name="demo") as guest:
        assert client.get(url + "?node=other", **opts).status_code == 409
        api.side_effect = [dict(name="other")]
        assert client.get(url, **opts).status_code == 502
        api.side_effect = [dict(name="demo", affinity="0-2,4", args="hidden"),
                           [dict(key="memory", value=2048), dict(key="cipassword", value="hidden")],
                           dict(cpuinfo=dict(flags="b a", model="demo", cpus=4, secret="hidden")),
                           [dict(name="host", vendor="default", custom=0, extra="hidden")]]
        report = client.get(url, **opts).json
        assert report["pins"] == {"CPU affinity": "0-2,4"} and "hidden" not in str(report)
        assert report["hosts"][0]["flags"] == ["a", "b"] and report["hosts"][0]["models"][0]["name"] == "host"
        guest["type"] = "lxc"
        api.side_effect = [dict(hostname="demo", lxc=[["lxc.mount.entry", "/secret"],
                           ["lxc.cgroup2.cpuset.cpus", "/secret"], ["lxc.cgroup2.cpuset.mems", "0"]]),
                           [], server.requests.RequestException("secret")]
        report = client.get(url, **opts).json
        assert report["pins"] == {"Logical CPUs": "Unverified", "NUMA memory nodes": "0"}
        assert report["hosts"] == [{"host": "src"}] and "secret" not in str(report)
    api.side_effect = None
    api.return_value = [dict(key="cipassword", value="secret"), dict(key="cores", value=2, pending=4)]
    assert client.get("/inspect/guest/104/settings", **opts).json == [dict(key="cores", value=2, pending=4)]
    api.return_value = [dict(key="net0", value="bridge=br,unknown=secret", pending="tag=0,script=/private"),
                        dict(key="tags", value="home", delete=1), dict(key="lock", value="backup"),
                        dict(key="description", value="secret")]
    assert client.get("/inspect/guest/104/settings", **opts).json == [
        dict(key="net0", value="bridge=br", pending="tag=0"), dict(key="tags", value="home", delete=1),
        dict(key="lock", value="backup")]
    assert server.comparable(dict(tags="home", lock="backup", timezone="UTC", template=0)) == dict(
        tags="home", timezone="UTC", template=0)
    assert server.pending_changes([dict(key="tags", value="home", pending="lab")])[0]["Pending"] == "lab"
    api.return_value = [dict(key="scsi0", value="file=store:drive,cache=none,size=32G,bps_rd_max_length=10,bps_wr=512,queues=2,rerror=stop,werror=enospc,detect_zeroes=0,scsiblock=secret",
                             pending="store:disk,size=64G,serial=secret,bps=secret,rerror=secret"),
                        dict(key="mp0", value="/private/path,mp=/host,ro=1,acl=0,quota=1", delete=1),
                        dict(key="cipassword", value="secret")]
    disks = client.get("/inspect/guest/104/disks", **opts).json
    assert len(disks) == 4 and disks[1]["size"] == "64G" and disks[0]["Storage"] == "store"
    assert disks[0]["bps_rd_max_length"] == "10" and disks[0]["bps_wr"] == "512"
    assert disks[0]["queues"] == "2" and disks[0]["detect_zeroes"] == "0"
    assert disks[0]["rerror"] == "stop" and disks[0]["werror"] == "enospc"
    assert disks[2]["acl"] == "0" and disks[2]["quota"] == "1"
    assert disks[2]["Storage"] == "Host path" and disks[3]["State"] == "Pending removal"
    assert "secret" not in str(disks) and "/private" not in str(disks)
    api.return_value = [dict(key="boot", value="order=scsi0;net0", pending="order=net0"),
                        dict(key="serial0", value="socket", pending="/private"),
                        dict(key="rng0", value="source=/private", delete=1),
                        dict(key="smbios1", value="secret")]
    devices = client.get("/inspect/guest/104/hardware", **opts).json
    assert [d["Device"] for d in devices[:3]] == ["scsi0", "net0", "net0"]
    assert devices[1]["Role"] == "Boot priority 2" and devices[2]["State"] == "Pending"
    assert devices[3]["Role"] == "Serial socket" and devices[-1]["State"] == "Pending removal"
    assert "/private" not in str(devices) and "secret" not in str(devices)
    api.return_value = [dict(key=k, value="secret", pending="secret") for k in
                        ("sshkeys", "cipassword", "ciuser", "cicustom", "unknown")] + [
                            dict(key="ipconfig0", value="ip=dhcp", delete=1), dict(key="ciupgrade", pending=0)]
    image = client.get("/inspect/guest/104/cloudinit", **opts).json
    api.assert_called_with(server.cfg, "/nodes/src/qemu/104/cloudinit")
    assert len(image) == 6 and "secret" not in str(image)
    assert image[-2]["Image"] == "ip=dhcp" and image[-2]["Pending"] == "Removal" and image[-1]["Pending"] == 0
    with patch.dict(server.state["data"]["guests"][0], type="lxc"):
        assert client.get("/inspect/guest/104/cloudinit", **opts).status_code == 404
        api.side_effect = [[dict(key="dev0", value="path=/dev/net/tun")],
                           dict(lxc=[["lxc.mount.entry", "/private mount"], ["lxc.hook.start", "secret"]])]
        devices = client.get("/inspect/guest/104/hardware", **opts).json
        assert [d["Role"] for d in devices] == ["TUN passthrough", "Custom mount"]
        assert "secret" not in str(devices) and "/private" not in str(devices)
        api.side_effect = None
    api.return_value = [dict(path="/", propagate=1), dict(path="/vms", propagate=0),
                        dict(path="/vms/104", roleid="demo", secret="hidden"), dict(path="/vms/1040", propagate=1)]
    assert client.get("/inspect/guest/104/permissions", **opts).json == [
        dict(path="/", propagate=1), dict(path="/vms/104", roleid="demo")]
    acl = client.get("/cluster/permissions", **opts).json
    assert len(acl) == 4 and "hidden" not in str(acl)
    api.assert_called_with(server.cfg, "/access/acl")
    with patch.dict(server.state["data"], storage=[dict(storage="pool", node="src")]):
        for url, path in [("guest/104/effective", "/vms/104"), ("host/src/effective", "/nodes/src"),
                          ("storage/pool/effective?node=src", "/storage/pool")]:
            api.return_value = {path: {"VM.Console": 0, "VM.Audit": 1}, "/": {"Other": 1}}
            assert client.get("/inspect/" + url, **opts).json == [
                dict(Path=path, Privilege="VM.Audit", Propagates="Yes"),
                dict(Path=path, Privilege="VM.Console", Propagates="No")]
            api.assert_called_with(server.cfg, "/access/permissions?path=" + path)
        api.return_value = [dict(path="/storage", propagate=1), dict(path="/storage/pool2", propagate=1)]
        assert client.get("/inspect/storage/pool/permissions?node=src", **opts).json == [dict(path="/storage", propagate=1)]
    for bad in ({}, {"/vms/104": {"VM.Audit": "0"}}, {"/vms/104": {"bad/key": 1}}):
        api.return_value = bad
        assert client.get("/inspect/guest/104/effective", **opts).status_code == 502
    api.return_value = [dict(key="net0", value="bridge=old,private=secret", pending="bridge=new"),
                        dict(key="ipconfig0", delete=1), dict(key="cipassword", value="secret")]
    for view in ("interfaces", "network"):
        for node in ("dst", "src&node=dst"):
            assert client.get(f"/inspect/guest/104/{view}?node={node}", **opts).status_code == 409
    assert client.get("/inspect/guest/104/network?node=src", **opts).json == [
        dict(Setting="net0", State="Current", bridge="old"), dict(Setting="net0", State="Pending", bridge="new"),
        dict(Setting="ipconfig0", State="Pending removal")]
    with patch.dict(server.state["data"]["guests"][0], type="lxc", status="running"):
        api.return_value = [{"name": "eth0", "ip-addresses": [
            {"ip-address": "192.0.2.1", "prefix": 24}, {"ip-address": "192.0.2.2", "extra": "hidden"}]},
            {"name": "eth1", "inet6": "2001:db8::1", "hidden": "secret"}]
        assert client.get("/inspect/guest/104/interfaces", **opts).json == [
            {"name": "eth0", "ip-address": "192.0.2.1", "prefix": 24},
            {"name": "eth0", "ip-address": "192.0.2.2"}, {"name": "eth1", "inet6": "2001:db8::1"}]
        api.return_value = None
        assert client.get("/inspect/guest/104/interfaces", **opts).status_code == 502
    vm = dict(type="qemu", node="src", vmid=104, name="vm", status="running")
    with patch.dict(server.cfg, MANAGED_GUESTS={"104": ["qemu", "vm"]}, PROTECTED=[]), \
            patch.dict(server.state, data={"guests": [vm]}), patch("collect.api", return_value=[vm]):
        api.return_value = {"result": [{"name": "eth0", "secret": "private", "ip-addresses": [
            {"ip-address": "192.0.2.2", "prefix": 24, "extra": "private"}]}]}
        assert client.get("/inspect/guest/104/interfaces", **opts).json == [
            {"name": "eth0", "ip-address": "192.0.2.2", "prefix": 24}]
        api.assert_called_with(server.cfg, "/nodes/src/qemu/104/agent/network-get-interfaces")
        api.return_value = {"result": [{"mountpoint": "/", "disk": "secret", "used-bytes": 1}]}
        assert client.get("/inspect/guest/104/filesystems", **opts).json == [{"mountpoint": "/", "used-bytes": 1}]
        api.return_value = {"result": {"pretty-name": "Linux", "other": "secret"}}
        assert client.get("/inspect/guest/104/os", **opts).json == [{"pretty-name": "Linux"}]
        assert client.get("/inspect/guest/104/get-users", **opts).status_code == 404
        vm["status"] = "stopped"
        assert client.get("/inspect/guest/104/os", **opts).status_code == 404
    with patch.dict(server.state["data"], snapshots=[
            dict(vmid=104, node="src", name="old", created=1),
            dict(vmid=104, node="src", name="new", created=2),
            dict(vmid=105, node="src", name="foreign", created=2),
            dict(vmid=104, node="src", name="busy", created=3, state="delete")]):
        url = "/inspect/guest/104/compare?created=1&snapshot="
        impact = url.replace("compare", "snapshot-impact") + "old"
        assert client.get(impact, **opts).status_code == 404
        with patch.dict(server.cfg, MANAGED_GUESTS={"104": ["qemu", "demo"]}, PROTECTED=[]), patch.dict(
                server.state["data"]["guests"][0], name="demo"), patch.object(server, "snapshot_impact") as check:
            assert client.get(impact + "&against=new&at=2", **opts).status_code == 400
            assert client.get(impact.replace("created=1", "created=2"), **opts).status_code == 409
            check.assert_not_called()
            check.return_value = dict(pending=0)
            assert client.get(impact, **opts).json == {"pending": 0}
            check.assert_called_once_with(server.cfg, dict(id=104, host="src", name="demo", kind="qemu"), "old", 1)
        assert client.get(url + "other", **opts).status_code == 404
        assert client.get(url + "../", **opts).status_code == 404
        api.side_effect = [dict(snaptime=1, cores=1, cipassword="secret", mp0="/private,ro=1"),
                           dict(cores=2, sshkeys="secret", mp0="/private,ro=1")]
        diff = client.get(url + "old", **opts).json
        assert diff[0] == dict(Setting="cores", Current=2, Snapshot=1, Change="Changed")
        assert "secret" not in str(diff) and "/private" not in str(diff)
        api.side_effect = [dict(snaptime=1, scsi0="file=pool:vm-104-disk-0,size=2G,secret=hidden",
                                mp0="/private/disk,mp=/data", cipassword="hidden")]
        disks_url = url.replace("/compare", "/snapshot-disks") + "old&node="
        assert client.get(disks_url + "dst", **opts).status_code == 409
        assert client.get("/inspect/guest/104/disks?node=dst", **opts).status_code == 409
        refs = client.get(disks_url + "src", **opts).json
        assert refs[0]["Volume"] == "pool:vm-104-disk-0" and "Volume" not in refs[1]
        assert "hidden" not in str(refs) and "/private" not in str(refs)
        pair = url + "old&against=new&at=2"
        api.side_effect = [dict(snaptime=1, cores=1, memory=1024, net0="bridge=vmbr0,secret=hidden"),
                           dict(snaptime=2, cores=1, onboot=0, cipassword="secret")]
        diff = client.get(pair, **opts).json
        assert {r["Setting"]: r["Change"] for r in diff} == {
            "cores": "Unchanged", "memory": "Removed", "onboot": "Added", "net0": "Removed"}
        assert "hidden" not in str(diff) and "secret" not in str(diff)
        assert next(r["Target"] for r in diff if r["Setting"] == "onboot") == 0
        api.assert_called_with(server.cfg, "/nodes/src/qemu/104/snapshot/new/config")
        api.side_effect = [dict(snaptime=9)]
        assert client.get(pair, **opts).status_code == 409
        for req, code in [(pair + "&at=1", 400), (pair.replace("new", "old"), 400),
                          (pair.replace("new", "foreign"), 404), (pair.replace("new", "current"), 404),
                          (pair.replace("new", "busy"), 409), (pair.replace("at=2", "at=3"), 409)]:
            assert client.get(req, **opts).status_code == code
        api.side_effect = None
    api.return_value = [
        dict(key="cores", value=4), dict(key="onboot", value=1, pending=0),
        dict(key="memory", pending=2048), dict(key="net0", value="bridge=vmbr0,secret=private", delete=1),
        dict(key="scsi0", pending="local:private,size=16G"), dict(key="dev0", pending="path=/private"),
        dict(key="cipassword", value="private", pending="private"), dict(key="private", delete=1),
    ]
    with patch.dict(server.state["data"]["guests"][0], name="vm"):
        path = "/inspect/guest/104/pending"
        settings = api.return_value
        name = dict(key="name", value="vm")
        for extra in ([], [name, name], [dict(name, value="renamed")]):
            api.return_value = settings + extra
            assert client.get(path, **opts).status_code == 409
        api.return_value = settings + [name]
        pending = client.get(path, **opts).json
        api.assert_called_with(server.cfg, "/nodes/src/qemu/104/pending")
        assert pending["id"] == 104 and pending["host"] == "src"
        changes = pending["changes"]
        assert len(changes) == 7 and "private" not in str(changes) and "cipassword" not in str(changes)
        assert changes[0] == dict(Setting="onboot", Change="Modify", Current=1, Pending=0)
        assert changes[1]["Change"] == "Add" and changes[1]["Current"] is None
        assert changes[2] == dict(Setting="net0", Change="Remove", Current="bridge=vmbr0", Pending=None)
        assert "16G" in changes[3]["Pending"] and changes[5]["Pending"] == "Hidden"
        api.return_value = settings
        url = "/inspect/guest/104/components?node=src"
        assert client.get(url, **opts).status_code == 409
        api.return_value += [dict(key="name", value="vm"), dict(key="lock", value="backup"),
                             dict(key="sshkeys", value="private"), dict(key="usb0", value="host=private"),
                             dict(key="scsi1", value="fast:vm-104-disk-1,size=8G")]
        report = client.get(url, **opts).json
        assert report["locked"] and "private" not in str(report) and "sshkeys" not in str(report)
        assert report["components"][0] == dict(Setting="cores", Change="None", Current=4, Pending=None)
        assert report["components"][1:8] == changes
        assert report["disks"][-1]["Volume"] == "fast:vm-104-disk-1"
        assert client.get(url + "&node=src", **opts).status_code == 409
        assert client.get(url.replace("src", "dst"), **opts).status_code == 409
        api.return_value.append(dict(key="cores", value=4))
        assert client.get(url, **opts).status_code == 409
    assert client.get("/inspect/guest/104/io", **opts).status_code == 404
    with patch.dict(server.cfg, MANAGED_GUESTS={"104": ["qemu", "vm"]}, PROTECTED=[]), patch.dict(
            server.state["data"]["guests"][0], name="vm"):
        current = dict(vmid=104, name="vm", status="running", uptime=30, diskread=0, pid=987,
                       nics={"tap104i0": dict(netin=1, secret=2), "tap1040i0": dict(netin=10)},
                       blockstat={"scsi0": dict(rd_bytes=12, wr_bytes=-1, rd_operations="secret",
                       account_failed=True, failed_wr_operations=0), "/private": {}})
        api.return_value = current
        assert client.get("/inspect/guest/104/io", **opts).json == dict(
            vmid=104, name="vm", type="qemu", node="src", uptime=30, diskread=0,
            adapters={"net0": {"netin": 1}}, disks={"scsi0": dict(rd_bytes=12, failed_wr_operations=0)})
        api.assert_called_with(server.cfg, "/nodes/src/qemu/104/status/current")
        for changed in [dict(vmid=105), dict(name="other"), dict(status="stopped"), dict(qmpstatus="paused")]:
            api.return_value = current | changed
            assert client.get("/inspect/guest/104/io", **opts).status_code == 409
    api.return_value = [dict(n=1, t="104 rule"), dict(n=2, t="104 token=hidden"), dict(n=3, t="1040 unrelated")]
    assert client.get("/inspect/guest/104/firewall-log", **opts).status_code == 404
    with patch.dict(server.cfg, MANAGED_GUESTS={"104": ["qemu", "vm"]}, PROTECTED=[]), patch.dict(
            server.state["data"]["guests"][0], name="vm"), patch.object(server, "live_guest") as identity:
        url = "/inspect/guest/104/firewall-log?end="
        api.return_value = (api.return_value, 3)
        assert client.get("/inspect/guest/104/firewall-log", **opts).json == [
            {"Line": 1, "Event": "104 rule"}, {"Line": 2, "Event": "[sensitive line hidden]"}]
        api.side_effect = [([], 401), ([dict(n=i, t="104 event") for i in range(202, 402)], 401)]
        page = client.get(url + "latest", **opts).json
        assert page["start"] == 201 and page["end"] == 401 and page["rows"][0]["Line"] == 202
        api.assert_called_with(server.cfg, "/nodes/src/qemu/104/firewall/log?start=201&limit=200", with_total=True)
        api.side_effect = None
        api.return_value = ([dict(n=1, t="104 first")], 401)
        assert client.get(url + "1", **opts).json["end"] == 1
        api.assert_called_with(server.cfg, "/nodes/src/qemu/104/firewall/log?start=0&limit=1", with_total=True)
        api.return_value = ([dict(n=1, t="no content")], 1)
        assert client.get(url + "latest", **opts).json == dict(rows=[], total=0, start=0, end=0)
        assert client.get(url + "201", **opts).status_code == 409
        for value in ("-1", "0", "1/2", "1000000000"):
            assert client.get(url + value, **opts).status_code == 400
        identity.side_effect = ValueError("guest moved")
        assert client.get(url + "latest", **opts).status_code == 502
    api.return_value = [dict(storage="local", type="dir", active=0, enabled=0, avail=0,
                             path="/private", password="private", server="private")]
    assert client.get("/inspect/host/src/stores", **opts).json == [
        dict(storage="local", type="dir", active=0, enabled=0, avail=0)]
    api.assert_called_with(server.cfg, "/nodes/src/storage")
    api.reset_mock()
    for kind in ["host/absent", "guest/104", "storage/local"]:
        assert client.get("/inspect/" + kind + "/stores", **opts).status_code == 404
    api.assert_not_called()
    api.return_value = [dict(time=1, cpu=0.5, token="secret")]
    assert client.get("/inspect/host/src/history?period=day", **opts).json == [dict(time=1, cpu=0.5)]
    api.assert_called_with(server.cfg, "/nodes/src/rrddata?timeframe=day&cf=AVERAGE")
    api.return_value = [dict(time=2, pressurecpusome=3, maxdisk=4096, token="secret")]
    assert client.get("/inspect/guest/104/history?cf=MAX", **opts).json == [dict(time=2, pressurecpusome=3, maxdisk=4096)]
    api.assert_called_with(server.cfg, "/nodes/src/qemu/104/rrddata?timeframe=hour&cf=MAX")
    api.reset_mock()
    assert client.get("/inspect/guest/104/history?cf=MAX%26other", **opts).status_code == 400
    api.assert_not_called()
    replica = dict(guest=104, id="104-0", source="src", target="dst", vmtype="qemu")
    api.return_value = [dict(replica, error="secret", disable=1, pid=141), dict(replica, vmtype="lxc")]
    assert client.get("/inspect/guest/104/replication", **opts).json == [
        dict(replica, failed=True, disabled=True, running=True)]
    log_path = "/replication/104-0/log?end=latest"
    assert client.get(log_path, **opts).status_code == 404
    with patch.dict(server.cfg, MANAGED_GUESTS={"104": ["qemu", "vm"]}, PROTECTED=[]), patch.dict(
            server.state["data"]["guests"][0], name="vm"), patch.dict(server.state["data"], replication=[replica]), patch.object(
            server, "live_guest"):
        for invalid in ([], [replica, replica], [dict(replica, target="other")], [dict(replica, source="other")],
                        [dict(replica, guest=105)], [dict(replica, vmtype="lxc")]):
            api.return_value = invalid
            assert client.get(log_path, **opts).status_code == 409
        api.side_effect = [[replica], ([dict(n=1, t="sync finished"), dict(n=2, t="token=hidden"),
                                        dict(n=3, t="ssh root@host")], 3)]
        assert [r["Event"] for r in client.get(log_path, **opts).json["rows"]] == [
            "sync finished", "[sensitive line hidden]", "[sensitive line hidden]"]
        api.assert_called_with(server.cfg, "/nodes/src/replication/104-0/log?start=0&limit=200", with_total=True)
        api.side_effect = None
    assert client.get("/inspect/guest/104/tasks?page=-1", **opts).status_code == 400
    api.return_value = [dict(node="src", id="104", upid="UPID:src:test", type="qmstart", starttime=1)] * 51
    page = client.get("/inspect/guest/104/tasks?page=1", **opts).json
    api.assert_called_with(server.cfg, "/nodes/src/tasks?source=all&limit=51&start=50&vmid=104")
    assert page["more"] and len(page["rows"]) == 50 and "UPID:" not in str(page)
    api.return_value = [dict(api.return_value[0], id="105")]
    assert client.get("/inspect/guest/104/tasks", **opts).status_code == 502

with patch.dict(server.state, data={"nodes": [{"node": "src"}, {"node": "dst"}],
        "guests": [dict(type="lxc", name="example", node="src", vmid=104, status="running")]}), patch.dict(
        server.cfg, MANAGED_GUESTS={"104": ["lxc", "example"]}, PROTECTED=[]), patch("collect.review") as review:
    check = "/inspect/guest/104/power-check?action="
    with patch.object(server, "review") as power, patch.object(server, "api") as write:
        for bad in ("stop", "reset", "shutdown&action=shutdown", "start&force=1"):
            assert client.get(check + bad, **opts).status_code == 400
        with patch.dict(server.cfg, PROTECTED=[104]):
            assert client.get(check + "shutdown", **opts).status_code == 404
        power.assert_not_called()
        power.return_value = ("private", {}, "digest", ["Downtime"])
        for action, state in (("start", "stopped"), ("shutdown", "running")):
            spec = dict(id=104, name="example", host="src", kind="lxc", state=state, action=action)
            assert client.get(check + action, **opts).json == dict(spec=spec, result="Passed", notes=["Downtime"])
            power.assert_called_with(server.cfg, spec)
        power.side_effect = ValueError("Locked")
        assert client.get(check + "shutdown", **opts).json["result"] == "Blocked"
        power.side_effect = server.requests.RequestException("private")
        assert client.get(check + "shutdown", **opts).status_code == 502
        write.assert_not_called()
        assert not server.reviews and not server.tasks
    url = "/inspect/guest/104/migration?target="
    for invalid in ("src", "other", "dst%26force", ""):
        assert client.get(url + invalid, **opts).status_code == 400
    with patch.dict(server.cfg, PROTECTED=[104]):
        assert client.get(url + "dst", **opts).status_code == 404
    review.assert_not_called()
    spec = dict(id=104, name="example", host="src", kind="lxc", state="running", target="dst", action="migrate")
    review.return_value = ("private", {"restart": 1}, "sensitive", ["Downtime"])
    result = client.get(url + "dst", **opts).json
    assert result == dict(result="Passed", mode="Restart", notes=["Downtime"], spec=spec, capacity=[])
    review.assert_called_once_with(server.cfg, spec, capacity=[])
    review.side_effect = ValueError("Guest locked")
    assert client.get(url + "dst", **opts).json == dict(spec=spec, result="Blocked", notes=["Guest locked"])
    review.side_effect = server.requests.RequestException("private")
    assert client.get(url + "dst", **opts).status_code == 502
    assert not server.reviews and not server.tasks

with patch.dict(server.state, data={"nodes": [{"node": "src"}, {"node": "dst"}]}), patch.object(server, "api", autospec=read_api) as api:
    archive = "/activity/archive?"
    for param in ("host=other", "page=-1", "vmid=abc", "type=foo%26extra", "status=bogus",
                  "since=100&until=99", "until=bad", "source=active", "upid=foo"):
        assert client.get(archive + param, **opts).status_code == 400
    api.assert_not_called()
    task = dict(node="src", id="104", upid="UPID:src:demo", type="vzdump", status="token=secret", starttime=5)
    api.return_value = [task]
    page = client.get(archive + "host=src&vmid=104&type=vzdump&status=ok&since=1&until=9&page=2", **opts).json
    api.assert_called_once_with(server.cfg, "/nodes/src/tasks?source=archive&limit=51&start=100&vmid=104&typefilter=vzdump&statusfilter=ok&since=1&until=9")
    assert not page["more"] and "UPID" not in str(page) and "secret" not in str(page)
    api.side_effect = [[task] * 51, [task | dict(node="dst", upid="UPID:dst:demo", starttime=6)]]
    page = client.get(archive, **opts).json
    assert page["more"] and len(page["rows"]) == 51 and page["rows"][0]["node"] == "dst"
    api.side_effect = None
    for invalid in [dict(node="dst"), dict(upid="UPID:dst:other"), dict(id="105")]:
        api.return_value = [task | invalid]
        assert client.get(archive + "host=src&vmid=104", **opts).status_code == 502

with patch.object(server, "api", autospec=read_api) as api:
    assert client.get("/activity/unknown", **opts).status_code == 404
    api.assert_not_called()
    upid = "UPID:src:0000:vzdump:104:owner@pve:"
    api.return_value = [dict(node="src", type="vzdump", id="104", upid=upid, starttime=100)]
    row = client.get("/activity", **opts).json[0]
    assert "upid" not in row and "owner" not in str(row)
    url = "/activity/" + row["ref"]
    assert client.get(url + "?start=-1", **opts).status_code == 400
    api.side_effect = [dict(status="running"), [{"n": 1, "t": "progress"}, {"n": 2, "t": "password=hidden!"}],
                       dict(status="stopped"), [{"n": 3, "t": "TASK OK"}]]
    page = client.get(url, **opts).json
    assert page["running"] and "hidden!" not in str(page) and page["lines"][0]["text"] == "progress"
    page = client.get(url + "?start=2", **opts).json
    assert not page["running"] and page["lines"][0]["n"] == 3
    assert api.call_args.args[1].endswith("/log?start=2&limit=200")
    assert page["result"] is None
    for code, result in (("OK", "success"), ("WARNINGS: 2", "warning"), ("secret failure", "error")):
        api.side_effect = [dict(status="stopped", exitstatus=code), [dict(n=1, t=upid)]]
        page = client.get(url, **opts).json
        assert page["result"] == result and "UPID:" not in str(page) and "secret" not in str(page)
    long_line = "x " * 2048
    api.side_effect = [dict(status="running"), [dict(n=1, t=long_line), dict(n=2, t=long_line + "!"),
                                               dict(n=3, t=long_line + "password")]]
    assert client.get(url, **opts).json["lines"] == [
        dict(n=1, text=long_line), dict(n=2, text=long_line, truncated=True),
        dict(n=3, text="[sensitive line hidden]")]
    api.side_effect = [dict(status="unknown"), []]
    assert client.get(url, **opts).status_code == 502
with patch("socket.socket") as sock:
    assert client.post("/automation", json={"action": "apply"}, **opts).status_code == 403
    sock.assert_not_called()
    conn = sock.return_value.__enter__.return_value
    conn.makefile.return_value.__enter__.return_value.readline.return_value = b'{"jobs":[]}'
    assert client.get("/automation", **opts).json == {"jobs": []}
    conn.sendall.assert_called_once_with(b"{}\n")
with patch.dict(server.cfg, ACCESS_SERVICES=[104], MANAGED_GUESTS={"104": ["lxc", "example"]}), patch("socket.socket") as sock:
    preview = dict(action="preview", spec=dict(id=104, name="example", kind="lxc", workflow="guest-edit"))
    assert client.post("/automation", json=preview, headers={"Origin": origin}, **opts).status_code == 409
    sock.assert_not_called()
    conn = sock.return_value.__enter__.return_value
    conn.makefile.return_value.__enter__.return_value.readline.return_value = b'{"ok":true}'
    response = client.post("/automation", json=dict(preview, accessConfirmation="example"),
                           headers={"Origin": origin}, **opts)
    assert response.status_code == 200
    assert json.loads(conn.sendall.call_args.args[0]) == preview
with patch.object(server, "api", return_value="UPID:src:test") as power, patch.object(server, "review") as preflight:
    assert client.post("/guest/review", json={}, **opts).status_code == 403
    assert client.post("/power", json={}, headers={"Origin": origin}, **opts).status_code == 404
    power.assert_not_called()
    payload = dict(id=999, action="start", name="example", host="src", kind="lxc")
    def submit_power():
        payload["state"] = "stopped" if payload["action"] == "start" else "running"
        path = "/nodes/src/lxc/999/status/" + payload["action"]
        preflight.return_value = (path, {}, "digest", ["Downtime"])
        headers = {"Origin": origin}
        result = client.post("/guest/review", json=payload, headers=headers, **opts)
        if result.status_code != 200:
            return result
        data = {"review": result.json["review"]}
        response = client.post("/guest/confirm", json=data, headers=headers, **opts)
        power.assert_called_with(server.cfg, path, "POST", data={})
        assert client.post("/guest/confirm", json=data, headers=headers, **opts).status_code == 409
        return response
    with server.operations:
        assert submit_power().status_code == 409
    power.assert_not_called()
    for bad in (None, "UPID:other:invalid", "bad"):
        power.return_value = bad
        assert submit_power().status_code == 502
    for action, desired in [("start", "running"), ("shutdown", "stopped"), ("reboot", "running")]:
        power.return_value = "UPID:src:test"
        payload["action"] = action
        result = submit_power()
        assert result.status_code == 202 and "UPID" not in result.text
        assert result.json["log"] == server.task_ref(power.return_value)
        url = "/guest/task/" + result.json["task"]
        guest = dict(vmid=999, type="lxc", name="example", node="src", status=desired)
        done = dict(status="stopped", exitstatus="OK")
        with patch.object(server, "api", autospec=read_api) as api:
            api.side_effect = [dict(status="running"), dict(done, exitstatus="ERROR"), dict(done, exitstatus="WARNINGS: 1"),
                               done, [dict(guest, name="other")], done, [guest, guest], done, [dict(guest, node="dst")],
                               done, [dict(guest, status="unknown")], done, [guest]]
            assert client.get(url, **opts).json["status"] == "running"
            assert client.get(url, **opts).json["status"] == "failed"
            assert client.get(url, **opts).json["status"] == "warning"
            assert client.get(url, **opts).status_code == 409
            for _ in range(3):
                assert client.get(url, **opts).json["desired"] == desired
            assert client.get(url, **opts).json == dict(status="completed", observed=dict(node="src", status=desired))
    assert power.call_count == 6
    with patch.dict(server.state, data={"nodes": [{"node": "src"}, {"node": "peer"}]}):
        power.return_value = "UPID:peer:test"
        tracked = submit_power()
        assert tracked.status_code == 202
        with patch.object(server, "api", return_value=dict(status="running")) as api:
            assert client.get("/guest/task/" + tracked.json["task"], **opts).json["status"] == "running"
            api.assert_called_once_with(server.cfg, "/nodes/peer/tasks/UPID%3Apeer%3Atest/status")
            with patch.object(server.time, "monotonic", return_value=server.time.monotonic() + 86401):
                assert client.get("/guest/task/" + tracked.json["task"], **opts).status_code == 404
            assert api.call_count == 1

def submit(phase, data):
    return client.post("/guest/" + phase, json=data, headers={"Origin": origin}, **opts)


with patch("collect.recovery", return_value={"nextId": 104}) as recovery:
    assert client.post("/guest/recovery", json={"action": "clone"}, **opts).status_code == 403
    recovery.assert_not_called()
    assert submit("recovery", {"action": "clone"}).json == {"nextId": 104}
    recovery.assert_called_once_with(server.cfg, {"action": "clone"})

with patch.object(server, "review") as review, patch.object(server, "api") as api:
    spec = dict(id=104, action="migrate", host="src", name="example", target="dst", state="running", kind="lxc")
    assert client.post("/guest/review", json=spec, **opts).status_code == 403
    plan = ("/nodes/src/lxc/104/migrate", {"target": "dst", "restart": 1}, "digest", ["restart"])
    review.return_value = plan
    with patch.dict(server.cfg, ACCESS_SERVICES=[104], MANAGED_GUESTS={"104": ["lxc", "example"]}):
        for ack in ({}, {"accessConfirmation": "other"}):
            key = submit("review", spec).json["review"]
            assert submit("confirm", {"review": key, **ack}).status_code == 409
        api.assert_not_called()
        key = submit("review", spec).json["review"]
        api.return_value = "UPID:src:demo"
        assert submit("confirm", {"review": key, "accessConfirmation": "example"}).status_code == 202
        api.assert_called_once_with(server.cfg, plan[0], "POST", data=plan[1])
        api.reset_mock()
    token = submit("review", spec).json["review"]
    assert submit("confirm", {"review": token, "target": "other"}).status_code == 400
    review.return_value = (*plan[:2], "different", plan[3])
    assert submit("confirm", {"review": token}).status_code == 409
    token = submit("review", spec).json["review"]
    with patch.object(server.time, "monotonic", return_value=server.time.monotonic() + 121):
        assert submit("confirm", {"review": token}).status_code == 409
    api.assert_not_called()
    token = submit("review", spec).json["review"]
    api.return_value = "UPID:src:test"
    result = submit("confirm", {"review": token})
    assert result.status_code == 202
    assert submit("confirm", {"review": token}).status_code == 409
    api.assert_called_once_with(server.cfg, plan[0], "POST", data=plan[1])
    task = "/guest/task/" + result.json["task"]
    done = dict(status="stopped", exitstatus="OK")
    arrived = dict(vmid=104, type="lxc", node="dst", name="example", status="running", secret="hidden")
    api.side_effect = [done, [], done, [dict(arrived, node="src")], done, [dict(arrived, name="reused")],
                       done, [arrived, arrived], dict(exitstatus="OK"), done, [arrived], done, [arrived]]
    assert client.get(task, **opts).json["status"] == "placement"
    assert client.get(task, **opts).json == dict(status="placement", target="dst", desired="running",
                                                 observed=dict(node="src", status="running"))
    assert client.get(task, **opts).status_code == 409
    assert client.get(task, **opts).json["status"] == "placement"
    assert client.get(task, **opts).status_code == 502
    with patch.object(server, "verify_placement", side_effect=[ValueError("Waiting for HA"), None]) as verify:
        assert client.get(task, **opts).json == dict(status="placement", reason="Waiting for HA",
            target="dst", desired="running", observed=dict(node="dst", status="running"))
        assert client.get(task, **opts).json == dict(status="completed", observed=dict(node="dst", status="running"))
        verify.assert_called_with(server.cfg, arrived)

for action, verb, path, expected in (
    ("reset", "POST", "/nodes/src/qemu/104/status/reset", "example"),
    ("stop", "POST", "/nodes/src/lxc/104/status/stop", "example"),
    ("delete-snapshot", "DELETE", "/nodes/src/lxc/104/snapshot/old", "old"),
):
    request = dict(spec, action=action, snapshot="old", kind="qemu" if action == "reset" else "lxc")
    if action == "delete-snapshot":
        assert submit("review", request).status_code == 409
        assert submit("review", dict(request, created=True)).status_code == 409
        request["created"] = 100
    with patch.object(server, "review", return_value=(path, {}, "digest", ["warning"])) as review, \
            patch.object(server, "api") as api:
        for wrong in ({}, {"confirmation": "wrong"}):
            token = submit("review", request).json["review"]
            assert submit("confirm", {"review": token, **wrong}).status_code == 409
            assert submit("confirm", {"review": token, "confirmation": expected}).status_code == 409
        token = submit("review", request).json["review"]
        review.return_value = (path, {}, "changed", ["warning"])
        assert submit("confirm", {"review": token, "confirmation": expected}).status_code == 409
        api.assert_not_called()
        token = submit("review", request).json["review"]
        api.return_value = "UPID:src:test"
        result = submit("confirm", {"review": token, "confirmation": expected})
        assert result.status_code == 202
        api.assert_called_once_with(server.cfg, path, verb, data={})
        url = "/guest/task/" + result.json["task"]
        if action == "reset":
            api.side_effect = [done]
        elif action == "stop":
            api.side_effect = [done, [], done, [dict(vmid=104, type="lxc", node="src", name="example", status="stopped")]]
            assert client.get(url, **opts).json["status"] == "stopping"
        else:
            deleted = dict(done, upid="UPID:src:test", node="src", type="vzdelsnapshot", id="104")
            source = [dict(vmid=104, node="src", type="lxc", name="example")]
            for points in ([], [dict(name="current"), dict(name="old")], [dict(name="current", parent="old")]):
                api.side_effect = [deleted, source, points]
                assert client.get(url, **opts).json["status"] == "unverified"
            api.side_effect = [deleted, source, [dict(name="current")]]
        assert client.get(url, **opts).json["status"] == "completed"

with patch.object(server, "api", autospec=read_api) as api:
    request = dict(spec, kind="qemu", action="snapshot", snapshot="before", memory=True)
    task = "UPID:src:private"
    with server.app.test_request_context("/"):
        url = "/guest/task/" + server.track_task(request, task)[0].json["task"]
    stopped = dict(done, upid=task, node="src", type="qmsnapshot", id="104", starttime=90)
    source = dict(vmid=104, node="src", type="qemu", name="example")
    point = dict(name="before", snaptime=100, vmstate=1)
    points = [dict(name="current"), point]
    record = dict(upid=task, starttime=90, endtime=110)
    saved = dict(name="example", snaptime=100, vmstate="store:private")
    reads = [stopped, [source], points, [record], saved]
    for index, change in [(0, dict(stopped, id="999")), (0, dict(stopped, type="vzsnapshot")),
                          (1, [source, source]), (1, [dict(source, node="dst")]), (2, points + [point]),
                          (2, [points[0], dict(point, snapstate="prepare")]), (2, [points[0], dict(point, snaptime=80)]),
                          (2, [points[0], dict(point, vmstate=0)]), (3, []), (3, [dict(record, endtime=99)]),
                          (3, [dict(record, upid="other")]), (4, dict(saved, snaptime=101)), (4, dict(saved, vmstate=None))]:
        changed = reads.copy()
        changed[index] = change
        api.side_effect = changed
        result = client.get(url, **opts)
        assert result.json["status"] == "unverified" and "private" not in result.text
    api.side_effect = reads
    assert client.get(url, **opts).json == dict(status="completed", snapshot="before", memory=True, created=100)

with patch.object(server, "api", autospec=read_api) as api, patch.dict(server.cfg, PBS_STORE="store"):
    with server.app.test_request_context("/"):
        url = "/guest/task/" + server.track_task(dict(spec, kind="qemu", action="backup"), task)[0].json["task"]
    stopped = dict(done, upid=task, node="src", type="vzdump", id="104", starttime=90)
    archive = "vm/104/1970-01-01T00:01:40Z"
    lines = ["INFO: starting new backup job: vzdump 104 --storage mnemosyne",
             "INFO: Starting Backup of VM 104 (qemu)",
             f"INFO: creating Proxmox Backup Server archive '{archive}'",
             "INFO: Finished Backup of VM 104 (00:00:20)"]
    point = dict(volid="mnemosyne:backup/" + archive, ctime=100, subtype="qemu",
                 content="backup", verification=dict(state="ok"), notes="private")

    def page(texts):
        return [dict(n=i, t=text) for i, text in enumerate(texts, 1)]

    for status, output, records in [
            (dict(stopped, id=""), lines, [point]), (stopped, lines[:-1], [point]),
            (stopped, lines + lines, [point]), (stopped, lines[::-1], [point]),
            (stopped, [lines[0] + " --storage other", *lines[1:]], [point]),
            (stopped, [t.replace("vm/104", "ct/104") for t in lines], [point]),
            (stopped, lines, [point, point]), (stopped, lines, [dict(point, ctime=99)]),
            (stopped, lines, [dict(point, verification=dict(state="failed"))])]:
        api.side_effect = [status, page(output), records]
        result = client.get(url, **opts)
        assert result.json["status"] == "unverified" and "private" not in result.text
    output = page(lines[:2] + ["private"] * 198 + lines[2:])
    api.side_effect = [stopped, output[:200], output[200:], [point]]
    assert client.get(url, **opts).json == dict(status="completed", backup="store/vm/104/100", verified=True)
    assert api.call_args_list[-2].args[1].endswith("/log?start=200&limit=200")

assert client.post("/logout", headers={"Origin": origin}, **opts).status_code == 200
assert client.get("/api", **opts).status_code == 401
print("PASS: proxy, session, callback, owner, origin, power request and sign-out")

assert submit("review", {}).status_code == 401
