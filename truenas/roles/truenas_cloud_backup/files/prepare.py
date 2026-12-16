#!/usr/bin/python3
"""Prepare a media catalog, consistent SQLite copies, or TrueNAS exports."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import stat
import shutil
import subprocess
import uuid
import tarfile
import tempfile
import urllib.request

SKIP = {'lancache', 'ollama', 'standalone-tools', '_cloud-backup', '.zfs'}


def catalog_media(source, target):
    """Publish a complete filename inventory without reading media contents."""
    started = datetime.now(timezone.utc).isoformat()
    if source.is_symlink() or not source.is_dir():
        raise RuntimeError('Media source must be an accessible directory')
    if target.resolve().is_relative_to(source.resolve()):
        raise RuntimeError('Media catalog must be outside the media source')

    def fail(error):
        raise error

    files, libraries = [], {}
    for directory, directories, filenames in os.walk(source, followlinks=False, onerror=fail):
        directories[:] = sorted(d for d in directories if d != '.zfs' and not (Path(directory) / d).is_symlink())
        for filename in sorted(filenames):
            path = Path(directory) / filename
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode):
                continue
            relative = path.relative_to(source)
            library = relative.parts[0] if len(relative.parts) > 1 else '_root'
            totals = libraries.setdefault(library, {'file_count': 0, 'size_bytes': 0})
            totals['file_count'] += 1
            totals['size_bytes'] += info.st_size
            files.append({
                'library': library, 'path': relative.as_posix(), 'size_bytes': info.st_size,
                'modified_at': datetime.fromtimestamp(info.st_mtime, timezone.utc).isoformat(),
            })
    catalog = {
        'schema_version': 1, 'source': str(source), 'started_at': started,
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'file_count': len(files), 'size_bytes': sum(item['size_bytes'] for item in libraries.values()),
        'libraries': libraries, 'files': files,
    }
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=target.parent, prefix='.media-catalog-')
    try:
        with os.fdopen(fd, 'w') as output:
            json.dump(catalog, output, indent=2)
            output.write('\n')
        os.replace(temporary, target)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return len(files)


def backup_sqlite(source, destination):
    count = 0
    for directory, directories, files in os.walk(source, followlinks=False):
        directories[:] = [d for d in directories if d not in SKIP and not (Path(directory) / d).is_symlink()]
        for filename in files:
            path = Path(directory) / filename
            if path.is_symlink() or path.suffix.lower() not in {'.db', '.sqlite', '.sqlite3'}:
                continue
            with path.open('rb') as stream:
                if stream.read(16) != b'SQLite format 3\0':
                    continue
            target = destination / path.relative_to(source)
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            fd, temporary = tempfile.mkstemp(dir=target.parent, prefix='.sqlite-')
            os.close(fd)
            try:
                with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as original:
                    with closing(sqlite3.connect(temporary)) as copied:
                        original.backup(copied)
                        copied.execute('PRAGMA journal_mode=DELETE')
                        try:
                            if copied.execute('PRAGMA quick_check').fetchone() != ('ok',):
                                raise RuntimeError('SQLite backup integrity check failed')
                        except sqlite3.OperationalError as error:
                            if 'no such collation sequence' not in str(error) or not path.is_relative_to(Path('/mnt/gaia/appdata/plex/config')):
                                raise
                            # Plex's own SQLite provides its required ICU collations.
                            container_copy = '/tmp/truenas-cloud-backup-' + uuid.uuid4().hex + '.db'
                            try:
                                subprocess.run(['docker', 'cp', temporary, 'ix-plex-plex-1:' + container_copy], check=True, capture_output=True)
                                result = subprocess.run(['docker', 'exec', '--user', '0', 'ix-plex-plex-1', '/usr/lib/plexmediaserver/Plex SQLite', '-readonly', container_copy, 'PRAGMA quick_check;'], check=True, capture_output=True, text=True)
                                if result.stdout.strip() != 'ok':
                                    raise RuntimeError('Plex SQLite backup integrity check failed')
                            finally:
                                subprocess.run(['docker', 'exec', '--user', '0', 'ix-plex-plex-1', 'rm', '-f', container_copy], check=True, capture_output=True)
                os.replace(temporary, target)
            finally:
                for suffix in ('', '-wal', '-shm'):
                    Path(temporary + suffix).unlink(missing_ok=True)
            count += 1
    return count


def export_config(target):
    from truenas_api_client import Client
    with Client() as client:
        port = client.call('system.general.config')['ui_port']
        job, url = client.call('core.download', 'config.save', [
            {'secretseed': True, 'pool_keys': True, 'root_authorized_keys': True}
        ], 'truenas-config.tar', True)
        # Reading a buffered download too early can close the writer on TrueNAS 27.
        client.call('core.job_wait', job, job=True, timeout=120)
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=target.parent, prefix='.config-')
    try:
        with os.fdopen(fd, 'wb') as output:
            # Keep the access-bearing URL out of process arguments and logs.
            with urllib.request.urlopen(f'http://127.0.0.1:{port}{url}', timeout=120) as response:
                while chunk := response.read(1024 * 1024):
                    output.write(chunk)
        with tarfile.open(temporary) as archive:
            if any(not archive.getmember(name).size for name in ('freenas-v1.db', 'pwenc_secret')):
                raise ValueError('Incomplete configuration archive')
        os.replace(temporary, target)
    finally:
        Path(temporary).unlink(missing_ok=True)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['sqlite', 'config', 'apps', 'media'])
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    if args.mode == 'sqlite':
        count = catalog_media(Path('/mnt/gaia/media'), args.destination.parent / 'media-catalog.json')
        print(f'Cataloged {count} media files')
        count = backup_sqlite(Path('/mnt/gaia/appdata'), args.destination)
        print(f'Prepared {count} consistent SQLite backups')
    elif args.mode == 'media':
        count = catalog_media(Path('/mnt/gaia/media'), args.destination)
        print(f'Cataloged {count} media files')
    elif args.mode == 'apps':
        args.destination.mkdir(mode=0o700, parents=True, exist_ok=True)
        shutil.copytree('/mnt/.ix-apps/app_configs', args.destination / 'configs', dirs_exist_ok=True, symlinks=True)
        print('Prepared protected application settings export')
    else:
        export_config(args.destination)
        print('Prepared protected TrueNAS configuration export')


if __name__ == '__main__':
    main()
