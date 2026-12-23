"""Offline worker policy tests. Never invoke the real provisioner."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import runner as r
import slot_access
import collect


class Policy(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(r, "STATE", Path(tmp.name)))
        self.enterContext(patch.object(r, "SOCKET", Path(tmp.name) / "control"))
        self.enterContext(patch.object(collect, "RUNNER_GUESTS", Path(tmp.name) / "managed.json"))
        r.HISTORY = Path(tmp.name) / "jobs.json"
        r.cfg = dict(dashboard_token_id="dash@pve!ui", slots={"100": "192.0.2.1/24"}, targets={"librespeed": {}}, node="test", gateway="192.0.2.254")
        r.jobs = []
        self.spec = dict(tool="terraform", kind="vm", slot="100", name="nc-test",
                         cores=2, disk=32, memory=2048, key="")

    @patch("slot_access.subprocess.run")
    @patch("slot_access.subprocess.check_output")
    def test_slot_grant(self, read, run):
        token = "dash@pve!ui"
        def pair(slot, name, role):
            return [dict(type=kind, ugid=value, roleid=role, path="/vms/" + slot) for kind, value in
                    (("user", name.split("!")[0]), ("token", name))]
        role = "NashCloudPower"
        roles = [dict(roleid=role, privs="VM.Audit,VM.Backup,VM.Console,VM.Migrate,VM.PowerMgmt,VM.Snapshot")]
        base = pair("110", token, role)
        reserved = base + pair("111", "runner@pve!create", "TerraformGuest")
        read.side_effect = map(json.dumps, [[dict(vmid=111)], [], roles, base, [], roles, reserved])
        for grant in (True, True, False):
            with self.assertRaises(SystemExit):
                slot_access.prepare("111", token, grant)
        run.assert_not_called()
        read.side_effect = map(json.dumps, [[], roles, reserved, reserved + pair("111", token, role)])
        slot_access.prepare("111", token, True)
        run.assert_called_once_with(["pveum", "acl", "modify", "/vms/111", "--users", "dash@pve",
                                    "--tokens", token, "--roles", role, "--propagate", "0"],
                                    check=True, capture_output=True)

    @patch("runner.time.sleep")
    def test_enroll_requires_created_identity(self, sleep):
        work = r.STATE / "100/terraform/proxmox"
        work.mkdir(parents=True)
        (work / "claimed").touch()
        (work / "terraform.tfstate").touch()
        guest = dict(id=100, kind="lxc", name="nc-app", node="test")
        row = dict(vmid=100, type="lxc", name="nc-app", node="test")
        with patch.object(r, "dashboard_access"), patch.object(r, "inventory") as fetch:
            for records in ([], [row, row], [dict(row, node="wrong")], [dict(row, lock="create")]):
                fetch.return_value = records
                with self.assertRaises(r.Refused):
                    r.enroll(guest, "test", work)
                self.assertFalse((work / "dashboard.json").exists())
            fetch.side_effect = [[], [row]]
            r.enroll(guest, "test", work)
            self.assertTrue(collect.managed(dict(PROTECTED=[], RUNNER_ENROLLMENT=True), row))
        with self.assertRaises(r.Refused):
            r.launch_checks(dict(guest, name="nc-controller"), "test", print)

    @patch("runner.time.monotonic")
    def test_watcher_poll(self, now):
        self.enterContext(patch.object(r, "watchers", {}))
        admin = "SSH administrator"
        poll = dict(action="poll", scope="guests")
        with self.assertRaises(r.Refused):
            r.dispatch(poll)
        for body in [dict(poll, scope="guest-copy"), dict(poll, id="x")]:
            with self.assertRaises(r.Refused):
                r.dispatch(body, admin)
        self.assertEqual(json.loads(r.dispatch({}, admin))["watchers"], [])
        now.return_value = 10
        self.assertEqual(json.loads(r.dispatch(poll, admin))["watchers"], ["guests"])
        now.return_value = 35
        self.assertEqual(json.loads(r.dispatch(dict(poll, scope="all"), admin))["watchers"], ["guests", "all"])
        now.return_value = 40
        self.assertEqual(json.loads(r.dispatch({}))["watchers"], ["all"])
        now.return_value = 65
        self.assertEqual(json.loads(r.dispatch({}))["watchers"], [])
        self.assertFalse(r.HISTORY.exists())

    def test_resize_scope_and_retries(self):
        self.enterContext(patch.object(r, "catalog", {"guest-edit": "terraform"}))
        flag = r.STATE / "active"
        self.enterContext(patch.object(r, "RESIZE_ENABLED", flag))
        self.enterContext(patch.object(r, "watchers", {}))
        spec = dict(tool="terraform", workflow="guest-edit", id=120, host="node", name="app",
                    kind="lxc", field="disk", value=16)
        preview = dict(action="preview", spec=spec)
        job = json.loads(r.dispatch(preview))["jobs"][0]
        poll = dict(action="poll", scope="resize")
        self.assertFalse(json.loads(r.dispatch(poll, "resize"))["jobs"])
        flag.touch()
        self.assertEqual(json.loads(r.dispatch(poll, "resize"))["jobs"], [job])
        claim = dict(action="claim", id=job["id"], phase="queued")
        for body in ({}, preview, dict(action="apply", id=job["id"]), dict(action="publish", workflows={})):
            with self.assertRaises(r.Refused):
                r.dispatch(body, "resize")
        with self.assertRaises(r.Refused):
            r.dispatch(claim, "SSH administrator")
        r.dispatch(claim, "resize")
        r.dispatch(dict(action="progress", id=job["id"], phase="checking", step="Generating Terraform plan"), "resize")
        for phase in r.ACTIVE:
            r.jobs[0]["status"] = phase
            before = json.dumps(r.jobs)
            self.assertEqual(json.loads(r.dispatch(preview, "SSH administrator"))["jobs"][0]["id"], job["id"])
            self.assertEqual(json.dumps(r.jobs), before)
            for value in (True, 17):
                with self.assertRaises(r.Refused):
                    r.dispatch(dict(preview, spec=dict(spec, value=value)))
        r.jobs[0]["spec"]["field"] = "onboot"
        self.assertFalse(json.loads(r.dispatch(poll, "resize"))["jobs"])
        with self.assertRaises(r.Refused):
            r.dispatch(claim, "resize")

    def test_slot_inventory(self):
        r.cfg.update(storage="local", vlan=40, endpoint="secret", provision="secret")
        data = json.loads(r.dispatch({}))
        self.assertEqual(data["occupied"], [])
        self.assertEqual(data["placement"], dict(storage="local", vlan=40))
        work = r.STATE / "100/terraform/proxmox"
        work.mkdir(parents=True)
        for filename in ("claimed", "terraform.tfstate"):
            with self.subTest(filename):
                (work / filename).write_text("secret")
                data = json.loads(r.dispatch({}))
                self.assertNotIn("secret", str(data))
                self.assertEqual(data["occupied"], ["100"])
                with self.assertRaisesRegex(r.Refused, "occupied"):
                    r.dispatch(dict(action="preview", spec=self.spec))
                self.assertFalse(r.jobs)
                (work / filename).unlink()

    def test_limits(self):
        r.validate(self.spec, r.cfg)
        for field, value in [("slot", "101"), ("cores", True), ("name", "nc-../"), ("disk", 16),
                             ("kind", "lxc"), ("extra", "-destroy")]:
            with self.assertRaises(r.Refused):
                r.validate(dict(self.spec, **{field: value}), r.cfg)
        with self.assertRaises(r.Refused):
            r.validate(dict(tool="ansible", target="librespeed", tag="--diff"), r.cfg)

    def test_private_apps_use_worker_inventory(self):
        for target in ("shlink", "spot_dashboard"):
            spec = dict(tool="ansible", target=target, tag="services")
            with self.assertRaises(r.Refused):
                r.validate(spec, r.cfg)
            r.cfg["targets"][target] = {}
            r.validate(spec, r.cfg)
            r.validate(dict(spec, tag="all"), r.cfg)
            with self.assertRaises(r.Refused):
                r.validate(dict(spec, extra_vars="/tmp/input"), r.cfg)

    def test_create_only(self):
        change = dict(actions=["create"], after={"vm_id": 100})
        resource = dict(mode="managed", address="proxmox_virtual_environment_vm.guest[0]", change=change)
        plan = dict(resource_changes=[resource], applyable=True)
        r.review(plan, self.spec)
        for actions in [["update"], ["delete", "create"], ["delete"]]:
            change["actions"] = actions
            with self.assertRaises(r.Refused):
                r.review(plan, self.spec)

    @patch.object(r.requests, "get")
    @patch.object(r.subprocess, "run")
    def test_saved_apply(self, run, get):
        root = r.HISTORY.parent
        work = root / "100/terraform/proxmox"
        work.mkdir(parents=True)
        plan = work / "saved.tfplan"
        (root / "provision").write_text("test-only")
        r.cfg.update(endpoint="https://example.invalid/", storage="local", vm="media:iso/test.iso",
                     bridge="vmbr0", vlan=40, dns="192.0.2.2")
        guest = {k: v for k, v in self.spec.items() if k not in ("tool", "slot")}
        guest.update(id=100, address=r.cfg["slots"]["100"], media=r.cfg["vm"],
                     **{k: r.cfg[k] for k in ("node", "storage", "bridge", "vlan", "gateway", "dns")})
        (work / "terraform.tfvars.json").write_text(json.dumps({"guest": guest}))
        cluster = dict(type="cluster", quorate=1)
        host = dict(node="test", status="online", mem=0, maxmem=2048 << 20)
        store = dict(storage="local", enabled=1, active=1, content="images", avail=33 << 30)
        source = dict(storage="media", enabled=1, active=1, content="iso")
        image = dict(volid=guest["media"], size=123, content="iso")
        bridge = dict(iface="vmbr0", type="bridge", active=1, bridge_vlan_aware=1, bridge_vids="2,40-45")
        other = dict(vmid=101, name="other")
        grants = [dict(path="/vms/100", roleid="NashCloudPower", type=kind, ugid=name)
                  for kind, name in (("user", "dash@pve"), ("token", "dash@pve!ui"))]
        rows = {"access/acl": grants, "cluster/status": [cluster], "cluster/resources?type=vm": [other],
                "cluster/resources?type=node": [host], "nodes/test/storage": [store, source],
                "nodes/test/storage/media/content?content=iso": [image], "nodes/test/network": [bridge]}

        def read(url, **kwargs):
            response = Mock(status_code=200)
            response.json.return_value = {"data": rows[url.split("api2/json/")[1]]}
            return response

        get.side_effect = read
        job = dict(events=[], spec=self.spec, digest=hashlib.sha256(b"approved").hexdigest())
        run.return_value.returncode = 0
        with patch.object(r, "STATE", root), patch.object(r, "creds", root, create=True):
            plan.write_bytes(b"changed")
            with self.assertRaises(r.Refused):
                r.terraform(job, True)
            plan.write_bytes(b"approved")
            for row, change in [(other, dict(vmid=100)), (other, dict(name="nc-test")),
                                (cluster, dict(quorate=0)), (host, dict(status="offline")),
                                (host, dict(mem=1)), (store, dict(avail=32 << 30)),
                                (store, dict(content="rootdir")), (source, dict(active=0)),
                                (image, dict(size=0)), (image, dict(volid="media:iso/other.iso")),
                                (bridge, dict(bridge_vids="40 50-20")), (bridge, dict(bridge_vids="1-39")),
                                (bridge, dict(bridge_vlan_aware=0)), (r.cfg, dict(vlan=41))]:
                with self.subTest(change=change), patch.dict(row, change):
                    with self.assertRaises(r.Refused):
                        r.terraform(job, True)
                    self.assertFalse((work / "claimed").exists())
            with patch.dict(rows, {"nodes/test/network": []}), self.assertRaises(r.Refused):
                r.terraform(job, False)
            with patch.dict(rows, {"access/acl": grants[:1]}), self.assertRaises(r.Refused):
                r.terraform(job, True)
            run.assert_not_called()
            self.assertFalse(collect.RUNNER_GUESTS.exists())
            store.update(content="rootdir", avail=32 << 30)
            source.update(content="vztmpl")
            image.update(content="vztmpl", volid="media:vztmpl/test.tar")
            rows["nodes/test/storage/media/content?content=vztmpl"] = [image]
            r.launch_checks(dict(guest, kind="lxc", media=image["volid"]), "test", job["events"].append)
            store.update(content="images", avail=33 << 30)
            source.update(content="iso")
            image.update(content="iso", volid=guest["media"])
            vm = dict(vmid=100, name="nc-test", node="test", type="qemu")
            def create(*args, **kwargs):
                rows["cluster/resources?type=vm"].append(vm)
                (work / "terraform.tfstate").touch()
                return Mock(returncode=0)
            run.side_effect = create
            r.terraform(job, True)
            policy = dict(MANAGED_GUESTS={}, PROTECTED=[], RUNNER_ENROLLMENT=True)
            self.assertTrue(collect.managed(policy, vm))
            self.assertFalse(collect.managed(policy, dict(vm, type="lxc")))
            self.assertFalse(collect.managed(policy, dict(vm, name="renamed")))
            self.assertFalse(collect.managed(policy, dict(vm, template=1)))
            self.assertFalse(collect.managed(dict(policy, PROTECTED=[100]), vm))
            self.assertFalse(collect.managed(dict(policy, RUNNER_ENROLLMENT=False), vm))
            collect.RUNNER_GUESTS.unlink()
            r.publish_guests()
            self.assertTrue(collect.managed(policy, vm))
            self.assertEqual(run.call_args.args[0][1:], ["apply", "-input=false", "-no-color", "saved.tfplan"])
            self.assertTrue((work / "claimed").exists())
            with self.assertRaises(r.Refused):
                r.terraform(job, True)
            run.assert_called_once()

    @patch.object(r.threading.Thread, "start")
    def test_approval(self, start):
        preview = dict(action="preview", spec=self.spec)
        job = json.loads(r.dispatch(preview, "SSH administrator"))["jobs"][0]
        self.assertEqual(job["actor"], "SSH administrator")
        self.assertNotIn("key", job["spec"])
        approve = dict(action="apply", id=job["id"])
        for payload in [approve, preview]:
            with self.assertRaises(r.Refused):
                r.dispatch(payload)
        r.event(r.jobs[0], "ok", "review")
        for payload in [dict(approve, id="other"), dict(approve, spec=self.spec)]:
            with self.assertRaises(r.Refused):
                r.dispatch(payload)
        r.dispatch(approve)
        self.assertIn("Approved by Pocket ID owner", r.jobs[0]["events"])
        self.assertEqual(start.call_count, 2)
        with self.assertRaises(r.Refused):
            r.dispatch(approve)
        r.jobs[0].update(status="review", updated=1)
        with self.assertRaises(r.Refused):
            r.dispatch(approve)


if __name__ == "__main__":
    unittest.main()
