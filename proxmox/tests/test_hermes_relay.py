import importlib.util
import json
import sqlite3
import sys
import threading
import unittest
from http.server import HTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / 'proxmox/files/hermes-relay'))
server = module('relay_server', root / 'proxmox/files/hermes-relay/server.py')
consumer = module('relay_events', root / 'truenas/files/hermes/relay_events.py')


class RelayTest(unittest.TestCase):
    def test_job_text_round_trips_without_changing_other_jobs(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        server.job_history.initialize(db)
        titles = ["Ana's backup; 50% _done", "東京 backup"]
        for number, title in enumerate(titles, 1):
            server.job_history.record(db, number, title, {}, {})
        self.assertEqual(db.execute('SELECT summary FROM jobs ORDER BY id').fetchall(),
                         [(title,) for title in titles])
        self.assertIn(titles[0], server.job_history.describe(db, 1))

    def test_queue_retries_until_hermes_accepts(self):
        server.keys = {'writer': 'write', 'reader': 'read', 'approver': 'approve'}
        server.db = sqlite3.connect(':memory:', check_same_thread=False)
        self.addCleanup(server.db.close)
        server.db.execute('CREATE TABLE events(id INTEGER PRIMARY KEY, message TEXT NOT NULL)')
        server.job_history.initialize(server.db)
        httpd = HTTPServer(('127.0.0.1', 0), server.Handler)
        self.addCleanup(httpd.server_close)
        worker = threading.Thread(target=httpd.serve_forever)
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(httpd.shutdown)
        url = f'http://127.0.0.1:{httpd.server_port}'
        with self.assertRaises(HTTPError) as denied:
            urlopen(Request(url + '/next', data=b''))
        self.assertEqual(denied.exception.code, 403)
        payload = {'embeds': [{'author': {'name': 'Atlas'}, 'title': 'Maintenance complete MEDIA:sample'}]}
        with urlopen(Request(url + '/events/write', data=json.dumps(payload).encode())) as response:
            self.assertEqual(json.load(response)['id'], '1')
        cfg = {'url': url, 'reader': 'read'}
        with self.assertRaises(RuntimeError):
            consumer.drain(cfg, lambda _: self.fail_delivery())
        delivered = []
        consumer.drain(cfg, delivered.append)
        consumer.drain(cfg, delivered.append)
        self.assertEqual(delivered, ['#1 · Atlas · Maintenance complete MEDIA：sample'])

        self.assertIn('Maintenance complete', json.loads(consumer.post(cfg, '/jobs/1')))
        with self.assertRaises(HTTPError) as denied:
            consumer.post(cfg, '/approve/1')
        self.assertEqual(denied.exception.code, 403)

    @staticmethod
    def fail_delivery():
        raise RuntimeError('offline')

    def test_compact_job_outcomes(self):
        def report(title, description='', **fields):
            return server.render({'embeds': [{'author': {'name': 'prometheus'}, 'title': title,
                'description': description, 'fields': [{'name': k, 'value': v} for k, v in fields.items()]}]})
        self.assertEqual(report('vzdump backup status (prometheus.example): backup failed ',
                                Type='vzdump', Severity='error', Timestamp='123'), 'prometheus · Backup failed')
        self.assertEqual(report('✅ 4 containers checked', '**4** completed'), 'prometheus · ✅ 4 containers checked')
        self.assertIn('skipped', report('✅ 4 containers checked', '**4** completed · **1** skipped'))

    def test_native_producer_formats(self):
        self.assertIn('plex (update)', server.render({
            'hostname': 'diun', 'diun_version': '4', 'image': 'plex', 'status': 'update',
        }))
        self.assertEqual(server.render({'title': 'Speedtest', 'message': 'Slow upload'}), 'Speedtest\nSlow upload')


if __name__ == '__main__':
    unittest.main()
