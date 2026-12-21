"""Exercise the same review builder used at confirmation without network access."""
import unittest
from unittest.mock import patch

from collect import verify_placement, migration_check, recovery, review
from check_migrations import audit


class GuestTest(unittest.TestCase):
    def setUp(self):
        self.spec = dict(id=104, name="demo", kind="lxc", state="running", host="a", action="migrate", target="b")
        self.live = dict(vmid=104, name="demo", type="lxc", status="running", node="a", maxmem=1024)
        self.conf = dict(digest="one", rootfs="local:disk,size=4G", net0="name=eth0,bridge=vmbr0")
        self.check = {"allowed-nodes": ["b"], "running": 1}
        self.routes = {
            "/cluster/resources?type=vm": [self.live],
            "/access/permissions": {"/vms/104": {"VM.Migrate": 1, "VM.Backup": 1, "VM.Snapshot": 1},
                                    "/storage/mnemosyne": {"Datastore.AllocateSpace": 0}},
            "/cluster/status": [dict(type="cluster", quorate=1), dict(type="node", name="a", online=1),
                                dict(type="node", name="b", online=1)],
            "/cluster/resources?type=node": [dict(node="b", maxmem=4096, mem=1024)],
            "/nodes/b/network": [dict(iface="vmbr0", type="bridge", active=1, bridge_ports="eth0")],
            "/nodes/b/storage": [dict(storage="local", active=1, enabled=1, content="images,rootdir", avail=8 << 30)],
            "/nodes/a/storage": [dict(storage="mnemosyne", type="pbs", active=1)],
            "/cluster/ha/resources": [dict(sid="ct:104", state="started")],
            "/cluster/backup": [],
            "/cluster/ha/rules": [],
            "/cluster/ha/status/current": [
                {"type": "lrm", "id": "lrm:b", "node": "b", "maintenance-requested": 0, "maintenance-request-queued": 0},
                dict(type="service", id="service:ct:104", sid="ct:104", node="a", request_state="started",
                     crm_state="started", failback=0)],
            "/cluster/replication": [dict(guest=104, id="104-0", disable=1, source="a", target="b")],
            "/nodes/a/replication": [dict(guest=104, id="104-0", vmtype="lxc", disable=1, source="a",
                                          target="b", error="secret", fail_count=2, last_sync=0)],
            "/nodes/a/lxc/104/feature?feature=snapshot": {"hasFeature": 1},
            "/nodes/a/lxc/104/snapshot": [{"name": "old"}],
        }
        for kind in ("qemu", "lxc"):
            self.routes[f"/nodes/a/{kind}/104/pending"] = []
            self.routes[f"/nodes/a/{kind}/104/config"] = self.conf
            self.routes[f"/nodes/a/{kind}/104/config?current=1"] = self.conf
            self.routes[f"/nodes/a/{kind}/104/migrate?target=b"] = self.check
        self.enterContext(patch("collect.api", side_effect=lambda cfg, path: self.routes[path]))

    def plan(self, **changes):
        return review({"PROTECTED": [109]}, self.spec | changes)

    def test_destination_runtime_and_ha(self):
        self.conf["hostname"] = "demo"
        runtime = self.routes["/nodes/a/lxc/104/status/current"] = dict(name="demo", status="running")
        service = self.routes["/cluster/ha/status/current"][1]
        verify_placement({}, self.live)
        for record, change in [(runtime, dict(name="reused")), (runtime, dict(status="stopped")),
                               (self.conf, dict(lock="migrate")), (self.conf, dict(digest="")),
                               (service, dict(node="b")), (service, dict(crm_state="migrate"))]:
            with patch.dict(record, change), self.assertRaises(ValueError):
                verify_placement({}, self.live)
        self.conf["name"] = "demo"
        self.routes["/nodes/a/qemu/104/status/current"] = runtime
        vm = dict(self.live, type="qemu")
        for state in ["paused", "prelaunch", None]:
            with patch.dict(runtime, qmpstatus=state), self.assertRaisesRegex(ValueError, "runtime"):
                verify_placement({}, vm)
        runtime.update(qmpstatus="stopped", status="stopped")
        verify_placement({}, dict(vm, status="stopped"))

    def test_backup_selection(self):
        self.conf.update(mp0="/private/path,mp=/data", mp1="local:data,mp=/other", unused0="local:old")
        jobs = self.routes["/cluster/backup"]
        jobs.extend([dict(id="disabled", enabled=0), dict(id="hourly", enabled=1)])
        disks = [dict(id="104:rootfs", included=1), dict(id="104:mp0", included=0, reason="/private/path")]
        guest = dict(id=104, type="lxc", children=disks)
        self.routes["/cluster/backup/hourly/included_volumes"] = dict(children=[guest])
        plan = self.plan(action="backup")
        self.assertIn("Included by schedule · rootfs", plan[3])
        self.assertIn("Excluded by schedule · mp0", plan[3])
        self.assertIn("Missing from schedule report · mp1", plan[3])
        self.assertNotIn("/private", str(plan))
        self.assertNotIn("unused0", str(plan))
        disks.reverse()
        self.assertEqual(plan, self.plan(action="backup"))
        disks[0]["included"] = 1
        self.assertNotEqual(plan, self.plan(action="backup"))
        jobs.append(dict(id="weekly", enabled=1))
        self.routes["/cluster/backup/weekly/included_volumes"] = dict(children=[guest | dict(children=disks[1:])])
        self.assertIn("disagree", str(self.plan(action="backup")[3]))
        jobs.pop()
        for changes in [dict(type="qemu"), dict(children=[]), dict(children=disks * 2),
                        dict(children=[dict(id="104:mp9", included=1)])]:
            self.routes["/cluster/backup/hourly/included_volumes"] = dict(children=[guest | changes])
            self.assertIn("unavailable", str(self.plan(action="backup")[3]))
        jobs[1]["id"] = "../bad"
        self.assertIn("unavailable", str(self.plan(action="backup")[3]))
        jobs.pop()
        self.assertIn("No enabled schedule", str(self.plan(action="backup")[3]))

    def test_backup_prelaunch(self):
        self.live.update(type="qemu", status="prelaunch")
        self.conf["lock"] = "backup"
        for action in ("migrate", "backup", "snapshot"):
            with self.assertRaisesRegex(ValueError, "backup lock"):
                self.plan(kind="qemu", state="prelaunch", action=action)
        self.conf.pop("lock")
        with self.assertRaisesRegex(ValueError, "not ready"):
            self.plan(kind="qemu", state="prelaunch")
        self.live["status"] = "stopped"
        with self.assertRaisesRegex(ValueError, "state changed"):
            self.plan(kind="qemu", state="prelaunch")

    def test_recovery(self):
        self.routes["/cluster/resources?type=node"][0]["status"] = "online"
        self.routes["/cluster/nextid"] = "105"
        self.routes["/nodes/b/storage"][0]["content"] = "rootdir"
        self.routes["/nodes/a/lxc/104/feature?feature=copy"] = dict(hasFeature=1, nodes=["b"])
        record = dict(subtype="lxc", ctime=100, content="backup", verification={"state": "ok"},
                      volid="mnemosyne:backup/ct/104/1970-01-01T00:01:40Z")
        self.routes["/nodes/b/storage/mnemosyne/content?vmid=104"] = [record]
        cfg = dict(PROTECTED=[109], MANAGED_GUESTS={"104": ["lxc", "demo"]})
        self.conf.update(hostname="demo", unprivileged=1)
        clone = dict(self.spec, action="clone")
        result = recovery(cfg, clone)
        self.assertEqual(result["required"], 4 << 30)
        self.assertEqual(result["adapters"], ["net0"])
        self.assertEqual(result["stores"], [dict(name="local", free=8 << 30, capacity="Fits")])
        with patch.dict(self.routes["/nodes/b/storage"][0], avail=123):
            self.assertEqual(recovery(cfg, clone)["stores"][0]["capacity"], "Insufficient")
        with patch.dict(self.routes["/nodes/b/storage"][0], enabled=0), self.assertRaises(ValueError):
            recovery(cfg, clone)
        with patch.dict(self.conf, unprivileged=0), self.assertRaisesRegex(ValueError, "Privileged"):
            recovery(cfg, clone)
        with patch.dict(self.conf, mp0="/private"), self.assertRaisesRegex(ValueError, "Host-specific"):
            recovery(cfg, clone)
        spec = dict(self.spec, action="restore", time=100)
        self.assertIn(record["volid"], recovery(cfg, spec)["notes"])
        self.assertIsNone(recovery(cfg, spec)["required"])
        with patch.dict(self.conf, meta="ctime=101,uid=private"):
            notes = recovery(cfg, spec)["notes"]
            self.assertIn("predates", notes[1])
            self.assertNotIn("private", str(notes))
        with patch.dict(self.conf, meta="ctime=100,rtime=200000"):
            self.assertNotIn("predates", str(recovery(cfg, spec)["notes"]))
        with patch.dict(self.routes, {"/nodes/b/storage/mnemosyne/content?vmid=104": [record, record]}), self.assertRaises(ValueError):
            recovery(cfg, spec)
        for change in [dict(subtype="qemu"), dict(ctime=99), dict(verification={"state":"failed"})]:
            with patch.dict(record, change), self.assertRaises(ValueError):
                recovery(cfg, spec)
        with self.assertRaises(ValueError):
            recovery(cfg, dict(spec, target="offline"))

    def test_migration_adapters(self):
        bridge = self.routes["/nodes/b/network"][0]
        bridge.update(bridge_vlan_aware=1, bridge_vids="2-40 52,60-90")
        self.conf.update(net0="name=eth0,bridge=vmbr0,tag=40,trunks=2;52;90", net1="bridge=vmbr0,link_down=1")
        notes = self.plan()[3]
        self.assertIn("net0 · vmbr0 · VLAN 40 · Trunks 2;52;90", notes)
        self.assertIn("net1 · vmbr0 · Untagged · Disconnected", notes)
        for change in [dict(type="eth"), dict(active=0), dict(bridge_vlan_aware=0), dict(bridge_vids="2-40"),
                       dict(bridge_vids="2-90,99-95"), dict(bridge_vids="2-4095"), dict(bridge_vids="2-90 bad")]:
            with patch.dict(bridge, change), self.assertRaisesRegex(ValueError, "net0"):
                self.plan()
        for extra in ["tag=41", "tag=0", "trunks=52;0", "trunks=2;52;53", "tag=4e1", "trunks=20;"]:
            with patch.dict(self.conf, net0="bridge=vmbr0," + extra), self.assertRaisesRegex(ValueError, "VLAN"):
                self.plan()
        self.routes["/nodes/b/network"].append(bridge)
        with self.assertRaisesRegex(ValueError, "one active"):
            self.plan()

    def test_migration_pending_and_storage(self):
        pending = self.routes["/nodes/a/lxc/104/pending"]
        pending.append(dict(key="tags", pending="a"))
        self.plan()
        for change in [dict(key="rootfs", pending="secret"), dict(key="net1", delete=1)]:
            pending.append(change)
            with self.assertRaisesRegex(ValueError, "pending " + change["key"]):
                self.plan()
            pending.pop()
        pool = self.routes["/nodes/b/storage"][0]
        for change in [dict(content="images"), dict(content=""), dict(enabled=0), dict(active=0)]:
            with patch.dict(pool, change), self.assertRaisesRegex(ValueError, "rootfs"):
                self.plan()
        self.live.update(type="qemu")
        with patch.dict(pool, content="rootdir", shared=1), self.assertRaisesRegex(ValueError, "images"):
            self.plan(kind="qemu")
        self.routes["/nodes/b/storage"].append(pool)
        with self.assertRaisesRegex(ValueError, "unavailable"):
            self.plan(kind="qemu")

    def test_destination_capacity(self):
        self.conf.update(mp0="local:second,size=512M", mp1="shared:third,size=8G")
        self.routes["/nodes/b/storage"].append(dict(storage="shared", active=1, enabled=1, content="rootdir", shared=1))
        metrics = []
        plan = review({"PROTECTED": []}, self.spec, capacity=metrics)
        self.assertEqual(metrics, [
            dict(resource="RAM", required=1024, free=3072),
            dict(resource="local", devices=["mp0", "rootfs"], shared=False, required=4608 << 20, free=8 << 30),
            dict(resource="shared", devices=["mp1"], shared=True, required=None, free=None)])
        self.routes["/nodes/b/storage"][0]["avail"] = 4608 << 20
        self.assertEqual(plan, self.plan())
        self.routes["/nodes/b/storage"][0]["avail"] -= 1
        with self.assertRaisesRegex(ValueError, "local needs"):
            self.plan()
        del self.routes["/cluster/resources?type=node"][0]["mem"]
        with self.assertRaisesRegex(ValueError, "Cannot verify destination RAM"):
            self.plan()

    def test_modes(self):
        path, args, _, notes = self.plan()
        self.assertEqual((path, args), ("/nodes/a/lxc/104/migrate", {"target": "b", "restart": 1}))
        self.assertIn("disabled", str(notes))
        self.live.update(type="qemu")
        self.check.update(allowed_nodes=["b"], local_disks=[{"cdrom": 0}])
        self.assertEqual(self.plan(kind="qemu")[1], {"target": "b", "online": 1, "with-local-disks": 1})
        self.live.update(status="stopped")
        self.check.update(running=0)
        self.assertEqual(self.plan(kind="qemu", state="stopped")[1], {"target": "b"})

    def test_migration_placement(self):
        manager, live = self.routes["/cluster/ha/status/current"]
        for key in ("maintenance-requested", "maintenance-request-queued"):
            for value in (1, None):
                with patch.dict(manager, {key: value}), self.assertRaisesRegex(ValueError, "maintenance"):
                    self.plan()
        for change in [dict(node="b"), dict(sid="vm:104"), dict(crm_state="migrate"), dict(request_state="stopped")]:
            with patch.dict(live, change), self.assertRaisesRegex(ValueError, "HA"):
                self.plan()
        self.routes["/cluster/ha/rules"] = [dict(type="node-affinity", resources="ct:101, ct:104",
                                                  strict=1, nodes="a:0,b:10,old:5", comment="secret")]
        notes = " ".join(self.plan()[3])
        for text in ("Failback off", "a:0", "missing hosts · old", "a → b", "Previous error", "No successful sync"):
            self.assertIn(text, notes)
        self.assertNotIn("secret", notes)
        replica = self.routes["/nodes/a/replication"][0]
        with patch.dict(replica, pid=22), self.assertRaisesRegex(ValueError, "Replication is running"):
            self.plan()
        with patch.dict(replica, vmtype="qemu"):
            self.assertIn("Cannot verify direction", str(self.plan()[3]))
        with patch.dict(replica, last_sync=123, fail_count=0, error=None, disable=0), patch.dict(
                self.routes["/cluster/replication"][0], disable=0):
            self.assertIn("may reverse direction", str(self.plan()[3]))

    def test_pinned_container(self):
        cpu = dict(model="fixture", sockets=2, cores=4, cpus=8)
        profile = dict(name="demo", cpus="0,2", mems="0", nodes={"a": cpu, "b": cpu})
        cfg = dict(PROTECTED=[], MIGRATION_CPUSETS={"104": profile})
        self.routes["/nodes/a/status"] = self.routes["/nodes/b/status"] = {"cpuinfo": cpu}
        pins = [["lxc.cgroup2.cpuset.cpus", "0,2"], ["lxc.cgroup2.cpuset.mems", "0"]]
        self.conf["lxc"] = pins
        with self.assertRaises(ValueError):
            self.plan()
        plan = review(cfg, self.spec)
        self.assertIn("CPU pinning", plan[3][0])
        self.assertEqual(plan[1], {"target": "b", "restart": 1})
        for change in [dict(lxc=pins + [["lxc.mount.entry", "disk"]]), dict(lxc=pins[:1]),
                       dict(lxc=[pins[0], [pins[1][0], "1"]]), dict(unused0="local:disk")]:
            with patch.dict(self.conf, change), self.assertRaises(ValueError):
                review(cfg, self.spec)
        self.routes["/nodes/b/status"] = {"cpuinfo": dict(cpu, cpus=4)}
        with self.assertRaises(ValueError):
            review(cfg, self.spec)

    def test_guards(self):
        for changed in [dict(id=109), dict(host="c"), dict(kind="qemu"), dict(name="renamed"),
                        dict(state="stopped"), dict(target="a"), dict(target="../"), dict(action="delete")]:
            with self.assertRaises(ValueError):
                self.plan(**changed)
        for conf in [dict(lock="backup"), dict(mp0="/mnt,mp=/mnt"), dict(hostpci0="dev"),
                     dict(rootfs="local:disk,size=9G"), dict(net0="bridge=other")]:
            with patch.dict(self.conf, conf), self.assertRaises(ValueError):
                self.plan()
        for value in [{"allowed-nodes": []}, {"dependent-ha-resources": ["ct:105"]}]:
            with patch.dict(self.check, value), self.assertRaises(ValueError):
                self.plan()
        self.routes["/cluster/ha/rules"] = [dict(type="node-affinity", resources="ct:104", strict=1, nodes="a")]
        with self.assertRaises(ValueError):
            self.plan()

    def test_audit_covers_every_guest_and_peer(self):
        self.routes["/cluster/resources?type=vm"].extend([
            dict(self.live, vmid=109), dict(self.live, vmid=110, node="b")])
        self.routes["/cluster/status"].append(dict(type="node", name="c", online=0))
        result = {(s["id"], s["target"]): status for s, status, _ in audit({"PROTECTED": [109]})}
        self.assertEqual(result, {(104, "b"): "PASS", (104, "c"): "BLOCKED",
                                  (109, "b"): "PROTECTED", (109, "c"): "PROTECTED",
                                  (110, "a"): "BLOCKED", (110, "c"): "BLOCKED"})

    def test_review_explains_blockers(self):
        for conf, reason in [(dict(lock="backup"), "backup lock"), (dict(dev0="/dev/net/tun"), "/dev/net/tun"),
                             (dict(lxc=[["lxc.mount.entry", "device"]]), "Custom LXC mounts"),
                             (dict(mp0="/mnt,mp=/mnt"), "host path")]:
            with patch.dict(self.conf, conf), self.assertRaisesRegex(ValueError, reason):
                self.plan()
        self.live.update(type="qemu")
        self.conf.update(serial0="socket", cpu="host")
        with self.assertRaisesRegex(ValueError, "Host CPU"):
            self.plan(kind="qemu")
        self.live.update(status="stopped")
        self.check.update(running=0)
        self.assertEqual(self.plan(kind="qemu", state="stopped")[1], {"target": "b"})
        self.conf.update(serial0="/dev/ttyS0")
        with self.assertRaisesRegex(ValueError, "serial0"):
            self.plan(kind="qemu", state="stopped")

    def test_offline_preflight(self):
        self.live.update(type="qemu")
        self.conf.update(cpu="cputype=host,flags=+aes", scsi0="local:vm-104,size=4G")
        cfg = dict(PROTECTED=[], MANAGED_GUESTS={"104": ["qemu", "demo"]})
        result = migration_check(cfg, self.live, "b")
        self.assertEqual((result["result"], result["mode"]), ("Blocked", "Shutdown required"))
        self.assertEqual([c["resource"] for c in result["capacity"]], ["RAM", "local"])
        self.assertFalse(any("Live VM" in note for note in result["notes"]))
        with self.assertRaisesRegex(ValueError, "Host CPU"):
            self.plan(kind="qemu", offline=True)
        self.routes["/nodes/b/storage"][0]["avail"] = 1
        blocked = migration_check(cfg, self.live, "b")
        self.assertNotIn("mode", blocked)
        self.assertIn("local needs", blocked["notes"][0])

    def test_privileged_mount_review(self):
        raw = [["lxc.cgroup2.devices.allow", "a"],
               ["lxc.mount.entry", "/dev/ttyUSB0 dev/ttyUSB0 none bind,optional,create=file"]]
        profile = dict(nodes=["a", "b"], name="demo", digest="one", lxc=raw)
        cfg = dict(PROTECTED=[], MANAGED_GUESTS={"104": ["lxc", "demo"]},
                   MIGRATION_PRIVILEGED={"104": profile})
        self.conf.update(lxc=raw)
        plan = review(cfg, self.spec)
        self.assertEqual(plan[1], {"target": "b", "restart": 1})
        self.assertIn("Privileged", plan[3][0])
        self.assertIn("NFS", plan[3][1])
        for changes in [dict(unprivileged=1), dict(digest="changed"), dict(lxc=raw[:-1]),
                        dict(lxc=raw + [["lxc.mount.entry", "other"]]), dict(dev0="/dev/random")]:
            with patch.dict(self.conf, changes), self.assertRaises(ValueError):
                review(cfg, self.spec)
        for changes in [dict(nodes=["a", "c"]), dict(nodes=["b", "c"]), dict(name="other")]:
            with patch.dict(profile, changes), self.assertRaises(ValueError):
                review(cfg, self.spec)
        with self.assertRaises(ValueError):
            review(cfg | {"MANAGED_GUESTS": {}}, self.spec)
        del self.conf["lxc"]
        with self.assertRaises(ValueError):
            review(cfg, self.spec)

    def test_exact_tun_router(self):
        raw = [["lxc.cgroup2.devices.allow", "c 10:200 rwm"],
               ["lxc.mount.entry", "/dev/net/tun dev/net/tun none bind,create=file"]]
        profile = dict(nodes=["a", "b"], name="demo", digest="one", lxc=raw)
        cfg = dict(PROTECTED=[], ACCESS_SERVICES=[104], MANAGED_GUESTS={"104": ["lxc", "demo"]},
                   MIGRATION_ROUTER={"104": profile})
        self.conf.update(unprivileged=1, lxc=raw)
        plan = review(cfg, self.spec)
        self.assertEqual(plan[1], {"target": "b", "restart": 1})
        self.assertIn("interrupts Tailscale", plan[3][0])
        for changes in [dict(unprivileged=0), dict(digest="changed"), dict(lxc=raw[::-1]),
                        dict(lxc=raw + [["lxc.mount.entry", "other"]]), dict(dev0="/dev/net/tun")]:
            with patch.dict(self.conf, changes), self.assertRaises(ValueError):
                review(cfg, self.spec)
        for changes in [dict(nodes=["a", "c"]), dict(name="other"), dict(lxc=[])]:
            with patch.dict(profile, changes), self.assertRaises(ValueError):
                review(cfg, self.spec)
        with self.assertRaises(ValueError):
            review(cfg | {"ACCESS_SERVICES": []}, self.spec)
        del self.conf["lxc"]
        with self.assertRaises(ValueError):
            review(cfg, self.spec)

    def test_verified_devices(self):
        profile = dict(name="demo", nodes=["a", "b"], devices={"dev0": "/dev/net/tun"})
        cfg = dict(PROTECTED=[], MIGRATION_DEVICES={"104": profile})
        self.conf.update(unprivileged=1, dev0="/dev/net/tun")
        self.assertIn("/dev/net/tun", review(cfg, self.spec)[3][0])
        for diff in [dict(dev1="/dev/other"), dict(dev0="/dev/random"), dict(unprivileged=0),
                     dict(mp0="/mnt,mp=/mnt"), dict(lxc=[["lxc.cap.drop", ""]])]:
            with patch.dict(self.conf, diff), self.assertRaises(ValueError):
                review(cfg, self.spec)
        del self.conf["dev0"]
        self.conf["mp0"] = "/src,mp=/dst,ro=1,shared=1,replicate=0"
        profile["devices"] = {"mp0": self.conf["mp0"]}
        self.assertIn("NFS", review(cfg, self.spec)[3][0])
        for diff in [dict(name="renamed"), dict(nodes=["a", "c"])]:
            with patch.dict(profile, diff), self.assertRaises(ValueError):
                review(cfg, self.spec)
        for flag in ("ro=1", "shared=1", "replicate=0"):
            with patch.dict(self.conf, mp0=self.conf["mp0"].replace(flag, "")), self.assertRaises(ValueError):
                review(cfg, self.spec)

    def test_snapshot_current_attachments(self):
        base = "/nodes/a/lxc/104"
        self.routes[base + "/config"] = dict(self.conf, rootfs="future:disk")
        self.conf.update(rootfs="local:disk,size=4G,backup=0", mp0="/secret,mp=/data",
                         mp1="local:disk,size=secret", unused0="local:secret",
                         lxc=[["lxc.mount.entry", "/secret"]])
        self.routes[base + "/snapshot"].append(dict(name="current", parent="old"))
        self.routes[base + "/pending"].append(dict(key="rootfs", pending="secret"))
        notes = self.plan(action="snapshot", snapshot="new")[3]
        self.assertIn("Current parent · old", notes)
        self.assertIn("rootfs · Attached on local · 4G", notes)
        for label in ["mp0 · External", "Custom container", "Pending changes", "unused0 · Unused disk"]:
            self.assertIn(label, str(notes))
        for private in ["secret", "future"]:
            self.assertNotIn(private, str(notes))

    def test_snapshot_memory_is_explicit_and_rechecked(self):
        cfg = {"PROTECTED": [], "MANAGED_GUESTS": {"104": ["qemu", "demo"]}}
        self.live["type"] = "qemu"
        base = "/nodes/a/qemu/104"
        self.routes[base + "/feature?feature=snapshot"] = {"hasFeature": 1}
        self.routes[base + "/snapshot"] = []
        runtime = self.routes[base + "/status/current"] = dict(name="demo", qmpstatus="running")
        store = dict(storage="local", content="images", active=1, avail=4 << 30)
        self.routes["/nodes/a/storage"] = [store]
        self.conf.update(memory="1024", scsi0="local:disk,size=4G")
        self.conf["ide2"] = "images:iso/private.iso,media=cdrom"
        spec = dict(self.spec, kind="qemu", action="snapshot", snapshot="example", vmstate=1)
        preview = review(cfg, spec)
        self.assertEqual(preview[1], {"snapname": "example"})
        self.assertIn("ide2 · CD-ROM", str(preview[3]))
        self.assertNotIn("private.iso", str(preview))
        for invalid in [1, "true", None]:
            with self.assertRaises(ValueError):
                review(cfg, dict(spec, memory=invalid))
        spec["memory"] = True
        self.assertEqual(review(cfg, spec)[1], {"snapname": "example", "vmstate": 1})
        for obj, changes in [(runtime, dict(qmpstatus="paused")), (store, dict(avail=100)),
                             (store, dict(active=0)), (self.conf, dict(efidisk0="different:vol"))]:
            with patch.dict(obj, changes), self.assertRaises(ValueError):
                review(cfg, spec)
        self.live.update(status="stopped")
        with self.assertRaises(ValueError):
            review(cfg, dict(spec, state="stopped"))

    def test_power_boundary(self):
        cfg = dict(PROTECTED=[], MANAGED_GUESTS={"104": ["lxc", "demo"]})
        spec = dict(self.spec, action="shutdown")
        with self.assertRaisesRegex(ValueError, "permission"):
            review(cfg, spec)
        self.routes["/access/permissions"]["/vms/104"]["VM.PowerMgmt"] = 0
        self.routes["/nodes/a/lxc/104/pending"] = [dict(pending="secret"), dict(delete=1)]
        for change in [dict(id=2), dict(host="wrong"), dict(kind="qemu"), dict(state="stopped"),
                       dict(action="delete"), dict(action="start"), dict(name="other")]:
            with self.assertRaises(ValueError):
                review(cfg, spec | change)
        with self.assertRaises(ValueError):
            review(cfg | {"PROTECTED": [104]}, spec)
        with patch.dict(self.conf, lock="backup"), self.assertRaisesRegex(ValueError, "backup lock"):
            review(cfg, spec)
        for action in ("shutdown", "reboot", "start"):
            if action == "start":
                self.live["status"] = spec["state"] = "stopped"
            plan = review(cfg, dict(spec, action=action, forceStop=True))
            self.assertEqual(plan[:3], ("/nodes/a/lxc/104/status/" + action, {}, "one"))
            self.assertIn("changes: 2", str(plan[3]))
            self.assertIn("HA manages", str(plan[3]))
            self.assertNotIn("secret", str(plan))

    def test_vm_power(self):
        cfg = {"PROTECTED": [], "MANAGED_GUESTS": {"104": ["qemu", "demo"]}}
        self.live["type"] = "qemu"
        self.routes["/access/permissions"]["/vms/104"]["VM.PowerMgmt"] = 0
        status = self.routes["/nodes/a/qemu/104/status/current"] = dict(name="demo", qmpstatus="running")
        def run(action):
            return review(cfg, dict(self.spec, kind="qemu", action=action, todisk=1))[:2]
        self.assertEqual(run("reboot"), ("/nodes/a/qemu/104/status/reboot", {}))
        with patch.dict(status, qmpstatus="paused"), self.assertRaisesRegex(ValueError, "paused"):
            run("shutdown")
        for action, endpoint in (("pause", "suspend"), ("reset", "reset"), ("resume", "resume")):
            status["qmpstatus"] = "paused" if action == "resume" else "running"
            self.assertEqual(run(action), ("/nodes/a/qemu/104/status/" + endpoint, {}))
        with self.assertRaises(ValueError):
            run("pause")
        self.routes["/cluster/ha/resources"] = [dict(sid="vm:104")]
        with self.assertRaises(ValueError):
            run("resume")
        cfg["MANAGED_GUESTS"].clear()
        with self.assertRaises(ValueError):
            run("resume")

    def test_stop_and_snapshot_deletion(self):
        cfg = dict(PROTECTED=[], MANAGED_GUESTS={"104": ["lxc", "demo"]})
        stop = dict(self.spec, action="stop", skiplock=1)
        delete = dict(self.spec, action="delete-snapshot", snapshot="old", force=1)
        with self.assertRaises(ValueError):
            review(cfg, stop)
        self.routes["/access/permissions"]["/vms/104"]["VM.PowerMgmt"] = 1
        self.assertEqual(review(cfg, stop)[:2], ("/nodes/a/lxc/104/status/stop", {}))
        snap = self.routes["/nodes/a/lxc/104/snapshot"][0]
        snap["snaptime"] = 100
        points = self.routes["/nodes/a/lxc/104/snapshot"]
        points.append(dict(name="current", parent="old"))
        saved = self.routes["/nodes/a/lxc/104/snapshot/old/config"] = dict(snaptime=100)
        plan = review(cfg, delete)
        self.assertIn("last named", str(plan[3]))
        self.assertIn("immediate parent", str(plan[3]))
        for extra in [dict(name="old"), dict(name="bad", parent="bad"), dict(name="busy", snapstate="delete"),
                      dict(name="missing", parent="gone")]:
            points.append(extra)
            with self.assertRaises(ValueError):
                review(cfg, delete)
            points.pop()
        points.append(dict(name="branch", parent="old", snaptime=101))
        self.assertIn("Direct child snapshots · branch", review(cfg, delete)[3])
        points.pop()
        with self.assertRaises(ValueError):
            review(cfg, delete | {"created": 99})
        with patch.dict(saved, snaptime=99), self.assertRaises(ValueError):
            review(cfg, delete)
        self.assertEqual(plan[:2], ("/nodes/a/lxc/104/snapshot/old", {}))
        snap["snaptime"] += 1
        saved["snaptime"] += 1
        self.assertNotEqual(plan, review(cfg, delete))
        for bad in ["current", "pending", "vzdump", "gone", "../old", "old?force=1", "old/"]:
            with self.assertRaises(ValueError):
                review(cfg, dict(delete, snapshot=bad))
        for action in (stop, delete):
            for change in [dict(PROTECTED=[104]), dict(MANAGED_GUESTS={}),
                           dict(MANAGED_GUESTS={"104": ["lxc", "renamed"]})]:
                with self.assertRaises(ValueError):
                    review(cfg | change, action)
        self.live["status"] = "stopped"
        with self.assertRaises(ValueError):
            review(cfg, dict(stop, state="stopped"))

    def test_creation_only(self):
        for name in ["old", "current", "vzdump", "pending", "../bad", "x&delete", ""]:
            with self.assertRaises(ValueError):
                self.plan(action="snapshot", snapshot=name)
        self.assertEqual(self.plan(action="snapshot", snapshot="pre-change")[1], {"snapname": "pre-change"})
        self.assertEqual(self.plan(action="backup", storage="other", remove=1)[:2],
                         ("/nodes/a/vzdump", dict(vmid=104, storage="mnemosyne", mode="snapshot", remove=0)))
        self.routes["/access/permissions"].clear()
        with self.assertRaises(ValueError):
            self.plan(action="backup")


if __name__ == "__main__":
    unittest.main()
