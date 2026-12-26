"""Inspect local vzdump tasks. Run only an approved snapshot retry for verified failed guests."""
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import time
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError('Relay redirect refused')


def api(verb, path, *args):
    result = subprocess.run(['pvesh', verb, path, *args, '--output-format', 'json'],
                            capture_output=True, check=True, timeout=40)
    return json.loads(result.stdout)


def classify(log):
    completed = set(re.findall(r'^INFO: Finished Backup of VM (\d+) ', log, re.M))
    errors = re.findall(r'^ERROR: Backup of VM (\d+) failed - (.*)$', log, re.M)
    if not errors:
        return [], 'Proxmox recorded a failure without a recognized per-guest cause.', False
    details, guests, transient = [], [], True
    for vm, reason in errors:
        if vm not in guests:
            guests.append(vm)
        disabled = re.search(r"storage '([A-Za-z0-9_.-]+)' is disabled", reason)
        if disabled:
            details.append(f'VM {vm}: storage {disabled[1]} was disabled')
            transient = False
        elif re.search(r'timed? ?out|timeout|connection reset|temporarily unavailable', reason, re.I):
            details.append(f'VM {vm}: temporary connection or timeout error')
        else:
            details.append(f'VM {vm}: backup failed; inspect the Proxmox task log')
            transient = False
    return guests, f'{len(completed)} guests backed up. ' + '; '.join(details) + '.', transient


def inspect(node, schedule, stamp, cfg):
    base = '/nodes/' + node
    tasks = api('get', base+'/tasks', '--typefilter', 'vzdump', '--since', str(stamp-86400),
                '--until', str(stamp+30), '--limit', '500')
    matches = [t for t in tasks if t.get('starttime', 0) <= stamp+2
               and abs(t.get('endtime', 0)-stamp) <= 30 and t.get('status') not in (None, 'OK')]
    if len(matches) != 1:
        return '', {}, [], 'No unique failed Proxmox task matched the notification time.', ''
    upid = matches[0]['upid']
    local = Path('/var/lib/pve-manager/jobs', 'vzdump-'+schedule+'.json')
    last = json.loads(local.read_text()) if local.exists() else {}
    result = subprocess.run(['pvenode','task','log',upid], check=True, capture_output=True, timeout=20)
    guests, evidence, transient = classify(result.stdout.decode(errors='replace'))
    if last.get('upid') != upid:
        evidence = 'Matched by node and completion time. ' + evidence
    evidence += ' Task started ' + datetime.datetime.fromtimestamp(matches[0]['starttime']).strftime('%b %d %H:%M') + '.'
    if ' was disabled' in evidence:
        evidence += ' Review the guest storage configuration before retrying.'
    if not transient or last.get('upid') != upid or last.get('state') != 'stopped':
        return upid, {}, [], evidence, ''
    job = api('get','/cluster/backup/'+schedule)
    storage = cfg['schedules'][schedule]
    excluded = set(re.split(r'[,;\s]+', job.get('exclude','')))
    selected = set(re.split(r'[,;\s]+', job.get('vmid','')))
    resources = api('get','/cluster/resources','--type','vm')
    local_ids = {str(r['vmid']) for r in resources if r.get('node') == node and not r.get('template')}
    if (job.get('storage') != storage or job.get('mode') != 'snapshot' or not job.get('enabled')
            or job.get('node') not in (None,node) or set(job) - {
                'id','type','enabled','node','schedule','all','vmid','exclude','mode','storage','compress',
                'notes-template','tmpdir','notification-mode','prune-backups','fleecing','comment',
                'next-run','repeat-missed'} or job.get('fleecing', {}).get('enabled')
            or not set(guests) <= local_ids or set(guests) & excluded
            or not job.get('all') and not set(guests) <= selected
            or not 0 <= time.time() - stamp <= 21600):
        return upid, {}, [], evidence, ''
    proposal = f"Retry snapshot backup of {', '.join(guests)} on {node} to {storage}."
    return upid, job, guests, evidence, proposal


