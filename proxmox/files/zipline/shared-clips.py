#!/usr/bin/python3
"""Publish finished files from the read-only Shared mount without uploading their bytes."""
import argparse
import fcntl
import json
import re
import os
from pathlib import Path
import secrets
import stat
import subprocess
import sys
import time
import uuid

SHARED = Path("/srv/zipline-media/Shared")
SNAPSHOTS = SHARED.parent / "snapshots"
UPLOADS = Path("/var/lib/zipline/uploads")
APP = Path("/opt/zipline")
STATE = APP / "shared-clips.json"
COMPOSE = ["docker", "compose", "--project-directory", str(APP), "exec", "-T"]
MEDIA = {".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/quicktime",
         ".webm": "video/webm", ".mkv": "video/x-matroska"}
SETTLE_SECONDS = 10


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def save(state):
    temp = STATE.with_suffix(".new")
    with temp.open("w", encoding="utf-8") as output:
        json.dump(state, output)
        output.flush()
        os.fsync(output.fileno())
    temp.replace(STATE)
    sync_directory(STATE.parent)


def sql(statement):
    result = subprocess.run(COMPOSE + ["postgresql", "psql", "-XqAt", "-v", "ON_ERROR_STOP=1", "-v", "VERBOSITY=terse",
                                       "-U", "zipline", "-d", "zipline"],
                            input="SET standard_conforming_strings=on;\n" + statement, text=True,
                            stdout=subprocess.PIPE, check=True)
    return result.stdout.strip()


def literal(value):
    # psql reads batches from stdin. Only hex digits from data enter the SQL text.
    return f"convert_from(decode('{value.encode('utf-8').hex()}', 'hex'), 'UTF8')"


def signature(source):
    info = source.lstat()
    if stat.S_ISREG(info.st_mode) and info.st_size:
        return [info.st_ino, info.st_size, info.st_mtime_ns]
    return None


def media_mounts(mountinfo, expected, container=False):
    result = {}
    ancestors = set().union(*(p.parents for p in expected))
    seen_parents = set()
    for line in mountinfo.splitlines():
        mount, fs = line.split(" - ", 1)
        fields, fs_fields = mount.split(), fs.split()
        path = Path(fields[4])
        if path in ancestors:
            if path in seen_parents:
                raise RuntimeError("Stacked mount above a media export")
            seen_parents.add(path)
        if container and path in (SHARED, SHARED.parent):
            raise RuntimeError("Live Shared must stay outside clip-serving containers")
        if path not in expected:
            if any(root in path.parents for root in expected):
                raise RuntimeError("Unexpected nested mount in a media export")
            continue
        if path in result:
            raise RuntimeError("Stacked mounts on a media export")
        options = set(fields[5].split(","))
        if (fs_fields[0] not in ("nfs", "nfs4") or not {"ro", "nosymfollow"} <= options
                or not fields[3].startswith("/") or ":/" not in fs_fields[1]):
            raise RuntimeError("Media requires a read-only NFS export root with nosymfollow")
        subdir = fields[3]
        if subdir != "/" and (str(Path(subdir)) != subdir or ".." in Path(subdir).parts):
            raise RuntimeError("Invalid NFS filesystem root")
        export = fs_fields[1] if subdir == "/" else fs_fields[1].rstrip("/") + subdir
        result[path] = (fields[2], fs_fields[0], export)
    if set(result) != expected:
        raise RuntimeError("Missing protected media mount")
    return result


