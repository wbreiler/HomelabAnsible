"""Watch one PBS guest's snapshot freshness and send state changes through Hermes."""

import argparse
import fcntl
import http.client
import json
import os
import socket
import ssl
import subprocess
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, urlencode

STATE_DIR = Path('/opt/data/pbs-monitor')


def snapshots(config, **filters):
    # Use the LAN proxy address and verify the PBS hostname before sending the token.
    context = ssl.create_default_context()
    conn = http.client.HTTPSConnection(config['hostname'], timeout=15, context=context)
    try:
        with socket.create_connection((config['proxy_address'], 443), timeout=15) as raw:
            conn.sock = context.wrap_socket(raw, server_hostname=config['hostname'])
        query = urlencode({'ns': config['namespace'], **filters})
        path = f"/api2/json/admin/datastore/{quote(config['datastore'], safe='')}/snapshots"
        conn.request('GET', f'{path}?{query}', headers={'Authorization': 'PBSAPIToken=' + config['token']})
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError(f'PBS snapshot query returned HTTP {response.status}')
        rows = json.loads(response.read(2_000_001))['data']
        if not isinstance(rows, list):
            raise ValueError('Unexpected PBS snapshot response')
        return rows
    finally:
        conn.close()


def latest_backups(rows, now):
    latest = {}
    for row in rows:
        timestamp = row['backup-time']
        if (0 <= timestamp <= now
                and (row.get('verification') or {}).get('state') != 'failed'
                and any(item['filename'] == 'index.json.blob' for item in row['files'])):
            key = (row['backup-type'], row['backup-id'])
            latest[key] = max(timestamp, latest.get(key, 0))
    return latest


def assess(config):
    now = time.time()
    try:
        kind, guest = config['guest_type'], config['guest_id']
        rows = snapshots(config, **{'backup-type': kind, 'backup-id': guest})
        latest = latest_backups(rows, now).get((kind, guest))
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError) as error:
        return {'state': 'unavailable', 'detail': str(error) if type(error) is ValueError else type(error).__name__}
    return backup_assessment(config, latest, now)


def backup_assessment(config, latest, now):
    age = None if latest is None else round((now - latest) / 3600, 2)
    return {
        'state': 'stale' if latest is None or now - latest >= config['max_age_hours'] * 3600 else 'healthy',
        'backup_at': datetime.fromtimestamp(latest, timezone.utc).isoformat() if latest is not None else None,
        'age_hours': age,
    }


def send(message):
    result = subprocess.run(
        ['hermes', 'send', '--to', 'discord', '--file', '-', '--quiet'],
        input=message, text=True, capture_output=True, timeout=60, check=False,
    )
    if result.returncode:
        raise RuntimeError(f'Hermes Discord delivery failed (exit {result.returncode}). Will retry.')


def alert_text(config, assessment, previous):
    kind = config.get('guest_type', 'ct').upper()
    target = f"PBS backup for {config['guest_name']} ({kind} {config['guest_id']})"
    state = assessment['state']
    if state == 'unavailable':
        return f"CHECK FAILED | {target}: {assessment['detail']}. Backup freshness is unknown."
    age = assessment['age_hours']
    evidence = 'No usable snapshot found.' if age is None else f"Latest snapshot: {assessment['backup_at']} ({age:.1f} hours old)."
    if state == 'stale':
        return f"ALERT | {target} is overdue. {evidence} Threshold: {config['max_age_hours']} hours."
    if previous == 'unavailable':
        return f"RECOVERY | PBS check is reachable. {target} is current. {evidence}"
    return f"RECOVERY | {target} is current. {evidence}"


def record_change(path, config, assessment, deliver=send, prefix=''):
    key = f"pbs:{config.get('guest_type', 'ct')}:{config['guest_id']}"
    record_events(path, config, [(key, config['guest_name'], assessment,
                                  lambda previous: alert_text(config, assessment, previous))], deliver, prefix)


def record_events(path, config, observations, deliver=send, prefix=''):
    def append(event):
        log.seek(0, os.SEEK_END)
        log.write(json.dumps({'time': datetime.now(timezone.utc).isoformat(), **event}) + '\n')
        log.flush()
        os.fsync(log.fileno())

    legacy_key = f"pbs:{config.get('guest_type', 'ct')}:{config['guest_id']}"
    retired = set(config.get('retired_checks', []))
    with path.open('a+', encoding='utf-8') as log:
        fcntl.flock(log, fcntl.LOCK_EX)
        log.seek(0)
        events = [json.loads(line) for line in log]
        states = {event.get('check', legacy_key): event['state'] for event in events if event['type'] == 'transition'}
        for key, label, assessment, message in observations:
            previous = states.get(key)
            if previous == assessment['state']:
                continue
            notify = previous is not None or assessment['state'] != 'healthy'
            transition = {
                'type': 'transition', 'id': uuid.uuid4().hex, 'check': key,
                'guest': label, **assessment, 'message': prefix + message(previous) if notify else '',
            }
            append(transition)
            events.append(transition)
        delivered = {event['id'] for event in events if event['type'] == 'delivered'}
        pending = [event for event in events
                   if event['type'] == 'transition' and event['message'] and event['id'] not in delivered
                   and event.get('check', legacy_key) not in retired]
        while pending:
            batch, length = [], 0
            while pending and length + len(pending[0]['message']) + 1 <= 1800:
                batch.append(pending.pop(0))
                length += len(batch[-1]['message']) + 1
            if not batch:
                batch.append(pending.pop(0))
            deliver('\n'.join(event['message'][:1799] for event in batch))
            for event in batch:
                append({'type': 'delivered', 'id': event['id']})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--status', action='store_true', help='Read PBS without changing state or sending alerts')
    mode.add_argument('--live-report', action='store_true', help='Return labeled fresh lab checks without sending alerts')
    mode.add_argument('--test-discord', action='store_true', help='Send a labeled alert and recovery from isolated fixture state')
    args = parser.parse_args()
    config = json.loads((STATE_DIR / 'config.json').read_text())
    if args.test_discord:
        with tempfile.TemporaryDirectory(dir=STATE_DIR) as tmp:
            fixture = Path(tmp) / 'incidents.jsonl'
            for state, age in [('stale', 9.0), ('healthy', 0.5)]:
                sample = {'state': state, 'age_hours': age, 'backup_at': 'simulated snapshot'}
                record_change(fixture, config, sample, prefix='[TEST - simulated] ')
        print('Discord accepted the test alert and recovery.')
        return
    if args.live_report and not config.get('lab_enabled'):
        parser.error('Lab monitoring is disabled')
    if args.live_report and not config.get('lab'):
        parser.error('Lab monitoring configuration is missing')
    if 'lab' in config and (args.status or config.get('lab_enabled')):
        from lab_checks import collect_lab
        observations = collect_lab(config)
        if args.live_report:
            print(json.dumps({
                'time': int(time.time()),
                'checks': {key: {'label': label, **data} for key, label, data, _ in observations},
            }), flush=True)
            return
        if not args.status:
            record_events(STATE_DIR / 'incidents.jsonl', config, observations)
            if config.get('relay'):
                from relay_events import drain
                with (STATE_DIR / 'relay.lock').open('a') as lock:
                    fcntl.flock(lock, fcntl.LOCK_EX)
                    drain(config['relay'], send)
        print(json.dumps({key: data for key, _, data, _ in observations}), flush=True)
        return
    assessment = assess(config)
    if not args.status:
        record_change(STATE_DIR / 'incidents.jsonl', config, assessment)
    print(json.dumps(assessment), flush=True)


if __name__ == '__main__':
    main()
