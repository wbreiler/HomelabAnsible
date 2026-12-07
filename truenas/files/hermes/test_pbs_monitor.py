import json
import tempfile
import unittest
from pathlib import Path

from lab_checks import result
from pbs_monitor import latest_backups, record_change, record_events


class BackupMonitorTest(unittest.TestCase):
    def test_namespace_enumeration_ignores_missing_manifests_and_failed_verification(self):
        good = {'backup-type': 'ct', 'backup-id': '101', 'backup-time': 50,
                'files': [{'filename': 'index.json.blob'}]}
        failed = {**good, 'backup-time': 70, 'verification': {'state': 'failed'}}
        incomplete = {**good, 'backup-time': 80, 'files': []}
        future = {**good, 'backup-time': 101}
        vm = {**good, 'backup-type': 'vm', 'backup-time': 45}
        self.assertEqual(latest_backups([good, failed, incomplete, future, vm], 100),
                         {('ct', '101'): 50, ('vm', '101'): 45})

    def test_lab_transitions_batch_and_remember_each_source(self):
        config = {'guest_id': '101'}
        sent = []
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / 'incidents.jsonl'
            failing = [result('a', 'First', 'degraded'), result('b', 'Second', 'unavailable')]
            record_events(log, config, failing, sent.append)
            record_events(log, config, failing, sent.append)
            record_events(log, config, [result('a', 'First', 'healthy'), failing[1]], sent.append)
        self.assertEqual(len(sent), 2)
        self.assertEqual(len(sent[0].splitlines()), 2)
        self.assertTrue(sent[1].startswith('RECOVERY | First:'))

    def test_failed_delivery_retries_and_recovery_is_sent_once(self):
        config = {'guest_name': 'fixture', 'guest_id': '101', 'max_age_hours': 8}
        healthy = {'state': 'healthy', 'age_hours': 1, 'backup_at': 'fixture'}
        stale = {'state': 'stale', 'age_hours': 9, 'backup_at': 'fixture'}
        sent = []

        def fail(_message):
            raise RuntimeError('fixture transport failure')

        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / 'incidents.jsonl'
            record_change(log, config, healthy, sent.append)
            self.assertEqual(sent, [])
            with self.assertRaises(RuntimeError):
                record_change(log, config, stale, fail)

            for observation in (stale, stale, healthy, healthy):
                record_change(log, config, observation, sent.append)

            self.assertEqual([message.split(' | ')[0] for message in sent], ['ALERT', 'RECOVERY'])
            events = [json.loads(line) for line in log.read_text().splitlines()]
            self.assertEqual([event['type'] for event in events],
                             ['transition', 'transition', 'delivered', 'transition', 'delivered'])


if __name__ == '__main__':
    unittest.main()
