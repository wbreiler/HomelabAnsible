"""Exercise opt-in publication, retries, and revocation without a live Zipline."""
import contextlib
import importlib.util
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

path = Path(__file__).resolve().parents[1] / "files/zipline/shared-clips.py"
spec = importlib.util.spec_from_file_location("shared_clips", path)
clips = importlib.util.module_from_spec(spec)
spec.loader.exec_module(clips)


class SharedClipsTest(unittest.TestCase):
    def test_container_boxes_and_symlinks(self):
        with tempfile.TemporaryDirectory() as tmp:
            media = Path(tmp) / "clip.mp4"
            media.write_bytes(b"\0\0\0\x08moov\0\0\0\x0cmdat1234")
            self.assertTrue(clips.complete_movie(media, media.stat().st_size))
            media.write_bytes(media.read_bytes()[:-1])
            self.assertFalse(clips.complete_movie(media, media.stat().st_size))
            link = Path(tmp) / "outside.mp4"
            link.symlink_to(media)
            self.assertIsNone(clips.signature(link))

    def test_nested_scan_and_folder_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "Shared"
            game = root / "Overwatch"
            nested = game / "Player's picks"
            nested.mkdir(parents=True)
            (game / "Empty").mkdir()
            hidden = root / ".staging"
            hidden.mkdir()
            (hidden / "secret.mp4").write_bytes(b"private")
            (root / "shortcut").symlink_to(hidden, target_is_directory=True)
            for folder in (root, game, nested):
                (folder / "round.mp4").write_bytes(b"video")
            files, folders = clips.scan_tree(root)
            self.assertEqual(set(files), {"round.mp4", "Overwatch/round.mp4", "Overwatch/Player's picks/round.mp4"})
            self.assertEqual(folders, ["Overwatch", "Overwatch/Empty", "Overwatch/Player's picks"])
            root_id = "a" * 32
            relative = nested.relative_to(root)
            game_id = clips.folder_id(root_id, relative.parent)
            self.assertEqual(clips.folder_id(root_id, Path(".")), root_id)
            user = "owner"
            inserts = clips.folder_inserts(root_id, [relative, *relative.parents], user)
            for name, parent in (("Overwatch", root_id), ("Player's picks", game_id)):
                self.assertIn(f"{clips.literal(name)},{clips.literal(user)},{clips.literal(parent)}", inserts)

    def test_clip_text_is_utf8_hex_and_size_is_a_positive_bigint(self):
        name = "Ana's picks; 50% " + chr(92) + " café\n東京"
        self.assertEqual(clips.literal(name), f"convert_from(decode('{name.encode().hex()}', 'hex'), 'UTF8')")
        for size in ("12", True, 1.5, 0, -1, 2**63):
            with self.subTest(size=size), self.assertRaisesRegex(ValueError, "Invalid clip size"):
                clips.publish(Path("clip.mp4"), {"sig": [1, size, 2]}, "a" * 32, "owner")

    def test_snapshot_mount_policy(self):
        root = clips.SNAPSHOTS / "release-1"
        line = f"54 30 0:45 / {root} ro,nosymfollow - nfs4 nas:/dataset/.zfs/snapshot/release-1/Shared ro"
        self.assertEqual(clips.media_mounts(line, {root}, container=True)[root][0], "0:45")
        equivalent = line.replace("0:45 / ", "0:45 /Shared ").replace("release-1/Shared ro", "release-1 ro")
        self.assertEqual(clips.media_mounts(line, {root}), clips.media_mounts(equivalent, {root}))
        for wrong in [line.replace("ro,nosymfollow", "ro"), line.replace("0:45 / ", "0:45 /../root "),
                      line.replace("- nfs4 ", "- ext4 "), line + "\n" + line,
                      line + "\n" + line.replace(str(root), str(root / "nested")),
                      line + "\n" + line.replace(str(root), str(clips.SHARED))]:
            with self.subTest(wrong=wrong), self.assertRaises(RuntimeError):
                clips.media_mounts(wrong, {root}, container=True)

    def test_export_identity_and_mount_namespace(self):
        version = "release-2"
        export = f"nas:/dataset/.zfs/snapshot/{version}/Shared"
        live = f"8 1 0:41 /Shared {clips.SHARED} ro,nosymfollow - nfs4 nas:/dataset ro"
        retained = f"9 1 0:45 / {clips.SNAPSHOTS/version} ro,nosymfollow - nfs4 {export} ro"
        manifest = unittest.mock.Mock()
        manifest.read_text.return_value = clips.json.dumps({version: export})
        with (patch.object(Path, "read_text", return_value=live + "\n" + retained),
              patch.object(clips.subprocess, "check_output", return_value=retained) as read):
            self.assertEqual(clips.retained_versions(manifest, True), {version: export})
            read.assert_not_called()
            self.assertEqual(clips.retained_versions(manifest, False), {version: export})
            for wrong in [retained.replace("0:45", "0:46"), retained.replace(export, "nas:/dataset/Shared")]:
                read.return_value = wrong
                with self.assertRaises(RuntimeError):
                    clips.retained_versions(manifest, False)
            manifest.read_text.return_value = clips.json.dumps({version: "nas:/dataset/Shared"})
            with self.assertRaisesRegex(RuntimeError, "Incorrect retained snapshot mount"):
                clips.retained_versions(manifest, True)

    def test_migration_preserves_renamed_url_and_rejects_a_different_baseline(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.ExitStack() as env:
            root = Path(tmp)
            live = root / "Shared"
            snapshots = root / "snapshots"
            uploads = root / "uploads"
            catalog = root / "preview-catalog" / "clips.json"
            path = Path("Nested/game.webm")
            version = "held-1"
            target = snapshots / version / path
            source = live / path
            source.parent.mkdir(parents=True)
            target.parent.mkdir(parents=True)
            uploads.mkdir()
            source.write_bytes(b"accepted")
            stamp = source.stat().st_mtime_ns
            target.write_bytes(b"WRONG!!!")
            os.utime(target, ns=(stamp, stamp))
            for key,value in dict(APP=root, STATE=root/"state", SHARED=live, SNAPSHOTS=snapshots, UPLOADS=uploads).items():
                env.enter_context(patch.object(clips, key, value))
            env.enter_context(patch.object(clips, "retained_versions", return_value={version: "nas:/snapshot"}))
            record = dict(id="b"*32, storage="shared-"+"a"*32+".webm", published=True, sig=clips.signature(source))
            link = uploads / "renamed.webm"
            link.symlink_to(source)
            clips.save({"folder":"c"*32, "files":{path.as_posix():record}})
            stmt = env.enter_context(patch.object(clips, "sql", side_effect=lambda s:
                link.name if s.startswith("SELECT name") else record["id"]))
            frame = env.enter_context(patch.object(clips, "thumbnail", return_value=b"jpeg"))
            original = clips.STATE.read_bytes()
            with self.assertRaisesRegex(RuntimeError, "No retained snapshot matches"):
                clips.reconcile(mode="preflight")
            self.assertEqual(link.readlink(), source)
            self.assertEqual(clips.STATE.read_bytes(), original)
            target.write_bytes(source.read_bytes())
            os.utime(target, ns=(stamp, stamp))
            with self.assertRaisesRegex(RuntimeError, "Run clip migration"):
                clips.reconcile()
            with contextlib.redirect_stdout(io.StringIO()) as status:
                clips.reconcile(mode="preflight")
            self.assertEqual(status.getvalue(), "migration-required\n")
            self.assertFalse(catalog.exists())
            self.assertEqual(clips.STATE.read_bytes(), original)
            with contextlib.redirect_stdout(io.StringIO()) as status:
                clips.reconcile(mode="migrate")
            self.assertEqual(status.getvalue(), "changed\n")
            self.assertEqual(link.readlink(), target)
            self.assertEqual(link.read_bytes(), b"accepted")
            frame.assert_called_once_with(target, len(b"accepted"))
            self.assertEqual(clips.json.loads(catalog.read_text()), {
                record["storage"]: {"path":path.as_posix(), "snapshot":version}})
            saved = clips.json.loads(clips.STATE.read_text())["files"][path.as_posix()]
            self.assertEqual(saved["id"], record["id"])
            self.assertTrue(saved["published"])
            source.write_bytes(b"replacement")
            self.assertEqual(link.read_bytes(), b"accepted")
            with contextlib.redirect_stdout(io.StringIO()) as status:
                clips.reconcile(mode="migrate")
            self.assertEqual(status.getvalue(), "")
            # A retry can finish an interrupted swap using the persisted immutable pin.
            link.unlink()
            link.symlink_to(source)
            with contextlib.redirect_stdout(io.StringIO()) as status:
                clips.reconcile(mode="migrate")
            self.assertEqual(status.getvalue(), "changed\n")
            self.assertEqual(link.read_bytes(), b"accepted")
            self.assertTrue(all(args.args[0].startswith("SELECT ") for args in stmt.call_args_list))
            with patch.object(clips, "retained_versions", return_value={version: "nas:/another/snapshot"}):
                with self.assertRaisesRegex(RuntimeError, "missing or has changed"):
                    clips.reconcile(mode="preflight")
            clips.remove_entry(source, saved)
            self.assertFalse(link.is_symlink())
            self.assertEqual(target.read_bytes(), b"accepted")

    def test_new_publication_reads_only_the_pinned_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            live, snapshots, uploads = root / "Shared", root / "snapshots", root / "uploads"
            live.mkdir()
            uploads.mkdir()
            (snapshots / "version-1").mkdir(parents=True)
            source = live / "clip.webm"
            target = snapshots / "version-1" / source.name
            source.write_bytes(b"first revision")
            target.write_bytes(source.read_bytes())
            with (patch.object(clips, "SHARED", live), patch.object(clips, "SNAPSHOTS", snapshots),
                  patch.object(clips, "UPLOADS", uploads), patch.object(clips, "sql"),
                  patch.object(clips, "thumbnail", return_value=b"jpeg") as frame):
                sig = clips.signature(source)
                saved = source.rename(live / "original")
                source.write_bytes(b"other revision")
                with self.assertRaises(InterruptedError):
                    clips.matching_version(source.name, sig, ["version-1"])
                saved.replace(source)
                self.assertEqual(clips.matching_version(source.name, sig, ["version-1"]), "version-1")
                entry = {"snapshot": "version-1", "sig": sig, "id": "a" * 32, "storage": "shared-clip.webm"}
                self.assertTrue(clips.publish(source, entry, "b" * 32, "owner"))
                frame.assert_called_once_with(target, sig[1])
                source.write_bytes(b"second revision")
                self.assertEqual((uploads / entry["storage"]).read_bytes(), b"first revision")

    def test_preflight_rejects_unknown_managed_link_without_creating_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            uploads = root / "uploads"
            uploads.mkdir()
            with (patch.object(clips,"retained_versions",return_value={"s1": "nas:/snapshot"}), patch.object(clips,"APP",root),
                  patch.object(clips,"STATE",root/"state"), patch.object(clips,"UPLOADS",uploads),
                  patch.object(clips,"SHARED",root/"Shared")):
                clips.reconcile(mode="preflight")
                self.assertFalse(clips.STATE.exists())
                (uploads/"untracked.mp4").symlink_to(clips.SHARED/"unknown.mp4")
                with self.assertRaisesRegex(RuntimeError,"Untracked"):
                    clips.reconcile(mode="preflight")
                self.assertFalse(clips.STATE.exists())

    def test_withdrawal_only_unlinks_managed_alias(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.mp4"
            source.write_bytes(b"original")
            uploads = root / "uploads"
            uploads.mkdir()
            (uploads / "renamed.mp4").symlink_to(source)
            unrelated = uploads / "old-name.mp4"
            unrelated.write_bytes(b"unrelated")
            with patch.object(clips, "UPLOADS", uploads), patch.object(clips, "sql", side_effect=["renamed.mp4", ""]):
                clips.remove_entry(source, {"id": "test", "storage": unrelated.name})
            self.assertEqual(source.read_bytes(), b"original")
            self.assertEqual(unrelated.read_bytes(), b"unrelated")
            self.assertFalse((uploads / "renamed.mp4").is_symlink())

    def test_preview_readiness_and_dashboard_deletion(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "admin.json").write_text('{"username":"owner"}')
            current = {"Nested/Silent.webm": [20, 1000, 50]}
            with (patch.object(clips, "APP", root), patch.object(clips, "STATE", root / "state"),
                  patch.object(clips, "scan_tree", return_value=(current, ["Nested"])),
                  patch.object(clips, "retained_versions", return_value={"snap": "nas:/snapshot"}),
                  patch.object(clips, "matching_version", return_value="snap"),
                  patch.object(clips, "sql", return_value="owner-id"),
                  patch.object(clips, "ready_previews", return_value=set()) as ready,
                  patch.object(clips, "publish", return_value=True) as publish,
                  patch.object(clips.time, "time") as clock):
                clock.return_value = 1
                clips.reconcile()
                clock.return_value = 15
                clips.reconcile()
                publish.assert_not_called()
                state = clips.json.loads(clips.STATE.read_text())
                entry = state["files"]["Nested/Silent.webm"]
                manifest = root / "preview-catalog/clips.json"
                self.assertEqual(clips.json.loads(manifest.read_text()),
                                 {entry["storage"]: {"snapshot": "snap", "path": "Nested/Silent.webm"}})
                ready.return_value = {entry["storage"].rsplit(".", 1)[0] + ".mp4"}
                clips.reconcile()
                publish.assert_called_once()
                # Dashboard deletion removes the encoding request while preserving the source.
                clips.reconcile()
                self.assertEqual(clips.json.loads(manifest.read_text()), {})
                self.assertTrue(clips.json.loads(clips.STATE.read_text())["files"]["Nested/Silent.webm"]["published"])

    def test_wait_retry_remove_and_reentry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "admin.json").write_text('{"username":"owner"}')
            current = {"My clip.mp4": [10, 1000, 100]}
            with (patch.object(clips, "APP", root), patch.object(clips, "STATE", root / "state"),
                  patch.object(clips, "scan_tree", return_value=(current, [])),
                  patch.object(clips, "retained_versions", return_value={"snap": "nas:/snapshot"}),
                  patch.object(clips, "matching_version", side_effect=[InterruptedError(), "snap", "snap"]),
                  patch.object(clips, "sql", return_value="owner-id"),
                  patch.object(clips, "ready_previews", side_effect=lambda: {
                      entry["storage"].rsplit(".", 1)[0] + ".mp4" for entry in
                      clips.json.loads(clips.STATE.read_text())["files"].values() if "storage" in entry}),
                  patch.object(clips, "publish", side_effect=[False, True, True]) as publish,
                  patch.object(clips, "remove_entry") as remove, patch.object(clips.time, "time") as clock):
                clock.return_value = 1
                clips.reconcile()
                clock.return_value = 10
                clips.reconcile()
                publish.assert_not_called()
                current["My clip.mp4"] = [10, 1200, 105]
                clock.return_value = 11
                clips.reconcile()
                clock.return_value = 20
                clips.reconcile()
                publish.assert_not_called()
                clock.return_value = 21
                clips.reconcile()
                self.assertNotIn("unmatched", clips.json.loads(clips.STATE.read_text())["files"]["My clip.mp4"])
                clips.reconcile()
                clips.reconcile()
                clips.reconcile()
                self.assertEqual(publish.call_count, 2)
                first_id = publish.call_args.args[1]["id"]
                current.clear()
                clips.reconcile()
                self.assertEqual(remove.call_args.args[1]["id"], first_id)
                current["My clip.mp4"] = [10, 1000, 100]
                clips.reconcile()
                self.assertEqual(publish.call_count, 2)
                clock.return_value = 250
                clips.reconcile()
                self.assertEqual(publish.call_count, 3)
                self.assertNotEqual(publish.call_args.args[1]["id"], first_id)


if __name__ == "__main__":
    unittest.main()
