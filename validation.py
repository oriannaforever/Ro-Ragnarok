"""Untrusted build boundary. Only modelled values may reach the native runtime."""

import re
from functools import lru_cache

STATS = (
    "STR",
    "AGI",
    "VIT",
    "INT",
    "DEX",
    "LUK",
    "POW",
    "STA",
    "WIS",
    "SPL",
    "CON",
    "CRT",
)
TARGET = (
    "size",
    "element",
    "element_lv",
    "race",
    "class",
    "def",
    "defc",
    "res",
    "mdef",
    "mdefc",
    "mres",
)
OPTIONAL_TARGET = {"monster_luk", "damage_multiplier_percent", "damage_reduction"}
EXTRA = {"MHP", "MSP", "石碑開啟格數", "石碑精煉"}
REQUIRED = {*STATS, *TARGET, "JOB", "BaseLv", "JobLv"}
COMBAT = "_roitemsearch_combat"
META = "_roitemsearch_build"
SPECIAL = {
    "wanzih",
    "poison_weak",
    "magic_poison",
    "attribute_seal",
    "sneak_attack",
    "dark_crow",
    "rush_attack",
    "spore_attack",
    "oleum_attack",
    "lex_aeterna",
}
TOGGLES = {
    "attack_element_auto",
    "include_job_bonus",
    "use_logout_hpsp",
    "hpsp_input_widget",
}
NUMBERS = {
    "monster_luk",
    "damage_multiplier_percent",
    "betelgeuse_reduction_percent",
    "skill_id",
    "skill_level",
    "attack_element",
    "hp_percent",
    "sp_percent",
    "mhp",
    "msp",
    "mhp_now",
    "msp_now",
}
MAXIMUM = {
    "size": 2,
    "element": 9,
    "attack_element": 9,
    "element_lv": 4,
    "class": 2,
    "race": 11,
    "hp_percent": 100,
    "sp_percent": 100,
    "betelgeuse_reduction_percent": 100,
}


def only(obj, keys, field):
    if not isinstance(obj, dict) or obj.keys() - keys:
        raise ValueError(f"{field}: unknown or unsupported fields. Use engine_info and explicit input.")


def number(key, value, minimum=0):
    # Resource ceiling for integer inputs. Actual eligibility also depends on native data.
    if type(value) is not int or not minimum <= value <= MAXIMUM.get(key, 2**31 - 1):
        raise ValueError(f"Invalid integer or out of range: {key}")


def combat(values):
    only(values, NUMBERS | TOGGLES | {"special", "skill_weights"}, "overrides")
    for key in NUMBERS & values.keys():
        number(key, values[key], int(key in ("skill_level", "skill_id")))
    flags = values.get("special", {})
    only(flags, SPECIAL, "special")
    if any(type(v) is not bool for v in flags.values()) or any(
        type(values[k]) is not bool for k in TOGGLES & values.keys()
    ):
        raise ValueError("Combat switches must be boolean")
    weights = values.get("skill_weights", {})
    only(weights, {"weapon", "shield", "cart"}, "skill_weights")
    for k, v in weights.items():
        number(k, v)


def buff_ids(value):
    if isinstance(value, str):
        value = value.split(",") if value else []
    if type(value) is int:
        value = [value]
    if (
        not isinstance(value, list)
        or len(value) > 512
        or any(type(x) not in (str, int) or not str(x).strip().isdecimal() for x in value)
    ):
        raise ValueError("Expected up to 512 numeric BUFF IDs")
    return {str(x).strip() for x in value}


def validate_buffs(values, core, rt):
    requested = buff_ids(values)
    names = core.character_build_enabled_skill_names(values, rt.data.skill_entries)
    recognized = set()
    for name in names:
        recognized.update(core._character_build_parse_buff_ids(rt.data.skill_entries[name].get("buff")))
    if requested - recognized:
        raise ValueError(
            "Unknown or mutually exclusive BUFF IDs: " + ",".join(sorted(requested - recognized))
        )
    return names


@lru_cache(maxsize=2)
def item_index(mode):
    from engine import load_engine

    _, rt, _ = load_engine(mode)
    result = {}
    for key, record in rt.data.parsed_items.items():
        result.setdefault(record.get("name"), []).append(key)
    return result


