"""Combine a verified fork build with the existing private session helper."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tarfile

os.umask(0o077)
base, release, target = (Path(arg).resolve() for arg in sys.argv[1:])
profile = json.loads((base / 'candidate.profile.json').read_text())
settings = json.loads((base / 'app-vars.json').read_text())
target.mkdir(mode=0o700)
with tarfile.open(release) as bundle:
    for name in ('api', 'api-runtime', 'web'):
        member = bundle.getmember(name + '.tgz')
        if not member.isfile():
            raise ValueError(name)
        with (target / member.name).open('xb') as output:
            shutil.copyfileobj(bundle.extractfile(member), output)

for name in ('session', 'session-runtime'):
    shutil.copyfile(base / (name + '.tgz'), target / (name + '.tgz'))
for name, expected in settings['cobalt_archives'].items():
    with (target / (name + '.tgz')).open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    if name.startswith('session') and digest != expected:
        raise ValueError('Session archive mismatch')
    settings['cobalt_archives'][name] = digest

with tarfile.open(target / 'web.tgz') as web:
    version = json.load(web.extractfile('./version.json'))
    if version['remote'] != 'zImPatrick/cobalt' or version['version'] != '11.8':
        raise ValueError('Unexpected web build')
    web.getmember('./_libav/libav-6.8.7.1-encode-cli.wasm.mjs')
with tarfile.open(target / 'api.tgz') as api:
    if api.extractfile('./.git/logs/HEAD').read().decode().split()[1] != version['commit']:
        raise ValueError('API and web revisions differ')
settings['cobalt_archive_dir'] = str(target)
profile['app_vars_file'] = str(target / 'app-vars.json')
for name, data in [('app-vars.json', settings), ('candidate.profile.json', profile)]:
    (target / name).write_text(json.dumps(data, indent=2) + '\n')
print(version['remote'], version['version'], version['commit'])
