"""Native state regressions. The owner's complete case is an ignored local input."""

import copy
import json
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import analysis_tools
import build_tools
import character_state as state
import engine

ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / ".private" / "character-regression.json"
NATIVE = os.environ.get("RO_NATIVE_TESTS") == "1"
STONES = {
    "服飾頭上": (19955, 312403),
    "服飾頭中": (20215, 312404),
    "服飾頭下": (31731, 312405),
    "服飾斗篷": (20727, 312694),
}
COMBOS = {2000004394, 2000004395, 2000004396}


def synthetic(**changes):
    args = json.loads((ROOT / "fixtures/magic.json").read_text())
    args.update(
        job=4307,
        equipment={},
        buff_ids=[],
        skill_id=5456,
        skill_level=1,
        learned_skills={"5450": 5, "5456": 1},
    )
    return {**args, **changes}


def calculate(args):
    req = build_tools.create_build(**args)
    return engine.calculate(req["build"], req["overrides"])


def stone_set():
    return {k: {"item": i, "cards": [v]} for k, (i, v) in STONES.items()}


def desktop(args):
    """Use the native, unmodified desktop tree note path with original item tables."""
    core, rt, slots = engine.load_engine()
    levels = args["learned_skills"]
    raw = copy.deepcopy(args)
    raw.pop("learned_skills")
    raw.pop("combat_state", None)
    if "buffs" in raw:
        raw["buff_ids"] = [b["id"] for b in raw.pop("buffs")]
    for spec in raw["equipment"].values():
        spec.pop("unresolved_enchants", None)
    req = build_tools.create_build(**raw)
    native = {k: v for k, v in req["build"].items() if k not in state.FIELDS}
    # The native desktop loads random options from the equipment notes.
    templates = core.build_stage13_lapine_runtime(rt.data_dir, rt.data.parsed_items)["enchant_names"]
    for part, entries in req["build"].get("confirmed_options", {}).items():
        native[part + "_note"] = "\n".join(
            core._stage13_replace_percent_tokens(templates[e["code"]], str(e["value"])) for e in entries
        )
    code_ids = core.stage19_load_skill_csv_maps(rt.data_dir)[0]
    native["技能_note"] = core.stage19_build_enable_skill_note(
        {code: levels.get(str(sid), 0) for code, sid in code_ids.items()}, code_ids
    )
    return core.calculate_character_build(
        native, runtime=rt, refine_parts=slots, runtime_overrides=req["overrides"]
    ).to_dict()


class Boundary(unittest.TestCase):
    def test_replacement_drops_only_selected_ids(self):
        rows = {1: {"name": "same"}, 2: {"name": "same"}}
        prior = {"learned_skills": {"1": 1}}
        with self.assertRaisesRegex(ValueError, "Candidate IDs"):
            engine.apply_slots(prior, {"a": {"item": "same"}}, rows, {"a"})
        built = engine.apply_slots(prior, {"a": {"item": 2}}, rows, {"a"})
        self.assertEqual(built["item_ids"], {"a_equip": 2})
        self.assertEqual(
            engine.apply_slots(built, {"a": None}, rows, {"a"})["learned_skills"], prior["learned_skills"]
        )
        self.assertNotIn("item_ids", engine.apply_slots(built, {"a": None}, rows, {"a"}))

    def test_reject_combat_injection(self):
        for fields in ({"ap": -1}, {"ap": False}, {"rescue_angel": "true"}, {"raw": "UseSkill(1)"}):
            with self.assertRaises(ValueError):
                state.validate_state(fields)


