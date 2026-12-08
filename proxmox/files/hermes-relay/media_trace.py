"""Trace a Seerr request through fixed private application APIs. Return operational fields only."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import hmac
from http.cookiejar import CookieJar
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import build_opener, HTTPCookieProcessor, HTTPRedirectHandler, Request


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def read(req, opener=None):
    with (opener or build_opener(NoRedirect())).open(req, timeout=3) as response:
        data = response.read(1_000_001)
    if len(data) > 1_000_000:
        raise ValueError('response too large')
    return json.loads(data)


def get(cfg, service, path, **params):
    app = cfg[service]
    req = Request(app['url'] + path + ('?' + urlencode(params) if params else ''),
                  headers={'X-Api-Key': app['key']})
    return read(req)


def category(record):
    messages = ' '.join(str(m.get('messages', [])) for m in record.get('statusMessages', []))
    for pattern, reason in [('permission|access.*denied','permission error'), ('disk space|no space','disk full'),
                            ('does not exist|not accessible|cannot find','download path inaccessible'),
                            ('manual import|eligible for import|import failed','import needs review')]:
        if re.search(pattern, messages, re.I):
            return reason
    return None


def client_state(cfg, row):
    identity = row.get('downloadId','')
    client = str(row.get('downloadClient','')).lower()
    if not identity:
        return 'Downloader has no matching job ID.'
    if 'sab' in client:
        app = cfg['sabnzbd']
        for mode in ('queue','history'):
            params = urlencode(dict(mode=mode, output='json', apikey=app['key'], limit=100))
            data = read(Request(app['url']+'/api?'+params))[mode]
            for slot in data['slots']:
                if str(slot.get('nzo_id','')).lower() == identity.lower():
                    return 'SABnzbd: '+str(slot.get('status') or data.get('status') or mode)[:40]+'.'
        return 'SABnzbd job absent from the latest 100 queue and history entries.'
    if 'deluge' in client and re.fullmatch('[0-9a-fA-F]{40}', identity):
        app = cfg['deluge']
        opener = build_opener(NoRedirect(), HTTPCookieProcessor(CookieJar()))
        def rpc(method, params):
            res = read(Request(app['url'], data=json.dumps(dict(method=method,params=params,id=1)).encode(),
                               headers={'Content-Type':'application/json'}), opener)
            if res.get('error'):
                raise ValueError('Deluge read failed')
            return res['result']
        if rpc('auth.login',[app['password']]) is not True:
            raise ValueError('Deluge session unavailable')
        state = rpc('core.get_torrent_status',[identity.lower(),['state','progress']])
        return f"Deluge: {state['state']}, {state['progress']:.0f}%."
    return 'Downloader state unavailable for this job.'


def trace(cfg, number):
    if number is None:
        rows = get(cfg,'seerr','/request',take=5,skip=0,sort='added')['results']
        recent = ', '.join('#'+str(int(r['id'])) for r in rows)
        def queue(service):
            try:
                data = get(cfg,service,'/api/v3/queue',page=1,pageSize=15)
                problems = [category(r) or r.get('trackedDownloadStatus') for r in data['records']
                            if r.get('trackedDownloadStatus') in ('warning','error') or category(r)]
                return f"{service.title()}: {data['totalRecords']} queued" + (f" · {problems[0]}" if problems else '')
            except (OSError, ValueError, KeyError, TypeError):
                return service.title()+': queue unavailable'
        with ThreadPoolExecutor(max_workers=2) as pool:
            totals = list(pool.map(queue, ('sonarr','radarr')))
        return '\n'.join([*totals, 'Recent Seerr requests: '+(recent or 'none')+'.',
                          'Ask “Trace download request #N” for one request.'])
    try:
        request = get(cfg,'seerr','/request/'+str(number))
    except HTTPError as error:
        if error.code == 404:
            return f'Seerr has no request #{number}.'
        raise
    status = {1:'pending approval',2:'approved',3:'declined',4:'failed',5:'completed'}.get(request['status'],'unknown')
    lines = [f"Seerr #{number} · {request['type']} · {status}"]
    if request['status'] in (1,3):
        return '\n'.join(lines)
    media = request['media']
    service = 'radarr' if request['type']=='movie' else 'sonarr'
    id_key = 'movieId' if service=='radarr' else 'seriesId'
    external = 'tmdbId' if service=='radarr' else 'tvdbId'
    app_id = media.get('externalServiceId4k' if request.get('is4k') else 'externalServiceId')
    if not app_id or not media.get(external):
        return '\n'.join(lines+[f'Seerr has no confirmed {service.title()} library link.'])
    resource = 'movie' if service=='radarr' else 'series'
    try:
        entry = get(cfg, service, f'/api/v3/{resource}/{int(app_id)}')
    except HTTPError as error:
        return '\n'.join(lines+[f'{service.title()} library lookup returned HTTP {error.code}.'])
    except (OSError,ValueError):
        return '\n'.join(lines+[f'{service.title()} library lookup unavailable.'])
    if entry.get(external) != media[external]:
        return '\n'.join(lines+['The library identifier differs. This request cannot be traced reliably.'])
    params = {id_key:app_id}
    queue = get(cfg,service,'/api/v3/queue/details',**params)
    # Multi-season requests can have several simultaneous downloads.
    seasons = {s['seasonNumber'] for s in request.get('seasons',[]) if 'seasonNumber' in s}
    if service=='sonarr' and seasons:
        queue = [r for r in queue if r.get('seasonNumber') in seasons or r.get('seasonNumber') is None]
    if queue:
        row = next((r for r in queue if category(r) or r.get('trackedDownloadStatus') in ('warning','error')),queue[0])
        stage = row.get('trackedDownloadState') or row.get('status') or 'unknown'
        lines.append(f"{service.title()}: {len(queue)} matching queue entries · {category(row) or stage}.")
        try:
            lines.append(client_state(cfg,row))
        except (OSError,ValueError,TypeError,KeyError):
            lines.append('Linked downloader did not return a usable job status.')
    else:
        history = get(cfg,service,'/api/v3/history/'+resource,**params)
        history = sorted(history,key=lambda r:r.get('date',''),reverse=True)
        # A previous grab or import of this title can predate the request.
        created = datetime.fromisoformat(request['createdAt'].replace('Z','+00:00'))
        recent = [r for r in history if r.get('date')
                  and datetime.fromisoformat(r['date'].replace('Z','+00:00')) >= created]
        event = recent[0] if recent else None
        lines.append(service.title()+': no current queue entry.')
        if event:
            lines.append(f"Latest title history: {event['eventType']} ({event['date'][:16]} UTC).")
            if event.get('eventType') in ('grabbed','downloadFailed') and event.get('downloadId'):
                try:
                    lines.append(client_state(cfg,dict(event,downloadClient=event.get('data',{}).get('downloadClientName',''))))
                except (OSError,ValueError,TypeError,KeyError):
                    lines.append('Downloader history unavailable.')
        else:
            lines.append('No later grab or import in the returned history.')
    return '\n'.join(lines)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        route = re.fullmatch(r'/diagnostics/download(?:/([1-9][0-9]{0,8}))?', self.path)
        if not route or not hmac.compare_digest(self.headers.get('Authorization','').encode(),
                                                ('Bearer '+self.server.cfg['reader']).encode()):
            self.send_error(403)
            return
        try:
            reply = trace(self.server.cfg, int(route[1]) if route[1] else None)
        except (OSError, ValueError, KeyError, TypeError):
            reply = 'Media trace unavailable. A configured service could not supply its record.'
        body = json.dumps(reply).encode()
        self.send_response(200)
        self.send_header('Content-Type','application/json')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__=='__main__':
    server = ThreadingHTTPServer(('127.0.0.1',19444),Handler)
    server.cfg = json.loads(Path(os.environ['CREDENTIALS_DIRECTORY'],'settings').read_text())
    server.serve_forever()
