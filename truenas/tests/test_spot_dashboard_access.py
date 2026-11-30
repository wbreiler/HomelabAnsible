import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


MODULE = Path(__file__).resolve().parents[1] / "files" / "spot-dashboard-access.py"
module_spec = importlib.util.spec_from_file_location("spot_dashboard_access", MODULE)
access = importlib.util.module_from_spec(module_spec)
module_spec.loader.exec_module(access)


class SpotAccessTests(unittest.TestCase):
    @patch("pathlib.Path.is_relative_to", return_value=True)
    def test_account_grants_only_two_forced_reads(self, _):
        with tempfile.TemporaryDirectory() as parent:
            class Client:
                def call(self, method, *args):
                    if method == "user.query":
                        return []
                    self.payload = args[0]

            client = Client()
            spec = {
                "check": True,
                "home_parent": parent,
                "source": "192.0.2.15",
                "pool_key": "ssh-ed25519 AAAA pool",
                "gpu_key": "ssh-ed25519 BBBB gpu",
            }
            self.assertTrue(access.converge(client, spec))
            self.assertFalse(hasattr(client, "payload"))
            self.assertTrue(access.converge(client, {**spec, "check": False}))
            payload = client.payload
            self.assertEqual(payload["groups"], [])
            self.assertTrue(payload["password_disabled"])
            self.assertEqual(payload["sudo_commands_nopasswd"], [access.POOL_QUERY])
            self.assertEqual(payload["sshpubkey"].splitlines(), [
                f'from="192.0.2.15",restrict,command="/usr/bin/sudo -n {access.POOL_QUERY}" ssh-ed25519 AAAA',
                f'from="192.0.2.15",restrict,command="{access.GPU_QUERY}" ssh-ed25519 BBBB',
            ])
            with self.assertRaises(ValueError):
                access.converge(client, {**spec, "gpu_key": "ssh-ed25519 AAAA other"})

    def test_refuses_key_with_an_injected_second_entry(self):
        with self.assertRaises(ValueError):
            access.key_entry("192.0.2.15", "ssh-ed25519 AAAA\nssh-ed25519 BBBB", "read")


if __name__ == "__main__":
    unittest.main()
