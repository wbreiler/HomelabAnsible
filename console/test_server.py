"""Test the service in process with a fake identity and no network connections."""
import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

origin = "https://console.example.org"
proxy = "192.0.2.10"
issuer = "https://identity.example.org"
with tempfile.TemporaryDirectory() as tmp:
    Path(tmp, "cloud.json").write_text(json.dumps(dict(
        SECRET_KEY="test-only", CLIENT_ID="test-console", ISSUER=issuer,
        PROXY=proxy, SUBJECT="owner", ORIGIN=origin)))
    with patch.dict(os.environ, CREDENTIALS_DIRECTORY=tmp):
        import server

client = server.app.test_client()
opts = dict(base_url=origin, environ_overrides={"REMOTE_ADDR": proxy})
assert client.get("/automation", **opts).status_code == 401
assert client.get("/api", base_url=origin).status_code == 403
assert client.get("/api", **opts).status_code == 401
assert client.post("/power", headers={"Origin": origin}, **opts).status_code == 401
assert client.get("/callback?code=invalid&state=invalid", **opts).status_code == 403
with patch.object(server.oidc, "authorize_access_token") as auth:
    for subject, provider in [("other", issuer), ("owner", "https://wrong.example.org")]:
        auth.return_value = {"userinfo": {"sub": subject, "iss": provider}}
        assert client.get("/callback", **opts).status_code == 403
    auth.return_value = {"userinfo": {"sub": "owner", "iss": issuer}}
    assert client.get("/callback", **opts).status_code == 302
with patch("socket.socket") as sock:
    assert client.post("/automation", json={"action": "apply"}, **opts).status_code == 403
    sock.assert_not_called()
    conn = sock.return_value.__enter__.return_value
    conn.makefile.return_value.__enter__.return_value.readline.return_value = b'{"jobs":[]}'
    assert client.get("/automation", **opts).json == {"jobs": []}
    conn.sendall.assert_called_once_with(b"{}\n")
with patch.object(server, "power", return_value="test-task") as power:
    assert client.post("/power", json={}, **opts).status_code == 403
    power.assert_not_called()
    payload = {"id": 999, "action": "start"}
    assert client.post("/power", json=payload, headers={"Origin": origin}, **opts).status_code == 202
    power.assert_called_once_with(server.cfg, payload)
assert client.post("/logout", headers={"Origin": origin}, **opts).status_code == 200
assert client.get("/api", **opts).status_code == 401
print("PASS: proxy, session, callback, owner, origin, power request and sign-out")
