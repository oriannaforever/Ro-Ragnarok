"""Create local artifacts and link their hashes to a clean commit and tested local image."""

import hashlib
import json
import subprocess
import sys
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
    container = output("docker", "compose", "ps", "-q", "calculator")
    image = output("docker", "inspect", "--format={{.Image}}", container)
    script = 'import hashlib,json,pathlib;print(json.dumps({p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in pathlib.Path("/app").iterdir() if p.is_file()}))'
    files = json.loads(output("docker", "exec", container, "python", "-c", script))
    if not files or any(digest(Path(f)) != h for f, h in files.items()):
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
