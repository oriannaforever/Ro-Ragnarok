"""Report deployment prerequisites; never count synthetic adapter tests as native verification."""

import argparse
import asyncio
import importlib.util
import json
from pathlib import Path

import engine
from parity import check_native


def run(args):
    results = {}
    fixture = None
    try:
        info = engine.info()
        if not info["revision_matches"]:
            raise RuntimeError("Pinned revision mismatch")
        if not info["item_count"]:
            raise RuntimeError("Empty upstream database")
        results["native_runtime"] = {
            "ok": True,
            "version": info["core_version"],
            "item_count": info["item_count"],
            "commit": info["upstream_commit"],
        }
    except Exception as e:
        results["native_runtime"] = {"ok": False, "error": str(e)}
    results["mcp_sdk"] = {"ok": importlib.util.find_spec("mcp") is not None}
    if args.fixture:
        try:
            fixture = json.loads(args.fixture.read_text(encoding="utf-8-sig"))
            actual = engine.calculate(
                fixture["build"], fixture.get("overrides"), fixture.get("include_kro", False)
            )
            report = check_native(actual, fixture)
            results["independent_reference"] = {
                "ok": report["all_match"],
                "report": report,
                "note": "Reference must be independently captured; provenance not automatically verified.",
            }
        except Exception as e:
            results["independent_reference"] = {"ok": False, "error": str(e)}
    else:
        results["independent_reference"] = {
            "ok": False,
            "error": "No independently captured reference fixture supplied",
        }
    if args.mcp_url:
        try:
            from live_check import mcp_check

            results["live_mcp"] = {"ok": True, **asyncio.run(mcp_check(args.mcp_url, fixture))}
        except Exception as e:
            results["live_mcp"] = {"ok": False, "error": str(e)}
    else:
        results["live_mcp"] = {"ok": False, "error": "No live MCP endpoint supplied"}
    return {"passed": all(r["ok"] for r in results.values()), "checks": results}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--fixture", type=Path)
    p.add_argument("--mcp-url")
    a = p.parse_args()
    report = run(a)
    print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
    raise SystemExit(0 if report["passed"] else 1)