@unittest.skipUnless(NATIVE, "Private native data required")
class Character(unittest.TestCase):
    def test_precast_hat_and_expiry(self):
        spell = {"name": "魔法醒悟3", "cast_item": {"item": 400551, "refine": 12}}
        weapon = {"右手(武器)": {"item": 640034, "refine": 12}}
        before = calculate(synthetic(equipment=weapon))
        req = build_tools.create_build(**synthetic(
            equipment={**weapon, "頭上": spell["cast_item"]},
            buffs=[{**spell, "elapsed_seconds": 119}],
        ))
        changed = engine.prepare_build(req["build"], {"頭上": None})
        now = engine.calculate(changed, req["overrides"])
        trace = now["character_trace"]
        active, = trace["buff_status"]
        self.assertEqual((active["actual_level"], active["available_level"], active["remaining_seconds"]), (3, 0, 1))
        self.assertTrue(active["active"])
        self.assertNotIn("2206", trace["effective_skill_levels"])
        self.assertNotIn("頭上_equip", trace["items"])
        self.assertEqual(trace["point_budget"], before["character_trace"]["point_budget"])
        self.assertEqual(now["calculation_status"], "complete")
        self.assertEqual(now["damage"], calculate(synthetic(equipment=weapon, buff_ids=[355]))["damage"])
        self.assertGreater(now["damage"]["total_damage_min"], before["damage"]["total_damage_min"])
        expired = calculate(synthetic(equipment=weapon, buffs=[{**spell, "elapsed_seconds": 120}]))
        self.assertEqual(expired["damage"], before["damage"])
        self.assertFalse(expired["character_trace"]["buff_status"][0]["active"])
        for bad in [
            {"cast_item": {"item": 400551, "refine": 11}},
            {"cast_item": {"item": 400724, "refine": 12}},
            {"cast_item": {"item": 400551, "refine": 12, "note": "anything"}},
            {"name": "魔法省悟", "level": 4}, {"name": "赎罪3"}, {"level": 2},
            {"elapsed_seconds": -1}, {"elapsed_seconds": True},
        ]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                calculate(synthetic(buffs=[{**spell, **bad}]))

    def test_ring_checkbox_and_level_priority(self):
        ring = {"item": "炽天使LT"}
        gear = {"飾品右": ring}
        off = calculate(synthetic(equipment=gear))
        self.assertFalse(off["character_trace"]["buff_status"][0]["active"])
        self.assertEqual(off["character_trace"]["defenses"]["mdef"]["raw"], 10)
        for grade, selector, granted, actual in [
            ("N", {"buff_ids": [340]}, 3, 3),
            ("D", {"buffs": [{"name": "贖罪"}]}, 3, 3),
            ("A", {"buffs": [{"name": "赎罪"}]}, 5, 5),
            ("A", {"buffs": [{"name": "赎罪 Lv.3"}]}, 5, 3),
        ]:
            ring["grade"] = grade
            req = build_tools.create_build(**synthetic(equipment=gear, **selector))
            out = engine.calculate(req["build"], req["overrides"])["character_trace"]
            status, = out["buff_status"]
            self.assertEqual((status["available_level"], status["actual_level"]), (granted, actual))
            self.assertTrue(status["active"])
            self.assertEqual(status["ignore_def_mdef_pct"], actual * 5)
            self.assertEqual(out["defenses"]["mdef"]["raw"], (10 if grade == "N" else 15) + actual * 5)
            self.assertEqual([r["value"] for r in out["buffs"][0]["contributions"]], [actual * 5] * 2)
            self.assertNotIn("2053", req["build"]["learned_skills"])
            changed = engine.prepare_build(req["build"], {"飾品右": None})
            after = engine.calculate(changed, req["overrides"])["character_trace"]["buff_status"][0]
            self.assertEqual((after["available_level"], after["actual_level"]), (0, actual))
        expired = calculate(synthetic(buffs=[{"id": 340, "level": 3, "elapsed_seconds": 210}]))
        self.assertEqual(expired["character_trace"]["defenses"]["mdef"]["raw"], 0)
        self.assertFalse(expired["character_trace"]["buff_status"][0]["active"])

    def test_chat_lookup_and_updated_data(self):
        self.assertEqual(engine.buffs("魔法醒悟3")[0]["id"], 355)
        self.assertEqual(engine.buffs("赎罪3")[0]["id"], 340)
        self.assertEqual(engine.skill(2053)["buff"]["levels"][3]["ignore_def_mdef_pct"], 15)
        self.assertEqual(engine.skill(2206)["buff"]["levels"][3]["duration_seconds"], 120)
        self.assertEqual(engine.search("炽天使LT")["items"][0]["item_id"], 491123)
        self.assertEqual(engine.item(400551)["buff_grant"]["min_refine"], 12)
        self.assertEqual(engine.monster(22527)["data"]["monster_id"], 22527)

    def test_skill_boundaries(self):
        for lv in (
            {"5450": 11},
            {"5450": -1},
            {"5450": True},
            {"5450": 1.5},
            {"05450": 1},
            {"0": 1},
            {"5216": 1},
            {"5450) end": 2},
        ):
            with self.subTest(lv=lv), self.assertRaises(ValueError):
                build_tools.create_build(**synthetic(learned_skills=lv))
        missing = calculate(synthetic(learned_skills={"5456": 1}))
        self.assertTrue(any("requires 5450" in w for w in missing["warnings"]))
        self.assertEqual(missing["calculation_status"], "partial")
        self.assertEqual(state.learnable(4307, False, "超越極限", 2)[0]["skill_id"], 5075)
        self.assertEqual(state.learnable(4307, False, "HN_BREAKINGLIMIT", 2)[0]["skill_id"], 5461)

    def test_no_untrusted_notes_or_metadata(self):
        build = build_tools.create_build(**synthetic(equipment=stone_set()))["build"]
        for patch in [
            {"技能_note": "EnableSkill(5450,10)"},
            {"item_ids": {}},
            {"item_ids": {"服飾頭上_card1": 312404}},
            {"item_ids": {"技能_note": 312403}},
            {"calculation_source": {}},
            {"learned_skills": {"5450": "10"}},
        ]:
            with self.assertRaises(ValueError):
                engine.calculate({**build, **patch})
        for key in (1001327, "超級初學者石(頭上)", 312404):
            with self.assertRaises(ValueError):
                engine.prepare_build({}, {"服飾頭上": {"item": 19955, "cards": [key]}})
        with self.assertRaises(ValueError):
            engine.prepare_build({}, {"影子手套": {"item": 24744, "refine": 1}})

    def test_stones_and_grants(self):
        levels = {"5077": 5, "5450": 10, "5456": 1, "5457": 10}
        naked = calculate(synthetic(learned_skills=levels))
        carriers = {k: {"item": i} for k, (i, _) in STONES.items()}
        plain = calculate(synthetic(learned_skills=levels, equipment=carriers))
        self.assertEqual(plain["damage"], naked["damage"])
        self.assertEqual(plain["status"], naked["status"])
        args = synthetic(learned_skills=levels, equipment=stone_set())
        output = calculate(args)
        self.assertEqual(output["damage"], desktop(args)["damage"])
        self.assertTrue(COMBOS <= set(output["equipment"]["triggered_combo_ids"]))
        for part, (_, sid) in STONES.items():
            info = output["character_trace"]["items"][part + "_card1"]
            self.assertEqual((info["id"], info["script_source"]), (sid, "TW"))
            self.assertEqual(len(info["candidates"]), 2)
        terms = {
            (e["name"], v) for e in output["effect_trace"] for v, src in e["entries"] if "初學者石" in src
        }
        for element in "水風念":
            self.assertIn((element + "屬性 的魔法傷害", 10), terms)
        for name in ("雷鳴術風暴", "新霜凍術", "念力連擊攻擊"):
            self.assertIn((f"技能【{name}】傷害(裝備段)", 10), terms)
        self.assertTrue({("變動詠唱時間", -15), ("S.MATK", 5), ("對 全屬性 對象的魔法傷害", 15)} <= terms)

    def test_buffs_active_and_levels(self):
        args = synthetic(
            buffs=[{"name": "贖罪", "level": 3}, {"id": 355, "level": 3}],
            combat_state={"ap": 200, "no_death_bonus": True},
        )
        out = calculate(args)
        b = {a["name"]: a for a in out["character_trace"]["buffs"]}
        self.assertEqual(b["贖罪"]["actual_level"], 3)
        self.assertEqual(out["character_trace"]["defenses"]["mdef"]["raw"], 15)
        self.assertIsNone(b["魔法省悟"]["actual_level"])
        self.assertTrue(b["魔法省悟"]["active"])
        self.assertIn("無死亡獎勵", b)
        self.assertNotIn("突破規矩", b)
        self.assertEqual(
            out["damage"], calculate({**args, "combat_state": {"ap": 0, "no_death_bonus": True}})["damage"]
        )
        for patch in [
            {"buffs": [{"id": 340, "level": 6}]},
            {"buffs": [{"id": 340}, {"name": "贖罪"}]},
            {"buffs": [{"id": 340, "name": "贖罪"}]},
            {"buff_ids": [340]},
            {"buffs": [{"name": "魔法省悟", "level": 9}]},
            {"buffs": [{"id": 3043071}], "combat_state": {"no_death_bonus": False}},
        ]:
            with self.assertRaises(ValueError):
                calculate({**args, **patch})

    def test_confirmed_random_affix_cannot_leak(self):
        option = {"box": "Cursed_Blood", "source": "game_ui", "code": "VAR_PLUSASPDPERCENT", "value": 3}
        for update in (
            {"code": "VAR_PLUSASPD"},
            {"line": 1},
            {"value": 6},
            {"source": "guess"},
            {"box": "Gold_Statue"},
            {"code": "raw"},
            {"value": False},
            {"value": "2)"},
        ):
            with self.assertRaises(ValueError):
                engine.prepare_build(
                    {}, {"左手(盾牌)": {"item": 28945, "confirmed_options": [{**option, **update}]}}
                )
        shield = {"item": 28945}
        plain = calculate(synthetic(equipment={"左手(盾牌)": shield}))
        out = calculate(synthetic(equipment={"左手(盾牌)": {**shield, "confirmed_options": [option]}}))
        self.assertNotEqual(out["status"]["aspd"]["value"], plain["status"]["aspd"]["value"])
        self.assertFalse(out["build"]["左手(盾牌)_note"])
        self.assertEqual(engine.calculate(out["build"])["status"], out["status"])
        swapped = engine.prepare_build(out["build"], {"左手(盾牌)": shield})
        self.assertNotIn("confirmed_options", swapped)
        self.assertEqual(engine.calculate(swapped)["status"], plain["status"])

    def test_replacement_serialization_compare_optimize(self):
        args = synthetic(equipment=stone_set(), combat_state={"ap": 200}, buffs=[{"id": 340, "level": 3}])
        original = calculate(args)
        build = json.loads(json.dumps(original["build"]))
        self.assertEqual(original["damage"], engine.calculate(build)["damage"])
        changes = {"服飾斗篷": None}
        swapped = engine.prepare_build(build, changes)
        for field in ("learned_skills", "combat_state", "buffs", "服飾頭上_card1", "_roitemsearch_combat"):
            self.assertEqual(build[field], swapped[field])
        self.assertNotIn("服飾斗篷_card1", swapped["item_ids"])
        second = engine.calculate(swapped)
        self.assertFalse(COMBOS.intersection(second["equipment"]["triggered_combo_ids"]))
        self.assertTrue(analysis_tools.trace_delta(original, second)["changed_effect_sources"])
        compared = engine.compare(build, [{"equipment": changes, "label": "swap"}], detailed=True)
        self.assertEqual(compared["variants"][0]["result"]["damage"], second["damage"])
        opt = analysis_tools.optimize(build, {"服飾斗篷": [None, stone_set()["服飾斗篷"]]}, max_evaluations=2)
        self.assertEqual(opt["error_count"], 0)
        self.assertEqual(
            {r["maximum"] for r in opt["ranked"] + opt["flagged_not_ranked"]},
            {x["damage"]["total_damage"] for x in [original, second]},
        )

    def test_weapon_level_refine_and_dispersion(self):
        for item, level in ((1607, 2), (1611, 3), (550010, 4), (550055, 5)):
            with self.subTest(weapon=item):

                def run(refine, buffs, item=item, level=level):
                    output = calculate(
                        synthetic(equipment={"右手(武器)": {"item": item, "refine": refine}}, buff_ids=buffs)
                    )
                    self.assertEqual(output["character_trace"]["weapon"]["level"], level)
                    return output["damage"]

                plain = run(0, [])
                refined = run(7, [])
                active = run(7, [355])
                self.assertNotEqual(plain["total_damage"], refined["total_damage"])
                self.assertLess(refined["total_damage_min"], refined["total_damage"])
                self.assertEqual(active["total_damage"], refined["total_damage"])
                self.assertGreater(active["total_damage_min"], refined["total_damage_min"])
                # At +7, tiers 2–4 retain over-refine spread even with the skill on.
                self.assertEqual(active["total_damage_min"] == active["total_damage"], level == 5)

    def test_concurrent_states(self):
        def call(i):
            out = calculate(
                synthetic(learned_skills={"5450": i, "5456": 1}, buff_ids=[355] if i == 10 else [])
            )
            return out["character_trace"]["effective_skill_levels"]["5450"], bool(
                out["character_trace"]["used_skills"]
            )

        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(list(pool.map(call, [10, 5, 10, 5])), [(10, True), (5, False)] * 2)


