import json
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from notify import check, initialize, ping


class NotificationTest(unittest.TestCase):
    def test_waits_for_both_and_keeps_receipt_across_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            jobs = Path(tmp)
            local = jobs / "job-test"
            cloud = jobs / "job-openai-test"
            local.mkdir()
            cloud.mkdir()
            (cloud / "comparison.json").write_text('{"source_job":"job-test"}')
            (local / "transcript.json").touch()
            send = Mock(side_effect=[OSError(), "12345"])
            db = sqlite3.connect(jobs / "state.sqlite")
            started = initialize(db)
            check(db, jobs, started, send)
            send.assert_not_called()
            (cloud / "transcript.json").touch()
            with self.assertRaises(OSError):
                check(db, jobs, started, send)
            check(db, jobs, started, send)
            db.close()
            with sqlite3.connect(jobs / "state.sqlite") as reopened:
                check(reopened, jobs, initialize(reopened), send)
            self.assertEqual(send.call_count, 2)
            with sqlite3.connect(":memory:") as fresh:
                initialize(fresh)
                check(fresh, jobs, time.time()+1, send)
            self.assertEqual(send.call_count, 2)

    @patch("notify.http.client.HTTPSConnection")
    def test_mentions_only_owner_and_requires_receipt(self, connect):
        client = connect.return_value
        client.getresponse.return_value.status = 200
        client.getresponse.return_value.read.return_value = b'{"id":"42"}'
        self.assertEqual(ping("https://discord.com/api/webhooks/1/test", "123"), "42")
        _, path, body, _ = client.request.call_args.args
        self.assertTrue(path.endswith("?wait=true"))
        self.assertEqual(json.loads(body), {"content": "<@123> Your transcription is ready.",
                                           "allowed_mentions": {"parse": [], "users": ["123"]}})


if __name__ == "__main__":
    unittest.main()
