"""Run inside the editor environment. Optional argument: public two-speaker WAV."""
import json
import sys
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import numpy as np
import editor

SAMPLE = Path(sys.argv.pop()) if len(sys.argv) == 2 and not sys.argv[1].startswith("-") else None


class EditorTest(unittest.TestCase):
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
                selection = dict(rev=0, source="Merged", text="corrected")
                url = "/jobs/job-local/sections/10"
                self.assertEqual(client.put(url, json=selection).status_code, 403)
                headers = {"Origin": "http://localhost"}
                self.assertEqual(client.put(url, json=selection, headers=headers).status_code, 200)
                self.assertEqual(client.put(url, json=selection, headers=headers).status_code, 409)
                saved = client.get("/jobs/job-local").json["sections"]["10"]
                self.assertEqual(saved["text"], "corrected")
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
