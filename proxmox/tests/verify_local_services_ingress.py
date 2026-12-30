#!/usr/bin/env python3
"""Exercise installed routes in a private network namespace; production stays running.

Run as root inside the proxy guest: python3 verify_local_services_ingress.py
"""
import argparse
from pathlib import Path
import re
import subprocess
import sys
import tempfile


def run(*args):
    return subprocess.check_output(args, text=True, stderr=None).strip()


def main():
    if not __debug__:
        raise RuntimeError("Run ingress checks without Python optimization")
    parser = argparse.ArgumentParser()
    parser.add_argument("--kin-host", help="Only this hostname may serve Kin publicly")
    parser.add_argument("--isolated", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not args.isolated:
        subprocess.run(["unshare", "--net", sys.executable, __file__, "--isolated", *sys.argv[1:]], check=True)
        return
    run("ip", "link", "set", "lo", "up")
    for address in ("10.10.99.2/32", "203.0.113.2/32"):
        run("ip", "addr", "add", address, "dev", "lo")
    config = Path("/etc/nginx/conf.d/homelab-local-services.conf").read_text()
    listeners = re.findall(r"listen (\d+) ssl;\s*(?:listen \[::\]:443 ssl;\s*)?server_name ([^;]+);", config)
    if not listeners or len(listeners) != config.count("server_name "):
        raise RuntimeError("Could not identify every HTTPS listener")
    if args.kin_host and ("443", args.kin_host) not in listeners:
        raise RuntimeError("Requested Kin host missing from the HTTPS listeners")
    # Replace only the upstream with a response; exercise the actual admission rules.
    config = re.sub(r"proxy_pass [^;]+;", "return 204;", config)
    config = re.sub(r"proxy_redirect [^;]+;", "", config)
    config = re.sub(r"(?:access_log|error_log) [^;]+;", "", config)
    with tempfile.TemporaryDirectory(prefix="local-services-ingress-") as directory:
        root = Path(directory)
        (root / "logs").mkdir()
        fixture = root / "nginx.conf"
        fixture.write_text(
            "user www-data www-data;\n"
            f"pid {root / 'nginx.pid'}; error_log {root / 'error.log'};\n"
            "events {}\nhttp { access_log off;\n"
            "set_real_ip_from 203.0.113.0/24; real_ip_header X-Forwarded-For;\n"
            + config + "\n}\n"
        )
        run("nginx", "-p", directory, "-c", str(fixture), "-t")
        run("nginx", "-p", directory, "-c", str(fixture))
        try:
            for tls_port, name in listeners:
                def check(path, expected, source="10.10.99.2", scheme="https", forwarded=""):
                    port = tls_port if scheme == "https" else "80"
                    status = run("curl", "--noproxy", "*", "-ksS", "--max-time", "5", "--interface", source,
                                 "--resolve", f"{name}:{port}:127.0.0.1", "-H", f"X-Forwarded-For: {forwarded}",
                                 "-o", "/dev/null", "-w", "%{http_code}", f"{scheme}://{name}:{port}{path}")
                    assert status == expected, (name, port, path, source, status, expected)

                check("/", "204")
                kin = name == args.kin_host and tls_port == "443"
                for forwarded in ("", "10.10.99.2"):
                    for path in ("/", "/family", "/api/tree"):
                        check(path, "204" if kin else "403", "203.0.113.2", forwarded=forwarded)
                    for path in ("/mcp", "/kin/mcp", "/kin/mcp/"):
                        check(path, "404" if kin else "403", "203.0.113.2", forwarded=forwarded)
                if kin:
                    check("/mcp", "204")
                    check("/kin/mcp", "204")
                if tls_port == "443":
                    check("/", "301", scheme="http")
                    check("/", "301" if kin else "403", "203.0.113.2", scheme="http")
                for path in ("/.env", "/app/.env.local", "/.git/config", "/dir/.GIT"):
                    check(path, "404")
                for path in ("/.well-known/acme-challenge/sample", "/.well-known/openid-configuration",
                             "/team/project.git/info/refs", "/.github/workflows"):
                    check(path, "204")
        finally:
            run("nginx", "-p", directory, "-c", str(fixture), "-s", "quit")
    print(f"PASS: {len(listeners)} HTTPS routes passed admission and path checks")


if __name__ == "__main__":
    main()
