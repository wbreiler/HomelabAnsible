import json
import runpy
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'files/hermes-relay'))
import backup_worker as worker
import job_history as jobs


class BackupJobs(unittest.TestCase):
    def test_requires_current_proposal_and_preserves_diagnosis(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.execute('CREATE TABLE events(id INTEGER PRIMARY KEY, message TEXT)')
        jobs.initialize(db)
        now = int(time.time())
        payload = {'embeds': [{'author': {'name': 'atlas'}, 'fields': [
            {'name': k, 'value': v} for k, v in [('Type', 'vzdump'), ('Severity', 'error'),
            ('Timestamp', f'<t:{now}:F>'), ('Job ID', 'backup-demo')]]}]}
        jobs.record(db, 7, 'Backup failed', payload, ['atlas'])
        jobs.describe(db, 7, approve=True)
        self.assertEqual(jobs.work(db, 'atlas')[0][3], 'inspect')
        report = dict(id=7, previous='inspect', state='proposed', evidence='timeout', proposal='Retry VM 12')
        with self.assertRaises(ValueError):
            jobs.update(db, 'atlas', dict(report, proposal='x' * 251))
        jobs.update(db, 'wrong-node', report)
        self.assertEqual(jobs.work(db, 'atlas')[0][3], 'inspect')
        jobs.update(db, 'atlas', report)
        self.assertIn('Approve retry for #7', jobs.describe(db, 7))
        with patch.object(time, 'time', return_value=now+22000):
            self.assertIn('expired', jobs.describe(db, 7, approve=True))
        for _ in range(2):
            self.assertIn('Approved.', jobs.describe(db, 7, approve=True))
        jobs.update(db, 'atlas', dict(id=7, previous='approved', state='running', evidence='Retry started'))
        jobs.update(db, 'atlas', dict(id=7, previous='running', state='closed', evidence='Retry succeeded'))
        self.assertIn('timeout\nRetry started\nRetry succeeded', jobs.describe(db, 7))
        db.execute("UPDATE jobs SET evidence=? WHERE id=7",
                   ('Storage disabled. Review before retrying.\nResolved Dec 8. Pilot retired.',))
        self.assertEqual(jobs.describe(db, 7), '#7 · atlas · Resolved Dec 8. Pilot retired.')
        full = jobs.describe(db, 7, detailed=True)
        self.assertIn('Original alert: Backup failed', full)
        self.assertIn('Job ID: backup-demo', full)

    def test_stopped_game_without_version_still_returns_state(self):
        script = Path(worker.__file__).with_name('minecraft_sample.py')
        commands = [SimpleNamespace(stdout='inactive\n'), SimpleNamespace(returncode=1, stdout='')]
        with patch.object(Path, 'read_text', side_effect=FileNotFoundError), patch('builtins.print') as output, \
                patch('subprocess.run', side_effect=commands):
            runpy.run_path(str(script))
        sample = json.loads(output.call_args.args[0])
        self.assertEqual((sample['state'], sample['file_id']), ('inactive', ''))

    def test_oversized_retry_is_closed_without_an_intent(self):
        cfg = {'node': 'atlas', 'schedules': {'backup-demo': 'store'}}
        row = [7, 'backup-demo', int(time.time()), 'inspect', '', None]
        with tempfile.TemporaryDirectory() as tmp, patch.object(worker, 'inspect', return_value=(
                'task', {}, [], 'timeout', 'x' * 251)):
            report = worker.handle(row, cfg, Path(tmp))
            self.assertEqual(report['state'], 'closed')
            self.assertFalse(list(Path(tmp).iterdir()))

    def test_classifies_storage_and_ambiguous_tasks(self):
        guests, reason, eligible = worker.classify("ERROR: Backup of VM 141 failed - storage 'pilot' is disabled")
        self.assertEqual(guests, ['141'])
        self.assertIn('pilot', reason)
        self.assertFalse(eligible)
        with patch.object(worker, 'api', return_value=[dict(starttime=2, endtime=4, status='failed')]*2):
            self.assertIn('No unique', worker.inspect('node', 'backup-test', 4, {})[3])

    def test_proposal_requires_the_scheduler_task_and_current_guest_selection(self):
        now = int(time.time())
        job = {'mode':'snapshot', 'storage':'store', 'enabled':1, 'all':1}
        def query(verb, path, *args):
            if path.endswith('/tasks'):
                return [{'upid':'task', 'status':'job errors', 'starttime':now-60, 'endtime':now}]
            if path == '/cluster/resources':
                return [{'vmid':12, 'node':'atlas'}]
            return job
        log = SimpleNamespace(stdout=b'ERROR: Backup of VM 12 failed - connection timed out')
        with patch.object(worker, 'api', side_effect=query), patch.object(Path,'exists',return_value=True), \
                patch.object(Path,'read_text',return_value='{"upid":"task","state":"stopped"}') as read, \
                patch.object(worker.subprocess,'run',return_value=log):
            def plan():
                return worker.inspect('atlas','backup-test',now,{'schedules':{'backup-test':'store'}})[-1]
            self.assertIn('12 on atlas to store', plan())
            job['exclude'] = '12'
            self.assertFalse(plan())
            del job['exclude']
            read.return_value = '{"upid":"new-task","state":"stopped"}'
            self.assertFalse(plan())

    def test_one_retry_for_two_notifications_and_confirmation(self):
        cfg = {'node':'atlas', 'schedules':{'backup-demo':'store'}}
        now = int(time.time())
        row = [7,'backup-demo',now,'approved','Retry VM 12',now]
        def api(verb, path, *args):
            return [] if path.endswith('/tasks') else {'active':1}
        status = SimpleNamespace(stdout='LoadState=loaded\nSubState=exited\nResult=success\n')
        with tempfile.TemporaryDirectory() as tmp, patch.object(worker,'inspect', return_value=(
            'UPID:atlas:demo',{'storage':'store'},['12'],'timeout','Retry VM 12')), patch.object(worker,'api', side_effect=api), \
                patch.object(worker.subprocess,'run', return_value=status) as run:
            directory = Path(tmp)
            self.assertEqual(worker.handle([7,*row[1:3],'inspect','',None],cfg,directory)['state'], 'proposed')
            self.assertEqual(worker.handle([8,*row[1:3],'inspect','',None],cfg,directory)['state'], 'proposed')
            self.assertEqual(worker.handle(row,cfg,directory)['state'], 'running')
            self.assertEqual(worker.handle(row,cfg,directory)['state'], 'running')
            self.assertEqual(worker.handle([8,*row[1:]],cfg,directory)['state'], 'closed')
            row[3] = 'running'
            self.assertIn('succeeded', worker.handle(row,cfg,directory)['evidence'])
            self.assertEqual(sum(c.args[0][0]=='systemd-run' for c in run.call_args_list), 1)
