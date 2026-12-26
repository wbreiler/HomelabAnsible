"""Reconcile the two private copies used by Zipline and Compose."""
from pathlib import Path
import re
import secrets
from tempfile import NamedTemporaryFile


def reconcile(directory, database):
    files = [directory / "secrets.env", directory / ".env"]
    keys = ("CORE_SECRET", "POSTGRESQL_PASSWORD")
    values = {}
    for path in files:
        if path.is_symlink():
            raise ValueError("Refusing linked environment file")
        if not path.exists():
            continue
        for line in path.read_text().splitlines():
            key, _, value = line.partition("=")
            if key not in keys or not re.fullmatch("[a-fA-F0-9]{64}", value):
                raise ValueError("Restore the original Zipline environment")
            if values.setdefault(key, value) != value:
                raise ValueError("Conflicting Zipline secrets")
    if not values and not any(path.exists() for path in files) and not any(database.iterdir()):
        values = {key: secrets.token_hex(32) for key in keys}
    if values.keys() != set(keys):
        raise ValueError("Restore the original Zipline secrets")
    content = "".join(f"{key}={values[key]}\n" for key in keys)
    for path in files:
        if path.exists() and path.read_text() == content and path.stat().st_mode & 0o777 == 0o600:
            continue
        with NamedTemporaryFile("w", dir=directory, delete=False) as temp:
            temp.write(content)
        Path(temp.name).replace(path)
        print("changed")


if __name__ == "__main__":
    reconcile(Path("/opt/zipline"), Path("/var/lib/zipline/database"))
