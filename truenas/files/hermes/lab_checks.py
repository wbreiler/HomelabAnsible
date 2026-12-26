"""Read the lab's existing health endpoints and classify their observations."""

import http.client
import json
import socket
import ssl
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode

from pbs_monitor import alert_text, backup_assessment, latest_backups, snapshots

PROBE_ERRORS = (OSError, ValueError, http.client.HTTPException, KeyError, TypeError)
TLS = ssl.create_default_context()


def request(address, path, port=80, hostname=None, token=None, parse=True, timeout=10):
    if hostname:
        conn = http.client.HTTPSConnection(hostname, timeout=timeout, context=TLS)
    else:
        conn = http.client.HTTPConnection(address, port, timeout=timeout)
    try:
        if hostname:
            with socket.create_connection((address, port), timeout=timeout) as raw:
                conn.sock = TLS.wrap_socket(raw, server_hostname=hostname)
        headers = {'Authorization': f'Bearer {token}'} if token else {}
        conn.request('GET', path, headers=headers)
        response = conn.getresponse()
        if not parse:
            return response.status
        if response.status != 200:
            raise ValueError(f'HTTP {response.status}')
        return json.loads(response.read(2_000_001))
    finally:
        conn.close()


def result(key, label, state, detail=''):
    def message(_):
        if state == 'healthy':
            return f'{label} recovered'
        if state == 'unavailable' and detail == 'TimeoutError':
            return f'{label} check timed out'
        status = 'check failed' if state == 'unavailable' else 'degraded'
        return f'{label} {status}' + (f' ({detail})' if detail else '')

    return key, label, {'state': state, 'detail': detail}, message


def check(label, probe, *args):
    try:
        return probe(*args)
    except PROBE_ERRORS as error:
        detail = str(error) if type(error) is ValueError else type(error).__name__
        return [result(f'source:{label}', label, 'unavailable', detail)]


def recovered_source(label):
    return result(f'source:{label}', label, 'healthy', 'read succeeded')


def backups(config, guests):
    now = time.time()
    newest = latest_backups(snapshots(config), now)
    observations = [recovered_source('PBS snapshot API')]
    for guest in guests:
        target = {**config, **guest}
        kind, vmid = target['guest_type'], target['guest_id']
        observed = backup_assessment(target, newest.get((kind, vmid)), now)
        observations.append((f'pbs:{kind}:{vmid}', target['guest_name'], observed,
                             lambda previous, t=target, a=observed: alert_text(t, a, previous)))
    return observations


def pve(dashboard, expected_nodes, minimum_running):
    readings = request(dashboard, '/status', port=8765)
    if readings['demo']:
        raise ValueError('Dashboard returned demo data')
    nodes = {node['name']: node for node in readings['nodes']}
    observations = [recovered_source('Proxmox cluster API')]
    for name in expected_nodes:
        node = nodes.get(name, {})
        online = node.get('online') is True
        observations.append(result(f'pve:node:{name}', f'Proxmox {name}',
                                   'healthy' if online else 'degraded',
                                   'node online' if online else 'node offline or missing'))
        if online:
            for metric, limit in [('cpu', 95), ('memory', 90)]:
                value = node[metric]
                if value is None:
                    observations.append(result(f'pve:{name}:{metric}', f'{name} {metric}',
                                               'unavailable', 'no metric sample'))
                else:
                    observations.append(result(f'pve:{name}:{metric}', f'{name} {metric}',
                                               'degraded' if value >= limit else 'healthy',
                                               f'{value}% used (threshold {limit}%)'))
    running = readings['guests']['lxc']['running']
    observations.append(result('pve:lxc', 'Running Proxmox containers',
                               'degraded' if running < minimum_running else 'healthy',
                               f'{running} running (expected at least {minimum_running})'))
    return observations


def storage(dashboard, endpoint, expected_name, good_state):
    source = f'{expected_name} storage monitor'
    readings = request(dashboard, endpoint, port=8765)
    if readings['demo'] is not False:
        raise ValueError('Dashboard returned demo data')
    stores = {row['name']: row for row in readings['storage']}
    row = stores.get(expected_name)
    if not row:
        raise ValueError('Expected storage is missing')
    used = row['used']
    return [
        recovered_source(source),
        result(f'storage:{expected_name}:state', f'{expected_name} storage state',
               'healthy' if row['state'] == good_state else 'degraded', row['state']),
        result(f'storage:{expected_name}:space', f'{expected_name} storage capacity',
               'unavailable' if used is None else 'degraded' if used >= 85 else 'healthy',
               'capacity unavailable' if used is None else f'{used}% used (threshold 85%)'),
    ]


