"""Run inside the editor environment. Optional argument: public two-speaker WAV."""
import io
import json
import os
import wave
from collections import deque
import sys
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import numpy as np
import editor
import browser_audio
import compare

SAMPLE = Path(sys.argv.pop()) if len(sys.argv) == 2 and not sys.argv[1].startswith("-") else None


class EditorTest(unittest.TestCase):
    def test_shared_login_budget_expires_and_ignores_forwarded_addresses(self):
        client = editor.app.test_client()
        with patch.object(editor, "ORIGIN", "https://localhost"), patch.dict(os.environ, EDITOR_PROXY="127.0.0.1"), \
                patch.object(editor, "failed_logins", deque()), patch.object(Path, "read_bytes", return_value=b"test-only"), \
                patch.object(editor.time, "monotonic", return_value=100) as clock:
            for _ in range(12):
                self.assertEqual(client.get("/", headers={"X-Real-IP": "192.0.2.1"}).status_code, 401)
            for n in range(10):
                response = client.get("/", auth=("editor", "wrong"), headers={"X-Real-IP": "192.0.2.1", "X-Forwarded-For": str(n)})
                self.assertEqual(response.status_code, 401)
            response = client.get("/", auth=("editor", "test-only"), headers={"X-Real-IP": "192.0.2.1"})
            self.assertEqual(response.status_code, 429)
            self.assertGreater(int(response.headers["Retry-After"]), 0)
            self.assertEqual(client.get("/", auth=("editor", "test-only")).status_code, 403)
            with client.get("/", auth=("editor", "test-only"), headers={"X-Real-IP": "192.0.2.2"}) as fresh:
                self.assertEqual(fresh.status_code, 200)
            for peer in range(2, 7):
                for _ in range(10):
                    self.assertEqual(client.get("/", auth=("editor", "wrong"), headers={"X-Real-IP": f"192.0.2.{peer}"}).status_code, 401)
            self.assertEqual(client.get("/", auth=("editor", "wrong"), headers={"X-Real-IP": "192.0.2.99"}).status_code, 429)
            clock.return_value = 161
            with client.get("/", auth=("editor", "test-only"), headers={"X-Real-IP": "192.0.2.1"}) as response:
                self.assertEqual(response.status_code, 200)

    def test_non_audio_is_rejected_before_publication(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(editor, "INBOX", root), patch.object(editor, "JOBS", root):
                response = editor.app.test_client().post(
                    "/upload?providers=local,openai&title=sample.wav", data=b"plain text",
                    content_type="audio/wav", headers={"Origin": "http://localhost"})
                self.assertEqual(response.status_code, 422)
                self.assertEqual(list(root.iterdir()), [])

    def test_audio_admission_and_shared_worker_limit(self):
        out = io.BytesIO()
        with wave.open(out, "wb") as wav:
            wav.setparams((1, 2, 8000, 0, "NONE", ""))
            wav.writeframes(b"\x00\x00" * 8000)
        data = out.getvalue()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inbox, jobs = root / "inbox", root / "jobs"
            inbox.mkdir()
            jobs.mkdir()
            with patch.object(editor, "INBOX", inbox), patch.object(editor, "JOBS", jobs):
                client = editor.app.test_client()
                def submit():
                    return client.post("/upload?providers=local,openai&title=one", data=data,
                                       content_type="application/octet-stream", headers={"Origin": "http://localhost"})
                receipt = submit()
                self.assertEqual(receipt.status_code, 202)
                audio = inbox / receipt.json["id"] / "audio"
                self.assertEqual(len(browser_audio.read_audio(audio, collect=True)), 16000)
                with patch.object(browser_audio, "MAX_QUEUE_BYTES", 2 * len(data) - 1):
                    self.assertEqual(submit().status_code, 429)
                    job = jobs / audio.parent.name
                    job.mkdir()
                    (job / "local-web-ready").touch()
                    audio.rename(job / "audio")
                    (audio.parent / "ready").unlink()
                    self.assertEqual(submit().status_code, 429)
                    (job / "local-web-ready").rename(job / "local-web-ready.paused")
                    self.assertEqual(submit().status_code, 429)
                    (job / "local-web-ready.paused").unlink()
                    companion = jobs / ("job-openai-" + job.name.removeprefix("job-"))
                    companion.mkdir()
                    (companion / "cloud-ready.paused").touch()
                    self.assertEqual(submit().status_code, 429)
                with patch.object(browser_audio, "MAX_RECORDING_MINUTES", 0.01):
                    self.assertEqual(submit().status_code, 413)
                    with self.assertRaises(browser_audio.AudioTooLong):
                        browser_audio.read_audio(job / "audio", collect=True)
                self.assertEqual(len(list(inbox.iterdir())), 1)

    def test_budget_survives_reopen_and_charges_retries(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(browser_audio, "MAX_PAID_MINUTES", 2), \
                patch.object(browser_audio.time, "time", return_value=10) as clock:
            path = Path(directory) / "budget.sqlite"
            for _ in range(2):
                browser_audio.reserve_cloud_minutes(path, 1)
            with self.assertRaises(browser_audio.BudgetExceeded) as exc:
                browser_audio.reserve_cloud_minutes(path, 1)
            self.assertEqual(exc.exception.retry_at, 86410)
            clock.return_value = exc.exception.retry_at
            browser_audio.reserve_cloud_minutes(path, 1)

    def test_cloud_reserves_before_request_and_keeps_completed_parts_free(self):
        with tempfile.TemporaryDirectory() as directory:
            job = Path(directory)
            (job / "comparison.json").write_text('{"references":[]}')
            (job / "audio").write_bytes(compare.wav(np.zeros(16000, dtype=np.float32)))
            budget = job / "budget.sqlite"
            with patch.object(browser_audio, "MAX_PAID_MINUTES", 1), patch.object(compare, "request", return_value=[]) as provider:
                compare.compare(job, object(), browser_budget=budget)
                compare.compare(job, object(), browser_budget=budget)
                (job / "comparison-0001.json").unlink()
                with self.assertRaises(browser_audio.BudgetExceeded):
                    compare.compare(job, object(), browser_budget=budget)
                self.assertEqual(provider.call_count, 1)

    def test_summary_demands_matching_source_for_every_claim(self):
        source = "[00:00:01] Ana: We meet Thursday."
        def result(quote):
            return json.dumps({"points": [{"claim": "Meeting on Thursday.", "quote": quote}]})
        self.assertIn("We meet Thursday.", editor.cited_summary(result("We meet Thursday."), source))
        for bad in ("", "We meet Monday."):
            with self.assertRaises(ValueError):
                editor.cited_summary(result(bad), source)

    def test_resume_requests_only_paused_passes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            local, cloud = root / "job-local", root / "job-openai-local"
            for job in (local, cloud):
                job.mkdir()
                (job / "status").write_text("Paused by user")
            (local / "audio").touch()
            (cloud / "audio").hardlink_to(local / "audio")
            (cloud / "comparison.json").write_text('{"references":[]}')
            for job, marker in ((local, "local-web-ready"), (cloud, "cloud-ready")):
                (job / (marker + ".paused")).touch()
            with patch.object(editor, "JOBS", root), patch.object(editor, "RESUME_INBOX", root):
                client = editor.app.test_client()
                url = "/jobs/job-local/resume"
                self.assertEqual(client.post(url).status_code, 403)
                for _ in range(2):
                    self.assertEqual(client.post(url, headers={"Origin": "http://localhost"}).status_code, 202)
                self.assertEqual(sorted(r.name for r in root.glob("resume-*")), ["resume-job-local", "resume-job-openai-local"])

    def test_overlap_survives_final_transcript(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(editor, "STATE", Path(directory)):
            job = Path(directory) / "job-a"
            job.mkdir()
            original = dict(start=40.1, end=44.2, speaker="A", text="original")
            (job / "local-00001.json").write_text(json.dumps([original]))
            with closing(editor.database(job)) as db, db:
                db.execute("INSERT INTO overlaps VALUES (40,45,'Overlapping voice','')")
            partial = editor.segments(job)
            (job / "transcript.json").write_text(json.dumps({"segments": [original]}))
            self.assertEqual(partial, editor.segments(job))
            self.assertEqual(partial[1], original)
            self.assertEqual(len(partial), 2)

    def test_cloud_checkpoints_pair_and_section_conflicts(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(editor, "JOBS", root), patch.object(editor, "STATE", root):
                job, cloud = root / "job-local", root / "job-cloud"
                for path in [job, cloud]:
                    path.mkdir()
                    (path / "status").write_text("running")
                (job / "audio").touch()
                (cloud / "audio").hardlink_to(job / "audio")
                (cloud / "comparison.json").write_text('{"references":[]}')
                (cloud / "comparison-0002.json").write_text(json.dumps([
                    dict(start=1, end=2, speaker="A", text="cloud")]))
                client = editor.app.test_client()
                self.assertEqual(client.get("/jobs/job-local").json["companion"], "job-cloud")
                self.assertEqual(client.get("/jobs/job-cloud").json["rows"][0]["start"], 301)
                selection = dict(rev=0, source="Merged", text="Ana's notes; 50% _done\n東京")
                url = "/jobs/job-local/sections/10"
                self.assertEqual(client.put(url, json=selection).status_code, 403)
                headers = {"Origin": "http://localhost"}
                self.assertEqual(client.put(url, json=selection, headers=headers).status_code, 200)
                self.assertEqual(client.put(url, json=selection, headers=headers).status_code, 409)
                saved = client.get("/jobs/job-local").json["sections"]["10"]
                self.assertEqual(saved["text"], selection["text"])
                self.assertEqual(client.get("/jobs/job-cloud").json["rows"][0]["text"], "cloud")

    def test_saved_summary_tracks_edits(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            job = root / "job-a"
            job.mkdir()
            (job / "status").write_text("done")
            rows = [dict(start=0, end=2, speaker="A", text="original"),
                    dict(start=31, end=33, speaker="B", text="local")]
            (job / "transcript.json").write_text(json.dumps({"segments": rows}))
            with patch.object(editor, "STATE", root), patch.object(editor, "JOBS", root), patch.object(editor, "summarize", return_value="Overview") as model:
                with closing(editor.database(job)) as db, db:
                    db.execute("INSERT INTO sections VALUES (1,'Merged','merged text',1)")
                    db.execute("INSERT INTO edits VALUES (?,'corrected','Sherry',1)", (editor.key(rows[0]),))
                    db.execute("INSERT INTO voices VALUES (?,NULL)", (editor.key(rows[0]),))
                    db.execute("INSERT INTO voices VALUES (?,NULL)", (editor.key(rows[1]),))
                client = editor.app.test_client()
                url = "/jobs/job-a/summary"
                headers = {"Origin": "http://localhost"}
                self.assertEqual(client.post(url).status_code, 403)
                self.assertEqual(client.post(url, headers=headers).status_code, 202)
                for _ in range(100):
                    info = client.get("/jobs/job-a").json["summary"]
                    if not info["pending"]:
                        break
                    time.sleep(.01)
                self.assertTrue(info["current"])
                self.assertEqual(info["text"], "Overview")
                self.assertEqual(client.post(url, headers=headers).status_code, 200)
                model.assert_called_once_with("[00:00:00] Sherry: corrected\nmerged text")
                with closing(editor.database(job)) as db, db:
                    db.execute("UPDATE sections SET text='updated'")
                self.assertFalse(client.get("/jobs/job-a").json["summary"]["current"])

    def test_sidebar_speakers_are_recording_scoped(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(editor, "STATE", root), patch.object(editor, "JOBS", root):
                for name in ["job-a", "job-b"]:
                    (root / name).mkdir()
                    (root / name / "status").write_text("queued")
                client = editor.app.test_client()
                url = "/jobs/job-a/speakers"
                headers = {"Origin": "http://localhost"}
                self.assertEqual(client.post(url, json={"name": "Sherry"}).status_code, 403)
                for name in ("", " ", "A" * 101):
                    self.assertEqual(client.post(url, json={"name": name}, headers=headers).status_code, 400)
                for name in (" Sherry ", "Sherry"):
                    self.assertEqual(client.post(url, json={"name": name}, headers=headers).json["name"], "Sherry")
                self.assertEqual(client.get("/jobs/job-a").json["names"], ["Sherry"])
                self.assertEqual(client.get("/jobs/job-b").json["names"], [])

    def test_learning_and_correction(self):
        vectors = {"a": np.array([1., 0]), "b": np.array([.99, .01]), "c": np.array([0., 1.])}
        self.assertEqual(editor.suggestions(vectors, {"a": {"name": "Alice"}}), {"b": "Alice"})
        self.assertEqual(editor.suggestions(vectors, {"a": {"name": "Bob"}}), {"b": "Bob"})
        self.assertEqual(editor.suggestions(vectors, {"a": {"name": ""}}), {})

    @unittest.skipUnless(SAMPLE, "supply a speech WAV for the real speaker model check")
    def test_recording_scoped_audio_matches_and_edits(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(editor, "STATE", root), patch.object(editor, "JOBS", root):
                rows = [dict(start=2., end=7., speaker="Speaker 1", text="original"),
                        dict(start=2.1, end=6.9, speaker="Speaker 2", text="same voice")]
                for name in ["job-first", "job-next"]:
                    job = root / name
                    job.mkdir()
                    (job / "audio").symlink_to(SAMPLE)
                    (job / "status").write_text("done")
                    (job / "transcript.json").write_text(json.dumps({"segments": rows}))
                client = editor.app.test_client()
                url = "/jobs/job-first/" + editor.key(rows[0])
                edit = dict(text="corrected", name="Alice", rev=0)
                self.assertEqual(client.put(url, json=edit).status_code, 403)
                headers = {"Origin": "http://localhost"}
                self.assertEqual(client.put(url, json=edit, headers=headers).status_code, 200)
                self.assertEqual(client.put(url, json=edit, headers=headers).status_code, 409)
                for _ in range(100):
                    data = client.get("/jobs/job-first").json
                    if not data["analyzing"]:
                        break
                    time.sleep(.1)
                self.assertEqual(data["rows"][0]["text"], "corrected")
                self.assertEqual(data["rows"][1]["suggestion"], "Alice")
                self.assertEqual(client.get("/jobs/job-next").json["names"], [])
                self.assertIsNone(client.get("/jobs/job-next").json["rows"][1]["suggestion"])
                edit.update(name="Bob", rev=1)
                self.assertEqual(client.put(url, json=edit, headers=headers).status_code, 200)
                self.assertEqual(client.get("/jobs/job-first").json["rows"][1]["suggestion"], "Bob")
                with client.get("/jobs/job-first/audio", headers={"Range": "bytes=0-8"}) as response:
                    self.assertEqual(response.status_code, 206)


if __name__ == "__main__":
    unittest.main()
