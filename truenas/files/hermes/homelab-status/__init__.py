"""Reply to lab and service status requests with fresh checks."""

import json
import re
import subprocess
import sys
from collections import Counter

MONITOR = '/opt/data/scripts/pbs_monitor.py'
PROMPT = re.compile(
    r"(?:how(?:['’]s| is) (?:my |the )?homelab|(?:my |the )?homelab status)"
    r"[?!.]*(?:[\s,;:.–—-]+(concise|brief|detailed|full)(?: (?:status )?report)?)?[?!.]*",
    re.IGNORECASE,
)
SERVICE_PROMPT = re.compile(
    r"(?:(?:how(?:['’]s| is)|what(?:['’]s| is) (?:up|going on) with|status (?:of|for)|check) (?P<ask>.+?)(?: doing)?"
    r"|is (?P<up>.+?) (?:up|running|healthy|down|working)|(?P<status>.+?) status)[?!.]*",
    re.IGNORECASE,
)
RESOURCE_PROMPT = re.compile(
    r"\b(?:running (?:low on|out of)|resource (?:usage|headroom|pressure|status)|"
    r"(?:disk|storage) (?:space|capacity)|(?:memory|cpu) (?:usage|pressure)|"
    r"(?:free|available) (?:disk|storage|memory|ram)|(?:disk|storage|memory|ram) (?:free|available))\b",
    re.IGNORECASE,
)
GROUPS = {
    'pve': 'Proxmox', 'storage': 'Storage', 'pbs': 'Backups',
    'app': 'Apps', 'web': 'HTTPS', 'dns': 'DNS', 'tcp': 'Network', 'source': 'Data sources',
}


def service_checks(checks, name):
    name = re.sub(r'[^a-z0-9]+', '', name.casefold())
    if name == 'plexmediaserver':
        name = 'plex'
    for key, row in checks.items():
        kind, _, target = key.partition(':')
        aliases = {row['label']}
        if kind == 'app':
            aliases.add(target.rsplit(':', 1)[-1])
        elif kind == 'web':
            aliases.update((target, target.split('.', 1)[0]))
        elif kind in {'pve', 'storage'}:
            subject, separator, metric = target.partition(':')
            if separator:
                aliases.add(metric if subject == 'node' else subject)
        for alias in tuple(aliases):
            aliases.add(alias.removesuffix('-nash').removesuffix('-nas'))
        if name and any(re.sub(r'[^a-z0-9]+', '', alias.casefold()) == name for alias in aliases):
            yield row


def check_line(row):
    detail = row.get('detail')
    if 'age_hours' in row:
        age_hours = row['age_hours']
        detail = 'No usable snapshot' if age_hours is None else f'Latest snapshot {age_hours:.1f} hours old'
    return f'- **{row["label"]}** ({row["state"]})' + (f' · {detail}' if detail else '')


def read_live_report():
    # Return an explicit timeout before Hermes abandons the hook at 30 seconds.
    return json.loads(subprocess.check_output(
        [sys.executable, MONITOR, '--live-report'], timeout=24, stderr=subprocess.DEVNULL,
    ))


def format_report(sample, detailed, service=None, resources=False):
    checks = sample['checks']
    if not checks:
        raise ValueError('Empty status sample')
    stamp = sample['time']
    if resources:
        rows = [row for key, row in checks.items()
                if (key.startswith('pve:') and key.endswith((':cpu', ':memory')))
                or (key.startswith('storage:') and key.endswith(':space'))
                or (row['state'] == 'unavailable' and key in {
                    'source:Proxmox cluster API', 'source:mneme storage monitor', 'source:gaia storage monitor',
                })]
        headline = f'**Resource headroom** · checked <t:{stamp}:R>'
        scope = 'Scope: Proxmox CPU and RAM, PBS datastore, and Erebus data pool.'
        return '\n'.join([headline, *(check_line(row) for row in rows), scope])
    if service:
        matches = list(service_checks(checks, service))
        if not matches:
            return 'The live check returned no result for that name. Try the service name from the homelab report.'
        return '\n'.join([f'**Service status** · checked <t:{stamp}:R>', *(check_line(row) for row in matches)])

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

    lines.extend(check_line(row) for row in (issues if detailed else issues[:3]))
    if not detailed and len(issues) > 3:
        lines.append(f'{len(issues) - 3} more. Ask **Homelab status detailed** to see them.')
    return '\n'.join(lines)


def reply_for(platform, source, text, channel):
    if platform != 'discord' or not channel or source.get('chat_id') != channel or source.get('is_bot'):
        return None
    prompt = ' '.join(text.split())
    match = PROMPT.fullmatch(prompt)
    resources = RESOURCE_PROMPT.search(prompt) is not None
    service_match = SERVICE_PROMPT.fullmatch(prompt) if not (match or resources) else None
    if not (match or service_match or resources):
        return None
    service = next(filter(None, service_match.groups())) if service_match else None
    try:
        sample = read_live_report()
        detailed = bool(match and (match[1] or '').lower() in {'detailed', 'full'})
        reply = format_report(sample, detailed, service, resources)
    except subprocess.TimeoutExpired:
        reply = '**Live check timed out.** Current health is unknown.'
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError):
        reply = '**Live check failed.** Current health is unknown.'
    return {'action': 'handled', 'reply': reply}


def register(ctx):
    from hermes_cli.config import load_env

    channel = load_env().get('DISCORD_HOME_CHANNEL', '').strip()

    def on_message(platform, source, text, **_):
        return reply_for(platform, source, text, channel)

    ctx.register_hook('post_gateway_admission', on_message)
