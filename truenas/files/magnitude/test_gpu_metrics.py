import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

from gpu_metrics import WhisperTimings, requests


class UsageTest(unittest.TestCase):
    def test_decode_timing_excludes_diarization_and_reused_parts(self):
        with tempfile.TemporaryDirectory() as directory:
            jobs = Path(directory)
            job = jobs / "job-test"
            job.mkdir()
            (job / "local-web-ready").touch()
            (job / "local-00001.json").touch()
            status = job / "status"
            status.write_text("Part 2/4: identifying speakers: 99%")
            timings = WhisperTimings()
            self.assertEqual(timings.sample(jobs), [])
            status.write_text("Part 2/4: transcribing from minute 0 of 5")
            os.utime(status, (100,100))
            self.assertEqual(timings.sample(jobs), [])
            checkpoint = job / "local-00002.json"
            checkpoint.touch()
            os.utime(checkpoint, (110,110))
            status.write_text("Part 3/4: identifying speakers: 0%")
            for _ in range(2):
                self.assertEqual(timings.sample(jobs), [dict(job="job-test",part=2,count=4,seconds=10,completed=110)])

    def test_only_completed_local_requests_in_time_order(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory, "usage.sqlite")
            with sqlite3.connect(database) as db:
                db.execute("CREATE TABLE usage(model, completed_at, output, generation_ms, first_token_ms, complete)")
                db.executemany("INSERT INTO usage VALUES (?,?,?,?,?,?)", [
                    ("local:qwen", 1, 12, 200, 45, 1), ("local:qwen", 2, 0, 0, None, 1),
                    ("remote:cloud", 3, 20, 100, 15, 1), ("local:qwen", 4, 8, 400, 10, 0)])
            rows = requests(database)
            self.assertEqual([r["completed_at"] for r in rows], [2, 1])
            self.assertEqual([r["tps"] for r in rows], [None, 60])


if __name__ == "__main__":
    unittest.main()
