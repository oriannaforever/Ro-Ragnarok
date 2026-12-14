#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
python setup_upstream.py
mkdir -p .private/wheels .private/secrets
python -m pip download --only-binary=:all: -r requirements.txt -d .private/wheels
if [[ ! -e .private/snapshot ]]; then
    stage=$(mktemp -d .private/stage.XXXXXX)
    git -C upstream archive HEAD | tar -x -C "$stage"
    RO_UPSTREAM="$stage" python -c 'from integrity import verify; verify()'
    chmod -R a=rX "$stage"
    mv -Tn "$stage" .private/snapshot
fi
RO_UPSTREAM=.private/snapshot python -c 'from integrity import verify; verify()'
if [[ ! -f .private/secrets/access.json ]]; then
    python scripts/new_access.py
    install -m 0444 .private/access.json .private/secrets/access.json
fi
chmod 0755 .private/secrets
docker build --network=none -t "${RO_IMAGE:-ro-mcp:0.6.0-alpha.2}" .
