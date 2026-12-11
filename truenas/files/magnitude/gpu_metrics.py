"""Publish GPU samples and completed local inference timings for Transcript Studio."""
import csv
import json
import os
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


def main(database):
    history = []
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
        temp.write_text(json.dumps(dict(time=now, gpu=card, requests=recent, history=history)))
        temp.chmod(0o644)
        os.replace(temp, SNAPSHOT)
        time.sleep(5)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
