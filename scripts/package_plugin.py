"""Build an allowlisted private candidate. No local config, code, tokens or database."""

import argparse
import json
import re
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
FILES = (".codex-plugin/plugin.json", ".mcp.json", "assets/icon.svg", "skills/equipment/SKILL.md")


def package(origin=None, client_id=None):
    entries = {name: (ROOT / "plugin" / name).read_bytes() for name in FILES}
    manifest = json.loads(entries[FILES[0]])
    cfg = json.loads(entries[FILES[1]])
    endpoint = cfg["mcpServers"]["ro-equipment"]
    if origin is not None:
        u = urlsplit(origin)
        if (
            u.scheme != "https"
            or not u.hostname
            or u.path
            or u.query
            or u.fragment
            or u.username is not None
            or u.hostname.endswith(".invalid")
            or not re.fullmatch("[A-Za-z0-9.-]+(:[0-9]+)?", u.netloc)
        ):
            raise ValueError("An approved bare HTTPS origin is required")
        endpoint["url"] = origin + "/mcp"
        if client_id:
            if not re.fullmatch("[A-Za-z0-9._:-]{1,150}", client_id):
                raise ValueError("Use only a non-secret OAuth public client ID")
            endpoint["oauth"] = {"client_id": client_id}
    elif client_id:
        raise ValueError("Missing origin")
    entries[FILES[1]] = json.dumps(cfg, indent=2).encode()
    directory = ROOT / "dist"
    directory.mkdir(exist_ok=True)
    path = directory / ("ro-plugin-" + manifest["version"] + ("-candidate" if origin else "-draft") + ".zip")
    with ZipFile(path, "w") as output:
        for name, data in entries.items():
            output.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED)
    with ZipFile(path) as check:
        if (
            check.testzip()
            or set(check.namelist()) != set(FILES)
            or any(check.read(n) != entries[n] for n in FILES)
        ):
            raise RuntimeError("Invalid archive")
    return path


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--origin")
    cli.add_argument("--client-id")
    print(package(**vars(cli.parse_args())))
