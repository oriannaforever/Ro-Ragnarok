#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
python3.12 -m venv .venv
. .venv/bin/activate
python setup_upstream.py
python -m pip install --only-binary=:all: -r requirements.txt
python -m pip check
python cli.py info
