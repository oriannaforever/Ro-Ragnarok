"""Create a private local test keypair of files. Never print a token."""

import json
import os
import secrets
from hashlib import sha256
from pathlib import Path

os.umask(0o077)
root = Path(".private")
root.mkdir(exist_ok=True)
access = root / "access.json"
token = root / "token"
if not access.exists() and not token.exists():
    value = secrets.token_urlsafe(48)
    with token.open("x") as out:
        out.write(value)
    with access.open("x") as out:
        json.dump({sha256(value.encode()).hexdigest(): "owner"}, out)
elif not (
    token.exists()
    and access.exists()
    and sha256(token.read_bytes()).hexdigest() in json.loads(access.read_text())
):
    raise SystemExit("Existing files differ. Refusing to overwrite.")
