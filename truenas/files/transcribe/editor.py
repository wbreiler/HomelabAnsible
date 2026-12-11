# /// script
# requires-python = ">=3.13,<3.14"
# dependencies = ["flask==3.1.2", "waitress==3.0.2", "av==16.0.1", "sherpa-onnx==2.0.4", "numpy>=2,<3"]
# ///
"""Private transcript editor. Each recording has its own edits and voice vectors."""
import hashlib
import json
import os
import re
import sqlite3
import threading
from contextlib import closing
from functools import lru_cache
from pathlib import Path

import av
import numpy as np
from flask import Flask, abort, jsonify, request, send_file

app = Flask(__name__, static_folder=None)
app.config.update(MAX_CONTENT_LENGTH=64 * 1024, TRUSTED_HOSTS=["127.0.0.1", "localhost"])
JOBS, STATE = Path("/jobs"), Path("/state")
index_lock = threading.Lock()


def recording(name):
    if not re.fullmatch(r"job-[a-zA-Z0-9_-]+", name) or not (JOBS / name / "status").is_file():
        abort(404)
    return JOBS / name


def segments(job):
    final = job / "transcript.json"
    if final.is_file():
        rows = json.loads(final.read_text())["segments"]
    else:
        rows = [row for path in sorted(job.glob("local-*.json")) for row in json.loads(path.read_text())]
    with closing(database(job)) as db:
        extra = db.execute("SELECT start, end, speaker, text FROM overlaps").fetchall()
    return sorted(rows + [dict(row) for row in extra], key=lambda row: row["start"])


def key(row):
    return hashlib.sha256(json.dumps([row[k] for k in ("start", "end", "speaker", "text")],
                                     ensure_ascii=False).encode()).hexdigest()


