import json
from pathlib import Path
import tempfile
import unittest
import os
from unittest.mock import patch

import guest_edit as module

from guest_edit import Blocked, config_change, inspect_plan
from runner import Refused, validate_edit


class GuestEdit(unittest.TestCase):
    def setUp(self):
        self.spec = dict(tool="terraform", workflow="guest-edit", kind="lxc", id=115,
                         name="example", host="node", field="disk", value=33)
        self.address = "proxmox_virtual_environment_container.guest_115"
        self.before = dict(id="115", node_name="node", disk=[{"size": 32}])
        self.after = dict(self.before, disk=[{"size": 33}])
        self.change = dict(before=self.before, after=self.after, actions=["update"])
        self.entry = dict(address=self.address, mode="managed", change=self.change)
        self.plan = dict(resource_changes=[self.entry], applyable=True)

    @patch.object(module, "api")
    def test_disk_permissions(self, api):
        vm = {"/vms/115": {"VM.Config.Disk": 0}}
        store = {"/storage/fast": {"Datastore.AllocateSpace": 0}}
        api.side_effect = [vm]
        with self.assertRaisesRegex(Blocked, "VM.Config.Options on /vms/115"):
            module.check_disk_permissions({}, self.spec, "fast")
        api.side_effect = [vm, store]
        module.check_disk_permissions({}, dict(self.spec, kind="qemu"), "fast")
        vm["/vms/115"]["VM.Config.Options"] = 0
        api.side_effect = [vm, {}]
        with self.assertRaisesRegex(Blocked, "Datastore.AllocateSpace"):
            module.check_disk_permissions({}, self.spec, "fast")
        api.side_effect = [vm, store]
        module.check_disk_permissions({}, self.spec, "fast")

    def test_safe_permission_error(self):
        message = module.denied_permission("private data Permission check failed (/vms/115, VM.Config.Options) more")
        self.assertIn("VM.Config.Options on /vms/115", message)
        self.assertNotIn("private", message)
        self.assertIsNone(module.denied_permission("Permission check failed (/vms/115, unknown)"))

    @patch.dict(os.environ, NASH_RESIZE_ROOT="test")
    @patch.object(module, "dashboard_config", return_value={})
    @patch.object(module, "live_guest", return_value={"status": "running"})
    @patch.object(module, "api")
    def test_cpu_and_memory_denied(self, api, guest, cfg):
        for field, privilege in (("cores", "VM.Config.CPU"), ("memory", "VM.Config.Memory")):
            api.side_effect = [{"digest": "ok"}, [], {}]
            with self.assertRaisesRegex(Blocked, privilege):
                module.verify_live(dict(self.spec, field=field))

    @patch.dict(os.environ, NASH_RESIZE_ROOT="test")
    @patch.object(module, "dashboard_config", return_value={})
    @patch.object(module, "live_guest")
    @patch.object(module, "api")
    def test_partial_resize(self, api, guest, cfg):
        with tempfile.TemporaryDirectory() as tmp, patch.object(module, "TF", Path(tmp) / "config"):
            attrs = dict(self.before, disk=[{"size": 33}])
            row = dict(type="proxmox_virtual_environment_container", mode="managed", instances=[dict(attributes=attrs)])
            Path(tmp, "terraform.tfstate").write_text(json.dumps(dict(resources=[row])))
            api.side_effect = [[], {"rootfs": "pool:vol,size=32G"}]
            with self.assertRaisesRegex(Blocked, "Proxmox 32 · Terraform 33"):
                module.verify_result(self.spec)
            api.side_effect = [[{"key": "rootfs", "pending": "volume=pool:vol"}], {"rootfs": "pool:vol,size=33G"}]
            self.assertIn("pending", module.verify_result(self.spec)[1])
            self.assertEqual(module.disk_size("pool:vol,size=1T"), 1024)

    @patch.dict(os.environ, NASH_RESIZE_ROOT="test", NASH_GUEST_APPLY="1")
    def test_recovery_hold_and_missing_review(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(module, "TF", Path(tmp) / "config"):
            (module.TF / "artifacts").mkdir(parents=True)
            job = module.TF / "artifacts"
            self.assertIn("Saved review unavailable", module.edit(self.spec, job, True)[1][0])
            Path(tmp, "pending.cms").touch()
            self.assertIn("Unconfirmed PBS", module.edit(self.spec, job, False)[1][0])

    def test_single_tag(self):
        spec = self.spec | dict(field="tag-add", value="web-1")
        validate_edit(spec)
        for value in (None, 1, ["one"], "192.0.2.4", "12", "${var.secret}", "abc;more", "X", "a" * 65):
            with self.assertRaises(Refused):
                validate_edit(spec | dict(value=value))
        self.before["tags"] = ["192.0.2.4", "existing"]
        self.after = dict(self.before, tags=self.before["tags"] + ["web-1"])
        self.change["after"] = self.after
        self.assertEqual(inspect_plan(self.plan, spec, self.address), self.before["tags"])
        for extra in (dict(tags=["existing", "web-1"]), dict(tags=["192.0.2.4", "web-1"]),
                      dict(started=True), dict(tags=["existing", "other", "web-1"])):
            self.change["after"] = self.after | extra
            with self.assertRaises(Blocked):
                inspect_plan(self.plan, spec, self.address)
        self.change.update(before=self.after, after=self.before)
        self.assertEqual(inspect_plan(self.plan, spec | dict(field="tag-remove"), self.address), self.after["tags"])

    def test_tag_lifecycle(self):
        spec = self.spec | dict(field="tag-add", value="web")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "guests.local.tf"
            source = ('resource "proxmox_virtual_environment_container" "guest_115" {\n'
                      '  tags = ["192.0.2.1", "demo"]\n  lifecycle {\n'
                      '    ignore_changes = [tags, node_name, started]\n  }\n}\n')
            path.write_text(source + source.replace("guest_115", "guest_116"))
            live = ["192.0.2.2", "demo"]
            durable = config_change(root, spec)[2]
            staged = config_change(root, spec, live)[2]
            self.assertEqual(durable, path.read_text().replace('"demo"]', '"demo", "web"]', 1))
            self.assertEqual(staged, durable.replace("192.0.2.1", "192.0.2.2", 1).replace("[tags, ", "[", 1))
            with self.assertRaises(Blocked):
                config_change(root, spec, ["unrelated"])
            path.write_text(source.replace('"demo"', "var.demo"))
            with self.assertRaises(Blocked):
                config_change(root, spec, live)
            vm = "proxmox_virtual_environment_vm"
            resource = dict(vm_id=115, tags=["demo"], lifecycle={"ignore_changes": ["tags"], "prevent_destroy": True})
            file = root / "application-demo.local.tf.json"
            file.write_text(json.dumps({"resource": {vm: {"app": resource}}}))
            staged = config_change(root, spec | dict(kind="qemu"), live)[2]
            updated = json.loads(staged)["resource"][vm]["app"]
            self.assertEqual(updated["tags"], live + ["web"])
            self.assertEqual(updated["lifecycle"], dict(ignore_changes=[], prevent_destroy=True))
            self.assertEqual(json.loads(file.read_text())["resource"][vm]["app"], resource)

    def test_module_tag_sources(self):
        for module_name, name, label in [("pilot", "terraform-pilot", "pilot"),
                                          ("mc_router", "mc-router", "minecraft"),
                                          ("iso_installations", "example", "iso-install")]:
            with self.subTest(module=module_name), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                vm = module_name == "iso_installations"
                file = "iso-install" if vm else module_name.replace("_", "-")
                path = root / (file + ".auto.tfvars.json")
                guest = dict(vm_id=115, other=True)
                original = {module_name: {name: guest} if vm else guest}
                path.write_text(json.dumps(original))
                spec = self.spec | dict(kind="qemu" if vm else "lxc", name=name, field="tag-add", value="web")
                live = ["192.0.2.1", label, "terraform"]
                for current in (None, live):
                    _, _, text = config_change(root, spec, current)
                    result = json.loads(text)[module_name]
                    target = result[name] if vm else result
                    self.assertEqual(target, guest | dict(runtime_tags=sorted((current or live[1:]) + ["web"])))
                with self.assertRaises(Blocked):
                    config_change(root, spec, ["unexpected"])
                self.assertEqual(original, json.loads(path.read_text()))
                guest["runtime_tags"] = ["web"]
                path.write_text(json.dumps(original))
                text = config_change(root, spec | dict(field="tag-remove"), ["web"])[2]
                self.assertIn('"runtime_tags": []', text)

    def test_tag_override_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "media_override.tf"
            source = ('resource "proxmox_virtual_environment_container" "pilot" {\n  lifecycle {\n'
                      '    prevent_destroy = true\n    ignore_changes = [tags, operating_system[0].template_file_id]\n  }\n}\n')
            other = source.replace("pilot", "other")
            path.write_text(source + other)
            module.stage_tag_rules(root, "proxmox_virtual_environment_container.pilot[0]")
            self.assertEqual(path.read_text(), source.replace("[tags, ", "[") + other)
            path.write_text(source.replace("tags, ", "tags, network_interface, "))
            with self.assertRaises(Blocked):
                module.stage_tag_rules(root, "proxmox_virtual_environment_container.pilot[0]")

    def test_shared_installer_lifecycle_refused(self):
        address = 'proxmox_virtual_environment_vm.iso_installation["example"]'
        self.entry["address"] = address
        self.change.update(before=dict(self.before, tags=[]), after=dict(self.before, tags=["web"]))
        other = dict(address=address.replace("example", "other"), mode="managed", change=dict(actions=["no-op"]))
        self.plan["resource_changes"].append(other)
        with self.assertRaisesRegex(Blocked, "multiple guests"):
            inspect_plan(self.plan, self.spec | dict(kind="qemu", field="tag-add", value="web"), address)

    def test_tag_apply_restores_ignore(self):
        spec = self.spec | dict(field="tag-add", value="web")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            job = root / "artifacts/review"
            job.mkdir(parents=True)
            path = root / "guests.local.tf"
            source = ('resource "proxmox_virtual_environment_container" "guest_115" {\n'
                      '  tags = ["demo"]\n  lifecycle {\n    ignore_changes = [tags]\n  }\n}\n')
            path.write_text(source)
            live = ["192.0.2.2", "demo"]
            self.change.update(before=dict(self.before, tags=live), after=dict(self.before, tags=live + ["web"]))
            def execute(args, cwd, directory, label, env):
                self.assertIn("ignore_changes = []", (cwd / path.name).read_text())
                self.assertIn("192.0.2.2", (cwd / path.name).read_text())
                if label == "plan":
                    (directory / "review.tfplan").write_bytes(b"plan")
            with patch.object(module, "TF", root), patch.object(module, "verify_live", return_value=["ok", "running", live]), \
                    patch.object(module.guests, "load_environment"), patch.object(module, "run", side_effect=execute) as run, \
                    patch.object(module.subprocess, "check_output", return_value=json.dumps(self.plan)), \
                    patch.dict(os.environ, TF_BIN="mock", NASH_GUEST_APPLY="1"):
                self.assertEqual(module.edit(spec, job, False)[0], "review")
                self.assertEqual(path.read_text(), source)
                self.assertEqual(module.edit(spec, job, True)[0], "completed")
                self.assertEqual(path.read_text(), source.replace('["demo"]', '["demo", "web"]'))
                self.assertEqual([c.args[3] for c in run.call_args_list], ["plan", "apply"])

    def test_boot(self):
        spec = self.spec | dict(field="onboot", value=1)
        validate_edit(spec)
        for value in (True, "1", 2, -1):
            with self.assertRaises(Refused):
                validate_edit(spec | dict(value=value))
        self.change.update(before=dict(self.before, start_on_boot=False),
                           after=dict(self.before, start_on_boot=True))
        self.assertIs(inspect_plan(self.plan, spec, self.address), False)
        self.change["after"]["started"] = True
        with self.assertRaises(Blocked):
            inspect_plan(self.plan, spec, self.address)
        with tempfile.TemporaryDirectory() as tmp, patch.object(module, "TF", Path(tmp)):
            path = Path(tmp) / "guests.local.tf"
            source = 'resource "proxmox_virtual_environment_container" "guest_115" {\n  start_on_boot = false\n  started = false\n}\n'
            path.write_text(source)
            self.assertEqual(config_change(Path(tmp), spec)[2], source.replace("false", "true", 1))
            self.assertEqual(path.read_text(), source)
            path.write_text(source.replace("false", "var.boot", 1))
            with self.assertRaises(Blocked):
                config_change(Path(tmp), spec)
            vm = "proxmox_virtual_environment_vm"
            data = {"resource": {vm: {"demo": dict(vm_id=115, on_boot=True, started=True)}}}
            (Path(tmp) / "application-demo.local.tf.json").write_text(json.dumps(data))
            updated = config_change(Path(tmp), spec | dict(kind="qemu", value=0))[2]
            data["resource"][vm]["demo"]["on_boot"] = False
            self.assertEqual(json.loads(updated), data)
            private = Path(tmp) / "artifacts/deploy/nash-cloud/private"
            private.mkdir(parents=True)
            (private / "cloud.json").write_text("{}")
            config = dict(digest="abc", onboot=0)
            with patch.object(module, "live_guest", return_value=dict(status="running")), patch.object(
                    module, "api", side_effect=[config, [], config, [dict(sid="ct:115", state="ignored")]]):
                module.verify_live(spec)
                with self.assertRaises(Blocked):
                    module.verify_live(spec)

    def test_boot_order(self):
        old = ["scsi0", "net0"]
        spec = self.spec | dict(kind="qemu", field="boot_order", value=old[::-1])
        validate_edit(spec)
        for bad in [dict(kind="lxc"), dict(value=["net0"] * 2), dict(value=["net0", "args"]),
                    dict(value="scsi0,net0"), dict(value=[{}, "net0"])]:
            with self.assertRaises(Refused):
                validate_edit(spec | bad)
        self.change.update(before=dict(self.before, boot_order=old), after=dict(self.before, boot_order=old[::-1]))
        self.assertEqual(inspect_plan(self.plan, spec, self.address), old)
        self.change["after"]["started"] = True
        with self.assertRaises(Blocked):
            inspect_plan(self.plan, spec, self.address)
        with tempfile.TemporaryDirectory() as tmp, patch.object(module, "TF", Path(tmp)):
            path = Path(tmp) / "vms.local.tf"
            source = 'resource "proxmox_virtual_environment_vm" "guest_115" {\n  boot_order = ["scsi0", "net0"]\n}\n'
            path.write_text(source)
            self.assertEqual(config_change(Path(tmp), spec, live_order=old)[2], source.replace(json.dumps(old), json.dumps(old[::-1])))
            self.assertEqual(path.read_text(), source)
            for value in [old, ["net0", "ide2"]]:
                with self.assertRaises(Blocked):
                    config_change(Path(tmp), spec | dict(value=value))
            with self.assertRaises(Blocked):
                config_change(Path(tmp), spec, live_order=old[::-1])
            private = Path(tmp) / "artifacts/deploy/nash-cloud/private"
            private.mkdir(parents=True)
            (private / "cloud.json").write_text("{}")
            conf = dict(boot="order=scsi0;net0", net0="nic", scsi0="disk", digest="abc")
            with patch.object(module, "live_guest", return_value=dict(status="running")), patch.object(
                    module, "api", side_effect=[conf, [], conf, [dict(key="net0", delete=1)], conf | dict(net0="")]):
                self.assertEqual(module.verify_live(spec)[2], old)
                for _ in range(2):
                    with self.assertRaises(Blocked):
                        module.verify_live(spec)

    def test_installed_vm_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "iso-install.auto.tfvars.json"
            for method, media in [("pxe", "net0"), ("iso", "ide2")]:
                old = ["scsi0", media]
                spec = self.spec | dict(kind="qemu", field="boot_order", value=old[::-1])
                vm = dict(vm_id=115, boot_method=method, node_name="original", runtime_node_name="node")
                other = dict(vm_id=116, iso_filename="keep.iso")
                original = {"iso_installations": dict(example=vm, retained=other)}
                path.write_text(json.dumps(original))
                _, address, candidate = config_change(root, spec, live_order=old)
                self.assertEqual(address, 'proxmox_virtual_environment_vm.iso_installation["example"]')
                self.assertEqual(json.loads(candidate)["iso_installations"],
                                 dict(example=vm | dict(runtime_boot_order=old[::-1]), retained=other))
                self.assertEqual(json.loads(path.read_text()), original)
                with self.assertRaises(Blocked):
                    config_change(root, spec | dict(name="renamed"))
                with self.assertRaises(Blocked):
                    config_change(root, spec, live_order=old[::-1])
                path.write_text(candidate)
                reverted = config_change(root, spec | dict(value=old), live_order=old[::-1])[2]
                self.assertEqual(json.loads(reverted)["iso_installations"]["example"]["runtime_boot_order"], old)

    def test_runtime_modules(self):
        for module, name in (("pilot", "terraform-pilot"), ("mc_router", "mc-router")):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                path = root / (module.replace("_", "-") + ".auto.tfvars.json")
                config = {"vm_id": 115, "started": True, "routes": {"demo": "192.0.2.3"}}
                path.write_text(json.dumps({module: config}))
                with self.assertRaises(Blocked):
                    config_change(root, self.spec)
                for field, value, key in (("onboot", 0, "runtime_on_boot"), ("disk", 5, "runtime_disk_gb"),
                                          ("memory", 1024, "runtime_memory_mb")):
                    spec = self.spec | dict(name=name, field=field, value=value)
                    _, address, candidate = config_change(root, spec)
                    self.assertEqual(address, "proxmox_virtual_environment_container." + module + "[0]")
                    updated = json.loads(candidate)[module]
                    self.assertEqual(updated, config | {key: value})
                    if field == "onboot":
                        self.assertIs(updated[key], False)
                self.assertEqual(json.loads(path.read_text()), {module: config})

    def test_installed_runtime_edits_preserve_install_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "iso-install.auto.tfvars.json"
            vm = dict(vm_id=115, boot_method="pxe", on_boot=True, disk_gb=32)
            path.write_text(json.dumps({"iso_installations": {"example": vm}}))
            for field, value, key in (("onboot", 0, "runtime_on_boot"), ("disk", 33, "runtime_disk_gb")):
                spec = self.spec | dict(kind="qemu", field=field, value=value)
                _, _, candidate = config_change(Path(tmp), spec)
                self.assertEqual(json.loads(candidate)["iso_installations"]["example"], vm | {key: value})

    def test_validation(self):
        validate_edit(self.spec)
        for patch in [dict(value=False), dict(value=-1), dict(id=True), dict(path="/etc"),
                      dict(field="delete"), dict(host="../bad"), dict(kind="ct")]:
            with self.assertRaises(Refused):
                validate_edit(self.spec | patch)

    def test_exact_single_change(self):
        self.assertEqual(inspect_plan(self.plan, self.spec, self.address), 32)
        for plan in [dict(resource_drift=[self.entry]), dict(deferred_changes=[1]),
                     dict(resource_changes=[self.entry, self.entry]), dict(complete=False)]:
            with self.assertRaises(ValueError):
                inspect_plan(self.plan | plan, self.spec, self.address)
        for patch in [dict(after=self.after | {"started": False}), dict(actions=["delete", "create"]),
                      dict(before=self.before | {"id": "114"}), dict(importing={"id": "1"})]:
            self.entry["change"] = self.change | patch
            with self.assertRaises(Blocked):
                inspect_plan(self.plan, self.spec, self.address)
        self.entry["change"] = self.change
        self.after["disk"][0]["size"] = 30
        with self.assertRaises(Blocked):
            inspect_plan(self.plan, self.spec | dict(value=30), self.address)

    @patch.object(module, "dashboard_config", return_value={})
    @patch.object(module, "live_guest", return_value=dict(status="running", maxmem=1024 * 2**20))
    def test_hardware_review(self, guest, cfg):
        conf = dict(digest="ok", cores=2, sockets=2, memory="1024", scsi0="fast:disk,size=32G")
        host = dict(cpuinfo=dict(cpus=8), memory=dict(free=1024 * 2**20))
        for field, value, key in [("cores", 3, "sockets"), ("memory", 1536, "balloon"), ("disk", 33, "scsi0")]:
            spec = self.spec | dict(kind="qemu", field=field, value=value)
            with patch.object(module, "api", side_effect=[conf, [dict(key=key, delete=1)]]):
                with self.assertRaisesRegex(Blocked, "pending"):
                    module.verify_live(spec)
            if field != "disk":
                with patch.object(module, "api", side_effect=[conf, [dict(key="tags", pending="demo")], host]):
                    self.assertEqual(module.verify_live(spec)[2], int(conf[field]))
                if field == "memory":
                    with patch.dict(guest.return_value, status="stopped"), patch.object(
                            module, "api", side_effect=[conf, [], host]), self.assertRaisesRegex(Blocked, "capacity"):
                        module.verify_live(spec)
                with patch.object(module, "api", side_effect=[conf, []]), self.assertRaises(Blocked):
                    module.verify_live(spec | dict(value=int(conf[field])))

    @patch.object(module, "dashboard_config")
    @patch.object(module, "live_guest")
    @patch.object(module, "api")
    def test_current_hardware(self, api, guest, cfg):
        api.return_value = {"rootfs": "pool:vol,size=33G"}
        module.verify_result(self.spec)
        self.assertTrue(api.call_args.args[1].endswith("/config?current=1"))
        for conf in ({"rootfs": "pool:vol,size=32G"}, {"rootfs": "pool:vol,size=33G", "lock": "backup"}):
            api.return_value = conf
            with self.assertRaises(Blocked):
                module.verify_result(self.spec)

    def test_denial_still_backs_up_and_reports_live_mismatch(self):
        source = 'resource "proxmox_virtual_environment_container" "guest_115" {\n  disk {\n    size = 32\n  }\n}\n'
        self.enterContext(patch.object(module, "verify_result", side_effect=Blocked("Proxmox 32 · Terraform 33")))
        self.check_seal(source, source.replace("32", "33"), ["ok", "running", 32], denied=True)

    def test_review_seal_and_single_apply(self):
        source = 'resource "proxmox_virtual_environment_container" "guest_115" {\n  disk {\n    size = 32\n  }\n}\n'
        self.enterContext(patch.object(module, "verify_result", return_value=["verified"]))
        self.check_seal(source, source.replace("32", "33"), ["ok", "running", 32])

    def test_boot_order_approved_plan_only(self):
        old = ["sata0", "net0"]
        self.spec.update(field="boot_order", kind="qemu", value=old[::-1])
        self.entry["address"] = "proxmox_virtual_environment_vm.guest_115"
        self.change.update(before=dict(self.before, boot_order=old), after=dict(self.before, boot_order=old[::-1]))
        source = 'resource "proxmox_virtual_environment_vm" "guest_115" {\n  boot_order = ["sata0", "net0"]\n}\n'
        self.check_seal(source, source.replace(json.dumps(old), json.dumps(old[::-1])), ["ok", "running", old])

    def check_seal(self, original, expected, live, denied=False):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "config"
            root.mkdir()
            (root / "artifacts").mkdir()
            path = root / "guests.local.tf"
            if self.spec["field"] == "disk":
                self.enterContext(patch.dict(os.environ, NASH_RESIZE_ROOT=str(root.parent)))
                (root.parent / "sha256.json").write_text(json.dumps({path.name: ""}))
                (root / "backend.tf").write_text("")
                backup = self.enterContext(patch("resize_backup.archive"))
            path.write_text(original)
            def execute(args, cwd, directory, label, env):
                if label == "plan":
                    (directory / "review.tfplan").write_bytes(b"plan")
                elif denied:
                    (directory / "apply.log").write_text("Permission check failed (/vms/115, VM.Config.Options)")
                    raise module.subprocess.CalledProcessError(1, "terraform")
            with patch.object(module, "TF", root), patch.object(module, "verify_live", return_value=live), \
                    patch.object(module.guests, "load_environment"), patch.object(module, "run", side_effect=execute) as run, \
                    patch.object(module.subprocess, "check_output", return_value=json.dumps(self.plan)), \
                    patch.dict(os.environ, TF_BIN="mock", NASH_GUEST_APPLY="0"):
                job = root / "artifacts" / "preview"
                job.mkdir()
                if self.spec["field"] == "disk":
                    with patch.object(module, "verify_live", return_value=["ok", "running", 31]):
                        mismatch = root / "artifacts" / "mismatch"
                        mismatch.mkdir()
                        status, notes = module.edit(self.spec, mismatch, False)
                        self.assertEqual(status, "failed")
                        self.assertIn("hardware values differ", notes[0])
                        self.assertEqual([c.args[3] for c in run.call_args_list], ["plan"])
                        run.reset_mock()
                self.assertEqual(module.edit(self.spec, job, False)[0], "completed")
                self.assertFalse((job / "digest").exists())
                self.assertEqual(module.edit(self.spec, job, True)[0], "failed")
                os.environ["NASH_GUEST_APPLY"] = "1"
                job = root / "artifacts" / "review"
                job.mkdir()
                self.assertEqual(module.edit(self.spec, job, False)[0], "review")
                self.assertEqual(path.read_text(), original)
                (job / "review.tfplan").write_bytes(b"changed")
                self.assertEqual(module.edit(self.spec, job, True)[0], "failed")
                self.assertEqual(path.read_text(), original)
                (job / "review.tfplan").write_bytes(b"plan")
                if self.spec["field"] == "disk":
                    def change_plan(parent):
                        (job / "review.tfplan").write_bytes(b"modified during backup")
                    backup.side_effect = change_plan
                    self.assertEqual(module.edit(self.spec, job, True)[0], "failed")
                    self.assertEqual(path.read_text(), original)
                    (job / "review.tfplan").write_bytes(b"plan")
                    backup.reset_mock()
                    backup.side_effect = [TimeoutError(), "confirmed", "confirmed"]
                    self.assertEqual(module.edit(self.spec, job, True)[0], "failed")
                    self.assertEqual(path.read_text(), original)
                result, lines = module.edit(self.spec, job, True)
                self.assertEqual(result, "failed" if denied else "completed")
                if denied:
                    self.assertIn("VM.Config.Options", lines[0])
                    self.assertIn("Proxmox 32 · Terraform 33", lines)
                if self.spec["field"] == "disk":
                    self.assertEqual(backup.call_count, 3)
                self.assertEqual(path.read_text(), expected)
                self.assertEqual((job / "original.tf.bak").read_text(), original)
                self.assertFalse((job / "digest").exists())
                self.assertEqual([c.args[3] for c in run.call_args_list], ["plan", "plan", "apply"])

    def test_literal_edit_isolated(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "guests.local.tf"
            text = 'resource "proxmox_virtual_environment_container" "guest_115" {\n  disk {\n    size = 32\n  }\n}\n'
            source.write_text(text)
            _, address, candidate = config_change(root, self.spec)
            self.assertEqual(address, self.address)
            self.assertEqual(candidate, text.replace("32", "33"))
            self.assertEqual(source.read_text(), text)
            source.write_text(text.replace("32", "var.size"))
            with self.assertRaises(Blocked):
                config_change(root, self.spec)
            source.write_text(text)
            (root / "application-test.local.tf.json").write_text(json.dumps(
                {"resource": {"proxmox_virtual_environment_container":
                              {"other": {"vm_id": 115, "disk": {"size": 32}}}}}))
            with self.assertRaises(Blocked):
                config_change(root, self.spec)


if __name__ == "__main__":
    unittest.main()
