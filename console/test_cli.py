"""Offline checks for the SSH client. No external requests."""
import json
import runpy
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

client = runpy.run_path(str(Path(__file__).with_name("nash")))
job = dict(id="a" * 32, spec={}, actor="SSH administrator", events=[], status="review")


class Client(unittest.TestCase):
    @patch("subprocess.run")
    @patch("collect.review")
    @patch("guest_edit.dashboard_config", return_value={"MANAGED_GUESTS": {"101": ["qemu", "demo"]},
                                                        "PROTECTED": [], "ACCESS_SERVICES": [101]})
    def test_guest_check(self, config, review, run):
        argv = "nash --json guest-check 101 qemu one demo running".split()
        def check(options, status):
            with patch("sys.argv", argv + options.split()), patch("builtins.print") as output:
                self.assertEqual(client["main"](), status)
                return json.loads(output.call_args.args[0])

        review.return_value = "private", {"secret": 1}, "digest", ["test"]
        for action in ["start", "shutdown", "reboot", "backup", "pause", "resume", "reset", "stop", "delete-snapshot --snapshot old",
                       "snapshot --snapshot demo --memory"]:
            report = check(action, 0)
            self.assertEqual(report["spec"], review.call_args.args[1])
            self.assertEqual(report["result"], "Passed")
            self.assertIn("access service", report["notes"][0])
            self.assertNotRegex(str(report), "private|secret|digest")
        self.assertTrue(report["spec"]["memory"])
        self.assertEqual(check("delete-snapshot --snapshot old --created 100", 0)["spec"]["created"], 100)
        review.side_effect = ValueError("Guest locked")
        self.assertIn("Guest locked", check("backup", 1)["notes"])
        review.side_effect = KeyError("private")
        self.assertEqual(check("backup", 1)["result"], "Unavailable")
        review.reset_mock()
        config.return_value["PROTECTED"] = [101]
        self.assertEqual(check("stop", 1)["result"], "Blocked")
        for bad in ["snapshot", "stop --created 1", "delete-snapshot --snapshot old --created 0", "delete-snapshot --snapshot current", "backup --memory", "pause --snapshot old",
                    "restart", "reset --apply"]:
            with patch("sys.argv", argv + bad.split()), patch("sys.stderr"), self.assertRaises(SystemExit):
                client["main"]()
        review.assert_not_called()
        run.assert_not_called()

    @patch("collect.review")
    @patch("guest_edit.dashboard_config", return_value={"MANAGED_GUESTS": {"101": ["lxc", "demo"], "102": ["qemu", "vm"]},
                                                        "PROTECTED": [], "ACCESS_SERVICES": [101]})
    def test_migration_checks(self, config, review):
        def sample(cfg, spec, *, capacity):
            capacity.extend([dict(resource="RAM", required=3, free=10 if spec["id"] == 101 else 5),
                             dict(resource="pool", shared=True, devices=["rootfs"])])
            return "private", {"restart" if spec["id"] == 101 else "online": 1}, "secret", []
        review.side_effect = sample
        route = "--route 101 lxc one demo running two".split()
        argv = ["nash", "--json", "migration-check", *route, *"--route 102 qemu one vm running two".split()]
        with patch("sys.argv", argv), patch("builtins.print") as output:
            self.assertEqual(client["main"](), 1)
            result = json.loads(output.call_args.args[0])
            self.assertEqual(result["totals"], [dict(target="two", resource="RAM", required=6, free=5, guests=[101,102])])
            self.assertEqual([r["mode"] for r in result["routes"]], ["Restart", "Live"])
            self.assertIn("access service", result["routes"][0]["notes"][0])
            self.assertNotIn("secret", str(result))
            review.side_effect = [ValueError("Locked"), KeyError("private")]
            self.assertEqual(client["main"](), 1)
            result = json.loads(output.call_args.args[0])
            self.assertIsNone(result["totals"])
            self.assertEqual([r["result"] for r in result["routes"]], ["Blocked", "Unavailable"])
            self.assertNotIn("private", str(result))
        with patch("sys.argv", argv + route), patch("sys.stderr"), self.assertRaises(SystemExit):
            client["main"]()
        self.assertEqual(review.call_count, 4)

    @patch("subprocess.run")
    @patch("collect.recovery")
    @patch("guest_edit.dashboard_config", return_value={})
    def test_copy_check(self, config, recovery, run):
        recovery.return_value = dict(stores=[dict(capacity="Insufficient")])
        argv = "nash --json copy-check restore 101 lxc one demo two --time 100".split()
        with patch("sys.argv", argv), patch("builtins.print") as output:
            self.assertEqual(client["main"](), 1)
            self.assertEqual(json.loads(output.call_args.args[0]), recovery.return_value)
        self.assertEqual(recovery.call_args.args[1]["time"], 100)
        run.assert_not_called()

    @patch("collect.snapshot_impact")
    @patch("guest_edit.dashboard_config", return_value={})
    def test_snapshot_impact(self, config, check):
        check.return_value = dict(status="running", ha=None, locked=False, memory=False, newer=0,
                                  verified=None, pending=1, disks=[], networks=[dict(device="net0", change="tag", check="VLAN 12")])
        argv = "nash snapshot-impact 101 lxc one demo base 100".split()
        with patch("sys.argv", argv), patch("builtins.print") as out:
            client["main"]()
        self.assertEqual(check.call_args.args[2:], ("base", 100))
        out.assert_any_call("net0", "·", "tag", "·", "VLAN 12")
        out.assert_any_call("Newer Mnemosyne backups", 0, "· Latest verified", "None reported")
        with patch("sys.argv", argv + ["--apply"]), patch("sys.stderr"), self.assertRaises(SystemExit):
            client["main"]()
        check.assert_called_once()

    @patch("collect.retention_preview")
    @patch("guest_edit.dashboard_config", return_value={})
    def test_retention(self, config, preview):
        preview.return_value = {"rows": [{"ctime": 100, "mark": "protected"}]}
        with patch("sys.argv", "nash --json retention 101 lxc one demo night".split()), patch("builtins.print") as out:
            client["main"]()
        self.assertEqual(json.loads(out.call_args.args[0]), preview.return_value)
        self.assertEqual(preview.call_args.args[2], "night")
        self.assertEqual(preview.call_args.args[1]["id"], 101)

    @patch("collect.disk_check")
    @patch("guest_edit.dashboard_config", return_value={})
    def test_disk_check(self, config, check):
        check.return_value = {"volume": "a:vm-101-disk-0", "blockers": [], "notes": []}
        with patch("sys.argv", ["nash", "--json", "disk-check", "101", "qemu", "one", "demo", "scsi0", "b"]), patch("builtins.print") as output:
            client["main"]()
        self.assertEqual(check.call_args.args[2:], ("scsi0", "b"))
        self.assertEqual(json.loads(output.call_args.args[0]), check.return_value)

    @patch("subprocess.run")
    def test_slot_listing(self, run):
        run.return_value.stdout = json.dumps(dict(node="host", targets={}, jobs=[], slots={"100": "a", "101": "b"},
                                                  occupied=["100"], placement={"storage": "local"}))
        with patch("sys.argv", ["nash", "list"]), patch.dict("os.environ", NASH_SSH="runner"), patch("builtins.print") as output:
            client["main"]()
        output.assert_any_call("100", "a", "Occupied or awaiting reconciliation")
        output.assert_any_call("101", "b", "Unclaimed · verify in plan")
        output.assert_any_call("storage", "local")

    @patch("controller.work")
    @patch("subprocess.run")
    def test_guest_watch(self, run, work):
        def response(workflow, status):
            return json.dumps({"jobs": [dict(job, spec={"workflow": workflow}, status=status)]})

        with patch("sys.argv", ["nash", "watch", "--guests-only"]), patch.dict(
                "os.environ", NASH_SSH="runner"), patch("time.sleep", side_effect=[None, None, KeyboardInterrupt]):
            states = [response("hcp-proxmox", "approved"), response("guest-edit", "review"), response("guest-copy", "queued")]
            run.side_effect = [Mock(stdout=s) for s in states]
            with self.assertRaises(KeyboardInterrupt):
                client["main"]()
        work.assert_called_once()
        self.assertEqual(work.call_args.args[1], json.loads(states[-1]))
        for call in run.call_args_list:
            self.assertEqual(json.loads(call.kwargs["input"]), {"action": "poll", "scope": "guests"})

    @patch("guest_edit.dashboard_config", return_value={"MANAGED_GUESTS": {"101": ["lxc", "demo"]}, "PROTECTED": []})
    @patch("collect.api")
    @patch("collect.verify_placement")
    def test_verify_arrival(self, verify, api, config):
        guest = dict(vmid=101, type="lxc", node="two", name="demo", status="running")
        argv = "nash --json guest-check 101 lxc two demo running placement".split()
        with patch("sys.argv", argv), patch("builtins.print"):
            for result in [[], [guest, guest], [dict(guest, node="one")], [dict(guest, status="stopped")]]:
                api.return_value = result
                self.assertEqual(client["main"](), 1)
            verify.assert_not_called()
            api.return_value = [guest]
            self.assertEqual(client["main"](), 0)
            verify.assert_called_once_with(config.return_value, guest)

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
    def test_tags_preview(self, run):
        run.return_value.stdout = json.dumps({"jobs": [job]})
        with patch("sys.argv", ["nash", "edit", "115", "lxc", "node", "example", "tag-add", "demo"]), patch.dict(
                "os.environ", NASH_SSH="runner"), patch("builtins.print"):
            client["main"]()
        self.assertEqual(json.loads(run.call_args.kwargs["input"])["spec"]["value"], "demo")

    @patch("subprocess.run")
    def test_order_preview(self, run):
        run.return_value.stdout = json.dumps({"jobs": [job]})
        with patch("sys.argv", ["nash", "edit", "115", "qemu", "node", "example", "boot_order", "net0,scsi0"]), patch.dict(
                "os.environ", NASH_SSH="runner"), patch("builtins.print"):
            client["main"]()
        self.assertEqual(json.loads(run.call_args.kwargs["input"])["spec"]["value"], ["net0", "scsi0"])

    @patch("subprocess.run")
    def test_boot_preview(self, run):
        run.return_value.stdout = json.dumps({"jobs": [job]})
        with patch("sys.argv", ["nash", "edit", "115", "lxc", "node", "example", "onboot", "1"]), patch.dict(
                "os.environ", NASH_SSH="runner"), patch("builtins.print"):
            client["main"]()
        self.assertEqual(json.loads(run.call_args.kwargs["input"]), dict(action="preview", spec=dict(
            id=115, kind="lxc", host="node", name="example", field="onboot", value=1,
            tool="terraform", workflow="guest-edit")))

    @patch("controller.work")
    @patch("time.sleep")
    @patch("subprocess.run")
    def test_resize_follow_and_approve(self, run, sleep, work):
        spec = dict(tool="terraform", workflow="guest-edit", id=115, name="example",
                    kind="lxc", host="node", field="disk", value=16)
        def result(status):
            return Mock(stdout=json.dumps(dict(resizeEnabled=True, jobs=[dict(job, status=status, spec=spec)])))
        with patch.dict("os.environ", NASH_SSH="runner"), patch("builtins.print"):
            with patch("sys.argv", "nash edit 115 lxc node example disk 16".split()):
                run.side_effect = [result("queued"), result("checking"), result("review")]
                client["main"]()
                self.assertEqual(json.loads(run.call_args_list[0].kwargs["input"])["spec"], spec)
            with patch("sys.argv", ["nash", "approve"]), patch("sys.stdin.isatty", return_value=True), \
                    patch("builtins.input", return_value="approve 115 disk 16"):
                run.side_effect = [result("review"), result("approved"), result("applying"), result("completed")]
                client["main"]()
                self.assertEqual(json.loads(run.call_args_list[-3].kwargs["input"]), dict(action="apply", id=job["id"]))
            work.assert_not_called()

    @patch("subprocess.run")
    def test_missing_key(self, run):
        with patch("sys.argv", ["nash", "plan", "lxc", "100", "nc-demo"]), patch.dict(
                "os.environ", NASH_SSH="runner"), patch("sys.stderr"), self.assertRaises(SystemExit):
            client["main"]()
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
