"""Offline checks for the SSH client. No external requests."""
import json
import runpy
import unittest
from pathlib import Path
from unittest.mock import patch

client = runpy.run_path(str(Path(__file__).with_name("nash")))
job = dict(id="a" * 32, spec={}, actor="SSH administrator", events=[], status="review")


class Client(unittest.TestCase):
    def test_ambiguous_id(self):
        with self.assertRaises(SystemExit):
            client["find"]({"jobs": [job, dict(job, id="a" * 8 + "b" * 24)]}, "aaaaaaaa")

    @patch("subprocess.run")
    def test_apply_expands_id(self, run):
        run.return_value.stdout = json.dumps({"jobs": [job]})
        with patch("sys.argv", ["nash", "apply", "aaaaaaaa"]), patch.dict(
                "os.environ", NASH_SSH="runner"), patch("builtins.print"):
            client["main"]()
        self.assertEqual(json.loads(run.call_args.kwargs["input"]), {"action": "apply", "id": job["id"]})
        self.assertNotIn(job["id"], " ".join(run.call_args.args[0]))

    @patch("subprocess.run")
    def test_missing_key(self, run):
        with patch("sys.argv", ["nash", "plan", "lxc", "100", "nc-demo"]), patch.dict(
                "os.environ", NASH_SSH="runner"), patch("sys.stderr"), self.assertRaises(SystemExit):
            client["main"]()
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