@lru_cache(maxsize=256)
def allowed_enchants(mode, item_id):
    from engine import enchant

    table = enchant(item_id, mode)
    if not table:
        return {}
    return {s["slot_id"] + 1: {e.get("output_name") for e in s["entries"]} for s in table["slots"]}


def valid_grade(slot, grade):
    return str(grade).upper() in {"N", "D", "C", "B", "A", "0", "1", "2", "3", "4"} or (
        slot == "符文石碑" and str(grade) in {"5", "6"}
    )


def validate_equipment(values, core, rt, slots, mode):
    notes = []
    names = item_index(mode)
    items = rt.data.parsed_items

    ids = values.get("item_ids", {})
    only(
        ids,
        {part + s for part in slots for s in ("_equip", "_card1", "_card2", "_card3", "_card4")},
        "item_ids",
    )
    chosen = {}
    for field, item_id in ids.items():
        number(field, item_id, 1)
        name = values.get(field)
        if not name or items.get(item_id, {}).get("name") != name:
            raise ValueError(f"{field}: ID does not match the selected native name")
        if chosen.setdefault(name, item_id) != item_id:
            raise ValueError(
                f"Cannot represent multiple IDs for {name} in one native calculation: {names[name]}"
            )
    unresolved = values.get("unresolved_enchants", {})
    only(unresolved, set(slots), "unresolved_enchants")
    for part, labels in unresolved.items():
        if (
            not values.get(part + "_equip")
            or not isinstance(labels, list)
            or not 1 <= len(labels) <= 4
            or any(
                not isinstance(label, str) or not 1 <= len(label) <= 100 or not label.isprintable()
                for label in labels
            )
        ):
            raise ValueError(f"{part}: invalid unresolved_enchants")
        notes.append(f"{part}: unresolved enchant omitted from calculation")

    def resolve(name, field):
        if not isinstance(name, str):
            raise ValueError("Invalid item name")
        candidates = names.get(name, [])
        if field not in ids and len(candidates) != 1:
            raise ValueError(
                f"Unknown or ambiguous equipment/card name. Candidate IDs {candidates[:12]}. Use prepare_build with IDs."
            )
        key = ids.get(field) or candidates[0]
        if key not in rt.data.equipment_data and not items[key].get("is_rune_monument"):
            notes.append(f"{key}: effect data unavailable")
        return key

    for slot in slots:
        name = values.get(slot + "_equip", "")
        cards = [values.get(f"{slot}_card{i}", "") for i in range(1, 5)]
        grade = values.get(slot + "_階級", "N")
        refine = values.get(slot, values.get(slot + "_refine", 0))
        number("refine", refine)
        if slot in values and slot + "_refine" in values and values[slot] != values[slot + "_refine"]:
            raise ValueError("Conflicting refine inputs")
        if not valid_grade(slot, grade):
            raise ValueError("Unsupported grade")
        if values.get(slot + "_note", "") != "":
            raise ValueError("Custom equipment notes are disabled")
        if name == "":
            if refine or str(grade).upper() not in ("N", "0") or any(c != "" for c in cards):
                raise ValueError("Effects attached to empty slot")
            continue
        key = resolve(name, slot + "_equip")
        item = items[key]
        if refine and any("不可精煉" in line or "無法精煉" in line for line in item.get("description", [])):
            raise ValueError(f"{slot}: item cannot be refined")
        error = core.iteminfo_slot_error(item, slot, strict=True)
        if error:
            raise ValueError(f"{slot}: {error}")
        if slot == "右手(武器)" and values.get("左手(盾牌)_equip"):
            if core.stage21_get_equipment_item(items, rt.data.equipment_data, key)["blocks_left_hand"]:
                raise ValueError("Two-handed weapon blocks left hand")
        for pos, card in enumerate(cards, 1):
            if card == "":
                continue
            attachment_id = resolve(card, f"{slot}_card{pos}")
            attachment = items[attachment_id]
            error = core.iteminfo_slot_error(attachment, slot, f"卡片{pos}", equipped_item=item)
            if error:
                raise ValueError(f"{slot}: {error}")
            kind, _ = core.iteminfo_restriction(attachment)
            if slot in core._SLOT_RULES["costume_cards"]["slots"]:
                block = rt.data.equipment_data.get(attachment_id, "")
                if (
                    not re.match(r'^\{\s*Type\s*=\s*"card"', block)
                    or core.iteminfo_name_slot_error(card, slot, f"卡片{pos}") != ""
                ):
                    raise ValueError(f"{slot}: {attachment_id} is not a scripted costume stone")
                if cards.count(card) > 1:
                    raise ValueError(f"{slot}: duplicate costume stone")
            elif kind == "card":
                if pos > int(item.get("slot") or 0):
                    raise ValueError(f"{slot}: card exceeds socket count")
            else:
                options = allowed_enchants(mode, key)
                if not options:
                    raise ValueError(f"{slot}: no verified enchant table for attachment")
                if not {card, attachment.get("base_name")}.intersection(options.get(pos, set())):
                    raise ValueError(f"{slot}: enchant unavailable at position {pos}")
    return notes


