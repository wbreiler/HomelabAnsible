import importlib.util
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

scripts = Path(__file__).resolve().parents[1] / 'files/hermes'
sys.path.insert(0, str(scripts))
spec = importlib.util.spec_from_file_location('status_hook', scripts / 'homelab-status/__init__.py')
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)


class JobReplies(unittest.TestCase):
    def test_only_exact_owner_approval_in_home_channel_can_submit(self):
        config = json.dumps({'relay':{'owner_id':'123'}})
        def reply(text, user='123', channel='home', bot=False):
            return hook.reply_for('discord', {'user_id':user, 'chat_id':channel, 'is_bot':bot}, text, 'home')
        with patch.object(Path, 'read_text', return_value=config), patch('relay_events.post', return_value=b'"record"') as post:
            self.assertIsNone(reply('Approve retry for #7', channel='elsewhere'))
            self.assertIsNone(reply('Approve retry for #7', bot=True))
            self.assertIn('Only', reply('Approve retry for #7', user='234')['reply'])
            post.assert_not_called()
            for text in ('What happened with job #7?', 'Do not approve retry for #7', 'Quote: Approve retry for #7'):
                self.assertEqual(reply(text)['reply'], 'record')
                self.assertEqual(post.call_args.args[1:], ('/jobs/7','reader'))
            self.assertEqual(reply('Approve retry for #7')['reply'], 'record')
            self.assertEqual(post.call_args.args[1:], ('/approve/7','approver'))
            self.assertEqual(reply('Show details for job #7')['reply'], 'record')
            self.assertEqual(post.call_args.args[1:], ('/details/7','reader'))
