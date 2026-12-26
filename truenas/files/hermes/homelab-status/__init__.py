"""Reply to lab and service status requests with fresh checks."""

import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

MONITOR = '/opt/data/scripts/pbs_monitor.py'
RESOURCE_PROMPT = re.compile(
    r"\b(?:running (?:low on|out of)|resources?|headroom|capacity|"
    r"(?:disk|storage) (?:space|capacity)|(?:memory|cpu) (?:usage|pressure)|"
    r"(?:free|available) (?:disk|storage|memory|ram)|(?:disk|storage|memory|ram) (?:free|available))\b",
    re.IGNORECASE,
)
GROUPS = {
    'pve': 'Proxmox', 'storage': 'Storage', 'pbs': 'Backups',
    'app': 'Apps', 'web': 'HTTPS', 'dns': 'DNS', 'tcp': 'Network', 'source': 'Data sources',
}
TOPICS = {
    'pve': {'cpu', 'ram', 'memory', 'proxmox', 'pve', 'cluster', 'containers', 'lxcs'},
    'storage': {'storage', 'disk', 'disks', 'pool', 'pools', 'zfs', 'datastore'},
    'pbs': {'backup', 'backups', 'snapshots', 'pbs'},
    'app': {'apps', 'applications', 'services'},
    'web': {'https', 'certificates', 'tls'},
    'dns': {'dns'},
    'tcp': {'network', 'connectivity', 'listeners'},
}
SOURCE_TOPICS = {
    'Proxmox cluster API': 'pve', 'PBS snapshot API': 'pbs', 'Local DNS': 'dns',
    'mneme storage monitor': 'storage', 'gaia storage monitor': 'storage',
    'Linux apps': 'app', 'TrueNAS apps': 'app',
}
UNKNOWN = 'I can’t verify that from the live checks. I can check homelab health, monitored services, backups, and resource headroom.'


def words(text):
    return ' '.join(re.findall(r'[a-z0-9]+', text.casefold()))


MEDIA_SERVICES = {
    'plex', 'prowlarr', 'seerr', 'sonarr', 'radarr', 'jellyfin', 'tdarr',
    'threadfin', 'fastchannels', 'deluge', 'sabnzbd', 'cobalt', 'pinchflat', 'spotdl',
}


def service_checks(checks, question):
    question = f' {words(question)} '
    minecraft = []
    media = []
    minecraft_names = {words(key.removeprefix('tcp:Minecraft '))
                       for key in checks if key.startswith('tcp:Minecraft ')}
    matches = {}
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
        elif kind == 'tcp' and target.startswith('Minecraft '):
            minecraft.append(key)
            aliases.add(target.removeprefix('Minecraft '))
        if kind in {'web', 'app'}:
            names = {a.removesuffix('-nas').removesuffix('-nash') for a in aliases}
            if names & MEDIA_SERVICES:
                media.append(key)
            if 'bluemap' in names or minecraft_names.intersection(map(words, names)):
                minecraft.append(key)
        for alias in tuple(aliases):
            aliases.add(alias.removesuffix('-nash').removesuffix('-nas'))
        if any(clean and f' {clean} ' in question for clean in map(words, aliases)):
            matches[key] = row
    if ' minecraft ' in question and (' all ' in question or not matches.keys() & set(minecraft)):
        matches.update((key, checks[key]) for key in minecraft)
    if ' media ' in question and (' all ' in question or not matches.keys() & set(media)):
        matches.update((key, checks[key]) for key in media)
        for key in ('source:Linux apps', 'source:TrueNAS apps'):
            if key in checks and checks[key]['state'] == 'unavailable':
                matches[key] = checks[key]
    return matches.values()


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


