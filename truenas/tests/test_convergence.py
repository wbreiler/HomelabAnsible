"""Exercise real tags and rollback sequencing against a localhost-only midclt."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ConvergenceTests(unittest.TestCase):
    def run_domain(self, tag, check=False, **variables):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            # Keep ignored inventory and connection settings out of the fixture.
            shutil.copy(ROOT / "site.yml", path)
            for folder in ("roles", "filter_plugins"):
                (path / folder).symlink_to(ROOT / folder)
            (path / "ansible.cfg").write_text("[defaults]\n")
            midclt = path / "midclt"
            midclt.write_text("""#!/bin/sh
echo "$2" >> "$TRACE"
case "$2" in
  system.version) echo TrueNAS-27 ;;
  system.general.config|ssh.config) echo '{}' ;;
  sharing.smb.query) echo '[{"name":"sample","id":1},{"name":"sample","id":2}]' ;;
  sharing.nfs.query) echo '[]' ;;
  sharing.smb.delete) test "$3" = 1 ;;
  sharing.nfs.create) test "$3" = '{"path": "/mnt/demo"}' ;;
  interface.query) echo '[{"name":"a","mtu":1},{"name":"b","mtu":1}]' ;;
  group.query) if grep -q group.create "$TRACE"; then echo '[{"name":"staff","id":9}]'; else echo '[]'; fi ;;
  user.query) echo '[{"username":"alice","group":{"bsdgrp_group":"staff"},"groups":[9]}]' ;;
  interface.update|interface.commit|interface.checkin|system.info|group.create) ;;
  *) exit 1 ;;
esac
""")
            midclt.chmod(0o700)
            singletons = [dict(name=domain, tag=domain, query_method=method, desired={})
                          for domain, method in [('system', 'system.general.config'), ('access', 'ssh.config')]]
            values = dict(truenas_allow_changes=True, truenas_allow_management_access_changes=True,
                          truenas_singleton_configs=singletons, **variables)
            env = dict(os.environ, ANSIBLE_CONFIG=str(path / "ansible.cfg"), TRACE=str(path / 'calls'), PATH=tmp + ':' + os.environ['PATH'])
            result = subprocess.run(['ansible-playbook', '-i', 'truenas,', '-c', 'local', 'site.yml',
                                     '--tags', tag, '-e', json.dumps(values), *(['--check'] if check else [])],
                                    cwd=path, env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            return (path / 'calls').read_text().splitlines()

    def test_network(self):
        changed = dict(name='a', mtu=2)
        matched = dict(name='b', mtu=1)
        reads = ['system.version', 'interface.query']
        for interfaces in ([], [matched], [changed, matched], [matched, changed]):
            self.assertEqual(self.run_domain('network', truenas_interfaces=interfaces),
                             reads + (['interface.update', 'interface.commit', 'system.info', 'interface.checkin']
                                      if changed in interfaces else []))
        self.assertEqual(self.run_domain('network', check=True, truenas_interfaces=[changed]), reads)

    def test_domain(self):
        self.assertEqual(self.run_domain('access', check=True), ['system.version', 'ssh.config'])

    def test_shares(self):
        variables = dict(truenas_smb_shares=[dict(name='sample', state='absent')],
                         truenas_nfs_shares=[dict(path='/mnt/demo', state='present')])
        self.assertEqual(self.run_domain('shares', check=True, **variables),
                         ['system.version', 'sharing.smb.query', 'sharing.nfs.query'])
        self.assertEqual(self.run_domain('shares', truenas_allow_destructive_changes=True, **variables),
                         ['system.version', 'sharing.smb.query', 'sharing.smb.delete',
                          'sharing.nfs.query', 'sharing.nfs.create'])

    def test_identity(self):
        variables = dict(truenas_local_groups=[dict(name='staff')],
                         truenas_local_users=[dict(username='alice', group='staff', groups=['staff'])])
        self.assertEqual(self.run_domain('identity', **variables),
                         ['system.version', 'group.query', 'group.create', 'group.query', 'user.query'])
        self.assertEqual(self.run_domain('identity', check=True, **variables),
                         ['system.version', 'group.query', 'user.query'])


if __name__ == '__main__':
    unittest.main()
