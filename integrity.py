"""Pinned content identity for both Git and read-only, Git-free snapshots."""

import hashlib
import os
import subprocess
from pathlib import Path

UPSTREAM_SHA = "8dfcd5dadc599ec2f25f1319440aa6efce234b39"
TREE_SHA256 = "5ad5f09d6ccea9dd08eda89f389ce3809d563b2345a6f433771764a4dea22373"
DATA_TREE = "0106654758bc53f7dcb0b940adffd181cd935e8b"
UPSTREAM = Path(os.getenv("RO_UPSTREAM", Path(__file__).parent / "upstream")).resolve()


def git(*args):
    return subprocess.check_output(["git", "-C", str(UPSTREAM), *args], text=True).strip()


def verify(root=UPSTREAM):
    records = []
    for folder, dirs, files in os.walk(root, onerror=raise_error):
        path = Path(folder)
        if path == root and ".git" in dirs:
            dirs.remove(".git")
        if any((path / name).is_symlink() for name in dirs + files):
            raise RuntimeError("Symlinks are not allowed in upstream data")
        for name in files:
            file = path / name
            if path.name == "__pycache__" and name.endswith(".pyc"):
                continue  # engine imports with a separate, empty cache prefix
            if not file.is_file():
                raise RuntimeError("Unexpected upstream file type")
            records.append(
                file.relative_to(root).as_posix().encode()
                + b"\0"
                + hashlib.sha256(file.read_bytes()).digest()
            )
    if hashlib.sha256(b"".join(sorted(records))).hexdigest() != TREE_SHA256:
        raise RuntimeError("Unverified upstream files: missing, extra or modified content")
    return UPSTREAM_SHA


def raise_error(error):
    raise error
