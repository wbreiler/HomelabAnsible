"""Exercise restore selection without exposing any real guest command."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

import yaml


class Restore(unittest.TestCase):
    def test_selection(self):
        source = Path(__file__).parents[1] / 'roles/pbs_restore/tasks/restore_container.yml'
        vm = 'pbs:backup/vm/100/2025-01-01T00:00:00Z'
        ct = 'pbs:backup/ct/100/2026-01-01T00:00:00Z'
        guest = dict(vmid=100, type='lxc', status='stopped', node='local')
        for targets, force, expected in [
            ([dict(guest, vmid=1000)], False, 'restore'),
            ([guest], False, 'refuse'),
            ([guest], True, 'overwrite'),
            ([dict(guest, status='running')], True, 'refuse'),
            ([dict(guest, type='qemu')], True, 'refuse'),
        ]:
            with self.subTest(targets=targets, force=force), tempfile.TemporaryDirectory() as folder:
                tasks = yaml.safe_load(source.read_text())
                results = {'pbs_restore_guests': targets,
                           'pbs_restore_listing': [dict(volid=vm, ctime=1), dict(volid=ct, ctime=2)]}
                for task in tasks:
                    if 'ansible.builtin.command' not in task:
                        continue
                    command = task.pop('ansible.builtin.command')
                    if 'register' in task:
                        name = task['register']
                        task.clear()
                        task['ansible.builtin.set_fact'] = {name: {'stdout': json.dumps(results[name])}}
                    elif 'async' in task:
                        task.clear()
                        task['ansible.builtin.set_fact'] = {'actual': command['argv']}
                    else:
                        task['ansible.builtin.fail'] = {'msg': 'Unexpected automatic start'}
                argv = ['pct', 'restore', 100, ct, '--storage', 'store']
                if expected == 'overwrite':
                    argv += ['--force', '1']
                tasks.append({'ansible.builtin.assert': {'that': ['actual == expected']}})
                play = dict(hosts='localhost', connection='local', gather_facts=False, become=False,
                            vars=dict(pbs_storage_id='pbs', pbs_restore_node='local', expected=argv,
                                      pbs_restore_storage='store', restore_item=dict(vmid=100, force=force)),
                            tasks=tasks)
                fixture = Path(folder) / 'test.yml'
                fixture.write_text(yaml.safe_dump([play]))
                run = subprocess.run(['ansible-playbook', '-i', 'localhost,', str(fixture)],
                                     capture_output=True, text=True)
                if expected == 'refuse':
                    self.assertNotEqual(run.returncode, 0)
                    self.assertIn('Use an unused destination', run.stdout)
                else:
                    self.assertEqual(run.returncode, 0, run.stdout + run.stderr)


if __name__ == '__main__':
    unittest.main()
