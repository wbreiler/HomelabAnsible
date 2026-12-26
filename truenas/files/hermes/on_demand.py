"""Read-only diagnostics for the home-channel hook. Never called by the alert schedule."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import http.client
import json
from pathlib import Path
import re
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from lab_checks import app_state, request
from pbs_monitor import snapshots, STATE_DIR
from relay_events import post, safe_message

FAILURES = (OSError, ValueError, KeyError, TypeError, http.client.HTTPException)


REQUEST_ID = re.compile(r'\brequest\s*#?\s*([1-9][0-9]{0,8})\b', re.I)


def intent(text):
    s = text.casefold()
    if REQUEST_ID.search(s):
        return 'download'
    if re.search(r'\b(download|torrent|import|seerr)\b', s) and re.search(r'stuck|blocked|why|trace|request|stall',s):
        return 'download'
    if re.search(r'\bplex\b',s) and re.search(r'\b(changes?|changed|timeline|outage|restarts?|restarted|went down|failed)\b|\b(why|when)\b.*\b(down|offline|unavailable)\b',s):
        return 'plex'
    if re.search(r'\b(restore|recover|restorable|recoverable)\b',s):
        return 'restore'
    if re.search(r'\b(atm\s*10|minecraft)\b',s) and re.search(r'join|connect|getsockopt|pack version',s):
        return 'minecraft'
    return None


def public_json(url):
    req = Request(url, headers={'Accept':'application/json','User-Agent':'Cairn homelab diagnostics/1.0'})
    with urlopen(req, timeout=8) as res:
        body = res.read(1_000_001)
    if len(body)>1_000_000:
        raise ValueError('Oversize response')
    return json.loads(body)


def stamp(value):
    return f'<t:{int(value)}:R>'


def iso(value):
    return datetime.fromisoformat(value.replace('Z','+00:00')).timestamp()


def gather(probes):
    def run(item):
        label, fn = item
        try:
            return label, fn()
        except FAILURES:
            return label, None
    with ThreadPoolExecutor(max_workers=len(probes)) as pool:
        return dict(pool.map(run,probes.items()))


def minecraft(config, text):
    if re.search(r'\bminecraft\b', text, re.I) and not re.search(r'\batm\s*10\b', text, re.I):
        return 'Join tracing is configured for ATM10. Ask “Why can’t someone join ATM10?” or ask for Minecraft service status.'
    settings = config['diagnostics']
    host = settings['atm_host']
    rows = gather({
        'srv': lambda: public_json('https://dns.google/resolve?'+urlencode({'name':'_minecraft._tcp.'+host,'type':'SRV'})),
        'address': lambda: public_json('https://dns.google/resolve?'+urlencode({'name':host,'type':'A'})),
        'public': lambda: public_json('https://api.mcstatus.io/v2/status/java/'+host+'?query=false'),
        'guest': lambda: json.loads(post(config['relay'],'/diagnostics/minecraft')),
    })
    lines = ['**ATM10** · '+host]
    srv = rows['srv'] or {}
    records = [a['data'] for a in srv.get('Answer',[]) if a['type']==33]
    if records:
        lines.append('Public DNS · SRV '+', '.join(records[:3]))
    elif srv.get('Status') in (0,3) and any(a['type']==1 for a in (rows['address'] or {}).get('Answer',[])):
        lines.append('Public DNS · address resolves, default port 25565.')
    else:
        lines.append('Public DNS · route unverified.')
    public = rows['public'] or {}
    if isinstance(public.get('online'), bool) and public.get('retrieved_at'):
        seen = public['retrieved_at']/1000
        lines.append('External Java status · '+('responded' if public['online'] else 'no response')+' '+stamp(seen)+'.')
    else:
        lines.append('External Java status unavailable.')
    guest = rows['guest'] or {}
    if not 0 <= time.time()-guest.get('time',0) <= 300:
        lines.append('Recent guest version and join log unavailable.')
    else:
        file_id = guest['file_id']
        version = settings.get('pack_files',{}).get(file_id)
        version = version or (f'unknown (running file {file_id})' if file_id else 'unknown')
        lines.append(f"Guest · {guest['state']}, pack {version}.")
        events = guest.get('events',[])
        when = re.search(r'\bat\s+(\d{1,2}):(\d{2})\s*(am|pm)?\b', text, re.I)
        if when:
            hour, minute = int(when[1]), int(when[2])
            meridiem = (when[3] or '').lower()
            if not 0 <= minute < 60 or not (1 <= hour <= 12 if meridiem else 0 <= hour < 24):
                return '\n'.join(lines+['Use a valid local time, such as “at 8:15 pm”.'])
            if meridiem:
                hour = hour % 12 + 12 * (meridiem == 'pm')
            current = datetime.fromtimestamp(guest['time'], ZoneInfo(settings.get('timezone','UTC')))
            target = current.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if target > current + timedelta(minutes=2):
                target -= timedelta(days=1)
            if target < current - timedelta(minutes=30):
                return '\n'.join(lines+['That time falls outside the 30-minute join log.'])
            matches = [(t,label) for t,label in events if abs(t-target.timestamp()) <= 120]
            detail = ', '.join(label+' '+stamp(t) for t,label in matches[-4:]) or 'no matching login or disconnect in the retained entries'
            return '\n'.join(lines+['Within two minutes of that server-local time · '+detail+'.'])
        events = events[-4:]
        lines.append('Recent server log · '+(', '.join(label+' '+stamp(t) for t,label in events) if events
                     else 'no login or disconnect in the 30 minutes before the sample')+'.')
    return '\n'.join(lines)


def restore(config,text):
    normalize = lambda q: ' '+re.sub(r'[^a-z0-9]+',' ',q.lower()).strip()+' '
    question = normalize(text)
    candidates = [r for r in config['lab']['backups'] if any(
        normalize(v) in question for v in (r['guest_id'], r['guest_name'],r['guest_name'].removesuffix('-nash')))]
    if len(candidates)!=1:
        return 'Which guest? Use its name or ID, for example “Could I restore ATM10 today?”'
    guest = candidates[0]
    def read_store(store):
        entries = snapshots(dict(config,datastore=store), **{'backup-type':guest['guest_type'],'backup-id':guest['guest_id']})
        rows = [r for r in entries if any(f.get('filename')=='index.json.blob' for f in r.get('files',[]))]
        if not rows:
            return 'no snapshot visible for this guest.'
        newest = max(rows,key=lambda r:r['backup-time'])
        verified = []
        for r in rows:
            v = r.get('verification') or {}
            if v.get('state')=='ok':
                parts = v.get('upid','').split(':')
                if len(parts)>6 and re.fullmatch('[a-fA-F0-9]{8}',parts[5]):
                    verified.append((int(parts[5],16), r['backup-time']))
        status = (newest.get('verification') or {}).get('state','unverified')
        return 'latest '+stamp(newest['backup-time'])+f' ({status}) · '+(
            'latest passing verification job started '+stamp(max(verified)[0])+', newest verified copy '+stamp(max(t for _,t in verified)) if verified else 'no successful verification recorded')+'.'
    result = gather({'Local PBS':lambda: read_store(config['datastore']),
                     'Offsite PBS':lambda: read_store(config['diagnostics']['offsite_store'])})
    lines = [f"**Restore evidence · {guest['guest_name']} ({guest['guest_id']})**"]
    lines.extend(label+' · '+(value or 'snapshot inventory unavailable.') for label,value in result.items())
    receipts = STATE_DIR/'restore-tests.jsonl'
    tested = []
    if receipts.exists():
        import fcntl
        with receipts.open() as f:
            fcntl.flock(f, fcntl.LOCK_SH)
            for line in f:
                row = json.loads(line)
                if (str(row.get('guest_id'))==guest['guest_id'] and row.get('guest_type')==guest['guest_type']
                        and row.get('result')=='passed' and 0 < row.get('completed_at',0) <= time.time()):
                    tested.append(row['completed_at'])
    lines.append('Last successful test restore · '+(stamp(max(tested)) if tested else 'none recorded for this guest')+'.')
    return '\n'.join(lines)


def plex(config):
    observer = next((o for o in config['lab']['observers'] if 'plex' in o['apps']),None)
    def observe(path):
        if not observer:
            raise ValueError('No Plex observer')
        return request(observer['address'],path,port=19998,token=observer['token'],timeout=8)
    rows = gather({'updates':lambda:json.loads(post(config['relay'],'/diagnostics/plex-changes')),
                   'docker':lambda:observe('/health?app=plex'),
                   'lifecycle':lambda:observe('/plex-events'),
                   'logs':lambda:observe('/logs?app=plex&minutes=60&limit=50')})
    events = []
    since = time.time()-7*86400
    incidents = []
    history_available = True
    try:
        with (STATE_DIR/'incidents.jsonl').open() as f:
            for line in f:
                r=json.loads(line)
                if r.get('type')!='transition' or not re.search(r'(:plex$|:plex\.)',r.get('check',''),re.I):
                    continue
                t=iso(r['time'])
                if t>=since and r.get('message'):
                    incidents.append((t,r['check'],r['state']))
    except FileNotFoundError:
        history_available = False
    events.extend((t, 'Plex check '+state) for t,_,state in incidents)
    events.extend((t,label) for t,label in (rows['lifecycle'] or {}).get('events',[]) if t>=since)
    for number,t in rows['updates'] or []:
        events.append((t,f'update notice #{number}'))
    docker = rows['docker'] or {}
    for c in docker.get('checks',{}).get('containers',[]):
        if c.get('StartedAt') and not c['StartedAt'].startswith('0001'):
            t=iso(c['StartedAt'])
            if t>=since:
                events.append((t,'container started'))
    log = rows['logs'] or {}
    for r in log.get('entries',[]):
        if re.search(r'mount|stale file handle|input/output error|no such file or directory',r['message'],re.I):
            events.append((iso(r['time']),'storage or path error in Plex log'))
    failing_checks = set()
    failures = []
    for t,key,state in sorted(incidents):
        if state == 'healthy':
            failing_checks.discard(key)
        else:
            if not failing_checks:
                failures.append(t)
            failing_checks.add(key)
    state, detail = app_state(docker) if docker.get('status') else ('unknown','')
    lines = ['**Plex timeline** · currently '+state]
    if 'out-of-memory' in detail:
        lines.append('Container health checks pass. Docker records a prior out-of-memory event.')
    if failures:
        # Include the onset even if recent log noise would displace it.
        onset=max(failures)
        prior=sorted(set(e for e in events if e[0]<onset))[-3:]
        after=sorted(set(e for e in events if e[0]>=onset))[:4]
        shown=prior+after
    else:
        lines.append('No failed Plex check recorded in the last 7 days.' if history_available
                     else 'Plex incident history is unavailable.')
        shown=sorted(set(events))[-5:]
    lines.extend(stamp(t)+' · '+label for t,label in shown)
    if rows['lifecycle'] is None or rows['updates'] is None or rows['logs'] is None or log.get('coverage') in ('unavailable','partial','not_collected'):
        lines.append('Update, container-event, or log coverage is incomplete.')
    return '\n'.join(lines)


def diagnose(kind,text,config):
    if kind=='download':
        match=REQUEST_ID.search(text) or re.search(r'#\s*([1-9][0-9]{0,8})\b', text)
        path='/diagnostics/download'+('/'+match[1] if match else '')
        result=json.loads(post(config['relay'],path))
    elif kind=='minecraft':
        result=minecraft(config,text)
    elif kind=='restore':
        result=restore(config,text)
    else:
        result=plex(config)
    return safe_message(result.replace('@','@\u200b'))[:1900]


def record_restore_test(kind, guest_id):
    """Record operator acceptance after an isolated restore and application check."""
    import fcntl
    import os

    config = json.loads((STATE_DIR/'config.json').read_text())
    if not any(r['guest_type'] == kind and r['guest_id'] == guest_id for r in config['lab']['backups']):
        raise ValueError('Unknown monitored guest')
    record = dict(guest_type=kind, guest_id=guest_id, result='passed', completed_at=int(time.time()))
    os.umask(0o077)
    with (STATE_DIR/'restore-tests.jsonl').open('a') as target:
        fcntl.flock(target, fcntl.LOCK_EX)
        target.write(json.dumps(record)+'\n')
        target.flush()
        os.fsync(target.fileno())


if __name__ == '__main__':
    import argparse

    parser = argparse.ArgumentParser(description='Record a completed and validated isolated guest restore.')
    parser.add_argument('--record-tested-restore', nargs=2, metavar=('TYPE','ID'), required=True)
    args = parser.parse_args()
    record_restore_test(*args.record_tested_restore)
