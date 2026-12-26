import unittest
from unittest.mock import patch

from check_guest_actions import check_guest
from collect import live_guest, guest_dates, snapshot_impact, retention_preview, disk_check, archive_files, startup_overview, startup_settings, backup_members, config, check_access


class ConsoleTests(unittest.TestCase):
    def test_duplicate_identity_and_review_name(self):
        cfg = dict(PROTECTED=[], MANAGED_GUESTS={"101": ["lxc", "demo"]})
        guest = dict(vmid=101, node="one", type="lxc", name="demo", status="stopped")
        spec = dict(id=101, host="one", name="demo", kind="lxc")
        with patch("collect.api", return_value=[guest, guest]), self.assertRaisesRegex(ValueError, "guest changed"):
            live_guest(cfg, spec)
        points = [dict(name=name, snaptime=1) for name in ("review-check", "review-check-1")]
        with patch("collect.api", return_value=points), patch("collect.review") as review:
            self.assertEqual(check_guest(cfg, guest)["snapshot"], 1)
            self.assertEqual(review.call_args_list[0].args[1]["snapshot"], "review-check-2")

    def test_prefixed_storage(self):
        for prefix in ("file=", "volume="):
            data = dict(volumes=[], networks=[])
            config(dict(node="one", vmid=101), data, dict(scsi0=prefix + "pool:disk,size=2G"))
            self.assertEqual(data["volumes"][0]["storage"], "pool")

    def test_guest_dates(self):
        self.assertEqual(guest_dates(dict(meta="uid=private,rtime=1700000000999,ctime=1600000000")),
                         dict(created=1600000000, registered=1700000000))
        self.assertEqual(guest_dates(dict(meta="rtime=1700000000999")), dict(registered=1700000000))
        for value in [None, "ctime=0", "ctime=99,ctime=100", "ctime=private", "ctime=9999999999999"]:
            self.assertEqual(guest_dates(dict(meta=value)), {})

    @patch("collect.api")
    def test_snapshot_impact(self, api):
        cfg = dict(PROTECTED=[], MANAGED_GUESTS={"101": ["lxc", "demo"]})
        guest = dict(vmid=101, node="one", type="lxc", name="demo", status="running", hastate="started")
        spec = dict(id=101, host="one", name="demo", kind="lxc")
        point = dict(name="old", snaptime=99)
        old = dict(snaptime=99, rootfs="fast:subvol-101-disk-0,size=8G", mp0="/private,mp=/private",
                   unused0="secret:old", mp1="fast:subvol-101-disk-1", cipassword="secret")
        live = dict(rootfs="fast:subvol-101-disk-2", mp0="/private,mp=/private", mp2="fast:subvol-101-disk-3")
        old.update(net0="bridge=vmbr0,tag=12,firewall=1,ip=dhcp", net1="bridge=missing",
                   net3="bridge=/private", net4="bridge=vmbr0,tag=42")
        live.update(net0="bridge=vmbr0,tag=10,firewall=0,ip=secret", net2="bridge=vmbr0")
        storage = [dict(storage="fast", active=1, enabled=1, content="rootdir")]
        network = [dict(iface="vmbr0", type="bridge", active=1, bridge_vlan_aware=1,
                        bridge_vids="10-15", bridge_ports="eth0")]
        pending = [dict(pending=0), dict(delete=1), dict(value="secret")]
        backup = dict(subtype="lxc", volid="mnemosyne:backup/ct/101/1970-01-01T00:01:40Z",
                      ctime=100, verification=dict(state="ok"), notes="secret")
        api.side_effect = [[guest], [point], old, live, pending, storage, network, [backup, dict(subtype="qemu")]]
        report = snapshot_impact(cfg, spec, "old", 99)
        self.assertEqual((report["pending"], report["newer"], report["verified"]), (2, 1, 100))
        self.assertEqual({r["device"]: r["change"] for r in report["disks"]}, {
            "rootfs": "Different volume ID", "mp0": "Identity unavailable", "mp1": "Snapshot only", "mp2": "Current only"})
        nets = {r["device"]: r for r in report["networks"]}
        self.assertEqual(nets["net0"]["change"], "firewall, ip, tag")
        self.assertIn("VLAN 12", nets["net0"]["check"])
        self.assertIn("active Linux bridge", nets["net1"]["check"])
        self.assertEqual(nets["net2"]["change"], "Current only")
        self.assertEqual(nets["net3"]["check"], "Verify bridge manually")
        self.assertIn("outside", nets["net4"]["check"])
        disks = {r["device"]: r for r in report["disks"]}
        self.assertEqual(disks["rootfs"]["snapshotSize"], "8G")
        self.assertEqual(disks["mp1"]["check"], "Storage active")
        self.assertEqual(disks["mp0"]["check"], "Verify source manually")
        self.assertNotIn("secret", str(report))
        self.assertNotIn("/private", str(report))
        self.assertTrue(all(len(c.args) == 2 and not c.kwargs for c in api.call_args_list))
        api.side_effect = [[guest], [point], old, live, [], ValueError("secret"), None, []]
        missing = snapshot_impact(cfg, spec, "old", 99)
        self.assertEqual(missing["networks"][0]["check"], "Network inventory unavailable")
        self.assertEqual(missing["disks"][-1]["check"], "Storage inventory unavailable")
        for points in ([], [point, point], [dict(point, snaptime=100)], [dict(point, snapstate="delete")]):
            api.side_effect = [[guest], points]
            with self.assertRaises(ValueError):
                snapshot_impact(cfg, spec, "old", 99)
        for backups in ([backup, backup], [dict(backup, volid="other")]):
            api.side_effect = [[guest], [point], old, live, [], storage, network, backups]
            with self.assertRaises(ValueError):
                snapshot_impact(cfg, spec, "old", 99)
        api.side_effect = [[guest], [point], old, live, [], storage, network, [dict(backup, verification={"state": "failed"})]]
        self.assertIsNone(snapshot_impact(cfg, spec, "old", 99)["verified"])

    @patch("collect.api")
    def test_retention_preview(self, api):
        cfg = dict(PROTECTED=[], MANAGED_GUESTS={"101": ["lxc", "demo"]})
        spec = dict(id=101, host="one", kind="lxc", name="demo")
        guest = dict(vmid=101, node="one", type="lxc", name="demo")
        job = {"id": "night", "enabled": 1, "storage": "mnemosyne", "prune-backups": {"keep-last": "3"}}
        tree = dict(children=[dict(id=101, type="lxc")])
        base = dict(ctime=100, volid="mnemosyne:backup/ct/101/1970-01-01T00:01:40Z")
        record = dict(base, subtype="lxc", owner="secret")
        mark = dict(base, vmid="101", type="lxc", mark="remove", comment="hidden")
        for decision in ["remove", "keep", "protected"]:
            api.reset_mock()
            api.side_effect = [[guest], [job], tree, [dict(mark, mark=decision)], [dict(record, protected=decision == "protected")]]
            result = retention_preview(cfg, spec, "night")
            self.assertEqual(result["rows"], [dict(ctime=100, mark=decision)])
            self.assertEqual(result["policy"], "keep-last=3")
            self.assertTrue(all(len(c.args) == 2 and not c.kwargs for c in api.call_args_list))
            self.assertEqual(api.call_args_list[3].args[1],
                             "/nodes/one/storage/mnemosyne/prunebackups?vmid=101&type=lxc&prune-backups=keep-last%3D3")
        for marks, records in [([], [record]), ([mark], []), ([mark, mark], [record]),
                               ([mark], [dict(record, protected=True)]), ([dict(mark, type="qemu")], [record]),
                               ([dict(mark, mark="unknown")], [record]), ([dict(mark, vmid=102)], [record])]:
            api.side_effect = [[guest], [job], tree, marks, records]
            with self.assertRaises(ValueError):
                retention_preview(cfg, spec, "night")
        for changed, members in [(dict(job, enabled=0), tree), (dict(job, storage="local"), tree),
                                 (job, dict(children=[])), (dict(job, **{"prune-backups": {"other": 2}}), tree)]:
            api.side_effect = [[guest], [changed], members]
            with self.assertRaises(ValueError):
                retention_preview(cfg, spec, "night")

    def test_disk_check(self):
        cfg = dict(PROTECTED=[], MANAGED_GUESTS={"101": ["lxc", "demo"]})
        guest = dict(vmid=101, type="lxc", name="demo", node="one", status="running")
        spec = dict(id=101, kind="lxc", name="demo", host="one")
        config = dict(rootfs="a:subvol-101-disk-0,size=5G,backup=0", protection=1)
        pool = dict(storage="b", content="rootdir", active=1, enabled=1, avail=4 * 2**30)
        reads = {"/cluster/resources?type=vm": [guest], "/nodes/one/lxc/101/config?current=1": config,
                 "/nodes/one/storage": [pool], "/nodes/one/lxc/101/pending": [dict(key="rootfs", delete=1)],
                 "/cluster/replication": [dict(guest=101)], "/cluster/ha/resources": [dict(sid="ct:101")],
                 "/nodes/one/lxc/101/snapshot": [dict(name="demo")]}
        with patch("collect.api", side_effect=lambda cfg, path: reads[path]):
            report = disk_check(cfg, spec, "rootfs", "b")
            self.assertEqual(len(report["blockers"]), 4)
            self.assertEqual(len(report["notes"]), 5)
            self.assertEqual(report["required"], 5 * 2**30)
            for device, target in [("unused0", "b"), ("rootfs", "a"), ("rootfs", "../bad")]:
                with self.assertRaises(ValueError):
                    disk_check(cfg, spec, device, target)
            config["rootfs"] = "/private/path,size=1G"
            with self.assertRaises(ValueError):
                disk_check(cfg, spec, "rootfs", "b")

    def test_startup(self):
        cfg = dict(digest="private", onboot=1)
        self.assertEqual(startup_settings(cfg, "qemu"), dict(onboot=True, up=3, down=180))
        self.assertEqual(startup_settings(dict(cfg, startup="0,up=0,down=45"), "qemu"),
                         dict(order=0, onboot=True, up=0, down=45))
        with self.assertRaises(ValueError):
            startup_settings(dict(cfg, startup="up=-2"), "lxc")
        def get(_, path):
            return {
                "/cluster/resources?type=vm": [dict(vmid=i, node="a", type="qemu" if i == 3 else "lxc", template=i == 4)
                                              for i in range(1, 5)],
                "/cluster/ha/resources": [dict(sid="ct:1", state="stopped"), dict(sid="ct:2", state="ignored"),
                                          dict(sid="vm:2"), dict(sid="ct:3")],
                "/cluster/ha/status/manager_status": dict(manager_status=manager),
                "/nodes/a/config": {"startall-onboot-delay": 5},
                "/nodes/a/lxc/1/config?current=1": cfg,
                "/nodes/a/lxc/2/config?current=1": dict(cfg, startup="order=7"),
            }[path]
        manager = dict(timestamp=1)
        with patch("collect.api", side_effect=get):
            overview = startup_overview({}, "a")
            self.assertEqual(overview["delay"], 5)
            a, b, c = overview["guests"]
            self.assertEqual(a["ha"], "stopped")
            self.assertTrue(b["ignored"] and b["order"] == 7 and b["up"] == 0)
            self.assertTrue(c["unavailable"])
            self.assertIsNone(c["ha"])
            self.assertFalse(c["ignored"])
            self.assertNotIn("private", str(overview))
            manager["disarm"] = {"mode": "ignore"}
            self.assertTrue(startup_overview({}, "a")["guests"][0]["ignored"])

    def test_archive_files(self):
        files = [{"filename": "drive-tpmstate0-backup.img.fidx", "size": 0, "crypt-mode": "encrypt"},
                 {"filename": "root.pxar.didx", "owner": "private", "crypt-mode": "none"},
                 {"filename": "drive-scsi0.img.fidx/private", "size": -1, "crypt-mode": "private"}]
        self.assertEqual(archive_files(files), [
            dict(part="tpmstate0", size=0, mode="encrypt"),
            dict(part="Container filesystem", size=None, mode="none"),
            dict(part="Other file", size=None, mode=None)])
        for invalid in (None, {}, [None], [{}], [dict(filename=1)]):
            self.assertIsNone(archive_files(invalid))

    def test_backup_selection(self):
        disk = {"id": "1:mp0", "included": 0, "reason": "/private"}
        guest = {"id": 1, "type": "lxc", "name": "/private", "children": [
            {"id": "1:rootfs", "included": 1, "reason": "rootfs"}, disk]}
        tree = {"children": [guest]}
        self.assertEqual(backup_members(tree), [{"vmid": 1, "type": "lxc", "disks": [
            {"device": "rootfs", "included": True, "reason": "rootfs"},
            {"device": "mp0", "included": False, "reason": None}]}])
        for invalid in [{"id": "2:mp0"}, {"id": "1:/private"}, {"included": "0"}]:
            guest["children"] = [disk | invalid]
            with self.assertRaises(ValueError):
                backup_members(tree)

    def test_inventory_redacts(self):
        data = {"networks": [], "volumes": []}
        config({"node": "test", "vmid": 1}, data, {
            "rootfs": "local:disk,size=8G", "mp0": "/private/example,mp=/mnt",
            "net0": "name=eth0,bridge=vmbr0,tag=1,ip=dhcp", "cipassword": "secret",
        })
        self.assertEqual(len(data["volumes"]), 2)
        self.assertEqual(data["networks"][0]["ip"], "dhcp")
        self.assertNotIn("secret", str(data))
        self.assertNotIn("/private/example", str(data))

    def test_media_inventory_only(self):
        guest = dict(node="a", vmid=7)
        options = dict(ide0="file=shared:iso/Live.iso,media=cdrom,size=2G",
                       ide1="none,media=cdrom", ide2="local:vm-7-cloudinit,media=cdrom",
                       ide3="/private/path:iso/hidden.iso,media=cdrom",
                       unused0="local:private-unused", scsi0="local:private-disk,size=8G")
        data = dict(volumes=[])
        config(guest, data, options, inventory=True)
        self.assertEqual(data["volumes"][0]["iso"], "shared:iso/Live.iso")
        self.assertEqual(data["volumes"][1]["storage"], "Empty")
        self.assertEqual(data["volumes"][2]["role"], "Cloud-Init")
        self.assertEqual(data["volumes"][4]["role"], "Unused disk")
        self.assertNotIn("private", str(data))
        self.assertNotIn("hidden", str(data))
        devices = dict(volumes=[])
        config(guest, devices, options)
        self.assertEqual(devices["volumes"], [dict(**guest, storage="local", device="scsi0", size="8G")])

    def test_safe_volume_ids(self):
        data = dict(volumes=[])
        config(dict(node="n", vmid=7), data, dict(
            rootfs="volume=zfs:subvol-7-disk-0,size=4G", unused0="lvm:vm-7-disk-1",
            mp1="store:dir/private", scsi0="local:vm-7-disk-2/secret", mp2="/private"), inventory=True)
        self.assertEqual([r.get("volume") for r in data["volumes"]],
                         ["zfs:subvol-7-disk-0", "lvm:vm-7-disk-1", None, None, None])
        self.assertNotIn("private", str(data))
        self.assertNotIn("secret", str(data))

    def test_vm_network(self):
        data = {"networks": [], "volumes": []}
        config({"node": "test", "vmid": 2}, data, {
            "scsi0": "local:disk,size=4G",
            "net1": "virtio=02:00:00:00:01:02,bridge=vmbr1,mtu=1500,extra=secret",
            "ipconfig1": "ip=dhcp,gw6=2001:db8::1,private=hidden",
        })
        self.assertEqual(data["networks"], [dict(node="test", vmid=2, interface="net1", type="virtio",
            hwaddr="02:00:00:00:01:02", bridge="vmbr1", mtu="1500", ip="dhcp", gw6="2001:db8::1")])

    def test_access_service_power(self):
        cfg = dict(PROTECTED=[], ACCESS_SERVICES=[104], MANAGED_GUESTS={"104": ["lxc", "login"]})
        spec = dict(id=104, name="login", kind="lxc", host="a", action="shutdown")
        for payload in ({}, {"accessConfirmation": "other"}):
            with self.assertRaisesRegex(ValueError, "losing dashboard access"):
                check_access(cfg, spec, payload)
        check_access(cfg, spec, {"accessConfirmation": "login"})


if __name__ == "__main__":
    unittest.main()
