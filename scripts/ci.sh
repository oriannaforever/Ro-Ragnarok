#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python -m pip check
python -m compileall -q ./*.py tests scripts
python -m unittest discover -s tests -v
python tool_schemas.py | diff -u docs/tools.json -
python scripts/licenses.py | diff -u docs/dependencies.md -
python scripts/package_plugin.py
gitleaks git --no-banner --redact --log-opts=--all .
gitleaks dir --no-banner --redact --max-archive-depth 2 dist
pip-audit --no-deps --disable-pip --cache-dir "$PWD/.private/cache" -r requirements.lock
