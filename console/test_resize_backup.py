import hashlib
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest

from resize_backup import write_archive


class Recovery(unittest.TestCase):
    def test_manifest_tracks_archived_declaration(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "config").mkdir()
            (root / "sha256.json").write_text('{"guest.tf":"old"}')
            (root / "config/guest.tf").write_bytes(b"new")
            dest = io.BytesIO()
            with tarfile.open(fileobj=dest, mode="w") as tar:
                write_archive(root, ["config/guest.tf"], tar)
            dest.seek(0)
            with tarfile.open(fileobj=dest) as tar:
                manifest = json.load(tar.extractfile("sha256.json"))
                self.assertEqual(manifest, {"guest.tf": hashlib.sha256(b"new").hexdigest()})
                self.assertEqual(tar.extractfile("config/guest.tf").read(), b"new")
