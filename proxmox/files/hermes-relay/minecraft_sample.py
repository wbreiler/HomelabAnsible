"""Run inside the configured game guest. Output fixed fields, never player names or chat."""
import json
from pathlib import Path
import re
import subprocess
import time

root = Path('/opt/minecraft')
try:
    running = (root / '.running_version').read_text().strip()
except FileNotFoundError:
    running = ''
unit = 'minecraft@atm10.service'
state = subprocess.run(['systemctl', 'is-active', unit], capture_output=True, text=True).stdout.strip()
events = []
pattern = 'joined the game|logged in with entity|lost connection|disconnecting|mismatched mod|incompatible mod'
logs = subprocess.run(['journalctl', '--unit', unit, '--since=-30min', '--grep', pattern,
                       '--case-sensitive=no', '--lines=32', '--output=json', '--no-pager'],
                      capture_output=True, text=True, timeout=5)
if logs.returncode not in (0, 1):
    raise RuntimeError('Game journal unavailable')
for line in logs.stdout.splitlines():
    row = json.loads(line)
    msg = row.get('MESSAGE', '')
    if not isinstance(msg, str) or re.search(r'<[^>]+> |\[CHAT\]', msg):
        continue
    if re.search(r'mismatched mod|incompatible mod', msg, re.I):
        label = 'mod mismatch'
    elif re.search(r'lost connection|disconnecting', msg, re.I):
        label = 'disconnect'
    elif re.search(r'joined the game|logged in with entity', msg):
        label = 'login'
    else:
        continue
    events.append([int(row['__REALTIME_TIMESTAMP']) // 1000000, label])
print(json.dumps(dict(time=int(time.time()), state=state, file_id=running if running.isdecimal() else '',
                      events=events)))
