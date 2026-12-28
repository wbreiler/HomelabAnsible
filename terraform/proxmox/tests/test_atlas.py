"""No provider, credentials, or backup server required."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


class Atlas(unittest.TestCase):
    def test_apply_uses_only_the_reviewed_bytes(self):
        runner = Path(__file__).resolve().parents[1] / 'scripts/atlas'
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            base = root / 'artifacts/atlas-local'
            target = base / 'pbs'
            target.mkdir(parents=True)
            (base / 'endpoint').write_text('fixture\n')
            (target / 'terraform.tfstate').write_text('{}')
            (root / '.env').write_text('TF_BIN=./fake')
            fake = root / 'fake'
            fake.write_text("""#!/bin/bash
cd "${1#-chdir=}" || exit 1
case "$2" in
 plan) printf %s "$VALUE" > "${4#-out=}" ;;
 apply) cp "$4" applied ;;
 *) exit 2 ;;
esac
""")
            fake.chmod(0o700)
            (root / 'scripts').mkdir()
            backup = root / 'scripts/atlas-backup.sh'
            backup.write_text('test -d artifacts/atlas-local/.applying || exit 1\necho backup >> receipts')

            def run(*args, value='', success=True):
                result = subprocess.run(['bash', runner, 'pbs', *args], cwd=root, text=True,
                                        env=dict(os.environ, VALUE=value), capture_output=True)
                self.assertEqual(result.returncode == 0, success, result.stderr)
                return result.stdout.split()[-1] if result.stdout else None

            first = run('plan', value='first')
            second = run('plan', value='second')
            self.assertNotEqual(first, second)
            run('apply', success=False)
            run('apply', first)
            self.assertEqual((target / 'applied').read_text(), 'first')
            self.assertEqual((root / 'receipts').read_text().splitlines(), ['backup'] * 2)
            backup.write_text(f'echo changed > artifacts/atlas-local/pbs/{second}.tfplan')
            run('apply', second, success=False)
            self.assertEqual((target / 'applied').read_text(), 'first')
            (base / '.applying').mkdir()
            run('plan', success=False)

    def test_guest_storage(self):
        import runpy
        check = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'scripts/atlas_storage.py'))['check']
        servers = {('101', 'game')}
        disk = dict(datastore_id='helios')
        guest = dict(id='101', initialization=[dict(hostname='game')], disk=[disk])
        resource = dict(mode='managed', type='proxmox_virtual_environment_container',
                        address='guest', values=guest)
        plan = dict(resources=[resource])
        check(plan, servers)
        guest['initialization'][0]['hostname'] = 'router'
        with self.assertRaisesRegex(ValueError, 'erebus-shared'):
            check(plan, servers)
        disk['datastore_id'] = 'erebus-shared'
        check(plan, servers)
        resource['type'] = 'proxmox_virtual_environment_vm'
        guest['efi_disk'] = [dict(datastore_id='local-zfs')]
        with self.assertRaisesRegex(ValueError, 'efi_disk'):
            check(plan, servers)
