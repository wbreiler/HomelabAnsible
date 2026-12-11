"""Exercise private setup and adoption with a fake Zipline API."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from urllib.error import HTTPError


role = Path(__file__).resolve().parents[1] / "roles/zipline"
spec = importlib.util.spec_from_file_location("bootstrap", role / "files/initialize.py")
bootstrap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bootstrap)


class ZiplineBootstrapTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.credentials = Path(tmp.name) / "admin.json"
        self.anchor = self.credentials.with_name("verified-owner")

    def run_bootstrap(self, responses, owner="owner-id"):
        request = Mock(side_effect=responses)
        bootstrap.initialize("http://192.0.2.8:3000", self.credentials, request, lambda: owner)
        return request

    def test_private_setup_and_verified_repeat(self):
        request = self.run_bootstrap([{"firstSetup": True}, {"firstSetup": False}, {"user": {"id": "owner-id"}}])
        self.assertEqual(request.call_args_list[0].args, ("http://192.0.2.8:3000/api/setup",))
        self.assertEqual(self.credentials.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.anchor.read_text(), "owner-id")
        verified = self.run_bootstrap([HTTPError("setup", 403, "closed", None, None)])
        self.assertEqual(verified.call_count, 1)
        with self.assertRaisesRegex(RuntimeError, "ID changed"):
            self.run_bootstrap([{"firstSetup": False}], owner="other")
        with self.assertRaisesRegex(RuntimeError, "requires setup"):
            self.run_bootstrap([{"firstSetup": True}])

    def test_preflight_skips_fresh_setup_without_writing(self):
        request = Mock(return_value={"firstSetup": True})
        bootstrap.initialize("http://192.0.2.8:3000", self.credentials, request, Mock(), preflight=True)
        self.assertEqual(request.call_count, 1)
        self.assertFalse(self.credentials.exists())

    def test_closed_setup_requires_existing_credentials_and_matching_identity(self):
        with self.assertRaises(FileNotFoundError):
            self.run_bootstrap([{"firstSetup": False}])
        self.credentials.write_text(json.dumps({"username": "wbreiler", "password": "test"}))
        with self.assertRaisesRegex(RuntimeError, "missing"):
            self.run_bootstrap([{"firstSetup": False}], owner="")
        with self.assertRaisesRegex(RuntimeError, "authenticate"):
            self.run_bootstrap([{"firstSetup": False}, {"user": {"id": "other"}}])
        self.assertFalse(self.anchor.exists())
        self.run_bootstrap([{"firstSetup": False}, {"totp": True}])
        self.assertEqual(self.anchor.read_text(), "owner-id")


if __name__ == "__main__":
    unittest.main()
