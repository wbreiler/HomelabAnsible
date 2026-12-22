"""Exercise both sides of the shared workflow without SSH or cloud access."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import controller as c
import runner as r


class Handoff(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        r.STATE = Path(tmp.name)
        r.HISTORY = r.STATE / "jobs.json"
        r.jobs = []
        r.catalog = {}
        r.cfg = dict(node="test", gateway="test", slots={}, targets={})
        self.spec = dict(tool="terraform", workflow="hcp-proxmox")
        self.publish = dict(action="publish", workflows={"hcp-proxmox": "terraform"})

    def rpc(self, **body):
        return json.loads(r.dispatch(body, "SSH administrator"))

    def test_resize_between_clients(self):
        import resize_service
        r.catalog = {"guest-edit": "terraform"}
        spec = dict(tool="terraform", workflow="guest-edit", kind="lxc", host="node",
                    id=115, name="demo", field="disk", value=40)
        preview = dict(action="preview", spec=spec)
        job = json.loads(r.dispatch(preview))["jobs"][0]
        self.assertEqual(self.rpc(**preview)["jobs"][0]["id"], job["id"])
        flag = r.STATE / "enabled"
        flag.touch()
        self.enterContext(patch.object(r, "RESIZE_ENABLED", flag))
        self.enterContext(patch.object(r, "watchers", {}))
        self.enterContext(patch.object(c, "LOCAL", r.STATE))
        self.enterContext(patch.object(c, "TF", r.STATE / "config"))
        self.enterContext(patch.object(resize_service, "rpc", lambda **body: json.loads(r.dispatch(body, "resize"))))
        env = self.enterContext(patch.dict("os.environ", NASH_GUEST_APPLY="0", NASH_RESIZE_ROOT=str(r.STATE)))
        def edit(request, directory, apply, progress):
            self.assertEqual(request, spec)
            progress("Verifying guest configuration" if apply else "Generating Terraform plan")
            return ("completed", ["verified"]) if apply else ("review", ["10 → 40"])
        with patch("guest_edit.edit", side_effect=edit) as call:
            self.assertEqual(resize_service.tick(), "standby")
            call.assert_not_called()
            env["NASH_GUEST_APPLY"] = "1"
            resize_service.tick()
            self.assertEqual(self.rpc()["jobs"][0]["status"], "review")
            self.rpc(action="apply", id=job["id"])
            resize_service.tick()
            resize_service.tick()
            self.assertEqual(call.call_count, 2)
            status = json.loads(r.dispatch({}))["jobs"][0]
            self.assertEqual(status["status"], "completed")
            self.assertIn("Verifying guest configuration", status["events"])

    def test_recover_queue_report_without_replaying_apply(self):
        import resize_service as service
        self.enterContext(patch.object(c, "LOCAL", r.STATE))
        self.enterContext(patch.dict("os.environ", NASH_GUEST_APPLY="1"))
        with patch.object(service, "rpc") as rpc, patch.object(c, "work") as work:
            rpc.return_value = {"enabled": True, "jobs": []}
            service.queue_request(action="claim", id="123", phase="approved")
            service.tick()
            self.assertEqual(rpc.call_args.kwargs["status"], "failed")
            self.assertIn("interrupted", rpc.call_args.kwargs["events"][0])
            rpc.side_effect = TimeoutError()
            result = dict(action="report", id="456", status="completed", events=["verified"])
            with self.assertRaises(TimeoutError):
                service.queue_request(**result)
            rpc.side_effect = None
            service.tick()
            self.assertEqual(rpc.call_args.kwargs, result)
            self.assertFalse((r.STATE / "undelivered.json").exists())
            rpc.side_effect = service.StaleReport()
            service.queue_request(**result)
            self.assertFalse((r.STATE / "undelivered.json").exists())
            work.assert_not_called()

    def test_web_cannot_control_executor(self):
        self.assertRaises(r.Refused, r.dispatch, self.publish)
        self.rpc(**self.publish)
        self.assertRaises(r.Refused, r.dispatch, dict(action="preview", spec=dict(self.spec, args=["-destroy"])))
        r.dispatch(dict(action="preview", spec=self.spec))
        j = r.jobs[0]
        claim = dict(action="claim", id=j["id"], phase="queued")
        self.assertRaises(r.Refused, r.dispatch, claim)
        self.assertRaises(r.Refused, r.dispatch, dict(action="apply", id=j["id"]))
        self.rpc(**claim)
        self.assertRaises(r.Refused, self.rpc, **claim)
        self.assertRaises(r.Refused, r.dispatch, dict(action="report", id=j["id"], status="review", events=[]))

    def test_handoff(self):
        self.rpc(**self.publish)
        data = json.loads(r.dispatch(dict(action="preview", spec=self.spec)))
        with patch.object(c, "LOCAL", r.STATE), patch.object(c, "hcp") as run:
            run.side_effect = [("review", ["checked"]), ("completed", ["applied"])]
            c.work(self.rpc, data)
            j = r.jobs[0]
            self.assertEqual(j["status"], "review")
            data = json.loads(r.dispatch({"action": "apply", "id": j["id"]}))
            c.work(self.rpc, data)
            self.assertEqual(j["status"], "completed")
            self.assertEqual([call.args[1] for call in run.call_args_list], [False, True])

    def test_guest_edit_handoff(self):
        self.rpc(action="publish", workflows={"guest-edit": "terraform"})
        spec = dict(tool="terraform", workflow="guest-edit", id=115, kind="lxc",
                    host="node", name="test", field="memory", value=4096)
        with self.assertRaises(r.Refused):
            r.dispatch(dict(action="preview", spec=spec | {"path": "/tmp/other"}))
        data = json.loads(r.dispatch(dict(action="preview", spec=spec)))
        with patch.object(c, "LOCAL", r.STATE), patch("guest_edit.edit", return_value=("completed", ["Preview only"])) as edit:
            c.work(self.rpc, data)
            self.assertEqual(edit.call_args.args[0], spec)
            self.assertEqual(r.jobs[0]["status"], "completed")
            with self.assertRaises(r.Refused):
                r.dispatch(dict(action="apply", id=r.jobs[0]["id"]))

    def test_plan_failure_filters_output(self):
        log = """Plan: 1 to add, 0 to change, 1 to destroy.
  # example.guest must be replaced
      ~ node_name = private -> unknown # forces replacement
Error: Instance cannot be destroyed
secret output"""
        summary = c.plan_failure(log)
        self.assertIn("Node placement would replace 1 guests", summary)
        self.assertNotIn("secret", str(summary))

    def test_block_hcp_existing_changes(self):
        (r.STATE / "artifacts").mkdir()
        for action in ("delete", "update"):
            plan = {"resource_changes": [{"mode": "managed", "address": "example.guest",
                                         "change": {"actions": [action]}}]}
            with patch.object(c, "TF", r.STATE), patch.object(c.guests, "load_environment"), \
                    patch.dict(c.os.environ, TF_BIN="test"), patch.object(c, "run"), \
                    patch.object(c.subprocess, "check_output", return_value=json.dumps(plan)):
                self.assertEqual(c.hcp(r.STATE, False)[0], "failed")
                self.assertFalse((r.STATE / "digest").exists())


if __name__ == "__main__":
    unittest.main()
