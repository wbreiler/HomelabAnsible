# /// script
# requires-python = ">=3.13,<3.14"
# dependencies = ["faster-whisper==1.2.1", "openai==3.66.0", "av==16.0.1", "sherpa-onnx==2.0.4"]
# ///
"""Publish browser uploads into the local queue and run their OpenAI comparisons."""
import fcntl
import json
import os
import shutil
import time
import threading
from pathlib import Path

import httpx2 as httpx

from compare import compare
from faster_whisper.audio import decode_audio
from worker import RATE, recognize, save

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


def run():
    os.umask(0o077)
    while True:
        for marker in sorted(INBOX.glob("job-*/ready")):
            publish(marker.parent)
        time.sleep(1)


def local_queue():
    while True:
        for marker in sorted(JOBS.glob("job-*/local-web-ready")):
            job = marker.parent
            try:
                if not (job / "transcript.json").exists():
                    save(job / "status", "Decoding audio\n")
                    audio = decode_audio(str(job / "audio"), sampling_rate=RATE)
                    rows = recognize(job, audio)
                    del audio
                    if not rows:
                        raise ValueError("No speech detected")
                    save(job / "transcript.json", json.dumps(dict(provider="local", segments=rows), ensure_ascii=False))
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
            job = marker.parent
            try:
                with (job / ".comparison.lock").open("a") as lock:
                    fcntl.flock(lock, fcntl.LOCK_EX)
                    if not (job / "transcript.json").exists():
                        key = Path("/run/secrets/openai").read_text().strip()
                        with httpx.Client(headers={"Authorization": "Bearer " + key}, timeout=600, trust_env=False) as client:
                            compare(job, client)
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
