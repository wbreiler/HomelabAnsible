"""Exercise outage recovery without stopping the appliance or its VPN."""
from pathlib import Path
import runpy
import unittest
from unittest.mock import Mock, patch

recover = runpy.run_path(str(Path(__file__).resolve().parents[1] / "files/apps-startup.py"))["recover"]


class AppsStartupTest(unittest.TestCase):
    def test_delayed_default_link(self):
        client = Mock()
        failure = {"status": "FAILED", "description": "Default interface 'eth1' is not in active state"}
        client.call.return_value = failure
        with patch.dict(recover.__globals__, link_up=lambda: False):
            self.assertEqual(recover(client), "wait")
        client.call.assert_called_once_with("docker.status")
        with patch.dict(recover.__globals__, link_up=lambda: True):
            self.assertEqual(recover(client), "wait")
        client.call.assert_called_with("docker.state.start_service", True, timeout=1200)
        client.call.return_value = {"status": "FAILED", "description": "Pool locked"}
        with self.assertRaises(RuntimeError):
            recover(client)

    def test_vpn_dependency(self):
        containers = [{"service_name": name, "id": name, "state": state} for name, state in
                      [("gluetun", "running"), ("deluge", "crashed"), ("port-sync", "crashed")]]
        app = {"state": "CRASHED", "active_workloads": {"container_details": containers}}
        client = Mock()
        client.call.side_effect = lambda method, *args: {"status": "RUNNING"} if method == "docker.status" else [app]
        error = "cannot join network namespace of a non running container"
        for health, action in [("starting", "wait"), ("healthy", "start-deluge")]:
            with patch.dict(recover.__globals__, inspect=Mock(side_effect=[[error], [health]])):
                self.assertEqual(recover(client), action)
        app["state"] = "STOPPED"
        self.assertEqual(recover(client), "done")


if __name__ == "__main__":
    unittest.main()
