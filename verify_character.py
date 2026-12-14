"""Owner-only, loopback MCP regression. Do not print or send this case to external hosts."""

import asyncio
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

from live_check import call, connect

CASE = Path(".private/character-regression.json")


async def verify(url):
    if urlsplit(url).hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("The private regression is limited to loopback")
    fixture = json.loads(CASE.read_text())
    async with connect(url, retry_rejected=True) as session:
        inputs = fixture["inputs"]
        cases = []
        for row in fixture["cases"]:
            request = await call(session, "create_character_build", **{**inputs, "skill_id": row["skill_id"]})
            cases.append((row, request))

        async def run(row, request):
            result = await call(
                session,
                "calculate_build",
                build=request["build"],
                overrides=request["overrides"],
                detailed=True,
            )
            trace = result["character_trace"]
            d = result["damage"]
            if not all(
                (
                    result["calculation_status"] == "partial",
                    result["unresolved_items"],
                    result["include_kro"] is False,
                    d["total_damage"] == row["total"] == d["total_damage_min"],
                    d["skill"]["hits"] == row["hits"],
                    d["segments"][0]["damage_by_hit"] == row["per_hit"],
                    trace["defenses"]["mdef"]["raw"] == 100,
                    trace["effective_skill_levels"]["5450"] == 10,
                    len(trace["point_groups"]) == 3,
                    trace["weapon"]["level"] > 0,
                    trace["combat_state"]["ap"] == inputs["combat_state"]["ap"],
                    len(trace["items"])
                    == sum(1 + len(v.get("cards", [])) for v in inputs["equipment"].values()),
                )
            ):
                raise RuntimeError("Owner case failed")
            return result["adapter_version"]

        versions = await asyncio.gather(*(run(*case) for case in cases))
        first = cases[0][1]
        changed = await call(session, "prepare_build", native=first["build"], equipment={"服飾斗篷": None})
        if (
            changed["learned_skills"] != first["build"]["learned_skills"]
            or "服飾斗篷_card1" in changed["item_ids"]
        ):
            raise RuntimeError("Replacement state mismatch")

        # Deliberately overlap distinct builds on a single authenticated session.
        # Active and waiting requests are bounded by the gateway.
        async def different(build):
            res = await call(session, "calculate_build", build=build)
            return res["damage"]["total_damage"]

        values = await asyncio.gather(
            *(different(b) for b in (first["build"], changed, first["build"], changed))
        )
        if values[0] != values[2] or values[1] != values[3] or values[0] == values[1]:
            raise RuntimeError("Concurrent results or state mismatch")
        print(
            json.dumps(
                {
                    "adapter": versions[0],
                    "private_cases": len(versions),
                    "concurrent": len(values),
                    "passed": True,
                }
            )
        )


if __name__ == "__main__":
    asyncio.run(verify(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8766/mcp"))