def retained_versions(manifest, preflight):
    exports = json.loads(manifest.read_text())
    if not isinstance(exports, dict) or not exports or any(
            not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", v) for v in exports):
        raise ValueError("Invalid retained snapshot manifest")
    paths = {SNAPSHOTS / v for v in exports}
    guest = media_mounts(Path("/proc/self/mountinfo").read_text(), paths | {SHARED})
    if not guest[SHARED][-1].endswith("/Shared"):
        raise RuntimeError("Missing protected live Shared export")
    dataset = guest[SHARED][-1].removesuffix("/Shared")
    for version, export in exports.items():
        path = SNAPSHOTS / version
        if (export != f"{dataset}/.zfs/snapshot/{version}/Shared"
                or guest[path][-1] != export):
            raise RuntimeError(f"Incorrect retained snapshot mount: {version}")
    if not preflight:
        for service in ("zipline", "discord-preview"):
            info = subprocess.check_output(COMPOSE + [service, "cat", "/proc/self/mountinfo"], text=True)
            visible = media_mounts(info, paths, container=True)
            if any(visible[path] != guest[path] for path in paths):
                raise RuntimeError(f"Incorrect snapshot mount in {service}")
    return {version: exports[version] for version in sorted(exports, reverse=True)}


def matching_version(name, expected, versions):
    live = SHARED / name
    for version in versions:
        candidate = SNAPSHOTS / version / name
        try:
            info = candidate.lstat()
        except FileNotFoundError:
            continue
        if not stat.S_ISREG(info.st_mode) or info.st_size != expected[1]:
            continue
        # No symlink following on either mount. O_NONBLOCK also avoids a substituted FIFO.
        fd = os.open(live, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as original, candidate.open("rb") as retained:
            active = os.fstat(original.fileno())
            if not stat.S_ISREG(active.st_mode) or [active.st_ino, active.st_size, active.st_mtime_ns] != expected:
                raise InterruptedError("Clip changed before comparison")
            while True:
                block = original.read(1024 * 1024)
                matches = retained.read(1024 * 1024) == block
                if not matches or not block:
                    break
            if signature(live) != expected:
                raise InterruptedError("Clip changed during comparison")
            if matches:
                return version
    return None


def scan_tree(root):
    files = {}
    folders = []
    pending = [root]
    device = root.stat().st_dev
    while pending:
        directory = pending.pop()
        for path in directory.iterdir():
            if path.name.startswith(".") or not path.name.isprintable():
                continue
            try:
                info = path.lstat()
            except FileNotFoundError:
                continue
            if info.st_dev != device:
                continue
            relative = str(path.relative_to(root))
            if stat.S_ISDIR(info.st_mode):
                folders.append(relative)
                pending.append(path)
            elif stat.S_ISREG(info.st_mode) and info.st_size and path.suffix.lower() in MEDIA:
                files[relative] = [info.st_ino, info.st_size, info.st_mtime_ns]
    return files, sorted(folders)


def folder_id(root_id, path):
    if path == Path("."):
        return root_id
    return uuid.uuid5(uuid.UUID(root_id), str(path)).hex


def folder_inserts(root_id, paths, user):
    statements = []
    for path in sorted(paths, key=lambda p: len(p.parts)):
        is_root = path == Path(".")
        name = "Shared clips" if is_root else path.name
        parent = "NULL" if is_root else literal(folder_id(root_id, path.parent))
        statements.append(f'''INSERT INTO "Folder" (id,"updatedAt",name,"userId","parentId")
            VALUES ({literal(folder_id(root_id, path))},now(),{literal(name)},{literal(user)},{parent})
            ON CONFLICT (id) DO NOTHING;''')
    return "\n".join(statements)


def sync_folders(state, folders, user):
    root_id = state["folder"]
    current = {Path(name) for name in folders}
    old = {Path(name) for name in state.get("directories", [])}
    statements = [folder_inserts(root_id, current | {Path(".")}, user)]
    for path in sorted(old - current, key=lambda p: len(p.parts), reverse=True):
        fid = literal(folder_id(root_id, path))
        # Keep folders that the dashboard owner has repurposed or populated.
        statements.append(f'''DELETE FROM "Folder" WHERE id={fid} AND "userId"={literal(user)}
            AND "parentId"={literal(folder_id(root_id, path.parent))}
            AND name={literal(path.name)}
            AND NOT EXISTS (SELECT 1 FROM "File" WHERE "folderId"={fid})
            AND NOT EXISTS (SELECT 1 FROM "Folder" WHERE "parentId"={fid});''')
    sql("BEGIN;\n" + "\n".join(statements) + "\nCOMMIT;")
    state["directories"] = folders
    save(state)


def remove_entry(source, entry):
    if entry.get("snapshot"):
        source = SNAPSHOTS / entry["snapshot"] / source.relative_to(SHARED)
    fid = literal(entry["id"])
    # Zipline permits owners to rename public files. Remove only our own symlink.
    stored_name = sql(f'SELECT name FROM "File" WHERE id={fid};')
    for name in {stored_name, entry["storage"]}:
        if name and Path(name).name == name:
            link = UPLOADS / name
            if link.is_symlink() and link.readlink() == source:
                link.unlink()
    sql(f'DELETE FROM "File" WHERE id={fid};')
    (UPLOADS / (".thumbnail." + entry["id"] + ".jpg")).unlink(missing_ok=True)


def complete_movie(source, size):
    """Reject common truncated MP4/MOV copies before the preview decoder reads the first frame."""
    if source.suffix.lower() not in (".mp4", ".m4v", ".mov"):
        return True
    boxes = set()
    with source.open("rb") as media:
        while media.tell() < size:
            start = media.tell()
            header = media.read(8)
            if len(header) != 8:
                return False
            length = int.from_bytes(header[:4], "big")
            boxes.add(header[4:])
            if length == 1:
                length = int.from_bytes(media.read(8), "big")
            elif length == 0:
                length = size - start
            if length < media.tell() - start or start + length > size:
                return False
            media.seek(start + length)
    return {b"moov", b"mdat"} <= boxes


def thumbnail(source, size):
    # Make the preview from the NAS directly. Zipline's own worker stages full videos.
    if not complete_movie(source, size):
        return None
    picture = subprocess.run(COMPOSE + ["zipline", "ffmpeg", "-nostdin", "-v", "error",
        "-protocol_whitelist", "file", "-i", str(source), "-map", "0:v:0", "-frames:v", "1",
        "-vf", "scale=320:-2", "-c:v", "mjpeg", "-f", "image2pipe", "pipe:1"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=120)
    if picture.returncode or not picture.stdout.startswith(b"\xff\xd8"):
        return None
    return picture.stdout


def publish(live, entry, root_id, user):
    size = entry["sig"][1]
    if type(size) is not int or not 0 < size < 2**63:
        raise ValueError("Invalid clip size")
    source = SNAPSHOTS / entry["snapshot"] / live.relative_to(SHARED)
    picture = thumbnail(source, size)
    if not picture or signature(live) != entry["sig"]:
        return False
    storage = entry["storage"]
    link = UPLOADS / storage
    try:
        link.symlink_to(source)
    except FileExistsError:
        if not link.is_symlink() or link.readlink() != source:
            raise RuntimeError("Public file name collision")
    thumb = ".thumbnail." + entry["id"] + ".jpg"
    # Retry safely after interruption before the database transaction.
    with (UPLOADS / (thumb + ".tmp")).open("wb") as output:
        output.write(picture)
    os.chmod(output.name, 0o644)
    Path(output.name).replace(UPLOADS / thumb)
    fid = literal(entry["id"])
    parents = live.relative_to(SHARED).parents
    folder = literal(folder_id(root_id, parents[0]))
    sql(f"""BEGIN;
        {folder_inserts(root_id, parents, user)}
        INSERT INTO "File" (id,"updatedAt",name,"originalName",size,type,"userId","folderId")
            VALUES ({fid},now(),{literal(storage)},{literal(source.name)},{size},
                    {literal(MEDIA[source.suffix.lower()])},{literal(user)},{folder})
            ON CONFLICT (id) DO NOTHING;
        INSERT INTO "Thumbnail" (id,"updatedAt",path,"fileId") VALUES ({fid},now(),{literal(thumb)},{fid})
            ON CONFLICT ("fileId") DO NOTHING;
        COMMIT;""")
    return True


def preview_catalog(files):
    """Only this catalog, never Zipline credentials, is mounted in the encoder."""
    directory = APP / "preview-catalog"
    directory.mkdir(mode=0o755, exist_ok=True)
    # The publisher normally has umask 077. The encoder runs as nobody.
    directory.chmod(0o755)
    existing = {entry["id"] for entry in files.values() if entry.get("published")}
    if existing:
        rows = sql('SELECT id FROM "File" WHERE id IN (' + ",".join(map(literal, existing)) + ');')
        existing = set(rows.splitlines())
    catalog = {entry["storage"]: {"snapshot": entry["snapshot"], "path": name}
               for name, entry in files.items() if entry.get("snapshot") and "storage" in entry
               and (not entry.get("published") or entry["id"] in existing)}
    path = directory / "clips.json"
    data = json.dumps(catalog, sort_keys=True)
    if not path.exists() or path.read_text() != data:
        tmp = path.with_suffix(".new")
        tmp.write_text(data)
        tmp.chmod(0o644)
        tmp.replace(path)
        return True
    return False


def ready_previews():
    result = subprocess.run(COMPOSE + ["discord-preview", "ls", "-1", "/dev/shm"],
                            text=True, stdout=subprocess.PIPE, check=True, timeout=15)
    return set(result.stdout.splitlines())


def migrate(state, versions, preflight):
    files = state["files"]
    plans = []
    recognized = set()
    for name, entry in files.items():
        relative = Path(name)
        if (relative.is_absolute() or relative.as_posix() != name or
                any(part.startswith(".") for part in relative.parts) or relative.suffix.lower() not in MEDIA):
            raise RuntimeError("Invalid media path in publisher state")
        if "id" not in entry:
            continue
        if not re.fullmatch(r"[0-9a-f]{32}", entry["id"]) or not re.fullmatch(
                r"shared-[0-9a-f]{32}" + re.escape(relative.suffix.lower()), entry["storage"]):
            raise RuntimeError("Invalid identity in publisher state")
        live = SHARED / name
        version = entry.get("snapshot")
        db_name = sql('SELECT name FROM "File" WHERE id=' + literal(entry["id"]) + ';')
        if db_name and (db_name in (".", "..") or Path(db_name).name != db_name):
            raise RuntimeError("Invalid stored filename in Zipline")
        aliases = []
        for alias in {entry["storage"], db_name} - {""}:
            link = UPLOADS / alias
            if link.is_symlink() and link.readlink() == live:
                recognized.add(link)
                aliases.append(link)
            elif alias == db_name and not (version and link.is_symlink() and
                                           link.readlink() == SNAPSHOTS / version / name):
                raise RuntimeError("Database record has a missing or unexpected storage link")
        if version:
            target = SNAPSHOTS / version / name
            pinned = signature(target)
            if not pinned or pinned[1] != entry["sig"][1]:
                raise RuntimeError("Pinned clip is missing or has the wrong size")
        if not db_name and not aliases:
            continue  # Dashboard deletion is final until the opt-in source changes.
        if not version:
            if signature(live) != entry["sig"]:
                raise RuntimeError("Legacy clip changed before migration")
            version = matching_version(name, entry["sig"], versions)
            if not version:
                raise RuntimeError("No retained snapshot matches the recorded clip")
        if aliases or version != entry.get("snapshot") or (db_name and not entry.get("published")):
            plans.append((name, entry, version, aliases, bool(db_name)))

    live_root = SHARED.resolve()
    for link in UPLOADS.iterdir() if UPLOADS.exists() else ():
        if link.is_symlink() and link not in recognized:
            target = link.parent / link.readlink()
            if target.is_relative_to(SHARED) or target.resolve(strict=False).is_relative_to(live_root):
                raise RuntimeError("Untracked live-source alias in Zipline uploads")
    if preflight:
        return bool(plans)
    for name, entry, version, aliases, registered in plans:
        target = SNAPSHOTS / version / name
        if aliases and not thumbnail(target, entry["sig"][1]):
            raise RuntimeError("Retained clip failed media validation")
        # Persist the pin before replacing aliases. A retry accepts either managed target.
        entry["snapshot"] = version
        entry["snapshot_export"] = versions[version]
        if registered:
            entry["published"] = True
        save(state)
        for link in aliases:
            temp = UPLOADS / (".pin-" + entry["id"])
            try:
                temp.symlink_to(target)
            except FileExistsError:
                if not temp.is_symlink() or temp.readlink() != target:
                    raise RuntimeError("Migration temporary name collision")
            if not link.is_symlink() or link.readlink() != SHARED / name:
                raise RuntimeError("Zipline alias changed during migration")
            temp.replace(link)
            sync_directory(UPLOADS)
    return bool(plans)


def reconcile(manifest=None, mode=None):
    versions = retained_versions(manifest or APP / "snapshot-exports.json", mode == "preflight")
    state = json.loads(STATE.read_text()) if STATE.exists() else {"folder": secrets.token_hex(16), "files": {}}
    files = state["files"]
    for entry in files.values():
        if entry.get("snapshot") and (entry["snapshot"] not in versions or
                                      versions[entry["snapshot"]] != entry.get("snapshot_export")):
            raise RuntimeError("A pinned snapshot export is missing or has changed")
    if mode:
        changed = migrate(state, versions, mode == "preflight")
        if mode == "preflight":
            if changed:
                print("migration-required")
        else:
            if files and not state.get("pins_migrated"):
                state["pins_migrated"] = True
                save(state)
                changed = True
            if preview_catalog(files) or changed:
                print("changed")
        return
    if not state.get("pins_migrated"):
        if any("id" in entry for entry in files.values()):
            raise RuntimeError("Run clip migration before normal publication")
        migrate(state, versions, True)  # Refuse untracked legacy aliases after state loss.
        state["pins_migrated"] = True
    current, folders = scan_tree(SHARED)
    for name, entry in list(files.items()):
        if current.get(name) != entry["sig"]:
            if "id" in entry:
                remove_entry(SHARED / name, entry)
            del files[name]
            save(state)
    owner = json.loads((APP / "admin.json").read_text())["username"]
    structure_changed = folders != state.get("directories")
    if structure_changed or any(not entry.get("published") for entry in files.values()):
        user = sql('SELECT id FROM "User" WHERE username=' + literal(owner) + ';')
        if not user:
            raise RuntimeError("Zipline owner is missing")
    if structure_changed:
        sync_folders(state, folders, user)
    for name, sig in current.items():
        if name not in files:
            files[name] = {"sig": sig, "seen": time.time()}
            save(state)
            continue
        entry = files[name]
        if entry.get("published") or time.time() - entry["seen"] < SETTLE_SECONDS:
            continue
        if entry.get("snapshot") and "id" in entry:
            continue
        if not entry.get("snapshot"):
            candidates = [v for v in versions if v not in entry.get("unmatched", [])]
            if not candidates:
                continue
            try:
                version = matching_version(name, sig, candidates)
            except (FileNotFoundError, InterruptedError):
                continue  # The opt-in source moved during comparison.
            if version is None:
                entry["unmatched"] = list(versions)
                save(state)
                continue
            entry.pop("unmatched", None)
            entry["snapshot"] = version
            entry["snapshot_export"] = versions[version]
        if "id" not in entry:
            entry.update(id=secrets.token_hex(16), storage="shared-" + secrets.token_hex(16) + Path(name).suffix.lower())
        save(state)
    preview_catalog(files)
    pending = [(name, entry) for name, entry in files.items()
               if entry.get("snapshot") and "storage" in entry and not entry.get("published")]
    if not pending:
        return
    prepared = ready_previews()
    for name, entry in pending:
        if entry["storage"].rsplit(".", 1)[0] + ".mp4" not in prepared:
            continue
        try:
            ready = publish(SHARED / name, entry, state["folder"], user)
        except (FileNotFoundError, PermissionError, subprocess.TimeoutExpired) as error:
            print(f"Skipped one unavailable clip ({type(error).__name__})", file=sys.stderr)
            continue
        if ready:
            entry["published"] = True
            save(state)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--preflight", dest="mode", action="store_const", const="preflight")
    modes.add_argument("--migrate-only", dest="mode", action="store_const", const="migrate")
    args = parser.parse_args()
    if args.mode == "preflight":
        reconcile(args.manifest, args.mode)
        sys.exit(0)
    with (APP / ".shared-clips.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        reconcile(args.manifest, args.mode)
