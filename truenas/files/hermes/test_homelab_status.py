import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pbs_monitor import save_status

spec = importlib.util.spec_from_file_location(
    'homelab_status', Path(__file__).with_name('homelab-status') / '__init__.py',
)
status = importlib.util.module_from_spec(spec)
spec.loader.exec_module(status)


class HomelabStatusTest(unittest.TestCase):
    def test_discord_replies_from_the_monitor_sample_only_in_the_home_channel(self):
        observations = [
            ('storage:pool:space', 'Pool space', {'state': 'healthy', 'detail': '50% used'}, None),
            *((f'pbs:ct:{n}', f'Backup {n}', {'state': 'stale', 'age_hours': 42}, None) for n in range(4)),
        ]
        with tempfile.TemporaryDirectory() as directory:
            sample = Path(directory) / 'status.json'
            with patch('pbs_monitor.time.time', return_value=1000):
                save_status(sample, observations)
            source = {'chat_id': '123'}
            with patch.object(status, 'STATUS', sample), patch.object(status.time, 'time', return_value=1010):
                brief = status.reply_for('discord', source, 'How’s my homelab?', '123')['reply']
                detailed = status.reply_for('discord', source, 'How’s my homelab? Detailed', '123')['reply']
                self.assertIn('1/5 healthy · 4 stale', brief)
                self.assertIn('1 more', brief)
                self.assertNotIn('Backup 3', brief)
                self.assertIn('Backup 3', detailed)
                self.assertIn('Pool space** · 50% used', detailed)
                self.assertIsNone(status.reply_for('discord', source, 'How’s my homelab?', '456'))
                self.assertIsNone(status.reply_for('discord', source, 'Restart my homelab', '123'))
            with patch.object(status, 'STATUS', sample), patch.object(status.time, 'time', return_value=2000):
                self.assertIn('Current health is unknown',
                              status.reply_for('discord', source, 'Homelab status', '123')['reply'])
