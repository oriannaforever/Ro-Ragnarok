import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

import engine
from parity import compare_snapshots

ITEMS = {
    1: {"name": "Hat A", "base_name": "Hat A"},
    2: {"name": "Hat B", "base_name": "Hat B"},
    3: {"name": "Card", "base_name": "Card"},
}
SLOTS = {"頭上": {"slot": 10}, "右手(武器)": {"slot": 4}}


class AdapterTests(unittest.TestCase):
    def test_load_slots(self):
        self.assertEqual(engine.load_slots("refine_parts=" + repr(SLOTS)), SLOTS)

    def test_missing_slots(self):
        with self.assertRaises(RuntimeError):
            engine.load_slots("x=1")

    def test_whole_slot_replacement(self):
        base = {
            "頭上_equip": "Hat A",
            "頭上": 13,
            "頭上_階級": "A",
            "頭上_card1": "Card",
            "頭上_note": "old",
            "右手(武器)_equip": "other",
        }
        result = engine.apply_slots(base, {"頭上": {"item": 2, "refine": 12, "grade": "A"}}, ITEMS, SLOTS)
        self.assertEqual(result["頭上_equip"], "Hat B")
        self.assertEqual(result["頭上"], 12)
        self.assertEqual(result["頭上_card1"], "")
        self.assertEqual(result["頭上_note"], "")
        self.assertEqual(result["右手(武器)_equip"], "other")
        self.assertEqual(base["頭上_card1"], "Card")

    def test_cards_and_empty_slot(self):
        res = engine.apply_slots({}, {"頭上": {"item": "Hat B", "cards": [3]}}, ITEMS, SLOTS)
        self.assertEqual(res["頭上_card1"], "Card")
        res = engine.apply_slots(res, {"頭上": None}, ITEMS, SLOTS)
        self.assertEqual(res["頭上_equip"], "")
        self.assertEqual(res["頭上_card1"], "")

    def test_unknown_id(self):
        with self.assertRaises(ValueError):
            engine.resolve_name(999, ITEMS)

    def test_ambiguous_id(self):
        with self.assertRaises(ValueError):
            engine.resolve_name(1, {**ITEMS, 4: {"name": "Hat A"}})

    def test_unknown_slot(self):
        with self.assertRaises(ValueError):
            engine.apply_slots({}, {"bad": {"item": 1}}, ITEMS, SLOTS)

    def test_refine_validation(self):
        with self.assertRaises(ValueError):
            engine.apply_slots({}, {"頭上": {"item": 1, "refine": -1}}, ITEMS, SLOTS)

    def test_empty_card_validation(self):
        with self.assertRaises(ValueError):
            engine.apply_slots({}, {"頭上": {"item": None, "cards": [3]}}, ITEMS, SLOTS)

    def test_missing_damage_not_zero(self):
        self.assertFalse(engine.summary({"damage": None})["available"])
        self.assertIsNone(engine.relative(0, 5))

    def test_compare(self):
        def fake(b, *args):
            n = b.get("x", 100)
            return {
                "damage": {
                    "total_damage_min": n,
                    "total_damage": n * 2,
                    "skill": {"skill_id": 1, "level": 1},
                    "monster": {},
                }
            }

        with patch("engine.calculate", side_effect=fake):
            res = engine.compare({"x": 100}, [{"label": "test", "patch": {"x": 120}}])
        self.assertAlmostEqual(res["variants"][0]["maximum_change_pct"], 20)

    def test_compare_different_skill(self):
        def fake(b, *args):
            return {
                "damage": {
                    "total_damage_min": 1,
                    "total_damage": 2,
                    "skill": {"skill_id": b.get("x", 1)},
                    "monster": {},
                }
            }

        with patch("engine.calculate", side_effect=fake):
            res = engine.compare({}, [{"label": "test", "patch": {"x": 2}}])
        self.assertNotIn("maximum_change_pct", res["variants"][0])

    def test_compare_error_is_not_damage(self):
        with patch("engine.calculate", side_effect=[{"damage": None}, ValueError("bad")]):
            res = engine.compare({}, [{"label": "test", "patch": {}}])
        self.assertIn("error", res["variants"][0])

    def test_snapshot(self):
        r = compare_snapshots({"a": {"x": 10}}, {"b": 11}, [{"primary": "a.x", "reference": "b"}], 1)
        self.assertTrue(r["all_match"])
        r = compare_snapshots({}, {}, [{"primary": "x", "reference": "x"}])
        self.assertFalse(r["all_match"])

    def test_snapshot_bad_tolerance(self):
        with self.assertRaises(ValueError):
            compare_snapshots({}, {}, [], float("nan"))

    def test_trace(self):
        fake_result = NS(
            to_dict=lambda: {"damage": None, "build": {}},
            effect_result=NS(legacy_effect_dict={("MATK", ""): [(10, "test")]}),
        )
        fake_core = NS(
            RO_CORE_VERSION="TEST",
            calculate_character_build=lambda *a, **kw: fake_result,
        )
        with (
            patch("validation.validate_build", return_value=[]),
            patch("engine.load_engine", return_value=(fake_core, NS(include_kro=False), SLOTS)),
            patch(
                "engine.state.run",
                return_value=(
                    fake_result,
                    NS(enabled_skill_levels={}, used_skill_levels={}),
                    {"items": {}, "buffs": [], "unsupported": [], "supplements": {}},
                ),
            ),
            patch("engine.revision", return_value="mock"),
            patch("engine.provenance", return_value={}),
        ):
            res = engine.calculate({})
        self.assertEqual(res["effect_trace"][0]["entries"], [(10, "test")])
        self.assertFalse(res["damage_available"])
        self.assertEqual(res["calculation_status"], "failed")


if __name__ == "__main__":
    unittest.main()
