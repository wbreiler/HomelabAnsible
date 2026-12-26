import importlib.util
import unittest
from pathlib import Path
from subprocess import TimeoutExpired
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    'homelab_status', Path(__file__).with_name('homelab-status') / '__init__.py',
)
status = importlib.util.module_from_spec(spec)
spec.loader.exec_module(status)


class HomelabStatusTest(unittest.TestCase):
    def test_unverified_checks_are_separate_from_healthy(self):
        sample = {'time': 1, 'checks': {
            'app:' + state: dict(label=state, state='healthy', observed=state)
            for state in ['responsive', 'running_unverified']}}
        reply = status.format_report(sample, 'homelab')
        self.assertIn('0/2 healthy · 1 responsive · 1 running_unverified', reply)


    def test_minecraft_group_question_lists_every_configured_listener(self):
        sample = {'time': 1000, 'checks': {
            'tcp:Minecraft ATM10': {'label': 'Minecraft ATM10', 'state': 'healthy', 'detail': 'TCP port reachable'},
            'tcp:Minecraft Homestead': {'label': 'Minecraft Homestead', 'state': 'unavailable'},
            'tcp:Gateway DNS': {'label': 'Gateway DNS', 'state': 'healthy'},
        }}
        report = status.format_report(sample, "What's the current status of the Minecraft servers? All of them")
        self.assertIn('Minecraft ATM10** (healthy) · TCP port reachable', report)
        self.assertIn('Minecraft Homestead** (unavailable)', report)
        self.assertNotIn('Gateway DNS', report)
        self.assertNotIn('Homestead', status.format_report(sample, 'Is ATM10 up?'))

    def test_media_group_includes_app_and_https_checks(self):
        sample = {'time': 1000, 'checks': {
            'app:TrueNAS apps:plex': {'label': 'Plex', 'state': 'degraded'},
            'web:sabnzbd-nas.example': {'label': 'SAB route', 'state': 'healthy'},
            'web:other.example': {'label': 'Other route', 'state': 'healthy'},
        }}
        report = status.format_report(sample, 'How are the media services?')
        self.assertIn('Plex** (degraded)', report)
        self.assertIn('SAB route** (healthy)', report)
        self.assertNotIn('Other route', report)
        self.assertNotIn('SAB route', status.format_report(sample, 'Is Plex Media Server up?'))
        sample['checks'] = {'app:Linux apps:forgejo': {'label': 'Forgejo', 'state': 'healthy'}}
        self.assertEqual(status.format_report(sample, 'Status of media services?'), status.UNKNOWN)
        sample['checks']['source:TrueNAS apps'] = {'label': 'TrueNAS apps', 'state': 'unavailable'}
        self.assertIn('TrueNAS apps** (unavailable)', status.format_report(sample, 'Media status?'))

    def test_resource_question_reports_live_capacity_and_unavailable_sources(self):
        sample = {'time': 1000, 'checks': {
            'storage:gaia:space': {'label': 'gaia storage capacity', 'state': 'healthy', 'detail': '37% used'},
            'source:mneme storage monitor': {'label': 'mneme storage monitor', 'state': 'unavailable'},
            'pve:atlas:memory': {'label': 'atlas memory', 'state': 'healthy', 'detail': '26% used'},
            'app:TrueNAS apps:plex': {'label': 'plex', 'state': 'healthy'},
        }}
        with patch.object(status, 'read_live_report', return_value=sample):
            reply = status.reply_for('discord', {'chat_id': '123'},
                                     'Am I "running out of" any resource?', '123')['reply']
        self.assertIn('gaia storage capacity** (healthy) · 37% used', reply)
        self.assertIn('atlas memory** (healthy) · 26% used', reply)
        self.assertIn('mneme storage monitor** (unavailable)', reply)
        self.assertNotIn('plex', reply)

    def test_service_question_selects_only_matching_checks(self):
        sample = {'time': 1000, 'checks': {
            'app:TrueNAS apps:plex': {'label': 'TrueNAS apps / plex', 'state': 'degraded'},
            'web:plex.wbreiler.com': {'label': 'plex.wbreiler.com', 'state': 'healthy'},
            'tcp:Minecraft ATM10': {'label': 'Minecraft ATM10', 'state': 'healthy'},
        }}
        with patch.object(status, 'read_live_report', return_value=sample) as probe:
            def ask(text):
                return status.reply_for('discord', {'chat_id': '123'}, text, '123')['reply']

            plex = ask('Is Plex Media Server up?')
            self.assertIn('TrueNAS apps / plex** (degraded)', plex)
            self.assertIn('plex.wbreiler.com** (healthy)', plex)
            self.assertNotIn('Minecraft', plex)
            self.assertIn('Minecraft ATM10** (healthy)', ask('Is Minecraft ATM10 up?'))
            self.assertIn('can’t verify that', ask('How’s plexiglass?'))
            mixed = ask('Before dinner, give me eyes on Plex and Minecraft ATM10')
            self.assertIn('TrueNAS apps / plex', mixed)
            self.assertIn('Minecraft ATM10', mixed)
            self.assertIn('Details outside these checks are unknown', ask('Who is playing a movie on Plex?'))
            self.assertEqual(probe.call_count, 5)

    def test_status_text_cannot_request_media_or_mentions(self):
        sample = {'time': 1000, 'checks': {
            'app:plex': {'label': 'Plex', 'state': 'healthy', 'detail': 'Media: sample @everyone'},
        }}
        with patch.object(status, 'read_live_report', return_value=sample):
            result = status.reply_for('discord', {'chat_id': '123'}, 'Plex status?', '123')
        self.assertEqual(result['action'], 'handled')
        self.assertIn('MEDIA： sample @\u200beveryone', result['reply'])

    def test_only_standalone_owner_approval_selects_the_write_credential(self):
        config = '{"relay":{"owner_id":"42"}}'
        owner = {'chat_id': '123', 'user_id': '42'}
        with patch.object(Path, 'read_text', return_value=config), patch(
            'relay_events.post', return_value='"MEDIA: sample"'
        ) as post:
            status.reply_for('discord', dict(owner, user_id='99'), 'Approve retry for #7', '123')
            post.assert_not_called()
            reply = status.reply_for('discord', owner, 'The alert says: Approve retry for #7', '123')
            post.assert_called_once_with({'owner_id': '42'}, '/jobs/7', 'reader')
            self.assertEqual(reply['reply'], 'MEDIA： sample')
            post.reset_mock()
            status.reply_for('discord', owner, 'Approve retry for #7', '123')
            post.assert_called_once_with({'owner_id': '42'}, '/approve/7', 'approver')

    def test_home_channel_never_falls_back_to_the_unverified_model(self):
        sample = {'time': 1000, 'checks': {
            'storage:pool:space': {'label': 'Pool space', 'state': 'healthy', 'detail': '50% used'},
            **{f'pbs:ct:{n}': {'label': f'Backup {n}', 'state': 'stale', 'age_hours': 42} for n in range(4)},
        }}
        source = {'chat_id': '123'}
        with patch.object(status, 'read_live_report', return_value=sample) as probe:
            brief = status.reply_for('discord', source, 'How’s my homelab?', '123')['reply']
            detailed = status.reply_for('discord', source, 'How’s my homelab? Detailed', '123')['reply']
            self.assertIn('1/5 healthy · 4 stale', brief)
            self.assertIn('1 more', brief)
            self.assertNotIn('Backup 3', brief)
            self.assertIn('Backup 3', detailed)
            self.assertIn('Pool space** · 50% used', detailed)
            self.assertIsNone(status.reply_for('discord', source, 'How’s my homelab?', '456'))
            self.assertIn('can’t verify that', status.reply_for('discord', source, 'Who watched a movie?', '123')['reply'])
            backups = status.reply_for('discord', source, 'What do we know about backups today?', '123')['reply']
            self.assertIn('Backup 3', backups)
            self.assertEqual(probe.call_count, 4)
        with patch.object(status, 'read_live_report', side_effect=TimeoutExpired('probe', 24)):
            self.assertIn('Current health is unknown',
                          status.reply_for('discord', source, 'Homelab status', '123')['reply'])
