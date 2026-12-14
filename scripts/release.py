"""Create local artifacts and link their hashes to a clean commit and tested local image."""

import hashlib
import io
import json
import subprocess
import sys
import tarfile
from pathlib import Path
from zipfile import ZipFile

from package_plugin import package


def output(*cmd):
    return subprocess.check_output(cmd, text=True).strip()


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def main(report):
    if output("git", "status", "--porcelain"):
        raise SystemExit("Commit reviewed changes first")
    revision = output("git", "rev-parse", "HEAD")
    version = json.loads(Path("plugin/.codex-plugin/plugin.json").read_text())["version"]
    plugin = package()
    source = Path("dist", f"ro-source-{version}.zip")
    subprocess.run(["git", "archive", "--format=zip", f"--output={source}", revision], check=True)
    with ZipFile(source) as archive:
        if archive.testzip() or any(
            name.split("/")[0] in {".private", "upstream", ".landgris", ".venv", ".git", ".env"}
            for name in archive.namelist()
        ):
            raise RuntimeError("Unexpected archive content")
    test = json.loads((report / "contract.json").read_text())
    if test["tools_exercised"] != 19 or not (report / "tests.txt").read_text().strip().endswith("OK"):
        raise RuntimeError("Missing test success")
    for case in ("physical", "magic", "swapped"):
        gate = json.loads((report / f"{case}-live.json").read_text())
        if not gate["passed"] or gate["checks"]["live_mcp"]["commit"] != test["commit"]:
            raise RuntimeError("Missing live parity")
    if Path(".private/character-regression.json").is_file():
        regression = json.loads((report / "character.json").read_text())
        if not regression.get("passed") or regression.get("adapter") != version:
            raise RuntimeError("Missing private character smoke test")
    container = output("docker", "compose", "ps", "-q", "calculator")
    image = output("docker", "inspect", "--format={{.Image}}", container)
    # Read the image's application directory via Docker, without changing the runtime UID.
    raw = subprocess.check_output(["docker", "cp", container + ":/app/.", "-"])
    with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
        files = {}
        for member in archive:
            entry = Path(member.name)
            if entry.is_absolute() or ".." in entry.parts:
                raise RuntimeError("Unexpected path in application archive")
            if member.isdir():
                continue
            if not member.isfile() or entry in files:
                raise RuntimeError("Duplicate or non-regular application file")
            files[entry] = hashlib.sha256(archive.extractfile(member).read()).hexdigest()
    required = {
        Path(name)
        for name in (
            "requirements.lock", "requirements.txt", "server.py", "engine.py", "character_state.py", "random_options.py", "tw_random_options.json",
            "fixtures/physical.json", "fixtures/magic.json", "fixtures/verification.json",
        )
    }
    if not required <= files.keys():
        raise RuntimeError("Missing application files")
    if any(not f.is_file() or digest(f) != h for f, h in files.items()):
        raise RuntimeError("Container differs from the checked-out files")
    meta = {
        "version": version,
        "git": revision,
        "local_image_id": image,
        "contract": test,
        "test_reports_sha256": {f.name: digest(f) for f in sorted(report.iterdir())},
        "artifacts_sha256": {f.name: digest(f) for f in (plugin, source)},
    }
    Path("dist/evidence.json").write_text(json.dumps(meta, indent=2) + "\n")
    print(revision, image, source, plugin)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
