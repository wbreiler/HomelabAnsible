"""Verify multipart upload construction and returned host validation."""
import importlib.util
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "client", Path(__file__).resolve().parents[1] / "files/zipline/screenshot-upload.py"
)
client = importlib.util.module_from_spec(spec)
spec.loader.exec_module(client)


if not __debug__:
    raise RuntimeError("Run upload checks without Python optimization")


class Response:
    url = "https://i.wbreiler.com/example.png"

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def read(self):
        return json.dumps({"files": [{"url": self.url}]}).encode()


with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / "shot.png"
    image = b"png-content\x00\xff" * 15000
    path.write_bytes(image)

    def send(request, timeout):
        assert request.get_header("Authorization") == "private-token"
        assert request.get_header("User-agent") == "Wbreiler-Screenshot-Uploader/1.0"
        boundary = request.get_header("Content-type").split("boundary=")[1].encode()
        blocks = list(request.data)
        assert max(map(len, blocks)) <= 64 * 1024
        body = b"".join(blocks)
        assert int(request.get_header("Content-length")) == len(body)
        assert body == (b"--" + boundary + b'\r\nContent-Disposition: form-data; name="file"; '
                        b'filename="screenshot.png"\r\nContent-Type: image/png\r\n\r\n'
                        + image + b"\r\n--" + boundary + b"--\r\n")
        assert request.get_header("X-zipline-extensionless") == "true"
        assert timeout == 60
        return Response()

    with patch.object(client.urllib.request, "urlopen", send):
        assert client.upload(path, "private-token") == Response.url
        Response.url = "https://unexpected.example/image.png"
        try:
            client.upload(path, "private-token")
            raise AssertionError("Unexpected host was accepted")
        except ValueError:
            pass

    for result in (None, {}, {"files": []}, {"files": [None]}, {"files": [{"url": 1}]}):
        with patch.object(client.urllib.request, "urlopen", return_value=Response()), patch.object(
                Response, "read", return_value=json.dumps(result).encode()):
            try:
                client.upload(path, "private-token")
                raise AssertionError("Malformed upload response accepted")
            except ValueError:
                pass

print("Multipart upload, URL parsing, and unexpected-host rejection passed")