def app_state(row):
    status = row['status']
    if status in {'healthy', 'responsive', 'running_unverified'}:
        state = 'healthy'
    elif status in {'degraded', 'needs_review'}:
        state = 'degraded'
    else:
        state = 'unavailable'
    detail = f'observer reports {status}'
    checks = row.get('checks', {})
    containers = checks.get('containers', [])
    if (status == 'degraded' and checks.keys() == {'containers'} and containers
            and all(container.get('Status') == 'running' and container.get('healthcheck') == 'healthy'
                    for container in containers)
            and any(container.get('OOMKilled') is True for container in containers)):
        state = 'healthy'
        detail = 'Docker health checks pass now. Docker also records a prior out-of-memory event.'
    return state, detail


def apps(observer):
    label = observer['label']
    catalog = request(observer['address'], '/apps', port=19998, token=observer['token'])
    names = {row['app'] for row in catalog['apps']}
    if not names:
        raise ValueError('Observer returned an empty registry')

    def read_app(name):
        key, title = f'app:{label}:{name}', f'{label} / {name}'
        if name not in names:
            return result(key, title, 'unavailable', 'missing from observer registry')
        try:
            query = urlencode({'app': name})
            row = request(observer['address'], '/health?' + query, port=19998,
                          token=observer['token'], timeout=30)
            if row['app'] != name:
                raise ValueError('Observer returned a different application')
            state, detail = app_state(row)
        except PROBE_ERRORS as error:
            return result(key, title, 'unavailable', type(error).__name__)
        observation = result(key, title, state, detail)
        if row['status'] in {'responsive', 'running_unverified'}:
            observation[2]['observed'] = row['status']
        return observation

    with ThreadPoolExecutor(max_workers=4) as pool:
        return [recovered_source(label), *pool.map(read_app, observer['apps'])]


def web(proxy, target):
    name = target['name']
    try:
        code = request(proxy, target.get('path', '/'), port=443, hostname=name, parse=False, timeout=18)
        good = 200 <= code < 400 or code in target.get('expected', [])
        state, detail = ('healthy' if good else 'degraded'), f'HTTPS returned {code}'
    except PROBE_ERRORS as error:
        state, detail = 'unavailable', type(error).__name__
    return [result(f'web:{name}', name, state, detail)]


def tcp(target):
    try:
        with socket.create_connection((target['address'], target['port']), timeout=4):
            state, detail = 'healthy', 'TCP port reachable'
    except OSError as error:
        state, detail = 'unavailable', type(error).__name__
    return [result(f"tcp:{target['name']}", target['name'], state, detail)]


def dns(proxy, hostname):
    answers = {row[4][0] for row in socket.getaddrinfo(hostname, 443, family=socket.AF_INET)}
    return [recovered_source('Local DNS'),
            result('dns:proxy', 'Local DNS for the private proxy', 'healthy' if proxy in answers else 'degraded',
                   'expected private address resolved' if proxy in answers else 'expected private address is missing')]


def collect_lab(config):
    lab = config['lab']
    proxy, dashboard = lab['proxy_address'], lab['dashboard_address']
    probes = [
        ('PBS snapshot API', backups, config, lab['backups']),
        ('Proxmox cluster API', pve, dashboard, lab['nodes'], lab['minimum_lxc']),
        ('mneme storage monitor', storage, dashboard, '/status/pbs', 'mneme', 'Ready'),
        ('gaia storage monitor', storage, dashboard, '/status/truenas', 'gaia', 'Online'),
        ('Local DNS', dns, proxy, lab['dns_name']),
        *((entry['label'], apps, entry) for entry in lab['observers']),
        *((entry['name'], web, proxy, entry) for entry in lab['web']),
        *((entry['name'], tcp, entry) for entry in lab['tcp']),
    ]
    with ThreadPoolExecutor(max_workers=12) as pool:
        return [observation for group in pool.map(lambda entry: check(*entry), probes) for observation in group]
