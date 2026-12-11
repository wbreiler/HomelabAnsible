"""Admission limits for the private browser queue. SSH jobs have separate consent."""
from contextlib import closing
import math
import sqlite3
import time

import av
import numpy as np

RATE = 16000
MAX_RECORDING_MINUTES = 120
MAX_PAID_MINUTES = 240
MAX_QUEUE_BYTES = 256 * 1024 * 1024
MAX_QUEUE_JOBS = 8
FORMATS = "mp3,wav,flac,ogg,matroska,webm,mov,mp4,m4a,3gp,3g2,mj2,aac,aiff,asf,avi"


class AudioTooLong(ValueError):
    pass


class BudgetExceeded(ValueError):
    def __init__(self, retry_at):
        self.retry_at = retry_at
        super().__init__("Browser transcription budget reached")


def read_audio(path, *, collect):
    """Apply the same sample limit during validation and worker decode."""
    total = 0
    samples = bytearray()
    resampler = av.AudioResampler(format="flt", layout="mono", rate=RATE)

    def consume(frame):
        nonlocal total
        for mono in resampler.resample(frame):
            total += mono.samples
            if total > MAX_RECORDING_MINUTES * 60 * RATE:
                raise AudioTooLong("Recording exceeds the browser duration limit")
            if collect:
                samples.extend(mono.to_ndarray().tobytes())

    with path.open("rb") as file, av.open(file, options={"format_whitelist": FORMATS, "protocol_whitelist": ""}) as source:
        if not source.streams.audio:
            raise ValueError("No audio stream")
        for frame in source.decode(audio=0):
            if frame.sample_rate <= 0 or frame.samples / frame.sample_rate > MAX_RECORDING_MINUTES * 60:
                raise AudioTooLong("Audio frame exceeds the browser duration limit")
            frame.pts = None
            consume(frame)
        consume(None)
    if not total:
        raise ValueError("Empty audio stream")
    return np.frombuffer(samples, dtype=np.float32) if collect else total


def queue_has_room(inbox, jobs, size):
    # The publisher creates both worker markers before removing the inbox marker.
    pending = {p.parent.name for p in inbox.glob("job-*/ready")}
    pending.update(p.parent.name for p in jobs.glob("job-*/local-web-ready*"))
    pending.update("job-" + p.parent.name.removeprefix("job-openai-") for p in jobs.glob("job-openai-*/cloud-ready*"))
    pending.update(p.parent.name for p in jobs.glob("job-*/ready")
                   if (jobs / ("job-openai-" + p.parent.name[4:]) / "comparison.json").exists())
    if len(pending) >= MAX_QUEUE_JOBS:
        return False
    for name in pending:
        try:
            size += (inbox / name / "audio").stat().st_size
        except FileNotFoundError:
            try:
                size += (jobs / name / "audio").stat().st_size
            except FileNotFoundError:
                # An operator can remove a finished job during this snapshot.
                continue
    return size <= MAX_QUEUE_BYTES


def reserve_cloud_minutes(path, samples):
    # Reserve every uncached request before transmission, including ambiguous retries.
    with closing(sqlite3.connect(path, timeout=10)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS charges (at INTEGER, minutes INTEGER)")
        db.execute("BEGIN IMMEDIATE")
        now = int(time.time())
        db.execute("DELETE FROM charges WHERE at <= ?", (now - 86400,))
        used = db.execute("SELECT COALESCE(SUM(minutes),0) FROM charges").fetchone()[0]
        minutes = math.ceil(samples / (RATE * 60))
        if used + minutes > MAX_PAID_MINUTES:
            oldest = db.execute("SELECT MIN(at) FROM charges").fetchone()[0]
            raise BudgetExceeded(oldest + 86400)
        db.execute("INSERT INTO charges VALUES (?,?)", (now, minutes))
