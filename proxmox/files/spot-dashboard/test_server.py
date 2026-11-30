import argparse
import os
import subprocess
import unittest
from unittest.mock import patch

from server import TrueNAS, configure_sources, summarize_pbs, summarize_truenas


class StorageStatusTests(unittest.TestCase):
    def test_pbs_distinguishes_failed_and_unknown_datastores(self):
        result = summarize_pbs([
            {"store": "ready", "used": 25, "total": 100},
            {"store": "offline", "error": "internal detail"},
            {"store": "unknown"},
        ], demo=False)
        self.assertEqual(result["storage"], [
            {"name": "offline", "state": "Error", "used": None},
            {"name": "ready", "state": "Ready", "used": 25},
            {"name": "unknown", "state": "Unknown", "used": None},
        ])

    def test_truenas_keeps_degraded_and_unhealthy_pools_visible(self):
        result = summarize_truenas([
            {"name": "backup", "status": "DEGRADED", "allocated": 60, "size": 100},
            {"name": "data", "status": "ONLINE", "healthy": False},
        ], demo=False)
        self.assertEqual(result["storage"], [
            {"name": "backup", "state": "Degraded", "used": 60},
            {"name": "data", "state": "Warning", "used": None},
        ])

    @patch("server.subprocess.run")
    def test_truenas_uses_the_read_only_pool_query(self, run):
        run.return_value.stdout = b'[{"name":"data","status":"ONLINE"}]'
        self.assertEqual(TrueNAS("storage").read()["storage"][0]["state"], "Online")
        self.assertEqual(run.call_args.args[0][-3:], ["--", "storage", "midclt call pool.query"])
        run.side_effect = subprocess.TimeoutExpired("ssh", 8)
        self.assertIsNone(TrueNAS("storage").read())

    def test_existing_pve_configuration_can_start_without_new_credentials(self):
        with patch.dict(os.environ, {"PVE_URLS": "https://pve.example", "PVE_TOKEN": "test"}, clear=True):
            sources = configure_sources(argparse.Namespace(demo=False), argparse.ArgumentParser())
        self.assertEqual(sources["/status/pbs"](), {"configured": False})
        self.assertEqual(sources["/status/truenas"](), {"configured": False})


if __name__ == "__main__":
    unittest.main()
