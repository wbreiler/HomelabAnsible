"""Exercise the real ACL loop locally with a harmless command."""
from pathlib import Path
import subprocess
import tempfile
import unittest

import yaml


class Users(unittest.TestCase):
    def test_acl_omits_passwords(self):
        tasks = yaml.safe_load((Path(__file__).parents[1] / 'roles/users/tasks/main.yml').read_text())
        acl = next(t for t in tasks if t['name'].startswith('Grant DatastoreAdmin'))
        self.assertTrue(acl['no_log'])
        acl['ansible.builtin.command']['argv'][0] = '/usr/bin/true'
        play = dict(hosts='localhost', gather_facts=False, become=False, connection='local',
                    vars={'users_pbs_users': [{'name': 'fixture', 'password': 'synthetic-marker'}]},
                    tasks=[acl, {'ansible.builtin.assert': {'that': [
                        "users_pbs_acl_result.results[0].item == 'fixture'",
                        "users_pbs_acl_result.results[0].cmd[-1] == 'fixture@pbs'"]}}])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'test.yml'
            path.write_text(yaml.safe_dump([play]))
            result = subprocess.run(['ansible-playbook', '-i', 'localhost,', str(path)],
                                    capture_output=True, text=True)
        self.assertNotIn('synthetic-marker', result.stdout + result.stderr)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)


if __name__ == '__main__':
    unittest.main()
