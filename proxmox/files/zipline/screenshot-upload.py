#!/usr/bin/python3
"""Capture a selected region, upload it, and copy its public URL."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import urllib.request
import uuid

ENDPOINT = "https://i.wbreiler.com/api/upload"
TOKEN_FILE = Path.home() / ".config/zipline/token"


def upload(path, token):
    boundary = uuid.uuid4().hex
    prefix = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
              'filename="screenshot.png"\r\nContent-Type: image/png\r\n\r\n').encode()
    suffix = f"\r\n--{boundary}--\r\n".encode()

    def body():
        yield prefix
        with path.open("rb") as image:
            while block := image.read(64 * 1024):
                yield block
        yield suffix

    request = urllib.request.Request(ENDPOINT, data=body(), headers={
        "Authorization": token,
        "User-Agent": "Wbreiler-Screenshot-Uploader/1.0",
        "x-zipline-extensionless": "true",
        "Content-Type": "multipart/form-data; boundary=" + boundary,
        "Content-Length": str(len(prefix) + path.stat().st_size + len(suffix)),
    })
    with urllib.request.urlopen(request, timeout=60) as response:
        result = json.load(response)
    files = result.get("files") if isinstance(result, dict) else None
    if not isinstance(files, list) or not files or not isinstance(files[0], dict):
        raise ValueError("Server returned no image")
    url = files[0].get("url")
    if not isinstance(url, str) or not url.startswith("https://i.wbreiler.com/"):
        raise ValueError("Server returned an unexpected image URL")
    return url


def main():
    if TOKEN_FILE.stat().st_mode & 0o077:
        raise ValueError("Token permissions must be 0600")
    token = TOKEN_FILE.read_text().strip()
    if not token:
        raise ValueError("Upload token is empty")
    with tempfile.TemporaryDirectory(prefix="screenshot-") as directory:
        path = Path(directory) / "screenshot.png"
        subprocess.run(["/usr/sbin/screencapture", "-i", "-x", str(path)], check=True)
        if not path.exists():
            return  # Escape cancels without an upload.
        url = upload(path, token)
        subprocess.run(["/usr/bin/pbcopy"], input=url.encode(), check=True)
        print(url)
        subprocess.run(["/usr/bin/osascript", "-e",
                        'display notification "Image link copied to clipboard" with title "Screenshot uploaded"'],
                       check=False)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        print(f"Screenshot upload failed: {error}", file=sys.stderr)
        sys.exit(1)
