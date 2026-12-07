"""Reply to a homelab status request with the most recent scheduled sample."""

import json
import re
import time
from collections import Counter
from pathlib import Path

STATUS = Path('/opt/data/pbs-monitor/status.json')
MAX_AGE = 15 * 60
PROMPT = re.compile(
    r"(?:how(?:['’]s| is) (?:my |the )?homelab|(?:my |the )?homelab status)"
    r"[?!.]*(?:[\s,;:.–—-]+(concise|brief|detailed|full)(?: (?:status )?report)?)?[?!.]*",
    re.IGNORECASE,
)
GROUPS = {
    'pve': 'Proxmox', 'storage': 'Storage', 'pbs': 'Backups',
    'app': 'Apps', 'web': 'HTTPS', 'dns': 'DNS', 'tcp': 'Network', 'source': 'Data sources',
}


def format_report(sample, detailed, now):
    checks = sample['checks']
    if not checks:
        raise ValueError('Empty status sample')
    stamp = sample['time']
    age = now - stamp
    if age > MAX_AGE or age < 0:
        return f'**Homelab status is stale.** Last sample <t:{stamp}:R>. Current health is unknown.'

    healthy = sum(row['state'] == 'healthy' for row in checks.values())
    issues = sorted(
        (row for row in checks.values() if row['state'] != 'healthy'),
        key=lambda row: (row['state'] != 'unavailable', row['label'].casefold()),
    )
    summary = f'{healthy}/{len(checks)} healthy'
    if issues:
        counts = Counter(row['state'] for row in issues)
        summary += ''.join(f' · {count} {state}' for state, count in sorted(counts.items()))
    lines = [f'**Homelab status** · {summary} · checked <t:{stamp}:R>']

    if detailed:
        groups = {group: Counter() for group in GROUPS}
        for key, row in checks.items():
            groups[key.split(':', 1)[0]][row['state']] += 1
        lines.append(' '.join(f'**{label}** {groups[key]["healthy"]}/{sum(groups[key].values())} healthy.'
                              for key, label in GROUPS.items() if groups[key]))
        for key, row in checks.items():
            if key.startswith(('pve:', 'storage:')) and row['state'] == 'healthy' and row.get('detail'):
                lines.append(f'- **{row["label"]}** · {row["detail"]}')

    for row in issues if detailed else issues[:3]:
        detail = row.get('detail')
        if 'age_hours' in row:
            age_hours = row['age_hours']
            detail = 'No usable snapshot' if age_hours is None else f'Latest snapshot {age_hours:.1f} hours old'
        lines.append(f'- **{row["label"]}** ({row["state"]})' + (f' · {detail}' if detail else ''))
    if not detailed and len(issues) > 3:
        lines.append(f'{len(issues) - 3} more. Ask **Homelab status detailed** to see them.')
    return '\n'.join(lines)


def reply_for(platform, source, text, channel):
    if platform != 'discord' or not channel or source.get('chat_id') != channel or source.get('is_bot'):
        return None
    match = PROMPT.fullmatch(' '.join(text.split()))
    if not match:
        return None
    try:
        sample = json.loads(STATUS.read_text())
        reply = format_report(sample, (match[1] or '').lower() in {'detailed', 'full'}, time.time())
    except (OSError, ValueError, KeyError, TypeError):
        reply = '**Homelab status is unavailable.** The monitor has no readable sample.'
    return {'action': 'handled', 'reply': reply}


def register(ctx):
    from hermes_cli.config import load_env

    channel = load_env().get('DISCORD_HOME_CHANNEL', '').strip()

    def on_message(platform, source, text, **_):
        return reply_for(platform, source, text, channel)

    ctx.register_hook('post_gateway_admission', on_message)