def validate_build(values, overrides, core, rt, slots, mode, *, complete=True):
    import character_state as state

    allowed = REQUIRED | EXTRA | OPTIONAL_TARGET | state.FIELDS | {META, COMBAT, "buff", "skill_name"}
    for slot in slots:
        allowed.update(
            slot + suffix
            for suffix in (
                "",
                "_refine",
                "_階級",
                "_note",
                "_equip",
                "_card1",
                "_card2",
                "_card3",
                "_card4",
            )
        )
    only(values, allowed, "build")
    only(values.get(META, {}), {"schema", "version"}, "build metadata")
    combat(values.get(COMBAT, {}))
    combat(overrides)
    if complete and REQUIRED - values.keys():
        raise ValueError("Missing explicit inputs: " + ", ".join(sorted(REQUIRED - values.keys())))
    for k in ((REQUIRED | EXTRA | OPTIONAL_TARGET) - {"JOB"}) & values.keys():
        number(k, values[k], int(k in ("BaseLv", "JobLv", "element_lv")))
    if "JOB" in values:
        matches = [
            v
            for k, v in rt.data.job_dict.items()
            if v.get("name") and (str(k) == str(values["JOB"]) or v["name"] == values["JOB"])
        ]
        if len(matches) != 1:
            raise ValueError("Unknown job")
    validate_buffs(values.get("buff", ""), core, rt)
    notes = validate_equipment(values, core, rt, slots, mode)
    notes.extend(state.validate(core, rt, values, mode))
    if not complete:
        return notes
    effective = {**values.get(COMBAT, {}), **overrides}
    sid = effective.get("skill_id")
    if values.get("skill_name"):
        if type(values["skill_name"]) not in (str, int):
            raise ValueError("Invalid skill identifier")
        resolved = core._character_build_find_skill_id(values["skill_name"], rt.data.skill_map)
        if not resolved or (sid and resolved != sid):
            raise ValueError("Unknown or conflicting skill")
        sid = resolved
    if not sid or "skill_level" not in effective:
        raise ValueError("Supply skill_id and skill_level in overrides")
    row = core.stage17_get_skill_row(rt.data_dir, sid)
    if row and "learned_skills" not in values and re.search(r"GSklv\s*\(", str(row.get("Calculation")), re.I):
        notes.append("learned_skills omitted. Skill dependencies use native defaults and grants.")
    if not row or not row.get("Slv") or not row.get("Calculation") or row["Calculation"].strip() == "0":
        raise ValueError("No supported damage formula for this skill")
    from engine import client_skills

    limit = client_skills()[0].get(row["Code"], {}).get("MaxLv")
    if limit is None:
        notes.append("Maximum skill level not found in client data.")
    elif effective["skill_level"] > int(limit):
        raise ValueError("Skill level exceeds the native data range")
    for key, label in [
        ("cart", "CartWeight"),
        ("weapon", "WeaponWeight"),
        ("shield", "ShieldWeight"),
    ]:
        if label in row["Calculation"] and key not in effective.get("skill_weights", {}):
            raise ValueError("Supply skill_weights." + key)
    if row["Code"].split("_")[0] not in matches[0].get("selectskill", "").split("/"):
        notes.append("Skill outside native job filter. Check eligibility.")
    if "monster_luk" not in values and "monster_luk" not in effective:
        notes.append("Target LUK omitted. Native default 0 may affect critical hits.")
    return notes
