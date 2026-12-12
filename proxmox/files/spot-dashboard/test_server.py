import argparse
import base64
import hashlib
import json
import os
import re
import subprocess
import unittest
from unittest.mock import Mock, patch

from server import (
    GPU_QUERY, PAGE, Dashboard, TrueNAS, configure_sources, page_policy,
    read_gpu, read_pbs, summarize_pbs, summarize_truenas,
)


class StorageStatusTests(unittest.TestCase):
    def test_page_policy_matches_bundled_code(self):
        page = PAGE.read_text(encoding="utf-8").encode()
        policy = page_policy(page)
        self.assertIn("default-src 'none'", policy)
        self.assertIn("connect-src 'self'", policy)
        self.assertNotIn("unsafe-", policy)
        for tag in ("script", "style"):
            block, = re.findall(f"<{tag}>(.*?)</{tag}>".encode(), page, re.S)
            digest = base64.b64encode(hashlib.sha256(block).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{digest}'", policy)

    def test_status_only_returns_display_fields(self):
        sources = configure_sources(argparse.Namespace(demo=True), argparse.ArgumentParser())
        for path, source in sources.items():
            with self.subTest(path=path):
                data = source()
                handler = Mock(path=path)
                handler.server.status = {path: lambda: {**data, "token": "private"}}
                Dashboard.do_GET(handler)
                self.assertEqual(json.loads(handler.send_content.call_args.args[2]), data)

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

    def test_selected_pbs_datastore_counts_only_visible_backup_tasks(self):
        stores = [{"name": "mneme", "state": "Ready"}, {"name": "other", "state": "Ready"}]
        with patch("server.Proxmox") as client_class:
            client = client_class()
            client.origins = ["https://pbs.example"]
            client.read.return_value = {"demo": False, "storage": stores}
            client.get.side_effect = [
                {"/system/tasks": {"Sys.Audit": False}},
                [{"worker_type": "backup"}, {"worker_type": "syncjob"}],
            ]
            result = read_pbs(client, "mneme")
            self.assertEqual(result["storage"], stores[:1])
            self.assertEqual(result["active_backups"], 1)
            self.assertIn("store=mneme&typefilter=backup&running=true", client.get.call_args.args[1])

    def test_pbs_without_task_audit_does_not_report_zero_backups(self):
        with patch("server.Proxmox") as client_class:
            client = client_class()
            client.origins = ["https://pbs.example"]
            client.read.return_value = {"demo": False, "storage": [{"name": "mneme"}]}
            client.get.return_value = {}
            self.assertIsNone(read_pbs(client, "mneme")["active_backups"])
            self.assertEqual(client.get.call_count, 1)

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
        self.assertEqual(sources["/status/gpu"](), {"configured": False})

    @patch.dict(os.environ, {"SPOT_DASHBOARD_SSH_CONFIG": "/opt/spot-dashboard/ssh_config"})
    @patch("server.subprocess.run")
    def test_collector_can_use_its_own_ssh_config(self, run):
        run.return_value.stdout = b"NVIDIA RTX 5050, 1, 2, 3, 4, 100"
        self.assertEqual(read_gpu("nas-gpu")["devices"][0]["decode"], 3)
        self.assertEqual(run.call_args.args[0][:3], ["ssh", "-F", "/opt/spot-dashboard/ssh_config"])

    @patch("server.subprocess.run")
    def test_gpu_keeps_idle_distinct_from_unsupported_and_reads_each_card(self, run):
        run.return_value.stdout = (
            b"NVIDIA RTX 5050, 12, 64, 0, 2048, 8192\n"
            b"Other NVIDIA GPU, 0, [Not Supported], N/A, 64, 1024\n"
        )
        self.assertEqual(read_gpu("gpu-host"), {
            "demo": False,
            "devices": [
                dict(name="NVIDIA RTX 5050", gpu=12, encode=64, decode=0, memory=25),
                dict(name="Other NVIDIA GPU", gpu=0, encode=None, decode=None, memory=6),
            ],
        })
        self.assertEqual(run.call_args.args[0][-3:], ["--", "gpu-host", GPU_QUERY])
        run.side_effect = subprocess.TimeoutExpired("ssh", 8)
        self.assertIsNone(read_gpu("gpu-host"))


if __name__ == "__main__":
    unittest.main()
