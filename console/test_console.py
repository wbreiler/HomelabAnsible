"""Run under Debian with the service dependencies. Only loopback sockets and fake credentials."""
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time

import requests
from websockets.sync.client import connect
from websockets.exceptions import InvalidStatus, ConnectionClosed


def test():
    with tempfile.TemporaryDirectory() as tmp, socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        host = "127.0.0.1:" + str(listener.getsockname()[1])
        origin = "https://" + host
        config = dict(SECRET_KEY="fake", CLIENT_ID="test", ISSUER="https://example.invalid",
                      PROXY="127.0.0.1", SUBJECT="demo", ORIGIN=origin, PROTECTED=[101], ACCESS_SERVICES=[104],
                      MANAGED_GUESTS={"101": ["lxc", "demo"], "104": ["lxc", "demo"], "105": ["qemu", "vm"]},
                      PVE_HOSTS=["example.invalid"], PVE_TOKEN="fake", CA="fake")
        Path(tmp, "cloud.json").write_text(json.dumps(config))
        os.environ["CREDENTIALS_DIRECTORY"] = tmp
        from server import app
        cookie = app.config["SESSION_COOKIE_NAME"] + "=" + app.session_interface.get_signing_serializer(app).dumps(
            {"sub": "demo", "_permanent": True})
        Path(tmp, "fake.py").write_text('''
import server, collect, ssl, websockets.sync.client
from server import app
from queue import Queue
def api(cfg, path, method="GET", data=None):
    if path == "/cluster/resources?type=vm":
        return [dict(vmid=n, name=name, type=kind, node="src", status="running")
                for n, name, kind in [(101,"demo","lxc"), (104,"demo","lxc"), (105,"vm","qemu"), (106,"other","lxc")]]
    if path == "/access/permissions":
        return {f"/vms/{n}": {"VM.Console": 0} for n in [101,104,105,106]}
    if path.endswith("/status/current"):
        return dict(name="vm" if "qemu" in path else "demo",status="running")
    assert path in ["/nodes/src/lxc/104/vncproxy","/nodes/src/qemu/105/vncproxy"]
    assert method=="POST" and data=={"websocket": 1}
    return dict(port=5902, ticket="server-only",password="display")
class Fake:
    def __enter__(self):
        self.q = Queue()
        self.q.put(b"screen")
        return self
    def __exit__(self,*args): pass
    def send(self,b): self.q.put(b)
    def recv(self,timeout):
        from queue import Empty
        try: return self.q.get(timeout=timeout)
        except Empty: raise TimeoutError()
def connect(url,**kwargs):
    assert url.startswith("wss://example.invalid:8006/api2/json/nodes/src/")
    assert url.endswith("/vncwebsocket?port=5902&vncticket=server-only")
    assert kwargs["additional_headers"]["Authorization"]=="PVEAPIToken=fake"
    return Fake()
server.api=collect.api=api
ssl.create_default_context=lambda **kw:None
websockets.sync.client.connect=connect
''')
        fd = listener.fileno()
        proc = subprocess.Popen(["gunicorn", "--bind", f"fd://{fd}", "--threads", "6", "--pythonpath", tmp,
                                 "--graceful-timeout", "4", "--log-level", "error", "fake:app"], pass_fds=[fd])
        listener.close()
        try:
            def dial(o=origin, c=cookie):
                return connect(f"ws://{host}/console", origin=o, additional_headers={"Cookie": c},
                               proxy=None, open_timeout=3, close_timeout=1)
            for _ in range(60):
                try:
                    requests.get("http://" + host + "/api", timeout=2)
                    break
                except requests.ConnectionError:
                    time.sleep(0.05)
            for o, c, expected in [(origin, "", 401), ("https://other.invalid", cookie, 403)]:
                try:
                    dial(o, c)
                    raise AssertionError("Accepted unauthorized socket")
                except InvalidStatus as exc:
                    assert exc.response.status_code == expected, exc.response.status_code
            body = dict(id=104, name="demo", host="src", kind="lxc")
            for change in ({}, dict(accessConfirmation="other"), dict(id=101), dict(id=106, name="other"), dict(host="dst", accessConfirmation="demo"), dict(path="/other")):
                with dial() as ws:
                    ws.send(json.dumps(body | change))
                    try:
                        ws.recv(timeout=3)
                        raise AssertionError("Accepted invalid guest")
                    except ConnectionClosed:
                        pass
            for spec in (dict(body, accessConfirmation="demo"), dict(body, id=105, name="vm", kind="qemu")):
                cookie = app.config["SESSION_COOKIE_NAME"] + "=" + app.session_interface.get_signing_serializer(app).dumps(
                    {"sub": "demo", "_permanent": True, "sid": str(spec["id"])})
                with dial(c=cookie) as ws:
                    ws.send(json.dumps(spec))
                    assert json.loads(ws.recv(timeout=3)) == {"password": "display"}
                    assert ws.recv(timeout=3) == b"screen"
                    ws.send(b"key")
                    assert ws.recv(timeout=3) == b"key"
                    res = requests.post("http://" + host + "/logout", headers={"Origin": origin, "Cookie": cookie}, timeout=3)
                    assert res.ok
                    try:
                        ws.recv(timeout=4)
                        raise AssertionError("Session remained open after logout")
                    except ConnectionClosed:
                        pass
                try:
                    dial(c=cookie)
                    raise AssertionError("Reused signed-out session")
                except InvalidStatus as exc:
                    assert exc.response.status_code == 401
            print("PASS Gunicorn upgrade, origin, session, identity, protected and unmanaged guests, VM/LXC relay, logout")
        finally:
            proc.terminate()
            proc.wait(timeout=10)


if __name__ == "__main__":
    test()
