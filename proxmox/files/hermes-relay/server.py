"""Accept private job notifications and hold them until Hermes acknowledges delivery."""
import hmac
import json
import os
import re
import sqlite3
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlsplit


def render(payload):
    lines = [payload.get('content'), payload.get('title'), payload.get('body'), payload.get('message')]
    if payload.get('diun_version'):
        lines.append(f"Diun on {payload['hostname']}: {payload['image']} ({payload['status']})\n{payload.get('digest', '')}")
    for embed in payload.get('embeds', []):
        author = embed.get('author', {}).get('name', '')
        title = (embed.get('title') or '').strip()
        description = embed.get('description') or ''
        detail_fields = embed.get('fields', [])
        fields = {field['name']: field['value'] for field in detail_fields}
        if fields.get('Type') in {'vzdump', 'sync'} and title:
            # The native title already reports the outcome. Keep unusual severity visible.
            if author:
                title = re.sub(r'^vzdump backup status \([^)]+\): backup ', 'Backup ', title)
            if fields.get('Severity', '').lower() not in {'', 'info', 'error'}:
                title += f" ({fields['Severity']})"
            elif fields.get('Severity', '').lower() == 'error' and 'fail' not in title.lower():
                title += ' (error)'
            detail_fields = [field for field in detail_fields
                             if field['name'] not in {'Type', 'Severity', 'Job ID', 'Timestamp'}]
        count = re.fullmatch(r'✅ (\d+) containers? checked', title)
        if count and description.replace('**', '') == f'{count[1]} completed':
            description = ''
        lines.extend([' · '.join(filter(None, [author, title])), description])
        lines.extend(f"{field['name']}: {field['value']}" for field in detail_fields)
    text = '\n'.join(str(value) for value in lines if value)
    if not text.strip():
        raise ValueError('empty notification')
    return text.replace('@', '@\u200b')


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # Paths contain sender credentials.

    def respond(self, code, value=None):
        body = json.dumps(value).encode() if value is not None else b''
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        path = urlsplit(self.path).path
        if path == '/next' or path.startswith('/ack/'):
            if not hmac.compare_digest(self.headers.get('Authorization', '').encode(), ('Bearer ' + keys['reader']).encode()):
                return self.respond(403)
            if path == '/next':
                row = db.execute('SELECT id, message FROM events ORDER BY id LIMIT 1').fetchone()
                return self.respond(200 if row else 204, row)
            if not path[5:].isdigit():
                return self.respond(400)
            with db:
                db.execute('DELETE FROM events WHERE id = ?', (path[5:],))
            return self.respond(204)
        if not hmac.compare_digest(path.encode(), ('/events/' + keys['writer']).encode()):
            return self.respond(403)
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 65536:
                return self.respond(413)
            message = render(json.loads(self.rfile.read(size)))
        except (AttributeError, KeyError, TypeError, ValueError):
            return self.respond(400)
        with db:
            if db.execute('SELECT count(*) FROM events').fetchone()[0] >= 5000:
                return self.respond(503)
            event = db.execute('INSERT INTO events(message) VALUES (?)', (message,)).lastrowid
        self.respond(200, {'id': str(event)})


if __name__ == '__main__':
    os.umask(0o077)
    keys = json.loads(Path(os.environ['CREDENTIALS_DIRECTORY'], 'keys').read_text())
    db = sqlite3.connect('/var/lib/hermes-relay/events.sqlite')
    db.execute('CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, message TEXT NOT NULL)')
    HTTPServer(('127.0.0.1', 19443), Handler).serve_forever()
