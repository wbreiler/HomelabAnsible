import json
import tempfile
import unittest
from pathlib import Path

import httpx2 as httpx
import numpy as np

from compare import RATE, compare, wav


class ComparisonTest(unittest.TestCase):
    def test_separate_transcript_references_and_resume(self):
        with tempfile.TemporaryDirectory() as directory:
            job = Path(directory)
            audio = wav(np.zeros(RATE * 3, dtype=np.float32))
            (job / "audio").write_bytes(audio)
            (job / "isolated.wav").write_bytes(audio)
            (job / "comparison.json").write_text(json.dumps(dict(
                references=[dict(name="Alex", start=0, end=2, isolated=True)],
                isolated_name="Alex", isolated_offset=37)))
            calls = []

            def reply(request):
                calls.append(request.content)
                return httpx.Response(200, json={"segments": [
                    dict(start=1, end=2, speaker="Alex", text="example")]})

            with httpx.Client(transport=httpx.MockTransport(reply)) as client:
                compare(job, client)
                compare(job, client)
            self.assertEqual(len(calls), 2)
            self.assertIn(b'known_speaker_names[]', calls[0])
            self.assertIn(b'data:audio/wav;base64,', calls[0])
            self.assertNotIn(b'known_speaker_names[]', calls[1])
            rows = json.loads((job / "transcript.json").read_text())["segments"]
            self.assertEqual([(r["start"], r["speaker"]) for r in rows], [(1, "Alex"), (38, "Alex (isolated track)")])


if __name__ == "__main__":
    unittest.main()
