# /// script
# requires-python = ">=3.13,<3.14"
# dependencies = ["faster-whisper==1.2.1", "openai==3.66.0", "av==16.0.1", "nvidia-cublas-cu12==12.9.3.13", "nvidia-cudnn-cu12==9.29.0.40", "sherpa-onnx==2.0.4"]
# ///
"""Publish browser uploads into the local queue and run their OpenAI comparisons."""
import fcntl
import json
import os
import re
import shutil
import time
import threading
from pathlib import Path

import httpx2 as httpx

from browser_audio import BudgetExceeded
from compare import compare
from whisper_gpu import transcribe
from worker import save

INBOX, JOBS = Path("/incoming"), Path("/jobs")


def publish(upload):
    job = JOBS / upload.name
    other = JOBS / ("job-openai-" + upload.name[4:])
    for path in (job, other):
        path.mkdir(exist_ok=True)
    if not (job / "audio").exists():
        temp = job / "audio.upload"
        shutil.copyfile(upload / "audio", temp)
        temp.replace(job / "audio")
    if not (other / "audio").exists():
        os.link(job / "audio", other / "audio")
    title = (upload / "title").read_text()
    save(job / "title", title)
    save(other / "title", title + " · OpenAI")
    save(other / "comparison.json", json.dumps({"references": [], "source_job": job.name}))
    for path in (job, other):
        if not (path / "status").exists():
            save(path / "status", "Queued\n")
    # Marker creation precedes inbox acknowledgement so interrupted submissions resume.
    if not (job / "transcript.json").exists():
        (job / "local-web-ready").touch()
    (other / "cloud-ready").touch()
    (upload / "ready").unlink()
    (upload / "audio").unlink()


def resume_requested():
    for request in INBOX.glob("resume-job-*"):
        name = request.name.removeprefix("resume-")
        if re.fullmatch(r"job-[a-zA-Z0-9_-]+", name):
            job = JOBS / name
            for marker in ("local-web-ready", "cloud-ready"):
                paused = job / (marker + ".paused")
                if paused.is_file():
                    save(job / "status", "Resuming from saved checkpoints\n")
                    paused.rename(job / marker)
        request.unlink(missing_ok=True)


def run():
    os.umask(0o077)
    while True:
        resume_requested()
        for marker in sorted(INBOX.glob("job-*/ready")):
            publish(marker.parent)
        time.sleep(1)


def local_queue():
    while True:
        for marker in sorted(JOBS.glob("job-*/local-web-ready")):
            job = marker.parent
            try:
                if not (job / "transcript.json").exists():
                    transcribe(job)
                    save(job / "status", "Transcript ready\n")
                if not (job / "notes.txt").exists():
                    (job / "ready").touch()
            except Exception as exc:
                save(job / "status", f"Local transcription failed ({type(exc).__name__})\n")
            marker.unlink(missing_ok=True)
        time.sleep(1)


def cloud_queue():
    os.umask(0o077)
    while True:
        for marker in sorted(JOBS.glob("job-*/cloud-ready")):
            try:
                due = marker.stat().st_mtime
            except FileNotFoundError:
                continue
            if due > time.time():
                continue
            job = marker.parent
            try:
                with (job / ".comparison.lock").open("a") as lock:
                    fcntl.flock(lock, fcntl.LOCK_EX)
                    if not (job / "transcript.json").exists():
                        key = Path("/run/secrets/openai").read_text().strip()
                        with httpx.Client(headers={"Authorization": "Bearer " + key}, timeout=600, trust_env=False) as client:
                            compare(job, client, browser_budget=INBOX / "cloud-budget.sqlite")
            except BudgetExceeded as exc:
                save(job / "status", "Waiting for the daily browser transcription budget\n")
                try:
                    os.utime(marker, (exc.retry_at, exc.retry_at))
                except FileNotFoundError:
                    pass
                continue
            except Exception as exc:
                reason = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else type(exc).__name__
                save(job / "status", f"OpenAI failed ({reason})\n")
            marker.unlink(missing_ok=True)
        time.sleep(2)


if __name__ == "__main__":
    os.umask(0o077)
    threading.Thread(target=local_queue, daemon=True).start()
    threading.Thread(target=cloud_queue, daemon=True).start()
    run()
