import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

scripts = Path(__file__).resolve().parents[1]/'files/hermes'
sys.path.insert(0,str(scripts))
import on_demand as checks


class Diagnostics(unittest.TestCase):
    def test_phrases_select_the_right_source(self):
        for text, expected in [('Why can’t someone join ATM10?', 'minecraft'),('Could I restore ATM10 today?', 'restore'),
                               ('What changed before Plex went down?', 'plex'), ('Why is this download stuck?', 'download'),
                               ('What happened to request #7?', 'download'), ('What happened with job #7?', None),
                               ('Approve retry for #7', None), ('How are Media services?', None)]:
            self.assertEqual(checks.intent(text),expected)

    def test_recovery_never_substitutes_another_guest_or_a_verification_for_a_restore(self):
        config = dict(datastore='local',diagnostics={'offsite_store':'cloud'},
                      lab={'backups':[dict(guest_id='113',guest_type='ct',guest_name='atm10-nash')]})
        rows=[{'files':[{'filename':'index.json.blob'}],'backup-time':100,'verification':{'state':'failed'}}]
        with tempfile.TemporaryDirectory() as temp, patch.object(checks,'STATE_DIR',Path(temp)), \
                patch.object(checks,'snapshots',side_effect=[rows,rows]) as query:
            (Path(temp)/'restore-tests.jsonl').write_text(json.dumps(dict(result='passed',guest_id=123,guest_type='ct',completed_at=150)))
            report=checks.restore(config,'Could I restore ATM10 today?')
            self.assertIn('(failed)',report)
            self.assertIn('none recorded for this guest',report)
            self.assertEqual([c.kwargs['backup-id'] for c in query.call_args_list],['113','113'])

    def test_operator_can_record_only_a_configured_guest(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(checks,'STATE_DIR',Path(temp)):
            (Path(temp)/'config.json').write_text(json.dumps({'lab':{'backups':[{'guest_type':'ct','guest_id':'113'}]}}))
            with self.assertRaises(ValueError):
                checks.record_restore_test('ct','114')
            checks.record_restore_test('ct','113')
            row=json.loads((Path(temp)/'restore-tests.jsonl').read_text())
            self.assertEqual((row['guest_id'],row['result']),('113','passed'))

    def test_public_probe_failure_does_not_invent_an_outage(self):
        with patch.object(checks, 'gather', return_value={'public':None, 'guest':None, 'srv':None,'address':None}):
            text=checks.minecraft({'diagnostics':{'atm_host':'example.test'}},'join ATM10')
            self.assertIn('External Java status unavailable',text)
            self.assertIn('Recent guest version and join log unavailable',text)
