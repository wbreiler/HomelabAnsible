"""Persist compact job records and coordinate owner-approved backup retries."""
import re
import time


# Give the node one polling interval to attach its diagnosis to the first notice.
HOLD_SECONDS = 120


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS jobs(
        id INTEGER PRIMARY KEY, created INTEGER NOT NULL, summary TEXT NOT NULL, details TEXT NOT NULL,
        node TEXT, schedule TEXT, finished INTEGER, state TEXT NOT NULL,
        evidence TEXT DEFAULT '', proposal TEXT DEFAULT '', approved_at INTEGER)""")


def record(db, event, message, payload, workers):
    node = schedule = finished = None
    state = 'recorded'
    details = []
    for embed in payload.get('embeds', []):
        fields = {field['name']: field['value'] for field in embed.get('fields', [])}
        for name in ('Type', 'Severity', 'Job ID', 'Timestamp'):
            if name in fields:
                details.append(f"{name}: {fields[name]}".replace('@', '@\u200b'))
        author = embed.get('author', {}).get('name', '')
        stamp = re.fullmatch(r'<t:([0-9]{10})(?::[A-Za-z])?>', str(fields.get('Timestamp', '')))
        if (author in workers and fields.get('Type') == 'vzdump' and fields.get('Severity') == 'error'
                and re.fullmatch(r'backup-[a-zA-Z0-9-]{1,64}', str(fields.get('Job ID', ''))) and stamp):
            node, schedule, finished = author, fields['Job ID'], int(stamp[1])
            state = 'inspect'
            break
    now = int(time.time())
    db.execute('DELETE FROM jobs WHERE created < ? AND state NOT IN ("approved","running")', (now - 30*86400,))
    db.execute('INSERT INTO jobs(id,created,summary,details,node,schedule,finished,state) VALUES(?,?,?,?,?,?,?,?)',
               (event, now, message, '\n'.join(details)[:400], node, schedule, finished, state))


def describe(db, number, approve=False, detailed=False):
    row = db.execute('SELECT summary,state,evidence,proposal,finished,details,node FROM jobs WHERE id=?', (number,)).fetchone()
    if not row:
        return f'No retained record for #{number}.'
    summary, state, evidence, proposal, finished, details, node = row
    # Older records keep the operator's resolution or the worker's final outcome on the last line.
    history, _, outcome = evidence.rpartition('\n')
    resolved = state == 'closed' and (outcome.startswith('Resolved ') or outcome == 'Approved backup retry succeeded.')
    if resolved:
        if not detailed:
            return ' · '.join(filter(None, [f'#{number}', node, outcome]))
        return '\n'.join(filter(None, [f'#{number} · {outcome}', f'Original alert: {summary}', history, details]))[:1800]
    if approve and state == 'proposed':
        if not 0 <= int(time.time()) - finished <= 6 * 3600:
            return f'#{number} approval expired. Check the latest backup.'
        db.execute("UPDATE jobs SET state='approved',approved_at=? WHERE id=? AND state='proposed'",
                   (int(time.time()), number))
        state = 'approved'
    statuses = {'inspect': 'Checking the Proxmox task log.', 'approved': 'Approved. Waiting for the backup worker.',
                'running': 'Retry in progress.'}
    parts = [f'#{number} · {summary}', evidence, statuses.get(state)]
    if state == 'proposed':
        if 0 <= int(time.time()) - finished <= 6 * 3600:
            parts.append(f'{proposal} To authorize, send “Approve retry for #{number}”.')
        else:
            parts.append('The retry proposal expired.')
    elif approve and state not in {'approved','running'}:
        parts.append('No retry is available for this run.')
    if detailed:
        parts.append(details)
    return '\n'.join(filter(None, parts))[:1800]


def work(db, node):
    return db.execute("""SELECT id,schedule,finished,state,proposal,approved_at FROM jobs
        WHERE node=? AND state IN ('inspect','approved','running')
        ORDER BY CASE state WHEN 'approved' THEN 0 WHEN 'inspect' THEN 1 ELSE 2 END,id LIMIT 16""", (node,)).fetchall()


def update(db, node, report):
    number, old, state = report['id'], report['previous'], report['state']
    if state not in {'inspect': {'proposed','closed'}, 'approved': {'running','closed'},
                     'running': {'closed'}}.get(old, set()):
        raise ValueError('invalid transition')
    evidence, proposal = str(report['evidence'])[:650], str(report.get('proposal', ''))
    if len(proposal) > 250 or (state == 'proposed' and not proposal.strip()):
        raise ValueError('invalid retry proposal length')
    changed = db.execute(
        """UPDATE jobs SET state=?,
            evidence=CASE WHEN state IN ('approved','running')
                          THEN substr(evidence || char(10) || ?,1,1200) ELSE ? END,
            proposal=? WHERE id=? AND node=? AND state=?""",
        (state, evidence, evidence, proposal, number, node, old),
    ).rowcount
    if changed:
        summary = describe(db, number)
        # An older queue row may already be in a consumer's hands.
        held = old == 'inspect' and db.execute(
            'SELECT 1 FROM jobs WHERE id=? AND created > ?', (number, int(time.time())-HOLD_SECONDS)
        ).fetchone()
        if held and db.execute('UPDATE events SET message=? WHERE id=?', (summary, number)).rowcount:
            return
        if state != 'running':
            db.execute('INSERT INTO events(message) VALUES (?)', (summary,))
