"""Explicit native-input builder, no personal or combat defaults."""

import copy
import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import engine
import validation

STATS = validation.STATS
TARGET_FIELDS = validation.TARGET
TARGET_MAP = {
    "size": "size_id",
    "element": "element_id",
    "element_lv": "element_lv",
    "race": "race_id",
    "class": "class_id",
    "def": "def_after",
    "defc": "def_before",
    "res": "res",
    "mdef": "mdef_after",
    "mdefc": "mdef_before",
    "mres": "mres",
}


def from_monster(data):
    missing = [k for k in TARGET_MAP.values() if k not in data]
    if missing:
        raise ValueError("Missing normalized monster fields: " + ", ".join(missing))
    return {key: data[value] for key, value in TARGET_MAP.items()} | (
        {"monster_luk": data["monster_LUK"]} if "monster_LUK" in data else {}
    )


def integer(value, field, minimum=0):
    if not isinstance(value, int) or isinstance(value, bool) or value < minimum:
        raise ValueError(f"{field} requires integer >= {minimum}")
    return value


def device_check():
    """Recompute the two synthetic TW inputs on explicit request. No device or account data."""
    root = Path(__file__).parent / "fixtures"
    reference = json.loads((root / "verification.json").read_text(encoding="utf-8"))
    item = engine.item(600030)
    if not item or not item.get("name"):
        raise ValueError("Self-test item unavailable")
    receipt = {
        "run_id": str(uuid4()),
        "tested_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "item_id": item["item_id"],
        "item_name": item["name"],
        "warnings": [],
    }
    valid = item["item_id"] == 600030 and item["name"] == "黯淡冰晶雙手巨劍 [1]"
    for case in ("physical", "magic"):
        spec = json.loads((root / f"{case}.json").read_text(encoding="utf-8"))
        request = create_build(**spec)
        result = engine.calculate(request["build"], request["overrides"])
        if not result["damage_available"]:
            raise ValueError("Self-test damage unavailable")
        source = {
            "commit": result["upstream_commit"],
            "version": result["core_version"],
            "data_version": result["source"]["data_version"],
            "data_tree": result["source"]["data_tree"],
        }
        damage = result["damage"]
        receipt["source"] = source
        receipt["warnings"].extend(request["warnings"] + result["warnings"])
        actual = [
            damage["total_damage_min"],
            damage["total_damage"],
            damage["skill"]["hits"],
        ]
        receipt[case] = dict(zip(("min", "max", "hits"), actual, strict=True))
        fields = ("damage.total_damage_min", "damage.total_damage", "damage.skill.hits")
        expected = [reference[case]["fields"][field] for field in fields]
        valid &= source == reference["source"] and actual == expected
    receipt["verified"] = valid and not receipt["warnings"]
    return receipt


def create_build(
    job,
    base_level,
    job_level,
    stats,
    equipment,
    skill_id,
    skill_level,
    target=None,
    monster_id=None,
    buff_ids=None,
    native_fields=None,
    combat_overrides=None,
    include_kro=False,
    learned_skills=None,
    buffs=None,
    combat_state=None,
):
    """Create native payload with explicit combat inputs; return chosen build and overrides.
    Only explicitly supported optional fields are accepted.
    """
    validation.only(
        {} if native_fields is None else native_fields,
        validation.EXTRA,
        "native_fields",
    )
    validation.combat({} if combat_overrides is None else combat_overrides)
    if buff_ids is not None:
        if not isinstance(buff_ids, list):
            raise ValueError("buff_ids must be a list")
        validation.buff_ids(buff_ids)
    if combat_overrides and {"skill_id", "skill_level"} & combat_overrides.keys():
        raise ValueError("Supply skill_id and skill_level only once")
    if (target is None) == (monster_id is None):
        raise ValueError("Specify exactly one target object or cached monster ID")
    if not isinstance(stats, dict) or set(stats) != set(STATS):
        raise ValueError("Supply all 12 stat keys explicitly: " + ", ".join(STATS))
    for name, value in stats.items():
        integer(value, name)
    if monster_id is not None:
        data = engine.monster(monster_id, include_kro)
        if not data.get("available"):
            raise ValueError("Monster details unavailable; supply explicit target stats")
        target = from_monster(data["data"])
    if not isinstance(target, dict) or any(k not in target for k in TARGET_FIELDS):
        raise ValueError("Supply explicit target fields: " + ", ".join(TARGET_FIELDS))
    validation.only(target, set(TARGET_FIELDS) | validation.OPTIONAL_TARGET, "target")
    for k, v in target.items():
        validation.number(k, v)
    if not 1 <= target["element_lv"] <= 4:
        raise ValueError("element_lv must be 1–4")
    if target["size"] not in (0, 1, 2):
        raise ValueError("size must use native 0/1/2")
    with engine.LOCK:
        core, rt, slots = engine.load_engine(include_kro)
        # Resolve exact ID or exact job name; avoid native fallback to 0 when unknown.
        matches = [k for k, v in rt.data.job_dict.items() if str(k) == str(job) or v.get("name") == job]
        if len(matches) != 1:
            raise ValueError("Job ID/name missing or ambiguous; use search_jobs")
        resolved_job = matches[0]
        skill = core.stage17_get_skill_row(rt.data_dir, integer(skill_id, "skill_id", 1))
        if not skill:
            raise ValueError("Unknown native skill ID")
        native = copy.deepcopy(native_fields or {})
        native.update(
            {
                "JOB": resolved_job,
                "BaseLv": integer(base_level, "base_level", 1),
                "JobLv": integer(job_level, "job_level", 1),
                **stats,
                **target,
                "skill_name": str(skill_id),
            }
        )
        if buff_ids is not None:
            native["buff"] = list(buff_ids)
        elif "buff" not in native:
            native["buff"] = ""
        import character_state as state

        state.configure(native, core, rt, learned_skills, buffs, combat_state)
        known_buff = core.character_build_enabled_skill_names(native["buff"], rt.data.skill_entries)
        native = engine.apply_slots(native, equipment, rt.data.parsed_items, slots)
        state.pin_cast_levels(core, rt, native)
        overrides = copy.deepcopy(combat_overrides or {})
        overrides.update(skill_id=skill_id, skill_level=integer(skill_level, "skill_level", 1))
        if state.FIELDS & native.keys():
            native[validation.COMBAT] = copy.deepcopy(overrides)
            native["calculation_source"] = {
                **engine.provenance(include_kro),
                "core_version": core.RO_CORE_VERSION,
            }
        warnings = validation.validate_build(native, overrides, core, rt, slots, include_kro)
        return {
            "warnings": warnings,
            "build": native,
            "overrides": overrides,
            "include_kro": include_kro,
            "resolved_job": resolved_job,
            "recognized_buff_names": known_buff,
            "note": "Unspecified buffs are off. Native core validates game effects; job/skill eligibility and point allocation still require verification.",
        }
