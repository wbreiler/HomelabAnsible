"""Ping the Studio owner after both passes of a browser recording finish."""
import http.client
import json
import os
from pathlib import Path
import re
import sqlite3
import time
from urllib.parse import urlsplit


def initialize(db):
    with db:
        db.execute("CREATE TABLE IF NOT EXISTS settings (started REAL NOT NULL)")
        db.execute("INSERT INTO settings SELECT ? WHERE NOT EXISTS (SELECT 1 FROM settings)", (time.time(),))
        db.execute("CREATE TABLE IF NOT EXISTS delivery (job TEXT PRIMARY KEY, receipt TEXT)")
    return db.execute("SELECT started FROM settings").fetchone()[0]


def check(db, jobs, started, ping):
    for pair in jobs.glob("job-openai-*/comparison.json"):
        job = "job-" + pair.parent.name.removeprefix("job-openai-")
        try:
            if json.loads(pair.read_text()).get("source_job") != job:
                continue
        except (OSError, ValueError):
            continue
        stored = db.execute("SELECT receipt FROM delivery WHERE job=?", (job,)).fetchone()
        if stored and stored[0]:
            continue
        local, cloud = jobs / job / "transcript.json", pair.parent / "transcript.json"
        if not local.is_file() or not cloud.is_file():
            if not stored:
                with db:
                    db.execute("INSERT INTO delivery VALUES (?,NULL)", (job,))
            continue
        if not stored and max(local.stat().st_mtime, cloud.stat().st_mtime) < started:
            continue
        receipt = ping()
        with db:
            db.execute("INSERT OR REPLACE INTO delivery VALUES (?,?)", (job, receipt))
        print("Discord accepted a completion ping.", flush=True)


class Retry(Exception):
    def __init__(self, delay, status):
        self.delay, self.status = delay, status


def ping(url, owner):
    endpoint = urlsplit(url)
    payload = {"content": f"<@{owner}> Your transcription is ready.",
               "allowed_mentions": {"parse": [], "users": [owner]}}
    client = http.client.HTTPSConnection(endpoint.hostname, timeout=20)
    try:
        client.request("POST", endpoint.path + "?wait=true", json.dumps(payload),
                       {"Content-Type": "application/json", "User-Agent": "TranscriptStudio/1.0"})
        response = client.getresponse()
        if response.status == 429:
            raise Retry(max(1, float(json.loads(response.read())["retry_after"])), 429)
        if response.status != 200:
            raise Retry(300 if response.status < 500 else 30, response.status)
        receipt = json.loads(response.read())["id"]
        if not isinstance(receipt, str) or not receipt.isdecimal():
            raise ValueError("Missing Discord receipt")
        return receipt
    finally:
        client.close()


def main():
    os.umask(0o077)
    url = Path("/secrets/webhook").read_text().strip()
    owner = Path("/secrets/owner").read_text().strip()
    if not re.fullmatch(r"https://discord(?:app)?\.com/api/webhooks/\d+/[\w-]+", url) or not re.fullmatch(r"\d{16,20}", owner):
        raise SystemExit("Invalid notification settings")
    with sqlite3.connect("/state/notify.sqlite") as db:
        started = initialize(db)
        while True:
            delay = 15
            try:
                check(db, Path("/jobs"), started, lambda: ping(url, owner))
            except Retry as error:
                delay = error.delay
                print(f"Discord HTTP {error.status}. Retrying in {delay:g}s.", flush=True)
            except (OSError, ValueError, KeyError, sqlite3.Error, http.client.HTTPException) as error:
                print(f"Notification check will retry ({type(error).__name__})", flush=True)
                delay = 30
            time.sleep(delay)


if __name__ == "__main__":
    main()
