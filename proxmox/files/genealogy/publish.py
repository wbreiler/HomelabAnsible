"""Publish a staged private snapshot and retain one managed rollback directory."""
import pathlib, shutil, sys
stage, root = map(pathlib.Path, sys.argv[1:])
if root.is_symlink() or not (stage / 'index.html').is_file() or not (stage / 'records').is_dir():
    sys.exit('Invalid snapshot or destination')
if any(entry.is_symlink() for entry in stage.rglob('*')):
    sys.exit('Snapshot contains symbolic links')
previous = root.with_name('.' + root.name + '.previous')
marker = previous / '.managed-genealib-backup'
if previous.is_symlink() or marker.is_symlink() or (previous.exists() and not marker.is_file()):
    sys.exit('Refusing to replace an unmanaged backup')
shutil.chown(stage, 'root', 'www-data')
stage.chmod(0o750)
replacing = root.exists()
if replacing:
    if previous.exists():
        shutil.rmtree(previous)
    root.rename(previous)
try:
    stage.rename(root)
except OSError:
    if replacing:
        previous.rename(root)
    raise
if replacing:
    marker.touch(exist_ok=False)
