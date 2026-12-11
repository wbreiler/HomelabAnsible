"""Run an independent OpenAI comparison for one staged job. Read the key on stdin."""
import argparse
import base64
import fcntl
import io
import json
import os
import subprocess
import sys
import wave
from pathlib import Path

from worker import RATE, save

ENDPOINT = "https://api.openai.com/v1/audio/transcriptions"


def wav(samples):
    stream = io.BytesIO()
    with wave.open(stream, "wb") as out:
        out.setparams((1, 2, RATE, 0, "NONE", ""))
        out.writeframes((samples.clip(-1, 1) * 32767).astype("<i2").tobytes())
    return stream.getvalue()


def request(client, samples, refs):
    files = [("file", ("audio.wav", wav(samples), "audio/wav")),
             ("model", (None, "gpt-4o-transcribe-diarize")),
             ("response_format", (None, "diarized_json")),
             ("chunking_strategy", (None, "auto"))]
    for name, clip in refs:
        files.append(("known_speaker_names[]", (None, name)))
        files.append(("known_speaker_references[]", (None, clip)))
    response = client.post(ENDPOINT, files=files)
    response.raise_for_status()
    return response.json()["segments"]


def compare(job, client, *, browser_budget=None):
    config = json.loads((job / "comparison.json").read_text())
    isolated = None
    if browser_budget is None:
        from faster_whisper.audio import decode_audio
        if (job / "isolated.wav").exists():
            isolated = decode_audio(str(job / "isolated.wav"), sampling_rate=RATE)
        audio = decode_audio(str(job / "audio"), sampling_rate=RATE)
    else:
        from browser_audio import read_audio, reserve_cloud_minutes
        if config["references"] or (job / "isolated.wav").exists():
            raise ValueError("Browser comparisons accept only the submitted recording")
        audio = read_audio(job / "audio", collect=True)
    refs = []
    for ref in config["references"]:
        source = isolated if ref["isolated"] else audio
        clip = source[round(ref["start"] * RATE):round(ref["end"] * RATE)]
        if not 2 * RATE <= len(clip) <= 10 * RATE or len(refs) >= 4:
            raise ValueError("Invalid reference duration or count")
        refs.append((ref["name"], "data:audio/wav;base64," + base64.b64encode(wav(clip)).decode()))
    names = {name for name, _ in refs}
    rows = []
    count = (len(audio) + RATE * 300 - 1) // (RATE * 300)
    for i, start in enumerate(range(0, len(audio), RATE * 300), 1):
        save(job / "status", f"OpenAI comparison: part {i} of {count}\n")
        cache = job / f"comparison-{i:04}.json"
        if not cache.exists():
            chunk = audio[start:start + RATE * 300]
            if browser_budget is not None:
                reserve_cloud_minutes(browser_budget, len(chunk))
            save(cache, json.dumps(request(client, chunk, refs)))
        for seg in json.loads(cache.read_text()):
            label = seg["speaker"]
            rows.append(dict(start=start / RATE + seg["start"], end=start / RATE + seg["end"],
                             speaker=label if label in names else f"Part {i} / {label}", text=seg["text"]))
    if isolated is not None:
        save(job / "status", "OpenAI comparison: isolated voice\n")
        cache = job / "comparison-isolated.json"
        if not cache.exists():
            save(cache, json.dumps(request(client, isolated, [])))
        for seg in json.loads(cache.read_text()):
            rows.append(dict(start=config["isolated_offset"] + seg["start"],
                             end=config["isolated_offset"] + seg["end"],
                             speaker=config["isolated_name"] + " (isolated track)", text=seg["text"]))
    save(job / "transcript.json", json.dumps(dict(provider="openai", segments=sorted(rows, key=lambda r: r["start"])), ensure_ascii=False))
    save(job / "status", "done\n")


def main():
    import httpx2 as httpx

    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("job", type=Path)
    parser.add_argument("--detach", action="store_true")
    args = parser.parse_args()
    job = args.job
    if not (job / "comparison.json").is_file():
        parser.error("Select a staged comparison job")
    key = sys.stdin.buffer.read(4097).strip()
    if not key or len(key) > 4096 or any(byte <= 32 or byte >= 127 for byte in key):
        parser.error("Supply one API key on stdin")
    if args.detach:
        child = subprocess.Popen([sys.executable, __file__, str(job)], stdin=subprocess.PIPE,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        child.stdin.write(key)
        child.stdin.close()
        return
    with (job / ".comparison.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if (job / "transcript.json").exists():
            return
        try:
            with httpx.Client(headers={"Authorization": "Bearer " + key.decode()}, timeout=600, trust_env=False) as client:
                compare(job, client)
        except Exception as exc:
            code = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else type(exc).__name__
            stage = (job / "status").read_text().strip()
            save(job / "status", f"{stage}: failed ({code})\n")
            raise SystemExit(1) from None


if __name__ == "__main__":
    main()
