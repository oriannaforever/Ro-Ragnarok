#!/usr/bin/env bash
# Only on a private, authorized machine with loopback MCP running.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
url="${1:-http://127.0.0.1:8766/mcp}"
python -m pip check
python -m compileall -q ./*.py tests scripts
python capture_native.py
sha256sum -c fixtures/native.sha256
run=$(mktemp -d .private/verification.XXXXXX)
echo "Private reports: $run"
RO_NATIVE_TESTS=1 python -m unittest discover -s tests -v 2>&1 | tee "$run/tests.txt"
for f in physical magic swapped; do
    python verify_native.py ".private/native/$f.json" > "$run/$f.json"
    python preflight.py --fixture ".private/native/$f.json" --mcp-url "$url" > "$run/$f-live.json"
    echo "$f: native and live parity OK"
done
python contract.py "$url" | tee "$run/contract.json"
if [[ -f .private/character-regression.json && "$url" == http://127.0.0.1:*/mcp ]]; then
    python verify_character.py "$url" | tee "$run/character.json"
fi
