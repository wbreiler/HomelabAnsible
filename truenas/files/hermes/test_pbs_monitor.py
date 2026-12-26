import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from lab_checks import apps, result
from pbs_monitor import latest_backups, record_change, record_events


class BackupMonitorTest(unittest.TestCase):
    def test_incomplete_live_report_never_enters_scheduled_monitoring(self):
        import pbs_monitor
        with tempfile.TemporaryDirectory() as tmp, patch.object(pbs_monitor, 'STATE_DIR', Path(tmp)), \
                patch('sys.argv', ['monitor', '--live-report']), patch('pbs_monitor.assess') as assess, \
                patch('pbs_monitor.record_change') as write, patch('pbs_monitor.send') as send:
            (Path(tmp) / 'config.json').write_text('{"lab_enabled": true}')
            with self.assertRaises(SystemExit), patch('sys.stderr'):
                pbs_monitor.main()
            assess.assert_not_called()
            write.assert_not_called()
            send.assert_not_called()

    def test_storage_rejects_demo(self):
        from lab_checks import storage
        for endpoint, name in [('/status/pbs', 'mneme'), ('/status/truenas', 'gaia')]:
            with patch('lab_checks.request', return_value={'demo': True, 'storage': []}):
                with self.assertRaisesRegex(ValueError, 'demo'):
                    storage('fixture', endpoint, name, 'Ready')

    def test_diagnostics(self):
        import on_demand
        with patch.object(on_demand, 'post', return_value='"ok"') as post:
            self.assertEqual(on_demand.intent('request123'), 'download')
            on_demand.diagnose('download', 'request123', {'relay': {}})
            post.assert_called_once_with({}, '/diagnostics/download/123')
        rows = dict(docker={'status': 'healthy'}, lifecycle={}, logs={}, updates=[])
        with tempfile.TemporaryDirectory() as tmp, patch.object(on_demand, 'STATE_DIR', Path(tmp)), \
                patch.object(on_demand, 'gather', return_value=rows):
            report = on_demand.plex({'lab': {'observers': []}})
            self.assertIn('currently healthy', report)
            self.assertIn('history is unavailable', report)


    def test_recorded_oom_does_not_override_passing_current_health_checks(self):
        observer = {'label': 'Apps', 'address': 'fixture', 'token': 'fixture', 'apps': ['plex']}
        container = {'OOMKilled': True, 'Status': 'running', 'healthcheck': 'healthy'}
        for unhealthy, expected in ((False, 'healthy'), (True, 'degraded')):
            with self.subTest(unhealthy=unhealthy):
                containers = [container, {**container, 'healthcheck': 'unhealthy'}] if unhealthy else [container]
                response = {'app': 'plex', 'status': 'degraded', 'checks': {'containers': containers}}
                with patch('lab_checks.request', side_effect=[{'apps': [{'app': 'plex'}]}, response]):
                    _, _, result, _ = apps(observer)[1]
                self.assertEqual(result['state'], expected)
                if not unhealthy:
                    self.assertIn('prior out-of-memory event', result['detail'])

    def test_application_checks_only_probe_the_configured_names(self):
        observer = {'label': 'Apps', 'address': 'fixture', 'token': 'fixture', 'apps': ['active']}
        responses = [
            {'apps': [{'app': 'active'}, {'app': 'retired'}]},
            {'app': 'active', 'status': 'healthy'},
        ]
        with patch('lab_checks.request', side_effect=responses) as request:
            observations = apps(observer)
        self.assertEqual([call.args[1] for call in request.call_args_list],
                         ['/apps', '/health?app=active'])
        self.assertEqual([check[0] for check in observations], ['source:Apps', 'app:Apps:active'])

    def test_retired_checks_do_not_retry_queued_alerts(self):
        config = {'guest_id': '101'}
        sent = []
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / 'incidents.jsonl'
            fail = Mock(side_effect=RuntimeError('transport failed'))
            with self.assertRaises(RuntimeError):
                record_events(log, config, [result('retired', 'Retired app', 'degraded')], fail)
            record_events(log, {**config, 'retired_checks': ['retired']}, [], sent.append)
        self.assertEqual(sent, [])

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
        self.assertEqual(sent[1], 'First recovered')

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
