"""Notification freshness, redaction, delivery confirmation, and retry checks."""
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
import unittest
from unittest.mock import MagicMock, patch
import urllib.error

import jinja2
import yaml

SOURCE = Path(__file__).resolve().parents[1] / 'files/lxc-update-notify.py'
SPEC = importlib.util.spec_from_file_location('notify', SOURCE)
notify = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(notify)
URL = 'https://proxy.example:9443/events/' + 'a' * 64


class Notifications(unittest.TestCase):
    def test_current_report_lists_updates_and_failures_without_exception_details(self):
        report = {'invocation_id': 'new', 'results': [
            {'vmid': 100, 'name': 'diun-test', 'app': 'diun', 'status': 'updated', 'previous': '4.33.0', 'current': '4.33.1'},
            {'vmid': 101, 'name': 'forgejo-test', 'app': 'forgejo', 'status': 'failed', 'reason': 'private-credential'},
        ]}
        message = notify.summary('apps', 'exit-code', report, 'new', 'node')
        self.assertIn('Review required', message['title'])
        self.assertEqual(message['color'], 0xE74C3C)
        fields = {field['name']: field['value'] for field in message['fields']}
        self.assertIn('**Diun** · `diun-test (CT 100)`\nVersion `4.33.0` → `4.33.1`', fields['Updated'])
        self.assertIn('**Forgejo** · `forgejo-test (CT 101)`', fields['Needs attention'])
        self.assertLess(list(fields).index('Needs attention'), list(fields).index('Updated'))
        self.assertIn('journalctl -u lxc-app-updates.service', fields['Review on node'])
        self.assertNotIn('private-credential', json.dumps(message))

    def test_old_report_cannot_claim_current_run_success(self):
        report = {'invocation_id': 'old', 'results': [{'vmid': 100, 'app': 'old-app', 'status': 'updated'}]}
        message = notify.summary('apps', 'exit-code', report, 'new', 'node')
        self.assertIn('No report from this run', message['description'])
        self.assertNotIn('old-app', json.dumps(message))
        self.assertNotIn('Updated', json.dumps(message))

    def test_os_completion_counts_and_failed_service_result(self):
        report = {'invocation_id': 'new', 'results': [{'vmid': 100, 'status': 'completed'}, {'vmid': 101, 'status': 'skipped'}]}
        message = notify.summary('os', 'success', report, 'new', 'node')
        self.assertIn('1 container checked', message['title'])
        self.assertEqual(message['description'], '**1** completed  ·  **1** skipped')
        self.assertEqual(message['fields'], [])
        self.assertEqual(message['color'], 0x2ECC71)
        self.assertNotIn('journalctl', json.dumps(message))
        timed_out = notify.summary('os', 'timeout', report, 'new', 'node')
        self.assertIn('Review required', timed_out['title'])
        self.assertIn('timeout', json.dumps(timed_out))

    def test_package_counts_and_readable_versions(self):
        report = {'invocation_id': 'new', 'results': [
            {'vmid': 100, 'app': 'pocket_id', 'status': 'updated', 'previous': '2.19.0', 'current': '2.19.1'},
            {'vmid': 127, 'name': 'loki-test', 'app': 'packages', 'status': 'updated',
             'previous': {'grafana': '13.2.4', 'loki': '3.7.8'}, 'targets': {'grafana': '13.3.0', 'loki': '3.7.9'}},
        ]}
        message = notify.summary('apps', 'success', report, 'new', 'node')
        fields = {f['name']: f['value'] for f in message['fields']}
        self.assertIn('3 updates installed', message['title'])
        self.assertEqual(message['description'], '**1** app  ·  **2** packages')
        self.assertTrue(all(not f.get('inline') for f in message['fields']))
        self.assertIn('**Pocket ID** · `CT 100`\nVersion `2.19.0` → `2.19.1`', fields['Updated'])
        self.assertIn('**Managed packages** · `loki-test (CT 127)`\nGrafana `13.2.4` → `13.3.0`\nLoki `3.7.8` → `3.7.9`', fields['Updated'])
        self.assertEqual(fields['Updated'].count('CT 127'), 1)
        self.assertNotIn('Review on node', fields)

    def test_reports_without_previous_versions_label_them_unknown(self):
        report = {'invocation_id': 'new', 'results': [
            {'vmid': 100, 'app': 'pocket_id', 'status': 'updated', 'current': '2.19.1'},
            {'vmid': 127, 'app': 'packages', 'status': 'updated', 'targets': {'grafana': '13.3.0'}},
        ]}
        message = notify.summary('apps', 'success', report, 'new', 'node')
        field = next(f['value'] for f in message['fields'] if f['name'] == 'Updated')
        self.assertIn('Version `unknown` → `2.19.1`', field)
        self.assertIn('Grafana `unknown` → `13.3.0`', field)

    def test_os_failures_show_names_and_unknown_names_fall_back_to_ids(self):
        report = {'invocation_id': 'new', 'results': [
            {'vmid': 100, 'name': 'test-guest', 'status': 'failed'},
            {'vmid': 101, 'status': 'failed'},
            {'vmid': 102, 'name': '', 'status': 'failed'},
            {'vmid': 103, 'name': None, 'status': 'failed'},
        ]}
        message = notify.summary('os', 'exit-code', report, 'new', 'node')
        field = next(f['value'] for f in message['fields'] if f['name'] == 'Needs attention')
        self.assertEqual(field, '\n\n'.join([
            '**OS packages** · `test-guest (CT 100)`',
            '**OS packages** · `CT 101`',
            '**OS packages** · `CT 102`',
            '**OS packages** · `CT 103`',
        ]))

    def test_no_updates_is_compact_and_does_not_claim_latest_versions(self):
        report = {'invocation_id': 'new', 'results': [{'vmid': 100, 'app': 'homebridge', 'status': 'current'}]}
        message = notify.summary('apps', 'success', report, 'new', 'node')
        self.assertIn('No eligible updates', message['title'])
        self.assertEqual(message['fields'], [])
        self.assertNotIn('journalctl', json.dumps(message))

    def test_large_reports_preserve_counts_and_actions_within_embed_limits(self):
        for status, result in [('failed', 'exit-code'), ('updated', 'success')]:
            with self.subTest(status=status):
                rows = [{'vmid': i, 'name': 'long-guest-' * 40, 'app': 'long_app_' * 40,
                         'status': status, 'previous': '0' * 200, 'current': '1' * 200} for i in range(500)]
                message = notify.summary('apps', result, {'invocation_id': 'new', 'results': rows}, 'new', 'node')
                fields = {f['name']: f['value'] for f in message['fields']}
                self.assertIn('**500** ' + ('failed' if status == 'failed' else 'apps'), message['description'])
                self.assertIn('more. See the service log.', json.dumps(fields))
                self.assertIn('journalctl', fields['Review on node' if status == 'failed' else 'Full log on node'])
                self.assertLessEqual(len(message['title']), 256)
                self.assertLessEqual(len(message['description']), 4096)
                self.assertLessEqual(len(message['fields']), 25)
                total = len(message['title']) + len(message['description']) + len(message['author']['name']) + len(message['footer']['text'])
                for field in message['fields']:
                    self.assertLessEqual(len(field['name']), 256)
                    self.assertLessEqual(len(field['value']), 1024)
                    total += len(field['name']) + len(field['value'])
                self.assertLessEqual(total, 6000)

    def test_dynamic_labels_cannot_break_markdown_layout(self):
        report = {'invocation_id': 'new', 'results': [
            {'vmid': 100, 'name': 'test`\n**guest**', 'app': 'odd`name\n**heading**', 'status': 'updated',
             'previous': '1.1`\n```', 'current': '1.2`\n```'},
        ]}
        message = notify.summary('apps', 'success', report, 'new', 'node')
        field = next(f['value'] for f in message['fields'] if f['name'] == 'Updated')
        self.assertEqual(field.count('\n'), 1)
        self.assertNotIn('```', field)
        self.assertIn('`test guest (CT 100)`', field)
        self.assertIn('Version `1.1 ` → `1.2 `', field)

    def test_preview_uses_real_layout_and_clearly_labels_sample_data(self):
        for kind in notify.JOBS:
            with self.subTest(kind=kind), patch('sys.argv', ['notify', kind, '--test']), \
                    patch.object(Path, 'read_text', return_value=json.dumps({'webhook_url': URL})), \
                    patch.object(notify, 'send') as send, contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(notify.main(), 0)
                message = send.call_args.args[1]
                self.assertTrue(message['title'].startswith('TEST PREVIEW'))
                self.assertIn('Sample data only. No updates ran.', message['description'])
                self.assertIn('**1**', message['description'])
                self.assertEqual(message['color'], 0xE74C3C if kind == 'apps' else 0x2ECC71)
                if kind == 'apps':
                    self.assertIn('pocketid-nash (CT 100)', json.dumps(message))
                    self.assertIn('`2.19.0` → `2.19.1`', json.dumps(message, ensure_ascii=False))

    def test_service_hook_formats_the_matching_saved_report(self):
        files = {
            '/etc/lxc-update-notifications.json': {'webhook_url': URL},
            '/var/lib/homelab-app-updates/last-run.json': {'invocation_id': 'new', 'results': [
                {'vmid': 100, 'name': 'pocketid-test', 'app': 'pocket_id', 'status': 'updated', 'previous': '2.19.0', 'current': '2.19.1'},
            ]},
        }
        with patch('sys.argv', ['notify', 'apps']), \
                patch.object(Path, 'read_text', lambda path: json.dumps(files[str(path)])), \
                patch.dict(notify.os.environ, {'INVOCATION_ID': 'new', 'SERVICE_RESULT': 'success'}), \
                patch.object(notify, 'send') as send, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(notify.main(), 0)
        message = send.call_args.args[1]
        self.assertIn('1 update installed', message['title'])
        self.assertNotIn('TEST PREVIEW', message['title'])
        self.assertIn('Pocket ID', json.dumps(message))
        self.assertIn('pocketid-test (CT 100)', json.dumps(message))
        self.assertIn('`2.19.0` → `2.19.1`', json.dumps(message, ensure_ascii=False))

    def test_discord_confirms_delivery_and_mentions_are_disabled(self):
        response = io.BytesIO(b'{"id":"123"}')
        response.status = 200
        opener = MagicMock()
        opener.open.return_value = response
        with patch.object(notify.urllib.request, 'build_opener', return_value=opener):
            notify.send(URL, {'description': '@everyone test'})
        request = opener.open.call_args.args[0]
        self.assertTrue(request.full_url.endswith('?wait=true'))
        self.assertEqual(json.loads(request.data)['allowed_mentions'], {'parse': []})
        self.assertEqual(json.loads(request.data)['embeds'], [{'description': '@everyone test'}])

    def test_invalid_destinations_and_redirects_are_blocked(self):
        for url in ['http://discord.com/api/webhooks/123/token', 'https://evil.example/api/webhooks/123/token', URL + '?redirect=evil']:
            with self.subTest(url=url), patch.object(notify.urllib.request, 'build_opener') as opener, self.assertRaises(ValueError):
                notify.send(url, {'description': 'test'})
            opener.assert_not_called()
        with self.assertRaises(ValueError):
            notify.NoRedirect().redirect_request(None, None, 302, '', {}, 'https://elsewhere.example')

    def test_transient_rate_limit_retries_without_repeating_updates(self):
        response = io.BytesIO(b'{"id":"123"}')
        response.status = 200
        opener = MagicMock()
        limited = urllib.error.HTTPError(URL, 429, 'limited', {'Retry-After': '1'}, None)
        self.addCleanup(limited.close)
        opener.open.side_effect = [limited, response]
        with patch.object(notify.urllib.request, 'build_opener', return_value=opener), patch.object(notify.time, 'sleep') as sleep:
            notify.send(URL, {'description': 'test'})
        sleep.assert_called_once_with(1)
        self.assertEqual(opener.open.call_count, 2)

    def test_delivery_errors_do_not_log_webhook_credentials(self):
        output = io.StringIO()
        with patch('sys.argv', ['notify', 'os', '--test']), patch.object(Path, 'read_text', return_value=json.dumps({'webhook_url': URL})), \
                patch.object(notify, 'send', side_effect=urllib.error.URLError(URL)), contextlib.redirect_stdout(output):
            self.assertEqual(notify.main(), 1)
        self.assertNotIn(URL.rsplit('/', 1)[1], output.getvalue())
        self.assertIn('credentials omitted', output.getvalue())


