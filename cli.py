"""Local deployment smoke-test interface; no MCP dependency needed for this command."""

import argparse
import json
from pathlib import Path

import analysis_tools
import build_tools
import engine

p = argparse.ArgumentParser()
p.add_argument(
    "command", choices=["info", "calculate", "compare", "prepare", "create", "optimize", "explain"]
)
p.add_argument("input", nargs="?", type=Path)
p.add_argument("--include-kro", action="store_true")
a = p.parse_args()
if a.command == "info":
    result = engine.info(a.include_kro)
else:
    if a.input is None:
        p.error("JSON input file is required")
    d = json.loads(a.input.read_text(encoding="utf-8-sig"))
    a.include_kro = a.include_kro or d.get("include_kro", False)
    if not isinstance(a.include_kro, bool):
        p.error("include_kro must be boolean")
    if a.command == "calculate":
        result = engine.calculate(d["build"], d.get("overrides"), a.include_kro)
    elif a.command == "prepare":
        result = engine.prepare_build(d["native"], d["equipment"], a.include_kro)
    elif a.command == "create":
        result = build_tools.create_build(**{**d, "include_kro": a.include_kro})
    elif a.command == "optimize":
        result = analysis_tools.optimize(
            d["base"],
            d["groups"],
            d.get("overrides"),
            a.include_kro,
            d.get("top", 10),
            d.get("objective", "maximum"),
            d.get("max_evaluations", 256),
        )
    elif a.command == "explain":
        result = analysis_tools.trace_delta(
            engine.calculate(d["baseline"], d.get("overrides"), a.include_kro),
            engine.calculate(d["candidate"], d.get("overrides"), a.include_kro),
        )
    else:
        result = engine.compare(
            d["base"], d["variants"], d.get("overrides"), a.include_kro, d.get("detailed", False)
        )
print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
