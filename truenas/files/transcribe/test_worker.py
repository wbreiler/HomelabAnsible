import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import worker


class WorkerTest(unittest.TestCase):
    def test_incomplete_upload_never_enters_queue(self):
        with TemporaryDirectory() as directory, patch.object(worker, "JOBS", Path(directory)):
            with patch("sys.stdin", Mock(buffer=io.BytesIO(b"abc"))):
                with self.assertRaisesRegex(ValueError, "Incomplete upload"):
                    worker.submit(False, 20)
            self.assertFalse(list(Path(directory).glob("*/ready")))

    def test_local_failure_needs_job_consent_even_with_key(self):
        with TemporaryDirectory() as directory, patch.dict("os.environ", OPENAI_API_KEY="dummy"):
            with patch("faster_whisper.audio.decode_audio"), patch.object(worker, "local", side_effect=ValueError), patch.object(worker, "cloud") as cloud:
                with self.assertRaises(ValueError):
                    worker.process(Path(directory))
                cloud.assert_not_called()
                (Path(directory) / "allow-openai").touch()
                cloud.return_value = [dict(start=0, end=1, text="hello", speaker="Part 1 / Speaker A")]
                with patch.object(worker, "notes", return_value=["notes"]):
                    worker.process(Path(directory))
                cloud.assert_called_once()
                self.assertEqual(json.loads((Path(directory) / "transcript.json").read_text())["provider"], "openai")

    def test_two_hour_cloud_timeline_from_saved_parts(self):
        with TemporaryDirectory() as directory, patch("openai.OpenAI") as client:
            job = Path(directory)
            for part in range(1, 13):
                (job / f"openai-{part}.json").write_text(json.dumps([
                    dict(start=1.0, end=3.0, speaker="A", text="hello")]))
            rows = worker.cloud(job, range(worker.RATE * 7200))
            self.assertEqual(len(rows), 12)
            self.assertEqual(rows[-1]["start"], 6601)
            self.assertEqual(rows[-1]["speaker"], "Part 12 / Speaker A")
            client.return_value.audio.transcriptions.create.assert_not_called()


if __name__ == "__main__":
    unittest.main()
