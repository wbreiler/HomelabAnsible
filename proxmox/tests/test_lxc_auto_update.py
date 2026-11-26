"""Exercise update safety without contacting a guest or changing packages."""
from contextlib import redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch


SOURCE = Path(__file__).resolve().parents[1] / 'roles/lxc_auto_update/files/lxc-auto-update.py'
SPEC = importlib.util.spec_from_file_location('updater', SOURCE)
updater = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(updater)


class AutoUpdate(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        report = patch.object(updater, 'REPORT_FILE', Path(directory.name) / 'last-run.json')
        report.start()
        self.addCleanup(report.stop)
        self.config = dict(backup_storage='pbs', backup_max_age_hours=8, skip_vmids=[])
        self.guests = [dict(vmid=100, status='running', name='test')]
        self.backups = [dict(vmid=100, subtype='lxc', ctime=1000)]

    def api(self, path, *args):
        if path.endswith('/config'):
            return {}
        return self.backups if path.endswith('/content') else self.guests

    def run_updates(self, **kwargs):
        with patch.object(updater, 'api', side_effect=self.api), patch.object(updater.time, 'time', return_value=1100):
            return updater.update_guests(self.config, **kwargs)

    def test_backup_requires_correct_guest_type_age_and_no_failed_verification(self):
        for changes in ({'vmid': 101}, {'subtype': 'qemu'}, {'ctime': 30000}, {'ctime': -30000},
                        {'verification': {'state': 'failed'}}):
            with self.subTest(changes=changes):
                self.assertFalse(updater.recent_backup([{**self.backups[0], **changes}], 100, 8, 1100))
        self.assertTrue(updater.recent_backup(self.backups, 100, 8, 1100))

    @patch.object(updater, 'guest')
    def test_missing_backup_prevents_guest_commands(self, guest):
        self.backups = []
        self.assertEqual(self.run_updates(), 1)
        guest.assert_not_called()

    @patch.object(updater, 'guest')
    def test_stopped_and_excluded_guests_are_not_started_or_updated(self, guest):
        self.guests += [dict(vmid=101, status='stopped', name='stopped-guest')]
        self.config['skip_vmids'] = [100]
        self.assertEqual(self.run_updates(), 0)
        guest.assert_not_called()
        self.assertEqual(json.loads(updater.REPORT_FILE.read_text())['results'], [
            {'vmid': 100, 'name': 'test', 'status': 'skipped'},
            {'vmid': 101, 'name': 'stopped-guest', 'status': 'skipped'},
        ])

    @patch.object(updater.subprocess, 'run')
    @patch.object(updater, 'guest', return_value='')
    def test_dry_run_only_simulates_guest_package_changes(self, guest, run):
        self.assertEqual(self.run_updates(dry_run=True), 0)
        self.assertIn('--simulate', guest.call_args.args)
        run.assert_not_called()
        self.assertFalse(updater.REPORT_FILE.exists())

    @patch.object(updater, 'guest')
    def test_locked_guest_is_not_updated(self, guest):
        original = self.api
        self.api = lambda path, *args: {'lock': 'backup'} if path.endswith('/config') else original(path, *args)
        self.assertEqual(self.run_updates(), 1)
        guest.assert_not_called()

    @patch.object(updater, 'failed_services', return_value={})
    @patch.object(updater, 'guest', return_value='')
    @patch.object(updater.subprocess, 'run')
    def test_failed_update_does_not_hide_failure_or_block_other_guests(self, run, guest, failed):
        self.guests += [dict(vmid=101, status='running', name='other-guest')]
        self.backups += [dict(vmid=101, subtype='lxc', ctime=1000)]
        run.side_effect = [subprocess.CalledProcessError(100, 'apt-get'), None]
        self.assertEqual(self.run_updates(), 1)
        self.assertEqual(run.call_count, 2)
        results = json.loads(updater.REPORT_FILE.read_text())['results']
        self.assertEqual(results, [
            {'vmid': 100, 'name': 'test', 'status': 'failed'},
            {'vmid': 101, 'name': 'other-guest', 'status': 'completed'},
        ])
        for call in run.call_args_list:
            self.assertEqual(call.args[0][:2], ['pct', 'exec'])

    @patch.object(updater, 'guest', side_effect=['', 'tmp.mount loaded failed failed Temporary Directory', '',
                  'tmp.mount           loaded    failed failed Temporary Directory\n'
                  'wtmpdb-rotate.timer not-found failed failed wtmpdb-rotate.timer'])
    @patch.object(updater.subprocess, 'run')
    def test_new_timer_fails_job_without_recounting_old_mount(self, run, guest):
        self.assertEqual(self.run_updates(), 1)
        row, = json.loads(updater.REPORT_FILE.read_text())['results']
        self.assertEqual(row['new_failed_units'], ['wtmpdb-rotate.timer'])

    @patch.object(updater.subprocess, 'run')
    @patch.object(updater, 'guest', side_effect=[
        '', '', 'wtmpdb-rotate.timer\twtmpdb\t0.73.0-3\t/usr/lib/systemd/system/wtmpdb-rotate.timer',
        'wtmpdb-rotate.timer not-found failed failed wtmpdb-rotate.timer', 'removed',
    ])
    def test_confirmed_retired_timer_is_reported_without_failing(self, guest, run):
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(self.run_updates(), 0)
        self.assertIn('RETIRED 100: wtmpdb-rotate.timer', output.getvalue())
        row, = json.loads(updater.REPORT_FILE.read_text())['results']
        self.assertEqual(row['status'], 'completed')
        self.assertEqual(row['retired_timer_units'], ['wtmpdb-rotate.timer'])
        self.assertNotIn('new_failed_units', row)
        self.assertEqual(guest.call_args.args[-3:], (
            'wtmpdb', '0.73.0-3', '/usr/lib/systemd/system/wtmpdb-rotate.timer',
        ))

    @patch.object(updater.subprocess, 'run')
    @patch.object(updater, 'guest', side_effect=[
        '', '', 'wtmpdb-rotate.timer\twtmpdb\t0.73.0-3\t/usr/lib/systemd/system/wtmpdb-rotate.timer',
        'wtmpdb-rotate.timer not-found failed failed wtmpdb-rotate.timer\n'
        'backup.timer loaded failed failed Backup Timer\n'
        'web.service not-found failed failed Web Service', 'removed',
    ])
    def test_real_failures_still_fail_run_with_retired_timer(self, guest, run):
        self.assertEqual(self.run_updates(), 1)
        row, = json.loads(updater.REPORT_FILE.read_text())['results']
        self.assertEqual(row['status'], 'failed')
        self.assertEqual(row['retired_timer_units'], ['wtmpdb-rotate.timer'])
        self.assertEqual(row['new_failed_units'], ['backup.timer', 'web.service'])

    def test_retirement_check_requires_upgrade_and_removal_of_unit_file(self):
        with tempfile.TemporaryDirectory() as directory:
            sandbox = Path(directory)
            (sandbox / 'dpkg-query').write_text(r"""#!/bin/sh
case "$1" in
    -W) printf '%s\n' "$PACKAGE_STATE" ;;
    -L) printf '%s\n' "$PACKAGE_FILES" ;;
esac
""")
            (sandbox / 'dpkg').write_text("""#!/bin/sh
test "$1" = --compare-versions && test "$2" = 2 && test "$3" = gt && test "$4" = 1
""")
            (sandbox / 'dpkg-query').chmod(0o755)
            (sandbox / 'dpkg').chmod(0o755)
            fragment = sandbox / 'retired.timer'
            for state, files, file_exists, expected in (
                ('installed 2', '/usr/lib/systemd/system/another.timer', False, 'removed'),
                ('installed 1', '/usr/lib/systemd/system/another.timer', False, ''),
                ('config-files 2', '/usr/lib/systemd/system/another.timer', False, ''),
                ('installed 2', '/lib/systemd/system/retired.timer', False, ''),
                ('installed 2', '/usr/lib/systemd/system/another.timer', True, ''),
            ):
                with self.subTest(state=state, files=files, file_exists=file_exists):
                    if file_exists:
                        fragment.touch()
                    output = subprocess.check_output([
                        '/bin/sh', '-c', updater.TIMER_REMOVED,
                        'timer-removed', 'timer-package', '1', str(fragment),
                    ], text=True, env={
                        'PATH': directory, 'PACKAGE_STATE': state, 'PACKAGE_FILES': files,
                    })
                    self.assertEqual(output.strip(), expected)

    def test_unknown_requested_guest_is_an_error(self):
        self.assertEqual(self.run_updates(requested=[999]), 1)
        self.assertEqual(json.loads(updater.REPORT_FILE.read_text())['results'], [{'vmid': 999, 'status': 'failed'}])

    def test_upgrade_preserves_configuration_and_forbids_package_removal(self):
        self.assertIn('set -eu', updater.UPDATE)
        self.assertIn('APT::Update::Error-Mode=any', updater.UPDATE)
        self.assertIn('--force-confold', updater.UPDATE)
        self.assertIn('--no-remove', updater.UPDATE)
        self.assertNotIn('dist-upgrade', updater.UPDATE)
        self.assertNotIn('autoremove', updater.UPDATE)
        self.assertNotIn('allow-change-held-packages', updater.UPDATE)


if __name__ == '__main__':
    unittest.main()
