"""Private only: execute using RO_NATIVE_TESTS=1 after capture_native.py."""

import json
import os
import unittest
from pathlib import Path

import analysis_tools
import build_tools
import engine
from parity import check_native


def fixture(name):
    return json.loads(Path(".private/native", name + ".json").read_text())


def build(name="physical"):
    return build_tools.create_build(**fixture(name)["inputs"])


def calculate(request):
    return engine.calculate(request["build"], request["overrides"])


@unittest.skipUnless(os.getenv("RO_NATIVE_TESTS") == "1", "Private native data required")
class NativeTests(unittest.TestCase):
    def test_independent_references(self):
        for case in ("physical", "magic", "swapped"):
            with self.subTest(case=case):
                ref = fixture(case)
                actual = calculate(build(case))
                report = check_native(actual, ref)
                self.assertTrue(
                    report["all_match"], [f["primary_path"] for f in report["fields"] if not f["match"]]
                )
                self.assertTrue(actual["effect_trace"])
                self.assertTrue(actual["status"]["aspd"]["supported"])
                self.assertTrue(actual["damage"]["skill_timing"]["available"])

    def test_clear_combo_and_recalculate(self):
        request = build()
        original = calculate(request)
        change = json.loads(Path("fixtures/replacement.json").read_text())
        swap = engine.prepare_build(request["build"], change)
        self.assertFalse(swap["右手(武器)"])
        self.assertEqual(swap["右手(武器)_階級"], "N")
        self.assertTrue(all(not swap[f"右手(武器)_card{i}"] for i in range(1, 5)))
        new = engine.calculate(swap, request["overrides"])
        self.assertTrue(check_native(new, fixture("swapped"))["all_match"])
        self.assertTrue(original["equipment"]["triggered_combo_ids"])
        self.assertFalse(new["equipment"]["triggered_combo_ids"])
        self.assertEqual(original["damage"], calculate(request)["damage"])

    def test_effects_are_active(self):
        args = fixture("physical")["inputs"]
        ref = calculate(build())
        for key, new in [
            ("cards", [4004, 311449]),
            ("cards", [None, 311449, 311273, 311192]),
            ("grade", "N"),
            ("refine", 0),
        ]:
            with self.subTest(key=key, new=new):
                weapon = {**args["equipment"]["右手(武器)"], key: new}
                payload = engine.prepare_build(ref["build"], {"右手(武器)": weapon})
                res = engine.calculate(payload, fixture("physical")["overrides"])
                self.assertNotEqual(
                    ref["damage"]["base"] if key != "cards" else ref["effect_trace"],
                    res["damage"]["base"] if key != "cards" else res["effect_trace"],
                )
        self.assertNotEqual(
            ref["stat_summary"],
            calculate(build_tools.create_build(**{**args, "buff_ids": []}))["stat_summary"],
        )

    def test_target_defenses(self):
        request = build("magic")
        m = calculate(request)
        for key in ("mdef", "mres"):
            x = engine.calculate({**request["build"], key: 0}, request["overrides"])
            self.assertGreater(x["damage"]["total_damage"], m["damage"]["total_damage"])
        target = engine.monster(21064)["data"]
        self.assertEqual(target["size_id"], 0)
        self.assertTrue(
            calculate(build_tools.create_build(**{**fixture("magic")["inputs"], "monster_id": 21064}))[
                "damage_available"
            ]
        )

    def test_missing_and_unsupported(self):
        self.assertFalse(engine.monster(9999999)["available"])
        self.assertIsNone(engine.item(9999999))
        self.assertIsNone(engine.skill(9999999))
        self.assertEqual(engine.monsters("波利")[0]["id"], 1002)
        self.assertEqual(engine.skills("橫揮斬", 4255), [])
        self.assertGreater(engine.info(True)["item_count"], engine.info()["item_count"])
        for change in [
            {"monster_id": 9999999},
            {"job": 9999999},
            {"skill_id": 2},
            {"skill_level": 999},
            {"buff_ids": [999999999]},
            {"native_fields": {"formula_override": "1"}},
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                build_tools.create_build(**{**fixture("physical")["inputs"], **change})

    def test_invalid_equipment(self):
        for changes in [
            {"頭上": {"item": 600030}},
            {"鞋子": {"item": 470087, "cards": [4004]}},
            {"右手(武器)": {"item": 600030, "cards": [4004, 4004]}},
            {"右手(武器)": {"item": 600030, "cards": [4004, 311273]}},
            {"鞋子": {"item": 470087, "note": "custom"}},
        ]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                engine.prepare_build({}, changes)

    def test_invalid_native_input_paths(self):
        req = build()
        for patch in [
            {"JOB": 99999999},
            {"右手(武器)_note": "x"},
            {"鎧甲_equip": "unknown"},
            {"_roitemsearch_combat": {"ignore_slot_restrictions": True}},
            {"_roitemsearch_combat": {"formula_override": "1"}},
            {"鞋子_equip": ""},
            {"size": 9},
            {"STR": True},
            {"mres": None},
        ]:
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                engine.calculate({**req["build"], **patch}, req["overrides"])
        with self.assertRaises(ValueError):
            engine.calculate({}, req["overrides"])

    def test_batch_replacement(self):
        req = build()
        change = json.loads(Path("fixtures/replacement.json").read_text())
        result = engine.compare(
            req["build"],
            [
                {"label": "swap", "equipment": change},
                {"label": "reset", "equipment": {}},
                {"label": "different", "patch": {"def": 300}},
                {"label": "blocked", "patch": {"鞋子_equip": ""}},
            ],
            req["overrides"],
        )
        swapped, reset, other, blocked = result["variants"]
        self.assertEqual(
            swapped["summary"]["maximum"], fixture("swapped")["reference"]["damage_total_damage"]
        )
        self.assertEqual(reset["maximum_change_pct"], 0)
        self.assertNotIn("maximum_change_pct", other)
        self.assertIn("error", blocked)
        groups = {k: [v, fixture("physical")["inputs"]["equipment"][k]] for k, v in change.items()}
        ranked = analysis_tools.optimize(req["build"], groups, req["overrides"])
        self.assertEqual((ranked["clean_count"], ranked["error_count"]), (4, 0))
        self.assertEqual(ranked["ranked"][0]["maximum"], result["baseline"]["maximum"])