class UpdateScripts(unittest.TestCase):
    roles = SOURCE.parents[1] / 'roles'

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.env = dict(os.environ, PATH=f'{self.root}:{os.environ["PATH"]}', HERMES_RELAY_URL=URL,
                        HEALTHCHECK_STATE_DIR=temp.name, UPDATE_REMINDER_STATE_DIR=temp.name,
                        PACKAGE_THRESHOLD='1', REPEAT_AFTER_SECONDS='60')
        self.stub('logger', 'exit 0')
        self.stub('pct', 'exit 1')
        self.stub('curl', 'cat >/dev/null; cat <&3 > delivered')

    def stub(self, name, command):
        path = self.root / name
        path.write_text('#!/bin/sh\n' + command + '\n')
        path.chmod(0o700)

    def shell(self, script, *args):
        return subprocess.run(['bash', '-c', script, 'fixture', *args], cwd=self.root, env=self.env,
                              capture_output=True, text=True)

    def reminder(self, name):
        path = self.roles / f'{name}_reminder/templates/homelab-{name}-reminder.sh.j2'
        return self.shell(jinja2.Template(path.read_text()).render())

    def test_reminders_validate_payload_and_record_only_success(self):
        records = [{'type': 'node', 'node': 'example', 'status': 'offline'}, {'type': 'lxc', 'vmid': 123, 'status': 'running'}]
        self.stub('apt-get', 'echo "Inst example"')
        self.stub('pvesh', f"echo '{json.dumps(records)}'")
        self.env['INCLUDE_LXCS'] = 'false'
        stamp = self.root / 'last-notified'
        delivered = self.root / 'delivered'
        for name, expected in [('healthcheck', 'Node example: offline'), ('update', 'Host OS: 1')]:
            with self.subTest(name=name):
                self.stub('python3', 'if [ -n "$MESSAGE" ]; then exit 1; fi\nexec "' + sys.executable + '" "$@"')
                self.assertNotEqual(self.reminder(name).returncode, 0)
                self.assertFalse(stamp.exists())
                self.assertFalse(delivered.exists())
                (self.root / 'python3').unlink()
                result = self.reminder(name)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(expected, json.loads(delivered.read_text())['content'])
                stamp.unlink()
                delivered.unlink()

    def test_discovery_failure_keeps_cooldown_and_fails_automatic_selection(self):
        stamp = self.root / 'last-notified'
        stamp.write_text('123')
        self.stub('apt-get', 'exit 0')
        self.assertNotEqual(self.reminder('update').returncode, 0)
        self.assertEqual(stamp.read_text(), '123')
        template = self.roles / 'update_apps/templates/update-apps.sh.j2'
        script = jinja2.Template(template.read_text()).render(update_apps_skip_vmids=[110])
        self.assertNotEqual(self.shell(script, '--dry-run').returncode, 0)
        self.assertEqual(self.shell(script, '--self-test').returncode, 0)
        for predicate in ('is_vmid', 'is_skipped'):
            broken = script.replace(predicate + '() {', predicate + '() { return 0;')
            self.assertNotEqual(self.shell(broken, '--self-test').returncode, 0)

    def test_manual_update_rejects_failed_upgrade_and_unknown_manager(self):
        tasks = yaml.safe_load((self.roles / 'update_all/tasks/main.yml').read_text())[1]['block']
        discovery, update = [task['ansible.builtin.shell']['cmd'] for task in tasks if 'ansible.builtin.shell' in task]
        self.stub('pct', 'echo "100 stopped running-test"')
        result = self.shell(discovery)
        self.assertEqual((result.returncode, result.stdout), (0, ''))
        self.stub('pct', 'shift 3; test "$1" = sh || exit 2; PATH="$PWD" /bin/sh "$2" "$3"')
        script = jinja2.Template(update).render(vmid=100)
        self.assertEqual(self.shell(script).returncode, 1)
        self.stub('apt-get', '[ "$1" != dist-upgrade ] || exit 33')
        self.assertEqual(self.shell(script).returncode, 33)
        self.stub('apt-get', 'exit 0')
        self.assertEqual(self.shell(script).returncode, 0)


if __name__ == '__main__':
    unittest.main()
