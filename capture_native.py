"""Private reference capture in a fresh interpreter. No adapter imports or tool calls."""

import ast
import hashlib
import json
import sys
import tempfile
from copy import deepcopy
from pathlib import Path

from integrity import DATA_TREE, TREE_SHA256, UPSTREAM, verify

FIELDS = [
    "damage.total_damage_min",
    "damage.total_damage",
    "damage.skill.skill_id",
    "damage.skill.level",
    "damage.skill.hits",
    "damage.skill.attack_type",
    "damage.skill.attack_element",
    "damage.monster",
    "damage.segments",
    "damage.breakdown.rows",
    "equipment.triggered_combo_ids",
    "stat_summary",
    "status.aspd.value",
    "status.hpsp.mhp",
    "status.hpsp.msp",
    *[
        "damage.base." + key
        for key in (
            "front_atk",
            "weapon_atk_min",
            "weapon_atk_max",
            "magic_min",
            "magic_max",
            "total_patk",
            "total_smatk",
            "def_multiplier",
            "res_multiplier",
            "mdef_multiplier",
            "mres_multiplier",
        )
    ],
    *[
        "damage.skill_timing." + key
        for key in (
            "fixed_cast_seconds",
            "variable_cast_seconds",
            "global_post_delay_seconds",
            "cooldown_seconds",
        )
    ],
    "warnings",
]


def read(name):
    return json.loads(Path("fixtures", name + ".json").read_text())


def capture(core, rt, slots, spec):
    # Build the original flat desktop fields directly from the upstream database.
    monster = core.stage18_parse_monster_payload(
        core.stage18_load_cached_monster_payload(rt.data_dir, spec["monster_id"])
    )
    assert monster["monster_id"] == spec["monster_id"]
    build = dict(
        spec["stats"],
        JOB=spec["job"],
        BaseLv=spec["base_level"],
        JobLv=spec["job_level"],
        buff=spec["buff_ids"],
        skill_name=str(spec["skill_id"]),
        size=monster["size_id"],
        element=monster["element_id"],
        element_lv=monster["element_lv"],
        race=monster["race_id"],
        defc=monster["def_before"],
        mdef=monster["mdef_after"],
        mdefc=monster["mdef_before"],
        res=monster["res"],
        mres=monster["mres"],
        monster_luk=monster["monster_LUK"],
    )
    build["class"], build["def"] = monster["class_id"], monster["def_after"]
    for slot, equip in spec["equipment"].items():
        if equip is None:
            continue
        build[slot + "_equip"] = rt.data.parsed_items[equip["item"]]["name"]
        build[slot] = equip.get("refine", 0)
        build[slot + "_階級"] = equip.get("grade", "N")
        for i, card in enumerate(equip.get("cards", []), 1):
            build[f"{slot}_card{i}"] = rt.data.parsed_items[card]["name"]
    overrides = {k: spec[k] for k in ("skill_id", "skill_level")}
    native = core.calculate_character_build(
        build, runtime=rt, refine_parts=slots, runtime_overrides=overrides
    ).to_dict()
    if native["warnings"] or not native["damage"] or not native["damage"]["skill_timing"]["available"]:
        raise RuntimeError(native["warnings"] or "Incomplete native reference")
    values = {}
    for path in FIELDS:
        value = native
        for key in path.split("."):
            value = value[key]
        if value is None:
            raise RuntimeError(path)
        values[path.replace(".", "_")] = value
    return dict(
        build=build,
        overrides=overrides,
        include_kro=False,
        inputs=spec,
        reference=values,
        tolerance=0,
        fields=[dict(primary=p, reference=p.replace(".", "_")) for p in FIELDS],
        source=dict(
            entry="ro_core.calculate_character_build",
            version=core.RO_CORE_VERSION,
            commit=verify(),
            tree_sha256=TREE_SHA256,
            data_tree=DATA_TREE,
            data_version=(Path(rt.data_dir) / "version.txt").read_text().strip(),
        ),
    )


def main():
    verify()
    sys.path.insert(0, str(UPSTREAM))
    import ro_core as core

    source = (UPSTREAM / "ItemSearchApp.py").read_text(encoding="utf-8-sig")
    (slots,) = [
        ast.literal_eval(n.value)
        for n in ast.parse(source).body
        if isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "refine_parts" for t in n.targets)
    ]
    runtime = core.build_production_core_runtime(UPSTREAM / "data", include_kro=False)
    physical = read("physical")
    swapped = deepcopy(physical)
    swapped["equipment"].update(read("replacement"))
    out = Path(".private/native")
    out.mkdir(parents=True, exist_ok=True)
    for name, spec in [("physical", physical), ("magic", read("magic")), ("swapped", swapped)]:
        f = capture(core, runtime, slots, spec)
        raw = json.dumps(f, ensure_ascii=False, allow_nan=False, sort_keys=True, indent=2).encode()
        path = out / (name + ".json")
        if path.exists() and path.read_bytes() != raw:
            raise RuntimeError(f"Review changed reference in a new directory first: {path}")
        if not path.exists():
            path.write_bytes(raw)
        print(
            name,
            hashlib.sha256(raw).hexdigest(),
            f["reference"]["damage_total_damage_min"],
            f["reference"]["damage_total_damage"],
            f["reference"]["equipment_triggered_combo_ids"],
        )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        sys.dont_write_bytecode = True
        sys.pycache_prefix = tmp
        main()
