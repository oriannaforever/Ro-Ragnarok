import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import engine
from parity import compare_snapshots


class HardeningTests(unittest.TestCase):
    def test_wrong_revision_refused_before_import(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "ro_core.py").write_text('raise AssertionError("must not import")')
            engine.load_engine.cache_clear()
            try:
                with (
                    patch.object(engine, "UPSTREAM", root),
                    patch.object(engine, "revision", return_value="wrong"),
                ):
                    with self.assertRaisesRegex(RuntimeError, "pinned revision"):
                        engine.load_engine()
            finally:
                engine.load_engine.cache_clear()

    def test_empty_string_is_empty_slot(self):
        for extra in ({"refine": 12}, {"cards": [1]}, {"grade": "A"}, {"note": "x"}):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                engine.apply_slots({}, {"頭上": {"item": "", **extra}}, {1: {"name": "card"}}, {"頭上": {}})

    def test_invalid_native_ranges_are_unavailable(self):
        for lo, hi in ((None, 12), (12, 1), (0, float("inf")), (-1, 2), (False, 2)):
            with self.subTest(lo=lo, hi=hi):
                self.assertFalse(
                    engine.summary({"damage": {"total_damage_min": lo, "total_damage": hi}})["available"]
                )

    def test_null_is_not_parity(self):
        fields = [{"primary": "d", "reference": "d"}]
        self.assertFalse(compare_snapshots({"d": None}, {"d": None}, fields)["all_match"])

    def test_nonfinite_is_not_parity(self):
        fields = [{"primary": "d", "reference": "d"}]
        self.assertFalse(compare_snapshots({"d": float("inf")}, {"d": float("inf")}, fields)["all_match"])

    def test_boolean_not_relative_damage(self):
        self.assertIsNone(engine.relative(True, 2))
