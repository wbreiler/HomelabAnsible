import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import stage_agent as stage


class Stage(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for name in stage.SUPPORT:
            path = self.root / name
            path.parent.mkdir(exist_ok=True)
            path.write_text("fixture")
        (self.root / "main.tf").write_text("terraform {}")

    def test_only_configuration(self):
        for name in (".env", "cloud.local.tf", "terraform.tfstate", "bad.tfplan", "inventory.yml", "secret.json"):
            (self.root / name).write_text("token = bad")
        (self.root / "artifacts").mkdir()
        (self.root / "artifacts/secret.tf").write_text("token = bad")
        pub = self.root / "test.pub"
        pub.write_text("ssh-ed25519 AAAA")
        (self.root / "pxe.auto.tfvars.json").write_text(json.dumps({"pxe_server": {"ssh_public_key_file": str(pub)}}))
        files = stage.collect(self.root)
        key = json.loads(files["pxe.auto.tfvars.json"])["pxe_server"]["ssh_public_key_file"]
        self.assertEqual(set(files), {*stage.SUPPORT, "main.tf", "pxe.auto.tfvars.json", key})
        self.assertTrue(key.startswith("keys/"))
        self.assertEqual(files[key], pub.read_text() + "\n")

    def test_reject_secrets_and_symlinks(self):
        path = self.root / "main.tf"
        for text in ('password = "secret"', 'api_token = "secret"', '-----BEGIN OPENSSH PRIVATE KEY-----'):
            path.write_text(text)
            with self.assertRaises(ValueError):
                stage.collect(self.root)
        path.unlink()
        path.symlink_to(self.root / stage.SUPPORT[0])
        with self.assertRaises(ValueError):
            stage.collect(self.root)

    def test_changed_inputs_cannot_stage(self):
        with patch.object(stage, "ROOT", self.root), patch.object(sys, "argv", ["stage", "--reviewed", "stale"]), \
                patch("sys.stderr"), self.assertRaises(SystemExit):
            stage.main()
        self.assertFalse((self.root / "artifacts").exists())
