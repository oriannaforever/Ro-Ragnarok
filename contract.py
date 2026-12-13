"""Exercise the private MCP surface using captured data. Never contact an external Worker."""

import argparse
import asyncio
import json
from pathlib import Path

from live_check import TOOLS, call, connect
from parity import check_native


def verify(condition, message):
    if not condition:
        raise RuntimeError(message)


async def contract(url):
    names = set()
    async with connect(url) as session:

        async def use(tool, **args):
            names.add(tool)
            return await call(session, tool, **args)

        async def reject(tool, **args):
            reply = await session.call_tool(tool, args)
            verify(reply.isError, tool + " should have been rejected")
            names.add(tool)

        listed = (await session.list_tools()).tools
        verify(
            {t.name for t in listed} == TOOLS
            and all(
                t.annotations.readOnlyHint and not t.annotations.destructiveHint and t.outputSchema
                for t in listed
            ),
            "Incomplete MCP contract",
        )
        info = await use("engine_info")
        verify(info["revision_matches"] and info["item_count"] > 0, "No pinned runtime")
        tests = [
            (
                "search_items",
                dict(query="土波利卡片", part="右手(武器)", field_type="卡片", equipped_item_id=600030),
                lambda r: r["items"][0]["item_id"] == 4004,
            ),
            ("get_item", dict(item_id=600030), lambda r: r["description"] and r["effect_script"]),
            (
                "get_enchants",
                dict(item_id=600030, slot_id=2, query="橫揮斬"),
                lambda r: r["slots"][0]["entries"][0]["output_name"],
            ),
            ("search_jobs", dict(query="盧恩龍爵"), lambda r: r[0]["id"] == 4252),
            ("search_skills", dict(job_id=4252, query="橫揮斬"), lambda r: r[0]["skill_id"] == 5208),
            ("get_skill", dict(skill_id=5216), lambda r: r["hits"] == "8"),
            ("search_monsters", dict(query="21064"), lambda r: r[0]["id"] == 21064),
            ("get_monster", dict(monster_id=20994), lambda r: r["data"]["class_id"] == 1),
        ]
        buff = await use("search_skills", query="天使之賜福", buffs=True)
        verify(any(str(x["ids"]) == "10010" for x in buff["result"]), "BUFF lookup")
        for tool, args, test in tests:
            result = await use(tool, **args)
            verify(
                result["source"]["upstream_commit"] == info["upstream_commit"] and test(result["result"]),
                tool,
            )
        for tool, param in [
            ("get_monster", "monster_id"),
            ("get_item", "item_id"),
            ("get_skill", "skill_id"),
        ]:
            verify(not (await use(tool, **{param: 9999999}))["available"], tool + " missing data")
        results = {}
        base = overrides = None
        for case in ["physical", "magic", "swapped"]:
            fixture = json.loads(Path(".private/native", case + ".json").read_text())
            if case == "swapped":
                changes = json.loads(Path("fixtures/replacement.json").read_text())
                candidate = await use("prepare_build", native=base, equipment=changes)
                args = dict(build=candidate, overrides=overrides)
            else:
                created = await use("create_character_build", **fixture["inputs"])
                args = dict(build=created["build"], overrides=created["overrides"])
                if case == "physical":
                    base, overrides = args["build"], args["overrides"]
            out = await use("calculate_build", detailed=True, **args)
            check = check_native(out, fixture)
            verify(check["all_match"], case)
            results[case] = [out["damage"]["total_damage_min"], out["damage"]["total_damage"]]
        brief = await use("calculate_build", build=base, overrides=overrides)
        verify(
            brief["damage"]["total_damage"] == results["physical"][1] and "effect_trace" not in brief,
            "compact result",
        )
        verify(len(json.dumps(brief)) < len(json.dumps(out)) // 4, "oversize summary")
        page = await use("get_enchants", item_id=600030, slot_id=2, limit=1)
        slots = page["result"]["slots"]
        verify(
            len(slots) == 1 and slots[0]["slot_id"] == 2 and len(slots[0]["entries"]) == 1,
            "enchant pagination",
        )
        batch = await use(
            "compare_builds",
            base=base,
            overrides=overrides,
            variants=[{"label": "swap", "equipment": changes}, {"label": "reset", "equipment": {}}],
        )
        verify(
            batch["variants"][0]["summary"]["maximum"] == results["swapped"][1]
            and batch["variants"][1]["maximum_change_pct"] == 0,
            "state leak",
        )
        delta = await use("explain_build_difference", baseline=base, candidate=candidate, overrides=overrides)
        verify(delta["damage_change_percent"]["max"] < 0 and delta["changed_effect_sources"], "trace")
        page = await use("generate_equipment_candidates", slot="鞋子", query="灰狼", limit=2)
        ranked = await use(
            "optimize_equipment", base=base, groups={"鞋子": page["candidates"]}, overrides=overrides
        )
        verify(ranked["clean_count"] == 2 and ranked["evaluated"] == 2, "ranking")
        eq = await use(
            "compare_engine_snapshots", primary=out, reference=fixture["reference"], fields=fixture["fields"]
        )
        verify(eq["all_match"], "snapshot")
        disabled = await use("landgris_status")
        verify(not disabled["configured"], "Refusing a live Worker call")
        await reject("landgris_native_compute", operation="matk", payload={"test": True})
        await reject(
            "calculate_build",
            build={**base, "_roitemsearch_combat": {"formula_override": "1"}},
            overrides=overrides,
        )
        await reject(
            "compare_builds", base=base, overrides=overrides, variants=[{"label": str(i)} for i in range(5)]
        )
        await reject("optimize_equipment", base=base, groups={"鞋子": [None] * 17}, overrides=overrides)
        verify(names == TOOLS, "Untested tools")
        print(
            json.dumps(
                {
                    "tools_exercised": len(names),
                    "worker": "disabled, rejected as expected",
                    "damage": results,
                    "commit": info["upstream_commit"],
                }
            )
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    asyncio.run(contract(parser.parse_args().url))
