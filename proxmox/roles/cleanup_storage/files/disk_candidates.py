"""Find direct ZFS disk children without a local guest or configuration reference."""
from pathlib import Path
import re
import subprocess
import sys


DISK = re.compile(r'(?:subvol|vm)-([0-9]+)-disk-[0-9]+')


def candidates(dataset, local=Path('/etc/pve/local')):
    owners, referenced = set(), set()
    for command, directory in [('pct', 'lxc'), ('qm', 'qemu-server')]:
        lines = subprocess.check_output([command, 'list'], text=True).splitlines()
        for line in lines:
            if not line.strip():
                continue
            first = line.split()[0]
            if first == 'VMID':
                continue
            if not first.isdecimal():
                raise ValueError('Unexpected guest inventory')
            owners.add(first)
        for config in (local / directory).iterdir():
            if config.suffix == '.conf':
                owners.add(config.stem)
                referenced.update(m[0] for m in DISK.finditer(config.read_text()))
    children = subprocess.check_output(
        ['zfs', 'list', '-H', '-d', '1', '-o', 'name', '-t', 'filesystem,volume', dataset], text=True)
    for path in children.splitlines():
        parent, _, name = path.rpartition('/')
        disk = DISK.fullmatch(name)
        if parent == dataset and disk and disk[1] not in owners and name not in referenced:
            yield name


def main(dataset, approved=None):
    available = set(candidates(dataset))
    if approved is None:
        for name in sorted(available):
            print(name)
    elif approved not in available:
        sys.exit('The reviewed disk is no longer an unreferenced local child')
    else:
        subprocess.run(['zfs', 'destroy', f'{dataset}/{approved}'], check=True)


if __name__ == '__main__':
    main(*sys.argv[1:])