def database(job):
    db = sqlite3.connect(STATE / (job.name + ".sqlite"), timeout=10)
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE IF NOT EXISTS overlaps(start REAL, end REAL, speaker TEXT, text TEXT,
                                            PRIMARY KEY(start, end, speaker));
        CREATE TABLE IF NOT EXISTS edits(id TEXT PRIMARY KEY, text TEXT, name TEXT, rev INTEGER);
        CREATE TABLE IF NOT EXISTS voices(id TEXT PRIMARY KEY, vector BLOB);
    """)
    return db


@lru_cache(maxsize=1)
def extractor():
    import sherpa_onnx as s
    model = next(Path("/models").glob("snapshots/7829dca2f727a909e19d85983779c16db91a8f98/wespeaker_en_voxceleb_resnet34.onnx"))
    return s.SpeakerEmbeddingExtractor(s.SpeakerEmbeddingExtractorConfig(model=str(model), num_threads=1))


def vector(container, segment):
    start, end = segment["start"], segment["end"]
    if end - start < 1.5:
        return None
    start += max(0, (end - start - 6) / 2)
    end = min(end, start + 6)
    container.seek(int(start * av.time_base), backward=True)
    resample = av.AudioResampler(format="flt", layout="mono", rate=16000)
    samples = []
    for frame in container.decode(audio=0):
        if frame.time is None:
            continue
        if frame.time >= end:
            break
        for mono in resample.resample(frame):
            left = max(0, round((start - mono.time) * 16000))
            right = min(mono.samples, round((end - mono.time) * 16000))
            if right > left:
                samples.append(mono.to_ndarray().ravel()[left:right])
    if not samples:
        return None
    model = extractor()
    stream = model.create_stream()
    stream.accept_waveform(16000, np.concatenate(samples))
    stream.input_finished()
    if model.is_ready(stream):
        values = np.asarray(model.compute(stream), dtype=np.float32)
        norm = np.linalg.norm(values)
        if norm > 0:
            return (values / norm).tobytes()
    return None


def index(job, pending):
    try:
        with closing(database(job)) as db, av.open(str(job / "audio")) as audio:
            for row_id, row in pending:
                with db:
                    db.execute("INSERT OR IGNORE INTO voices VALUES (?,?)", (row_id, vector(audio, row)))
    except Exception as exc:
        app.logger.error("Voice analysis failed: %s", type(exc).__name__)
    finally:
        index_lock.release()


def suggestions(vectors, edits):
    groups = {}
    for row_id, edit in edits.items():
        if edit["name"] and row_id in vectors:
            groups.setdefault(edit["name"], []).append(vectors[row_id])
    if not groups:
        return {}
    labels = list(groups)
    centers = np.stack([np.mean(groups[name], axis=0) for name in labels])
    centers /= np.maximum(np.linalg.norm(centers, axis=1, keepdims=True), 1e-9)
    result = {}
    for row_id, voice in vectors.items():
        if edits.get(row_id, {}).get("name"):
            continue
        scores = centers @ voice
        best = int(scores.argmax())
        runner_up = np.partition(scores, -2)[-2] if len(scores) > 1 else 0
        if scores[best] >= 0.62 and scores[best] - runner_up >= 0.08:
            result[row_id] = labels[best]
    return result


@app.after_request
def private(response):
    response.headers.update({"Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
                             "X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff",
                             "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; frame-ancestors 'none'; object-src 'none'"})
    return response


@app.get("/")
def home():
    return send_file(Path(__file__).with_name("editor.html"))


@app.get("/editor.js")
def javascript():
    return send_file(Path(__file__).with_name("editor.js"))


@app.get("/jobs")
def jobs():
    return jsonify([dict(id=p.parent.name, title=(p.parent / "title").read_text().strip() if (p.parent / "title").is_file() else p.parent.name, status=p.read_text().strip())
                    for p in sorted(JOBS.glob("job-*/status"), key=lambda p: (p.parent / "audio").stat().st_mtime, reverse=True)
                    if not (p.parent / "fixture-on-hold").exists()])


@app.get("/jobs/<name>/audio")
def play(name):
    path = recording(name) / "audio"
    with av.open(str(path)) as container:
        fmt = container.format.name.split(",")[0]
    mime = {"mp3": "audio/mpeg", "mov": "audio/mp4", "ogg": "audio/ogg",
            "wav": "audio/wav", "flac": "audio/flac", "matroska": "audio/webm"}.get(fmt, "application/octet-stream")
    return send_file(path, mimetype=mime, conditional=True)


@app.get("/jobs/<name>")
def read(name):
    job = recording(name)
    rows = segments(job)
    ids = [key(row) for row in rows]
    current = set(ids)
    with closing(database(job)) as db:
        edits = {r["id"]: dict(r) for r in db.execute("SELECT * FROM edits") if r["id"] in current}
        cached = {k: v for k, v in db.execute("SELECT id,vector FROM voices") if k in current}
    learned = suggestions({k: np.frombuffer(v, np.float32) for k, v in cached.items() if v}, edits)
    pending = [(k, r) for k, r in zip(ids, rows) if k not in cached]
    named = sorted({e["name"] for e in edits.values() if e["name"]})
    if named and pending and index_lock.acquire(blocking=False):
        threading.Thread(target=index, args=(job, pending), daemon=True).start()
    for k, row in zip(ids, rows):
        edit = edits.get(k, {})
        row.update(id=k, name=edit.get("name", ""), rev=edit.get("rev", 0),
                   text=edit.get("text", row["text"]), suggestion=learned.get(k))
    return jsonify(rows=rows, names=named, analyzing=bool(named and pending),
                   status=(job / "status").read_text().strip())


@app.put("/jobs/<name>/<row_id>")
def update(name, row_id):
    if request.headers.get("Origin") != request.host_url.rstrip("/"):
        abort(403)
    job = recording(name)
    data = request.get_json()
    if not isinstance(data, dict) or not isinstance(data.get("text"), str) or not isinstance(data.get("name"), str):
        abort(400)
    text, speaker, rev = data["text"], data["name"].strip(), data.get("rev")
    if len(text) > 16000 or len(speaker) > 100 or type(rev) is not int:
        abort(400)
    if not any(key(row) == row_id for row in segments(job)):
        abort(404)
    with closing(database(job)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        prior = db.execute("SELECT rev FROM edits WHERE id=?", (row_id,)).fetchone()
        if rev != (prior[0] if prior else 0):
            abort(409)
        db.execute("INSERT OR REPLACE INTO edits VALUES (?,?,?,?)", (row_id, text, speaker, rev + 1))
    return jsonify(rev=rev + 1)


if __name__ == "__main__":
    from waitress import serve
    os.umask(0o077)
    serve(app, host="0.0.0.0", port=8080, threads=4)