def format_report(sample, question):
    checks = {key: dict(row, state=row.get('observed', row['state']))
              for key, row in sample['checks'].items()}
    if not checks:
        raise ValueError('Empty status sample')
    stamp = sample['time']
    terms = set(words(question).split())
    detailed = bool(terms & {'detailed', 'detail', 'details', 'full', 'thorough', 'everything'})
    scope = 'I can verify the checks shown here. Details outside these checks are unknown.'
    matches = list(service_checks(checks, question))
    if matches:
        return '\n'.join([f'**Service status** · checked <t:{stamp}:R>',
                          *(check_line(row) for row in matches), scope])

    if terms & {'minecraft', 'media'}:
        return UNKNOWN

    if RESOURCE_PROMPT.search(question):
        rows = [row for key, row in checks.items()
                if (key.startswith('pve:') and key.endswith((':cpu', ':memory')))
                or (key.startswith('storage:') and key.endswith(':space'))
                or (row['state'] == 'unavailable' and key in {
                    'source:Proxmox cluster API', 'source:mneme storage monitor', 'source:gaia storage monitor',
                })]
        headline = f'**Resource headroom** · checked <t:{stamp}:R>'
        return '\n'.join([headline, *(check_line(row) for row in rows),
                          'Scope: Proxmox CPU and RAM, PBS datastore, and Erebus data pool.', scope])

    topics = {kind for kind, keywords in TOPICS.items() if keywords & terms}
    if topics:
        matches = [row for key, row in checks.items() if key.partition(':')[0] in topics
                   or (key.startswith('source:') and row['state'] == 'unavailable'
                       and SOURCE_TOPICS.get(row['label']) in topics)]
        if not matches:
            return UNKNOWN
        matches.sort(key=lambda row: row['state'] == 'healthy')
        visible = matches if detailed else matches[:8]
        remaining = f'{len(matches) - len(visible)} more. Ask for full detail.' if len(visible) < len(matches) else ''
        return '\n'.join(filter(None, [f'**Related live checks** · checked <t:{stamp}:R>',
                                      *(check_line(row) for row in visible), remaining, scope]))

    if not (terms & {'homelab', 'lab', 'overall', 'everything', 'anything'}
            or re.search(r'\bwhat(?:[’\']s| is) (?:broken|down|unhealthy)\b', question, re.IGNORECASE)):
        return UNKNOWN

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
    return '\n'.join([*lines, scope])


def job_reply(text, source):
    approval = re.fullmatch(r'approve retry for #([1-9][0-9]{0,15})', text.strip(), re.I)
    lookup = re.search(r'(?:\bjob\s*#?\s*|#)([1-9][0-9]{0,15})\b', text, re.I)
    if not lookup:
        return None
    config = json.loads(Path('/opt/data/pbs-monitor/config.json').read_text())['relay']
    if approval and (not config.get('owner_id') or str(source.get('user_id')) != config['owner_id']):
        return 'Only the configured Discord owner can approve a backup retry.'
    from relay_events import post

    action = 'approve' if approval else 'jobs'
    if not approval and re.search(r'\b(details?|detailed|metadata|full)\b', text, re.I):
        action = 'details'
    credential = 'approver' if approval else 'reader'
    return json.loads(post(config, f'/{action}/{lookup[1]}', credential))


def reply_for(platform, source, text, channel):
    if platform != 'discord' or not channel or source.get('chat_id') != channel or source.get('is_bot'):
        return None
    if not text.strip():
        return None
    try:
        from on_demand import diagnose, intent
        from relay_events import safe_message

        kind = intent(text)
        if kind:
            config = json.loads(Path('/opt/data/pbs-monitor/config.json').read_text())
            reply = diagnose(kind, text, config)
        else:
            reply = job_reply(text, source) or format_report(read_live_report(), ' '.join(text.split()))
            reply = safe_message(reply.replace('@', '@\u200b'))
    except subprocess.TimeoutExpired:
        reply = '**Live check timed out.** Current health is unknown.'
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError):
        reply = 'The lookup failed. Check the relay before retrying.' if '#' in text else '**Live check failed.** Current health is unknown.'
    return {'action': 'handled', 'reply': reply}


def register(ctx):
    from hermes_cli.config import load_env

    sys.path.insert(0, '/opt/data/scripts')
    channel = load_env().get('DISCORD_HOME_CHANNEL', '').strip()

    def on_message(platform, source, text, **_):
        return reply_for(platform, source, text, channel)

    ctx.register_hook('post_gateway_admission', on_message)
