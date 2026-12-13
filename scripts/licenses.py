"""Inventory the installed hashed runtime. Keep bundled notices for distribution review."""

import re
from importlib import metadata
from pathlib import Path

print("# Python 3.12 runtime inventory\n")
print("Installed distribution metadata. Verify wheel notices and bundled libraries before redistribution.\n")
print("| Package | Version | Licence metadata | Licence files in wheel |")
print("|---|---|---|---:|")
for name, version in re.findall(r"^([\w-]+)==(\S+)", Path("requirements.lock").read_text(), re.M):
    package = metadata.distribution(name)
    if package.version != version:
        raise RuntimeError(f"{name} version differs from lock")
    license_text = (
        package.metadata.get("License-Expression") or package.metadata.get("License") or "Review required"
    )
    files = sum(
        1
        for f in (package.files or [])
        if any(s in f.name.lower() for s in ("license", "licence", "copying", "notice"))
    )
    print("|", name, "|", version, "|", license_text.splitlines()[0].replace("|", "/"), "|", files, "|")
