"""Check the access policy rendered for each private media app."""
from pathlib import Path
import re
import unittest

import jinja2
import yaml


ROOT = Path(__file__).resolve().parents[1]
ROLE = ROOT / "roles/media_ingress"


def config(app):
    template = (ROLE / "templates/nginx.conf.j2").read_text()
    return jinja2.Environment(undefined=jinja2.StrictUndefined).from_string(template).render(
        media_ingress_app=app, media_ingress_port=5523 if app == "fastchannels" else 8800,
        media_ingress_proxy="192.168.1.10", fastchannels_media_clients=["192.168.1.11"],
    )


class MediaIngressTests(unittest.TestCase):
    def test_only_ingress_publishes_ports(self):
        for name in ("fastchannels", "spotdl"):
            tasks = yaml.safe_load((ROOT / f"playbooks/{name}.yml").read_text())[0]["tasks"]
            services = next(task["vars"]["desired_app"]["custom_compose_config"]["services"]
                            for task in tasks if "desired_app" in task.get("vars", {}))
            self.assertEqual(services[name]["ports"], [])
            self.assertEqual(services["ingress"], "{{ media_ingress_service }}")
            gate = config(name)
            self.assertIn("allow 192.168.1.10;\n    deny all;", gate)
            self.assertIn("auth_basic_user_file /ingress/htpasswd;", gate)
            self.assertIn('limit_req zone=operator burst=80 nodelay;', gate)
            self.assertIn('limit_req_status 429;', gate)
            self.assertIn('proxy_set_header Authorization "";', gate)

    def test_only_media_clients_can_skip_fastchannels_login(self):
        gate = config("fastchannels")
        self.assertIn('map "$media_client:$request_method:$uri" $realm', gate)
        self.assertIn('default 0;', gate)
        self.assertIn('192.168.1.11 1;', gate)
        self.assertIn('default "FastChannels operator";', gate)
        patterns = [line.strip().split(" off;")[0].strip('"')[1:]
                    for line in gate.splitlines() if line.lstrip().startswith(("~^", '"~^'))]
        for prefix in ("0", "1"):
            for method in ("GET", "HEAD", "POST"):
                for path, media in [
                    ("/feeds/plex/native/m3u", True), ("/feeds/plex/native/epg.xml", True),
                    ("/play/freelivesports/2.m3u8", True), ("/admin/", False),
                    ("/api/feeds", False), ("/feeds/other/native/m3u", False),
                    ("/images/proxy/poster/image.jpg", False),
                ]:
                    with self.subTest(prefix=prefix, method=method, path=path):
                        self.assertEqual(any(re.search(pattern, f"{prefix}:{method}:{path}") for pattern in patterns),
                                         prefix == "1" and method in ("GET", "HEAD") and media)

    def test_spotdl_has_no_exception(self):
        gate = config("spotdl")
        self.assertIn('auth_basic "spotDL operator";', gate)
        self.assertNotIn('$realm', gate)
        self.assertNotIn('auth_basic off;', gate)
        self.assertIn('proxy_buffering off;', gate)


if __name__ == "__main__":
    unittest.main()