def atomic_json(path, value):
    temporary = path.with_suffix('.tmp')
    with temporary.open('w') as f:
        json.dump(value,f)
        f.flush()
        os.fsync(f.fileno())
    temporary.replace(path)
    fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def handle(row, cfg, state_dir):
    number, schedule, stamp, previous, proposed, approved_at = row
    node = cfg['node']
    def report(state, evidence, proposal=''):
        return dict(id=number, previous=previous, state=state, evidence=evidence, proposal=proposal)
    if schedule not in cfg['schedules'] or type(stamp) is not int or type(number) is not int:
        return report('closed','Backup schedule is outside this worker’s scope.')
    marker = state_dir / ('retry-'+str(number)+'.json')
    if previous in {'approved','running'} and marker.exists():
        receipt = json.loads(marker.read_text())
        if not receipt.get('unit'):
            return report('closed','Retry submission was interrupted. Check Proxmox before taking further action.')
        status = subprocess.run(['systemctl','show',receipt['unit'],'-p','LoadState','-p','SubState','-p','Result'],
                                capture_output=True, check=True, text=True, timeout=10)
        task = dict(line.split('=',1) for line in status.stdout.splitlines())
        if task['LoadState'] != 'loaded':
            return report('closed','Retry result unavailable after worker restart. Check the Proxmox task list.')
        if previous == 'approved':
            return report('running','Approved backup retry started.')
        if task['SubState'] in {'exited','failed','dead'}:
            outcome = 'succeeded' if task['Result'] == 'success' and task['SubState'] == 'exited' else 'failed'
            return report('closed','Approved backup retry '+outcome+'.')
        return None
    if previous == 'running':
        return report('closed','The local retry receipt is missing. Check the Proxmox task list.')
    upid, job, guests, evidence, plan = inspect(node,schedule,stamp,cfg)
    intent = state_dir / f'proposal-{number}.json'
    # Bind approval to the exact source task, guest selection, and effective backup options.
    options = {key: job[key] for key in ('storage','tmpdir','compress','notes-template') if key in job}
    if 'fleecing' in job:
        options['fleecing'] = '0'
    selection = [upid, guests, options]
    if len(plan) > 250:
        return report('closed', 'Retry unavailable. The guest list exceeds the review limit. ' + evidence)
    if previous == 'inspect':
        if plan:
            atomic_json(intent, selection)
        return report('proposed' if plan else 'closed', evidence, plan)
    if previous != 'approved' or not plan or plan != proposed or not approved_at or not 0 <= time.time()-approved_at <= 300:
        return report('closed','Retry skipped. Approval expired or the original plan is no longer current. '+evidence)
    if not intent.exists() or json.loads(intent.read_text()) != selection:
        return report('closed','Retry skipped. Approval expired or the original plan is no longer current. '+evidence)
    if api('get',f'/nodes/{node}/tasks','--source','active','--typefilter','vzdump'):
        return report('closed','Retry skipped because a backup is already running on this node.')
    storage = options['storage']
    if not api('get',f'/nodes/{node}/storage/{storage}/status').get('active'):
        return report('closed','Retry skipped because the backup destination is unavailable.')
    # Reserve the original UPID before submitting. A crash or duplicate notification cannot launch a second backup.
    reservation = state_dir / hashlib.sha256(upid.encode()).hexdigest()
    if reservation.exists():
        return report('closed','This failed run already has a retry reservation. Check the Proxmox task list.')
    atomic_json(reservation, number)
    atomic_json(marker, {})
    unit = 'hermes-backup-retry-'+reservation.name+'.service'
    # vzdump is synchronous. Its separate unit retains the exit status between polls.
    command = ['systemd-run','--expand-environment=no','--unit='+unit,'--property=RemainAfterExit=yes','--property=Type=exec',
               '/usr/bin/vzdump',*guests,'--mode','snapshot','--storage',storage,'--remove','0',
               '--notification-mode','notification-system']
    for option in ('tmpdir','compress','notes-template','fleecing'):
        if option in options:
            command.extend(['--'+option,str(options[option])])
    subprocess.run(command, capture_output=True, check=True, timeout=30)
    atomic_json(marker, {'unit':unit})
    return report('running','Approved backup retry started.')


def main():
    cfg = json.loads(Path('/etc/hermes-backup-worker.json').read_text())
    if cfg['node'] != socket.gethostname().split('.')[0]:
        raise ValueError('Worker node mismatch')
    state_dir = Path('/var/lib/hermes-backup-worker')
    lock = (state_dir / 'worker.lock').open('a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    opener = build_opener(NoRedirect())
    def post(route, payload):
        req = Request(cfg['url']+'/worker/'+cfg['node']+'/'+route, data=json.dumps(payload).encode(),
                      headers={'Authorization':'Bearer '+cfg['key'], 'Content-Type':'application/json'})
        with opener.open(req,timeout=10) as response:
            return response.read()
    for row in json.loads(post('work',{})):
        try:
            result = handle(row,cfg,state_dir)
        except (OSError,ValueError,KeyError,subprocess.SubprocessError) as error:
            print(f'Job {row[0]}: {type(error).__name__}', flush=True)
            if row[3] != 'inspect' or time.time()-row[2] < 300:
                continue
            result = dict(id=row[0], previous='inspect', state='closed',
                          evidence='Could not read the local Proxmox task. Check the node task history.')
        if result:
            post('report',result)

    if cfg.get('atm_guest'):
        script = Path(__file__).with_name('minecraft_sample.py').read_text()
        sample = subprocess.run(['pct', 'exec', str(int(cfg['atm_guest'])), '--', 'python3', '-'],
                                input=script, capture_output=True, text=True, check=True, timeout=10)
        post('minecraft', json.loads(sample.stdout))


if __name__ == '__main__':
    main()
