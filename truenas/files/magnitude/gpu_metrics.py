"""Publish GPU samples and completed local inference timings for Transcript Studio."""
import csv
import json
import os
import re
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
from contextlib import closing

OUTPUT = Path("/run/homelab-magnitude-metrics")
SNAPSHOT = OUTPUT / "sample.json"


def gpu():
    fields = "name,utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw"
    result = subprocess.run(["/usr/bin/nvidia-smi", "--query-gpu=" + fields, "--format=csv,noheader,nounits"],
                            capture_output=True, text=True, check=True, timeout=4)
    for name, *values in csv.reader(result.stdout.splitlines(), skipinitialspace=True):
        if name.endswith("RTX 5050"):
            return dict(zip(("usage", "used", "total", "temperature", "power"),
                            (float(v) if v.replace(".", "", 1).isdigit() else None for v in values)))
    return None


def requests(database):
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute("""
            SELECT model, completed_at, output, first_token_ms,
                   1000.0 * output / generation_ms AS tps
            FROM usage WHERE complete = 1 AND model LIKE 'local:%'
            ORDER BY completed_at DESC LIMIT 8
        """)]


class WhisperTimings:
    """Match a worker's decoding-start timestamp to its atomic checkpoint."""
    def __init__(self, recent=()):
        self.pending = {}
        self.recent = list(recent)

    def sample(self, jobs):
        for job in jobs.glob("job-*"):
            if not any((job / marker).is_file() for marker in ("local-web-ready", "ready")):
                continue
            try:
                with (job / "status").open() as status:
                    match = re.fullmatch(r"(?:Part (\d+)/(\d+): )?transcribing from minute 0 of \d+", status.read().strip())
                    if match:
                        part, count = (int(v or 1) for v in match.groups())
                        checkpoint = job / (f"local-{part:05}.json" if match[1] else "transcript.json")
                        self.pending[checkpoint] = (os.fstat(status.fileno()).st_mtime, part, count)
            except (FileNotFoundError, PermissionError):
                continue
        for checkpoint, (start, part, count) in list(self.pending.items()):
            try:
                end = checkpoint.stat().st_mtime
            except (FileNotFoundError, PermissionError):
                # A paused or failed attempt has no completed timing.
                if not any((checkpoint.parent / m).is_file() for m in ("local-web-ready", "ready")):
                    del self.pending[checkpoint]
                continue
            del self.pending[checkpoint]
            if end <= start or any(row["completed"] == end and row["job"] == checkpoint.parent.name for row in self.recent):
                continue
            duration = end - start
            self.recent.append(dict(job=checkpoint.parent.name, part=part, count=count, seconds=duration, completed=end))
        self.recent.sort(key=lambda row: row["completed"], reverse=True)
        del self.recent[8:]
        return self.recent


def main(database):
    try:
        previous = json.loads(SNAPSHOT.read_text())
    except (OSError, ValueError):
        previous = {}
    history = previous.get("history", [])
    timings = WhisperTimings(previous.get("whisper", []))
    while True:
        now = time.time()
        try:
            card = gpu()
        except (ValueError, OSError, subprocess.SubprocessError):
            card = None
        try:
            recent = requests(database)
        except sqlite3.Error:
            recent = None
        history = [point for point in history if point[0] > now - 300]
        history.append([now, card and card["usage"]])
        temp = SNAPSHOT.with_suffix(".tmp")
        temp.write_text(json.dumps(dict(time=now, gpu=card, requests=recent, history=history, whisper=timings.sample(Path("/tmp/jobs")))))
        temp.chmod(0o644)
        os.replace(temp, SNAPSHOT)
        # A short decode can start and finish between two GPU samples.
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            time.sleep(.25)
            timings.sample(Path("/tmp/jobs"))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
