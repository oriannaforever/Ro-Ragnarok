import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

import build_tools as b


class BuildTests(unittest.TestCase):
    def test_target(self):
        data = {v: 0 for v in b.TARGET_MAP.values()}
        data["element_lv"] = 4
        self.assertEqual(b.from_monster(data)["element_lv"], 4)
        with self.assertRaises(ValueError):
            b.from_monster({})

    def test_build(self):
        core = NS(
            stage17_get_skill_row=lambda *a: {"ID": 1},
            character_build_enabled_skill_names=lambda *a: ["fixture"],
        )
        rt = NS(
            data_dir="mock",
            data=NS(job_dict={1: {"name": "TestJob"}}, skill_entries={}, parsed_items={1: {"name": "Hat"}}),
        )
        target = {k: 0 for k in b.TARGET_FIELDS}
        target["element_lv"] = 1
        stats = {k: 0 for k in b.STATS}
        with (
            patch("validation.validate_build", return_value=[]),
            patch("engine.load_engine", return_value=(core, rt, {"頭上": {"slot": 10}})),
        ):
            r = b.create_build(
                "TestJob", 99, 50, stats, {"頭上": {"item": 1}}, 1, 5, target=target, buff_ids=[5]
            )
        self.assertEqual(r["build"]["頭上_equip"], "Hat")
        self.assertEqual(r["build"]["buff"], [5])
        self.assertEqual(r["overrides"]["skill_level"], 5)

    def test_no_invented_target(self):
        with self.assertRaises(ValueError):
            b.create_build(1, 99, 50, {}, {}, 1, 1)

    def test_explicit_stats(self):
        with self.assertRaises(ValueError):
            b.create_build(1, 99, 50, {}, {}, 1, 1, target={})


if __name__ == "__main__":
    unittest.main()
