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

    def test_review_seal_and_single_apply(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "artifacts").mkdir()
            path = root / "guests.local.tf"
            path.write_text('resource "proxmox_virtual_environment_container" "guest_115" {\n  disk {\n    size = 32\n  }\n}\n')
            original = path.read_text()
            def execute(args, cwd, directory, label, env):
                if label == "plan":
                    (directory / "review.tfplan").write_bytes(b"plan")
            with patch.object(module, "TF", root), patch.object(module, "verify_live", return_value=["ok"]), \
                    patch.object(module.guests, "load_environment"), patch.object(module, "run", side_effect=execute) as run, \
                    patch.object(module.subprocess, "check_output", return_value=json.dumps(self.plan)), \
                    patch.dict(os.environ, TF_BIN="mock", NASH_GUEST_APPLY="0"):
                job = root / "artifacts" / "preview"
                job.mkdir()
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
                self.assertEqual(module.edit(self.spec, job, True)[0], "completed")
                self.assertEqual(path.read_text(), original.replace("32", "33"))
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
