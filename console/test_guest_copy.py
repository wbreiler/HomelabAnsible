"""Exercise recovery guards with no live writes or access to credentials."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import guest_copy as c
from runner import Refused


class Recovery(unittest.TestCase):
    def setUp(self):
        self.spec = dict(tool="terraform", workflow="guest-copy", kind="lxc", id=115, name="example",
                         host="node", target="node2", storage="fast", operation="restore", time=100)
        self.volume = "mnemosyne:backup/ct/115/1970-01-01T00:01:40Z"
        self.conf = dict(hostname="example", net0="name=eth0,bridge=vmbr0", unprivileged=1,
                         onboot=1, rootfs="fast:disk,size=8G")
        self.plan = dict(spec=self.spec, volume=self.volume, newid=142, name="nc-recovery-142",
                         size=8 << 30, nets=["net0"], fingerprint="test", status="running", digest="digest")

    def test_validation(self):
        c.validate_copy(self.spec)
        for change in [dict(time=0), dict(operation="clone"), dict(operation="destroy"), dict(target="../"),
                       dict(id=True), dict(force=1), dict(storage="a; b"), dict(newid=115)]:
            with self.assertRaises(Refused):
                c.validate_copy(self.spec | change)
        self.assertEqual(c.layout(self.conf, self.spec), (8 << 30, ["net0"]))
        for flag in (0, "0"):
            self.assertEqual(c.layout(dict(self.conf, template=flag), self.spec), (8 << 30, ["net0"]))
        for flag in (1, "1", None, "", "false", 0.0):
            with self.assertRaises(c.Blocked):
                c.layout(dict(self.conf, template=flag), self.spec)
        for change in [dict(mp0="/test"), dict(hookscript="local:x"), dict(unprivileged=0),
                       dict(hostname="reused"), dict(rootfs="local:disk,size=8G,backup=0")]:
            with self.assertRaises(c.Blocked):
                c.layout(self.conf | change, self.spec)

    def test_isolation(self):
        for kind in ("lxc", "qemu"):
            spec = self.spec | dict(kind=kind)
            args = c.restore_args(self.plan | dict(spec=spec, nets=["net0", "net3"]), self.volume)
            self.assertEqual(args["vmid"], 142)
            self.assertEqual([args[k] for k in ("start", "onboot", "force", "unique")], [0, 0, 0, 1])
            self.assertTrue(all("link_down=1" in args[k] and "bridge" not in args[k] for k in ("net0", "net3")))
            if kind == "lxc":
                self.assertEqual(args["unprivileged"], 1)
                self.assertEqual(args["ostemplate"], self.volume)
            else:
                self.assertEqual(args["archive"], self.volume)

    @patch("guest_copy.preview")
    @patch("guest_copy.pve")
    @patch("guest_copy.api")
    def test_no_overwrite_or_retry(self, api, pve, preview):
        preview.return_value = self.plan | {"newid": 143}
        with self.assertRaises(c.Blocked):
            c.execute({}, self.plan)
        pve.assert_not_called()
        preview.return_value = self.plan
        pve.return_value = "115"
        with self.assertRaises(c.Blocked):
            c.execute({}, self.plan)
        pve.side_effect = ["142", TimeoutError()]
        with self.assertRaises(TimeoutError):
            c.execute({}, self.plan)
        writes = [x for x in pve.call_args_list if x.args[0] == "create"]
        self.assertEqual(len(writes), 1)
        self.assertEqual(writes[0].kwargs["force"], 0)

    @patch("guest_copy.preview")
    @patch("guest_copy.pve")
    @patch("guest_copy.api")
    def test_full_clone(self, api, pve, preview):
        plan = self.plan | dict(volume=None, spec=self.spec | dict(operation="clone", time=0))
        preview.return_value = plan
        pve.side_effect = [None, 142, None]
        api.side_effect = [dict(hostname=plan["name"], unprivileged=1, net0="name=eth0,link_down=1"),
                           dict(status="stopped")]
        with patch.object(c, "volumes", side_effect=lambda *_: [
                dict(ctime=100, notes=pve.call_args.kwargs["notes-template"])]), \
                patch.object(c, "archive", return_value=(self.volume, self.conf, "digest")):
            c.execute({}, plan)
        self.assertEqual(pve.call_args_list[0].kwargs["remove"], 0)
        self.assertEqual(pve.call_args_list[-1].kwargs["ostemplate"], self.volume)
        self.assertEqual(pve.call_args_list[-1].kwargs["vmid"], 142)

    @patch("guest_copy.preview")
    @patch("guest_copy.config")
    def test_seal(self, config, preview):
        preview.return_value = self.plan
        data = dict(applyable=True, complete=True, resource_changes=[{
            "address": "terraform_data.isolated_copy", "change": {"actions": ["create"], "after": {"input": self.plan}}}])
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, TF_BIN="mock", NASH_GUEST_APPLY="1"), \
                patch.object(c.subprocess, "check_output", return_value=json.dumps(data)), patch.object(c, "run") as run:
            job = Path(tmp)
            saved = job / "copy.tfplan"
            saved.write_bytes(b"saved")
            self.assertEqual(c.locked_copy(self.spec, job, False)[0], "review")
            saved.write_bytes(b"tampered")
            with self.assertRaises(c.Blocked):
                c.locked_copy(self.spec, job, True)
            saved.write_bytes(b"saved")
            self.assertEqual(c.locked_copy(self.spec, job, True)[0], "completed")
            with self.assertRaises(c.Blocked):
                c.locked_copy(self.spec, job, True)
            self.assertEqual([r.args[3] for r in run.call_args_list], ["init", "plan", "apply"])


if __name__ == "__main__":
    unittest.main()
