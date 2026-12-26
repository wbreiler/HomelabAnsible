"""Exercise role failure paths in temporary directories without guests or services."""
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest

import yaml


ROLES = Path(__file__).resolve().parents[1] / "roles"


def command(role, name):
    def walk(tasks):
        for task in tasks:
            yield task
            yield from walk(task.get("block", []))

    tasks = yaml.safe_load((ROLES / role / "tasks/main.yml").read_text())
    return next(t["ansible.builtin.command"]["argv"] for t in walk(tasks) if t["name"].startswith(name))


class Recovery(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.app = self.root / "app"
        self.app.mkdir()
        self.data = self.root / "data"
        self.data.mkdir()
        self.backup = self.root / "backup"
        self.stub("systemctl", """
echo "$*" >> calls
case "$1" in
  list-unit-files) echo "$2 enabled" ;;
  start) touch "data/$2.db-wal"; test -e app/original ;;
esac
""")
        self.stub("curl", "exit 1")
        self.stub("tar", 'test -f missing || cp -p release "$4/$APP"')
        self.stub("sleep", "exit 0")
        (self.app / "original").touch()
        (self.root / "release").touch(mode=0o755)

    def stub(self, name, source):
        path = self.root / name
        path.write_text("#!/bin/sh\n" + source)
        path.chmod(0o755)

    def deploy(self, role):
        args = command(role, "Deploy pinned")
        script = args[args.index("-c") + 1]
        result = subprocess.run(
            ["bash", "-c", script, "fixture", self.app, self.data, "archive", "2", "1", self.backup, "1234"],
            env={**os.environ, "APP": role.capitalize(), "PATH": f"{self.root}:{os.environ['PATH']}"},
            capture_output=True, cwd=self.root,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue((self.app / "original").exists())

    def test_missing_binary_does_not_stop_service(self):
        (self.root / "missing").touch()
        for role in ("sonarr", "radarr", "prowlarr"):
            self.deploy(role)
            self.assertFalse((self.root / "calls").exists())

    def test_failed_backup_restarts_old_service(self):
        self.backup.touch()
        for role in ("sonarr", "radarr"):
            self.deploy(role)
            self.assertEqual((self.root / "calls").read_text().splitlines()[-1], "start " + role)

    def test_rollback_removes_only_new_sidecars(self):
        self.stub("systemctl", """
case "$1" in
  list-unit-files) echo "$2 enabled" ;;
  start) test -e app/original || { touch "data/$2.db-wal"; exit 1; } ;;
esac
""")
        for role in ("sonarr", "radarr"):
            journal = self.data / f"{role}.db-journal"
            journal.write_text("original")
            self.deploy(role)
            self.assertFalse((self.data / f"{role}.db-wal").exists())
            self.assertEqual(journal.read_text(), "original")
            self.assertTrue(any(self.backup.glob("*/" + journal.name)))

    def test_forgejo_regular_launcher_survives_success_and_rollback(self):
        args = command("forgejo", "Deploy pinned")
        launcher = self.root / "forgejo"
        config = self.root / "app.ini"
        config.touch()
        self.stub("release", "exit 0")
        self.stub("ln", 'exec /bin/ln -sfn "$2" "$3"')
        script = args[args.index("-c") + 1].replace("/usr/local/bin/forgejo", str(launcher))
        for failed in (True, False):
            self.stub("curl", "exit " + str(int(failed)))
            launcher.write_text("previous")
            result = subprocess.run(
                ["bash", "-c", script, "fixture", self.app, config, self.root,
                 self.root / "release", "2", "1", self.backup, "1234"],
                env={**os.environ, "PATH": f"{self.root}:{os.environ['PATH']}"},
                capture_output=True, cwd=self.root,
            )
            self.assertEqual(result.returncode, int(failed), result.stderr)
            self.assertEqual(launcher.is_symlink(), not failed)
            self.assertTrue(launcher.is_file())
            if failed:
                self.assertEqual(launcher.read_text(), "previous")
                self.assertFalse((self.app / "forgejo-2-linux-amd64").exists())

    def test_zipline_recovers_either_copy_and_refuses_regeneration(self):
        reconcile = runpy.run_path(str(ROLES / "zipline/files/reconcile_secrets.py"))["reconcile"]
        reconcile(self.app, self.data)
        (self.data / "PG_VERSION").touch()
        paths = [self.app / "secrets.env", self.app / ".env"]
        expected = paths[0].read_text()
        for path in paths:
            path.unlink()
            reconcile(self.app, self.data)
            self.assertEqual(path.read_text(), expected)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        paths[1].write_text("CORE_SECRET=" + "0" * 64)
        with self.assertRaises(ValueError):
            reconcile(self.app, self.data)
        for path in paths:
            path.unlink()
        with self.assertRaises(ValueError):
            reconcile(self.app, self.data)
        self.assertFalse(any(path.exists() for path in paths))

    def test_pocket_id_rejects_empty_or_duplicate_keys(self):
        args = command("pocket_id", "Require one nonempty")
        for value, valid in [("", False), ("''", False), ('""', False), ("a\nENCRYPTION_KEY=b", False), ("abc=", True)]:
            result = subprocess.run(["awk", args[-2]], input="ENCRYPTION_KEY=" + value, text=True)
            self.assertEqual(result.returncode == 0, valid)

    def test_vlan_conflicts_ignore_comments_and_managed_block(self):
        args = command("network_tuning", "Reject conflicting")
        marker = "ANSIBLE MANAGED BLOCK - storage VLAN 20"
        for config, valid in [
            ("# iface vmbr0.20\nauto vmbr0.200", True),
            (f"# BEGIN {marker}\niface vmbr0.20 inet static\n# END {marker}", True),
            ("auto eth0 vmbr0.20", False),
            ("iface vmbr0.20 inet manual", False),
            (f"# BEGIN {marker}\n", False),
        ]:
            result = subprocess.run(["awk", "-v", "iface=vmbr0.20", "-v", f"marker={marker}", args[-2]],
                                    input=config, text=True)
            self.assertEqual(result.returncode == 0, valid)


if __name__ == "__main__":
    unittest.main()
