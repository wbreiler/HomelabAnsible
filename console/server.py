"""Nash Cloud application, behind the trusted TLS proxy."""
import json
import os
import threading
from datetime import timedelta
from pathlib import Path

import requests
from authlib.integrations.flask_client import OAuth
from flask import Flask, abort, jsonify, redirect, request, session, send_from_directory

from collect import collect, power

private = Path(os.environ["CREDENTIALS_DIRECTORY"])
cfg = json.loads((private / "cloud.json").read_text())
cfg["CA"] = "/opt/nash-cloud/ca.pem"
origin = cfg["ORIGIN"]
app = Flask(__name__, static_folder=None)
app.config.update(SECRET_KEY=cfg["SECRET_KEY"], SESSION_COOKIE_NAME="__Host-nash",
                  SESSION_COOKIE_SECURE=True, SESSION_COOKIE_HTTPONLY=True,
                  SESSION_COOKIE_SAMESITE="Lax", SESSION_REFRESH_EACH_REQUEST=False,
                  PERMANENT_SESSION_LIFETIME=timedelta(hours=4), MAX_CONTENT_LENGTH=2048)
oidc = OAuth(app).register(
    "pocket", client_id=cfg["CLIENT_ID"],
    server_metadata_url=cfg["ISSUER"] + "/.well-known/openid-configuration",
    client_kwargs={"scope": "openid", "code_challenge_method": "S256",
                   "token_endpoint_auth_method": "none"})
state = {"loading": False}
lock = threading.Lock()


def refresh():
    if not lock.acquire(False):
        return
    state["loading"] = True
    try:
        data = collect(cfg)
        if not data["nodes"]:
            raise ValueError
        state.update(data=data, error=None)
    except Exception as exc:
        app.logger.error("Inventory failed (%s)", type(exc).__name__)
        state["error"] = "Inventory unavailable. Check the Proxmox connection."
    finally:
        state["loading"] = False
        lock.release()


@app.before_request
def authorize():
    if request.remote_addr != cfg["PROXY"] or "https://" + request.host != origin:
        abort(403)
    if request.method == "POST" and request.headers.get("Origin") != origin:
        abort(403)
    if request.endpoint == "callback":
        return
    if session.get("sub") != cfg["SUBJECT"]:
        if request.path == "/" and request.method == "GET":
            session.clear()
            return oidc.authorize_redirect(origin + "/callback")
        abort(401)


@app.after_request
def secure(response):
    response.headers.update({
        "Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
        "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY",
        "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; font-src 'self' data:; "
                                   "style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'"
    })
    return response


@app.get("/callback")
def callback():
    try:
        claims = oidc.authorize_access_token()["userinfo"]
    except Exception:
        session.clear()
        abort(403, "Sign-in failed. Return to the console home page and sign in again.")
    session.clear()
    if claims.get("iss") != cfg["ISSUER"] or claims.get("sub") != cfg["SUBJECT"]:
        abort(403)
    session.permanent = True
    session["sub"] = claims["sub"]
    return redirect("/")


@app.post("/logout")
def logout():
    session.clear()
    return 'Signed out of Nash Cloud. <a href="/">Sign in again</a>'


@app.get("/")
def home():
    return send_from_directory("dist", "index.html")


@app.get("/assets/<path:name>")
def asset(name):
    return send_from_directory("dist/assets", name)


@app.get("/api")
def inventory():
    if not state.get("data") and not state["loading"] and not state.get("error"):
        refresh()
    return jsonify(state.copy())


@app.post("/refresh")
def update():
    refresh()
    return "", 204


@app.post("/power")
def change():
    body = request.get_json()
    if not isinstance(body, dict):
        abort(400)
    try:
        task = power(cfg, body)
    except ValueError as exc:
        return jsonify(error=str(exc)), 409
    except requests.RequestException:
        return jsonify(error="Could not confirm acceptance. Check Proxmox tasks before retrying."), 502
    app.logger.warning("Accepted %s for guest %s", body["action"], body["id"])
    return jsonify(task=task), 202


@app.route("/automation", methods=["GET", "POST"])
def automation():
    import socket
    body = request.get_json() if request.method == "POST" else {}
    if not isinstance(body, dict) or (request.method == "POST" and not body):
        abort(400)
    try:
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(4)
            client.connect("/run/nash-runner/control")
            client.sendall(json.dumps(body, ensure_ascii=False).encode() + b"\n")
            with client.makefile("rb") as stream:
                result = json.loads(stream.readline(1048576))
        return jsonify(result), 400 if "error" in result else 200
    except (OSError, ValueError):
        return jsonify(error="Automation worker unavailable. Refresh before retrying."), 503
