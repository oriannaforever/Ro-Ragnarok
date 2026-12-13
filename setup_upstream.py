"""Fetch once; never reset or update a checkout in place."""

import subprocess

from integrity import UPSTREAM, UPSTREAM_SHA, git, verify

if __name__ == "__main__":
    if not UPSTREAM.exists():
        subprocess.run(
            [
                "git",
                "clone",
                "--no-checkout",
                "https://github.com/z2911902/ROItemSearchApp.git",
                str(UPSTREAM),
            ],
            check=True,
        )
        git("checkout", "--detach", UPSTREAM_SHA)
    if git("status", "--porcelain") or git("rev-parse", "HEAD") != UPSTREAM_SHA:
        raise SystemExit("Existing checkout differs. Preserve it and choose a fresh RO_UPSTREAM.")
    print("Verified upstream", verify(), "at", UPSTREAM)
