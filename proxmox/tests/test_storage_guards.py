"""Run the publication and storage guards against local fixtures only."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import yaml

ROOT = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location("disks", ROOT / "roles/cleanup_storage/files/disk_candidates.py")
disks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(disks)


class StorageGuards(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)

    def test_reject_malformed_or_repeated_restore_targets(self):
        runner = self.root / "ansible-playbook"
        runner.write_text('#!/bin/bash\necho "${@: -2:1}"\n')
        runner.chmod(0o700)
        def restore(ids):
            return subprocess.run(["/bin/bash", ROOT / "pbs-restore.sh", "atlas", ids],
                                  env={"PATH": f"{self.root}:/usr/bin:/bin"}, text=True, capture_output=True)
        for ids in ["103,103", "10 3", "103,", ",103", "103,,104", "103\n104", "099"]:
            self.assertEqual(restore(ids).returncode, 2, ids)
        result = restore("103,104")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout.splitlines()[-1])["pbs_restore_containers"],
                         [dict(vmid=i, force=False, start_after_restore=False) for i in (103, 104)])

    def test_reference_and_inventory_recheck(self):
        for folder in ("lxc", "qemu-server"):
            (self.root / folder).mkdir()
        config = self.root / "qemu-server/105.conf"
        config.write_text("unused0: other:vm-102-disk-0\n")
        listing = "pool/data\npool/data/nested/vm-109-disk-0\n" + "".join(
            f"pool/data/vm-{i}-disk-0\n" for i in range(100, 106))
        with patch.object(disks.subprocess, "check_output", side_effect=[
            "VMID Status\n100 stopped", " VMID Name\n101 demo", listing,
            "VMID Status\n100 stopped", " VMID Name\n101 demo", listing,
            subprocess.CalledProcessError(1, "pct"),
        ]), patch.object(disks.subprocess, "run") as write:
            self.assertEqual(sorted(disks.candidates("pool/data", self.root)), ["vm-103-disk-0", "vm-104-disk-0"])
            config.write_text("scsi0: local-zfs:vm-103-disk-0,size=10G")
            with patch.object(disks, "candidates", wraps=lambda dataset, check=disks.candidates: check(dataset, self.root)):
                with self.assertRaises(SystemExit):
                    disks.main("pool/data", "vm-103-disk-0")
                with self.assertRaises(subprocess.CalledProcessError):
                    disks.main("pool/data", "vm-104-disk-0")
            write.assert_not_called()

    def test_publish_removes_stale_files_and_bounds_history(self):
        tasks = yaml.safe_load((ROOT / "genealogy-guests.yml").read_text())[0]["tasks"]
        block = next(t for t in tasks if t["name"].startswith("Publish a complete"))
        script = block["block"][1]["ansible.builtin.command"]["argv"][2]
        root = self.root / "viewer"
        previous = self.root / ".viewer.previous"
        stage = self.root / "stage"
        for generation in ("first", "second", "third", "linked"):
            (stage / "records").mkdir(parents=True)
            (stage / "index.html").write_text(generation)
            record = stage / "records" / generation
            if generation == "linked":
                record.symlink_to(previous / "index.html")
            else:
                record.touch()
            with patch.object(sys, "argv", ["publish", str(stage), str(root)]), patch("shutil.chown"):
                if generation == "linked":
                    with self.assertRaises(SystemExit):
                        exec(script, {})
                else:
                    exec(script, {})
        self.assertEqual((previous / "index.html").read_text(), "second")
        self.assertEqual((root / "index.html").read_text(), "third")
        self.assertFalse((root / "records/first").exists())
        self.assertFalse((root / "records/second").exists())
        self.assertFalse((root / "records/linked").exists())


if __name__ == "__main__":
    unittest.main()