@unittest.skipUnless(NATIVE and CASE.is_file(), "Owner-only fixture not mounted")
class PrivateCharacter(unittest.TestCase):
    def test_owner_case(self):
        fixture = json.loads(CASE.read_text())
        base = fixture["inputs"]
        self.assertEqual(len(base["learned_skills"]), 43)
        self.assertEqual(
            base["target"], build_tools.from_monster(engine.monster(fixture["target_reference"])["data"])
        )
        general = calculate({**base, "target": {**base["target"], "class": 0, "mdef": 300, "mres": 100}})
        defense = general["character_trace"]["defenses"]
        self.assertEqual((defense["mdef"]["class"], defense["mdef"]["overflow"]), (20, 20))
        self.assertEqual(defense["mdef"]["multiplier"], 1)
        self.assertLess(defense["mres"]["multiplier"], 1)
        normal = {k: v for k, v in base["equipment"].items() if not k.startswith(("影子", "服飾"))}
        with_shadow = {k: v for k, v in base["equipment"].items() if not k.startswith("服飾")}
        ordinary = calculate({**base, "equipment": normal})
        shadow = calculate({**base, "equipment": with_shadow})
        self.assertEqual(
            shadow["character_trace"]["defenses"]["mdef"]["raw"]
            - ordinary["character_trace"]["defenses"]["mdef"]["raw"],
            70,
        )
        self.assertFalse(COMBOS.intersection(shadow["equipment"]["triggered_combo_ids"]))
        for row in fixture["cases"]:
            sid = row["skill_id"]
            with self.subTest(skill=sid):
                old = calculate({**fixture["before"], "skill_id": sid})
                self.assertEqual(old["damage"]["total_damage"], row["old"])
                self.assertEqual(old["character_trace"]["defenses"]["mdef"]["overflow"], 10)
                self.assertEqual(old["calculation_status"], "partial")
                args = {**base, "skill_id": sid}
                full = calculate(args)
                d = full["damage"]
                self.assertEqual(d["total_damage"], row["total"])
                self.assertEqual(d["total_damage_min"], row["total"])
                self.assertEqual(full["calculation_status"], "partial")
                self.assertTrue(full["unresolved_items"])
                self.assertEqual(d["skill"]["hits"], row["hits"])
                for segment in ("raw_segments", "segments"):
                    self.assertEqual(len(d[segment]), 1)
                    hit = d[segment][0]
                    self.assertEqual(hit["damage_by_hit"], row["per_hit"])
                    self.assertEqual(hit["damage_by_hit"] * abs(row["hits"]), d["total_damage"])
                info = full["character_trace"]
                self.assertEqual(info["effective_skill_levels"]["5450"], 10)
                for key in ("2206", "2053"):
                    self.assertEqual(info["skills"][key]["learned"], 0)
                    self.assertEqual(info["skills"][key]["effective"], 3)
                    self.assertTrue(info["skills"][key]["matching_grant_sources"])
                self.assertEqual(info["skills"]["5462"]["learned"], 1)
                self.assertEqual(info["weapon"]["level"], 5)
                self.assertEqual(info["effective_skill_levels"].get("5461", 0), 0)
                self.assertEqual(info["items"]["影子手套_equip"]["id"], 24744)
                self.assertEqual(info["defenses"]["mdef"]["raw"], 100)
                self.assertEqual(info["defenses"]["mres"]["raw"], 0)
                self.assertTrue(
                    any(
                        "影子仙境" in src and "手套" in src and value == 70
                        for e in full["effect_trace"]
                        for value, src in e["entries"]
                    )
                )
                for key in ("43", "248", "5075", "5077", "5450"):
                    self.assertTrue(info["skills"][key]["contributions"])
                raw = {**args, "buff_ids": [r["id"] for r in args["buffs"]], "combat_state": {}}
                raw.pop("buffs")
                control = calculate(raw)
                ref = desktop(raw)
                for field in ("damage", "status", "stat_summary", "armor_bonus"):
                    self.assertEqual(control[field], ref[field])
                self.assertEqual(d["total_damage"], ref["damage"]["total_damage"])
                off = calculate({**args, "buffs": [r for r in args["buffs"] if r["id"] != 355]})["damage"]
                self.assertEqual(
                    (off["total_damage_min"], off["total_damage"]),
                    (row["without_recognition_min"], row["total"]),
                )
                no_self = {**raw, "learned_skills": {**raw["learned_skills"], "5450": 0}}
                zero = desktop(no_self)["damage"]
                self.assertEqual(calculate(no_self)["damage"], zero)
                self.assertLess(zero["total_damage"], row["total"])
                rescue = calculate({**args, "combat_state": {**args["combat_state"], "rescue_angel": True}})
                self.assertGreater(rescue["damage"]["total_damage"], row["total"])
                self.assertNotIn("5076", info["supplements"])
                self.assertIn("5076", rescue["character_trace"]["supplements"])
