"""Optional Landgris Worker adapter. No default public Worker or guessed formula.
Operator must supply a trusted and authorized compatible Worker URL.
"""

import json
import os
import urllib.error
import urllib.parse
import urllib.request

REFERENCE_COMMIT = "39d1fe89988330994bb72f3c1d6f563c343ce330"
PATHS = {"atk": "/compute-atk", "matk": "/compute-matk", "aspd": "/compute-aspd"}
MAX_BYTES = 2_000_000


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("Worker redirect refused; configure the exact authorized base URL")


def status():
    return {
        "configured": bool(os.getenv("LANDGRIS_WORKER_URL")),
        "frontend_reference_commit": REFERENCE_COMMIT,
        "native_operations": list(PATHS),
        "worker_revision_verified": False,
        "note": "Requires operator-provided authorized Worker and exact native payload. No automatic payload conversion or public service configured.",
    }


def compute(operation, payload):
    if operation not in PATHS:
        raise ValueError("Unsupported native operation")
    if not isinstance(payload, dict) or not payload:
        raise ValueError("A complete native Landgris input object is required")
    base = os.getenv("LANDGRIS_WORKER_URL", "").rstrip("/")
    if not base:
        raise RuntimeError("Landgris Worker is not configured; cannot perform second-engine computation")
    u = urllib.parse.urlparse(base)
    if (
        u.scheme not in ("http", "https")
        or not u.hostname
        or u.username
        or u.password
        or u.query
        or u.fragment
        or (u.scheme == "http" and u.hostname not in ("localhost", "127.0.0.1", "::1"))
    ):
        raise ValueError(
            "Worker must use HTTPS, or HTTP on loopback only, without credentials/query/fragment"
        )
    body = json.dumps(payload, allow_nan=False, ensure_ascii=False).encode()
    if len(body) > MAX_BYTES:
        raise ValueError("Native payload too large")
    req = urllib.request.Request(
        base + PATHS[operation],
        data=body,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    with urllib.request.build_opener(NoRedirect()).open(req, timeout=20) as resp:
        raw = resp.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Worker response too large")

    def reject_constant(s):
        raise ValueError("Non-finite worker result: " + s)

    result = json.loads(raw, parse_constant=reject_constant)
    if not isinstance(result, dict) or result.get("error") or not result:
        raise RuntimeError("Worker did not return a usable calculation: " + str(result)[:300])
    return {
        "operation": operation,
        "source": "operator-configured Landgris-compatible Worker",
        "worker_revision_verified": False,
        "frontend_reference_commit": REFERENCE_COMMIT,
        "native_result": result,
        "warning": "One native operation only; skill-specific multi-call and frontend post-processing may be required. Not automatically comparable to Python total damage.",
    }
