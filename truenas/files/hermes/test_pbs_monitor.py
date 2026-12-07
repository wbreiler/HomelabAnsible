import json
import tempfile
import unittest
from pathlib import Path

from pbs_monitor import record_change


class BackupMonitorTest(unittest.TestCase):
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
