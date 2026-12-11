import sqlite3
import tempfile
import unittest
from pathlib import Path

from gpu_metrics import requests


class UsageTest(unittest.TestCase):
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
