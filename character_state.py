"""Validated, serializable adapter state for the pinned native calculator.

Only typed numeric values and reviewed, pinned data can enter the native effect
reader. Nothing in the public build can supply Lua or an expression.
"""

import copy
import re
from dataclasses import replace
from functools import lru_cache
from types import FunctionType

import random_options
import validation

FIELDS = {
    "learned_skills",
    "buffs",
    "combat_state",
    "item_ids",
    "unresolved_enchants",
    "confirmed_options",
    "calculation_source",
}
STATUS = (
    "calculation_status",
    "missing_components",
    "unsupported_effects",
    "unresolved_items",
)
SWITCHES = {"no_death_bonus", "rescue_angel", "use_client_supplements"}
DEATH = "無死亡獎勵"
RECOGNIZED = "魔法省悟"
EXPIATIO = "贖罪"
TIMED = {
    RECOGNIZED: {"id": 355, "skill_id": 2206, "code": "WL_RECOGNIZEDSPELL", "aliases": ["魔法醒悟"]},
    EXPIATIO: {"id": 340, "skill_id": 2053, "code": "AB_EXPIATIO", "aliases": ["赎罪"]},
}
HAT, RING = 400551, 491123
ITEM_TERMS = {
    "冒险帽": "冒險帽",
    "冒险帽lt": "潛能激發冒險帽-LT",
    "冒險帽lt": "潛能激發冒險帽-LT",
    "潜能激发冒险帽lt": "潛能激發冒險帽-LT",
    "炽天使lt": "墮落熾天使之戒-LT",
    "熾天使lt": "墮落熾天使之戒-LT",
    "堕落炽天使之戒lt": "墮落熾天使之戒-LT",
}


def item_term(value):
    return ITEM_TERMS.get(re.sub(r"[-\s]", "", value).casefold(), value)


def item_buff(key):
    if key == HAT:
        return {"name": RECOGNIZED, "id": 355, "level": 3, "min_refine": 12,
                "auto_active": False, "precast_supported": True}
    if key == RING:
        return {"name": EXPIATIO, "id": 340, "level": 3, "grade_A_level": 5, "auto_active": False}
    raise ValueError("Unknown BUFF source")


def buff_term(value):
    """Only interpret trailing levels on reviewed names. Some native names contain digits."""
    if not isinstance(value, str):
        raise ValueError("Expected a BUFF name")
    m = re.fullmatch(r"(.+?)(?:\s*(?:lv\.?\s*)?([0-9]{1,3}))?", value.strip(), re.I)
    if m:
        for name, meta in TIMED.items():
            if m[1] in [name, *meta["aliases"]]:
                return name, int(m[2]) if m[2] else None
    return value, None


@lru_cache(maxsize=2)
def sources(mode):
    from skill_client_data import load_client_skill_sources

    import engine

    core, rt, _ = engine.load_engine(mode)
    return (
        *load_client_skill_sources(rt.data_dir, rt.data.job_dict, core.stage19_parse_skill_treeview_text),
        *core.stage19_load_skill_csv_maps(rt.data_dir)[:2],
    )


@lru_cache(maxsize=64)
def tree(job, mode):
    import engine

    core, rt, _ = engine.load_engine(mode)
    raw = core.stage19_build_skill_tree_payload(job, rt.data.job_dict, *sources(mode))
    nodes = {str(n["skill_id"]): n for n in raw["nodes"] if n["skill_id"]}
    return nodes, raw["groups"]


def skill_budget(core, nodes, groups, levels):
    """Reserve later-stage skills first. Only spare later points may flow back."""
    by_code = {node["code"]: levels.get(key, 0) for key, node in nodes.items()}
    usage = core._stage19_skill_region_used(by_code, list(nodes.values()))
    rows = [
        {
            "group": group["index"],
            "used": usage.get(group["index"], 0),
            "native_cap": group["max_points"],
            "remaining": group["max_points"],
            "funded_by": [],
        }
        for group in groups
    ]
    for index in reversed(range(len(rows))):
        row = rows[index]
        needed = row["used"]
        for source in rows[index:]:
            paid = min(needed, source["remaining"])
            if paid:
                row["funded_by"].append({"group": source["group"], "points": paid})
                source["remaining"] -= paid
                needed -= paid
            if not needed:
                break
        row["shortfall"] = needed
    return rows


def skill_check(core, rt, build, mode):
    levels = build["learned_skills"]
    if not isinstance(levels, dict) or len(levels) > 512 or "JOB" not in build:
        raise ValueError("Supply JOB and a learned_skills object of numeric skill ID strings to levels")
    job = core._character_build_resolve_job_id(build["JOB"], rt.data.job_dict)
    nodes, groups = tree(job, mode)
    by_code = sources(mode)[2]
    notes = []
    for key, level in levels.items():
        if key not in nodes:
            raise ValueError(f"Skill {key} outside native job tree {job}")
        node = nodes[key]
        validation.number(key, level)
        if level > node["max_level"]:
            raise ValueError(f"Skill {key} exceeds job tree maximum {node['max_level']}")
        if not level:
            continue
        for req in node["requires"]:
            parent = by_code.get(req["code"])
            if levels.get(str(parent), 0) < req["level"]:
                notes.append(
                    f"Skill {key} requires {parent or req['code']} Lv{req['level']}. No automatic allocation."
                )
    for row in skill_budget(core, nodes, groups, levels):
        if row["shortfall"]:
            notes.append(
                f"Skill points exceed available budget for group {row['group']} by {row['shortfall']}. "
                "Earlier points cannot pay for later skills."
            )
    return notes


def buff_list(core, rt, entries):
    """Canonicalize an unambiguous selector, keeping BUFF and skill IDs distinct."""
    if not isinstance(entries, list) or len(entries) > 512:
        raise ValueError("buffs must be a list of up to 512 entries")
    out = []
    skills = rt.data.skill_entries
    used = set()
    for entry in entries:
        validation.only(entry, {"name", "id", "level", "cast_item", "elapsed_seconds"}, "buff")
        implied = None
        if ("id" in entry) == ("name" in entry):
            raise ValueError("Each buff needs either an id or a name")
        if "id" in entry:
            validation.number("buff ID", entry["id"], 1)
            bid = str(entry["id"])
        else:
            name, implied = buff_term(entry["name"])
            if name not in skills:
                raise ValueError("Unknown BUFF name. Use search_skills with buffs=true.")
            ids = core._character_build_parse_buff_ids(skills[name].get("buff"))
            if len(ids) != 1:
                raise ValueError(f"{name}: specify an exact BUFF ID")
            bid = next(iter(ids))
        matches = [n for n, v in skills.items() if bid in core._character_build_parse_buff_ids(v.get("buff"))]
        if len(matches) != 1 or matches[0] in used:
            raise ValueError(f"Unknown, duplicate or ambiguous BUFF ID {bid}: {matches[:8]}")
        name = matches[0]
        used.add(name)
        row = {"id": int(bid)}
        if implied is not None and entry.get("level", implied) != implied:
            raise ValueError(f"{name}: conflicting BUFF levels")
        if implied is not None or "level" in entry:
            level = entry.get("level", implied)
            validation.number("buff level", level, 1)
            if level > 100 or name == DEATH:
                raise ValueError("Invalid level for BUFF")
            row["level"] = level
        if "cast_item" in entry:
            # A separate, historical source. Never place it in an equipment slot or
            # grant the ability to cast again. Some other hats cancel on removal.
            source = entry["cast_item"]
            validation.only(source, {"item", "refine"}, "cast_item")
            validation.number("cast item", source.get("item"), 1)
            validation.number("cast refine", source.get("refine"))
            if rt.include_kro or name != RECOGNIZED or source["item"] != HAT or source["refine"] < 12:
                raise ValueError("換裝保留僅核對台服 +12 以上潛能激發冒險帽-LT 的魔法省悟")
            if row.setdefault("level", 3) > 3:
                raise ValueError("冒險帽-LT 只能提供魔法省悟 Lv3")
            row["cast_item"] = source.copy()
        if "elapsed_seconds" in entry:
            if name not in TIMED or rt.include_kro:
                raise ValueError("Timing is available only for TW 魔法省悟 and 贖罪")
            validation.number("elapsed_seconds", entry["elapsed_seconds"])
            row["elapsed_seconds"] = entry["elapsed_seconds"]
        out.append(row)
    return out


def equipped_cast_level(rt, build, name):
    """Only consult actual equipment for a selected BUFF with no explicit level."""
    if rt.include_kro:
        return None
    slot, key = ("頭上", HAT) if name == RECOGNIZED else ("飾品右", RING)
    field = slot + "_equip"
    if not build.get(field) or build[field] != rt.data.parsed_items[key]["name"]:
        return None
    if build.get("item_ids", {}).get(field, key) != key:
        return None
    if name == RECOGNIZED:
        return 3 if build.get(slot, build.get(slot + "_refine", 0)) >= 12 else None
    return 5 if str(build.get(slot + "_階級", "N")).upper() in {"A", "4"} else 3


def pin_cast_levels(core, rt, build):
    """Freeze a selected cast before comparing other loadouts. Wearing gear never toggles it."""
    selected = validation.buff_ids(build.get("buff", ""))
    for name, rule in TIMED.items():
        if str(rule["id"]) not in selected:
            continue
        level = equipped_cast_level(rt, build, name)
        if level is None:
            continue
        if "buffs" not in build:
            build["buffs"] = buff_list(core, rt, [{"id": int(x)} for x in build["buff"]])
            build["buff"] = [row["id"] for row in build["buffs"]]
        for row in build["buffs"]:
            if row["id"] == rule["id"]:
                row.setdefault("level", level)


def validate_state(state):
    validation.only(state, SWITCHES | {"ap"}, "combat_state")
    if "ap" in state:
        validation.number("ap", state["ap"])
    if any(type(state[k]) is not bool for k in SWITCHES & state.keys()):
        raise ValueError("Combat state switches must be boolean")


def configure(build, core, rt, levels, entries, state):
    if levels is not None:
        build["learned_skills"] = copy.deepcopy(levels)
    if entries is not None:
        if build["buff"]:
            raise ValueError("Use buffs or buff_ids, not both")
        build["buffs"] = buff_list(core, rt, entries)
        build["buff"] = [row["id"] for row in build["buffs"]]
    if state is not None:
        validate_state(state)
        build["combat_state"] = state.copy()
        if state.get("no_death_bonus") and DEATH not in validation.validate_buffs(build["buff"], core, rt):
            extra = buff_list(core, rt, [{"name": DEATH}])[0]
            build["buff"] = [*list(build["buff"]), extra["id"]]
            if "buffs" in build:
                build["buffs"].append(extra)


def validate(core, rt, build, mode):
    import engine

    notes = []
    if "calculation_source" in build:
        expected = {**engine.provenance(mode), "core_version": core.RO_CORE_VERSION}
        if expected != build["calculation_source"]:
            raise ValueError("Build version or data mode differs. Recreate from original inputs.")
    if "learned_skills" in build:
        notes.extend(skill_check(core, rt, build, mode))
    if "confirmed_options" in build:
        _, _, option_notes = random_options.resolve(core, rt, engine.load_engine(mode)[2], build)
        notes.extend(option_notes)
    state = build.get("combat_state", {})
    validate_state(state)
    buff = build.get("buff", "")
    if "buffs" in build:
        rows = buff_list(core, rt, build["buffs"])
        if rows != build["buffs"] or [row["id"] for row in rows] != buff:
            raise ValueError("buffs and native buff selectors differ. Recreate the build.")
        buff_effects(core, rt, build)
    if "no_death_bonus" in state:
        names = core.character_build_enabled_skill_names(buff, rt.data.skill_entries)
        if state["no_death_bonus"] != (DEATH in names):
            raise ValueError("Conflicting no_death_bonus and BUFF inputs")
    if mode and (state.get("use_client_supplements") or state.get("rescue_angel")):
        raise ValueError("TW client supplements require include_kro=false")
    return notes


@lru_cache(maxsize=2)
def script_sources(mode):
    """Mirror the upstream's TW, USER override, KRO fill-only merge order."""
    import engine

    result = {}
    for name, source in [
        ("EquipmentProperties.lua", "TW"),
        ("USER_EquipmentProperties.lua", "USER"),
        ("KRO_equipmentproperties.lua", "KRO"),
    ]:
        path = engine.UPSTREAM / "data" / name
        if not path.exists() or source == "KRO" and not mode:
            continue
        for raw in re.findall(r"\[(\d+)\]\s*=\s*\{", path.read_text(encoding="utf-8-sig")):
            key = int(raw)
            if source != "KRO" or key not in result:
                result[key] = source
    return result


def equipment(rt, build, slots):
    index = validation.item_index(rt.include_kro)
    selected = build.get("item_ids", {})
    items = rt.data.parsed_items
    rows = {}
    excluded = set()
    for part in slots:
        for suffix in ("_equip", "_card1", "_card2", "_card3", "_card4"):
            field = part + suffix
            if not (name := build.get(field)):
                continue
            candidates = index[name]
            key = selected.get(field, candidates[0])
            excluded.update(set(candidates) - {key})
            row = {
                "id": key,
                "name": name,
                "script_source": script_sources(rt.include_kro).get(key),
            }
            if len(candidates) > 1:
                row["candidates"] = candidates.copy()
            rows[field] = row
    if excluded:
        # The facade rebuilds a name index each time. Exclude only the unselected
        # records in this request, before item validation, grants and combo lookup.
        items = items.copy()
        for key in excluded:
            del items[key]
    return items, rows


# Match each fixed-skill level against a pinned client row. Parameter numbers and
# handlers come from the reviewed native BUFF record. Check the maximum against
# that record before translating lower levels, so changed scripts fail closed.
LEVEL_TABLES = {
    "天使之賜福": (
        "AL_BLESSING",
        r"STR/INT/DEX\+(\d+)、HIT\+(\d+)",
        (
            "AddExtParam(0,103,{0})",
            "AddExtParam(0,106,{0})",
            "AddExtParam(0,107,{0})",
            "AddExtParam(0,49,{1})",
        ),
    ),
    "加速術": (
        "AL_INCAGI",
        r"AGI\+(\d+)、攻擊速度:\+(\d+)%",
        ("AddExtParam(0,104,{0})", "AddExtParam(0,167,{1})"),
    ),
    "神威祈福": (
        "PR_IMPOSITIO",
        r"ATK/MATK\+(\d+)",
        ("AddExtParam(1, 200, {0})", "Kamui_SpecialATK({0})"),
    ),
    "贖罪": (
        "AB_EXPIATIO",
        r"無視防禦\s*(\d+)%",
        ("SetIgnoreDefRace_Percent(9999, {0})", "SetIgnoreMdefRace(9999, {0})"),
    ),
}


def client_levels(code, pattern):
    from engine import client_skills

    text = client_skills()[1].get(code, "")
    rx = r"\[L(?:v|evel)\s*(\d+)\]\s*[:：]\s*" + pattern
    return {int(m[1]): tuple(map(int, m.groups()[1:])) for m in re.finditer(rx, text)}


@lru_cache(maxsize=2)
def timed_levels(name):
    """Read the same level rows as the native client. Refuse partial or changed tables."""
    from engine import client_skills

    code = TIMED[name]["code"]
    pattern = r"持續時間(\d+)秒"
    if name == EXPIATIO:
        pattern = LEVEL_TABLES[name][1] + r"\s*/\s*" + pattern
    table = client_levels(code, pattern)
    maximum = int(client_skills()[0][code]["MaxLv"])
    if set(table) != set(range(1, maximum + 1)):
        raise ValueError(f"Review changed timing table for {name}")
    return {
        n: {"duration_seconds": values[-1], **({"ignore_def_mdef_pct": values[0]} if name == EXPIATIO else {})}
        for n, values in table.items()
    }


def buff_catalog():
    return {
        name: {**meta, "levels": timed_levels(name)}
        for name, meta in TIMED.items()
    }


def buff_effects(core, rt, build):
    from engine import client_skills

    records = rt.data.skill_entries.copy()
    selectors = {str(b["id"]): b for b in build.get("buffs", [])}
    names = core.character_build_enabled_skill_names(build.get("buff", ""), records)
    trace = []
    for name in names:
        e = records[name]
        bids = core._character_build_parse_buff_ids(e.get("buff"))
        entry = next((selectors[i] for i in bids if i in selectors), {})
        level = entry.get("level")
        if name in TIMED and level is None:
            level = equipped_cast_level(rt, build, name)
        row = {
            "name": name,
            "ids": sorted(bids),
            "requested_level": level,
            "actual_level": None,
            "mode": "native_fixed",
            "source": "all_skill_entries.py",
            "exclusive": core._character_build_exclusive_groups(e.get("exclusive")),
        }
        script = e.get("code", [])
        code = script if isinstance(script, str) else "\n".join(script)
        if name in LEVEL_TABLES:
            skill, pattern, templates = LEVEL_TABLES[name]
            table = client_levels(skill, pattern)

            def render(n, table=table, templates=templates):
                return [t.format(*table[n]) for t in templates]

            if not table or render(max(table)) != script:
                raise ValueError(f"Review changed BUFF data for {name}")
            row["actual_level"] = max(table)
            if level is not None:
                if level not in table:
                    raise ValueError(f"{name}: unsupported BUFF level")
                if level != max(table):
                    if rt.include_kro:
                        raise ValueError("TW BUFF level tables require include_kro=false")
                    records[name] = {**e, "code": render(level)}
                    row.update(
                        mode="client_level",
                        actual_level=level,
                        source=f"SkillDescript.lub/{skill}",
                    )
        elif match := re.fullmatch(r"UseSkill\((\d+)\)", code):
            sid = int(match[1])
            if level is not None:
                skill = next((c for c, v in sources(rt.include_kro)[2].items() if v == sid), None)
                maximum = client_skills()[0].get(skill, {}).get("MaxLv")
                if not maximum or level > int(maximum):
                    raise ValueError(f"{name}: unsupported BUFF level")
            row.update(
                mode="active_flag",
                skill_id=sid,
                condition="UseSkill only. No native duration or level.",
            )
        elif match := re.search(r"GetSkillLevel\((\d+)\)", code):
            row.update(mode="skill_level", skill_id=int(match[1]))
        elif level is not None:
            row["reason"] = "Native BUFF is fixed. Requested level cannot be verified."
        if name in TIMED and not rt.include_kro:
            row["skill_id"] = TIMED[name]["skill_id"]
            row["active"] = True
            if "cast_item" in entry:
                row["cast_item"] = entry["cast_item"].copy()
            if level is None and "elapsed_seconds" in entry:
                raise ValueError(f"{name}: specify the cast level to check elapsed_seconds")
            selected = level or row["actual_level"]
            if selected is not None:
                row.update(selected_level=selected, **timed_levels(name)[selected])
                row["timing"] = "confirmed_active" if level else "native_default"
                if "elapsed_seconds" in entry:
                    elapsed = entry["elapsed_seconds"]
                    remaining = max(0, row["duration_seconds"] - elapsed)
                    row.update(elapsed_seconds=elapsed, remaining_seconds=remaining,
                               timing="active" if remaining else "expired", active=remaining > 0)
                    if not remaining:
                        # Keep the selector in the saved build, but never apply an
                        # expired UseSkill flag or either native defense modifier.
                        records[name] = {**e, "code": []}
        trace.append(row)
    return records, trace


def passive_records(rt, build, items):
    """Optional, pinned TW client records missing from skillbuff.lua.

    Recognize only complete numeric stat tuples. Never import raw text as code
    or overwrite a native passive. Report the portions the engine cannot model.
    """
    from engine import client_skills

    text = rt.data.skillbuff_text
    state = build.get("combat_state", {})
    extras = {}
    unsupported = []
    learned = build.get("learned_skills", {})
    if state.get("use_client_supplements"):
        for code, sid in sources(False)[2].items():
            level = learned.get(str(sid), 0)
            if not level or re.search(rf"\[{sid}\]\s*=", text):
                continue
            description = client_skills()[1].get(code, "")
            if not re.search(r"系列\s*[:：]\s*被動", description):
                continue
            stats = client_levels(code, r"ATK \+(\d+)、MHP (\d+)、MSP (\d+)、所受治癒量\+(\d+)%").get(level)
            if stats:
                atk, hp, sp, _ = stats
                text += f"\n[{sid}] = {{\nAddExtParam(1, 41, {atk})\nAddExtParam(1, 109, {hp})\nAddExtParam(1, 110, {sp})\n}}\n"
                extras[str(sid)] = f"SkillDescript.lub/{code} Lv{level}: ATK, MHP, MSP"
                unsupported.append(f"{code}: incoming healing modifier")
    if state.get("rescue_angel"):
        sid = sources(False)[2].get("NV_HELPANGEL")
        matched = []
        for row in items.values():
            for line in rt.data.parsed_items[row["id"]].get("description", []):
                if m := re.fullmatch(r"使用救援天使時，(\d+)秒以內全屬性魔法傷害\+(\d+)%。", line):
                    matched.append((row["id"], int(m[1]), int(m[2])))
        if not sid or not learned.get(str(sid)) or len(matched) != 1 or re.search(rf"\[{sid}\]\s*=", text):
            unsupported.append(
                "rescue_angel: needs learned skill and one matching TW stone, without native overlap"
            )
        else:
            key, seconds, percent = matched[0]
            text += f"\n[{sid}] = {{\nAddSkillMDamage(10, {percent})\n}}\n"
            extras[str(sid)] = f"TW item {key}, user confirmed active within {seconds}s"
    return text, extras, unsupported


def run(core, rt, slots, build, overrides):
    items, identity = equipment(rt, build, slots)
    records, buffs = buff_effects(core, rt, build)
    text, extras, unsupported = passive_records(rt, build, identity)
    data = replace(rt.data, parsed_items=items, skill_entries=records, skillbuff_text=text)
    learned = {int(k): v for k, v in build.get("learned_skills", {}).items() if v}
    # The pinned facade constructs its own context and doesn't return it. Bind
    # just the constructor in a private namespace, keeping the original code,
    # defaults and globals untouched. Both native skill readers see this map.
    contexts = []

    def context_factory(**kw):
        context = core.CalculationContext(input_skill_levels=learned.copy(), **kw)
        contexts.append(context)
        return context

    fn = core.calculate_character_build
    facade = FunctionType(
        fn.__code__,
        {**fn.__globals__, "CalculationContext": context_factory},
        fn.__name__,
        fn.__defaults__,
        fn.__closure__,
    )
    facade.__kwdefaults__ = fn.__kwdefaults__
    clean = {k: v for k, v in build.items() if k not in FIELDS}
    options, absent, _ = random_options.resolve(core, rt, slots, build)
    for slot, entries in options.items():
        clean[slot + "_note"] = random_options.render(core, entries)
    result = facade(
        copy.deepcopy(clean),
        runtime=replace(rt, data=data),
        refine_parts=slots,
        runtime_overrides=copy.deepcopy(overrides),
    )
    if len(contexts) != 1 or any(contexts[0].enabled_skill_levels.get(k, 0) < v for k, v in learned.items()):
        raise RuntimeError("Unexpected native skill context")
    return (
        result,
        contexts[0],
        {
            "items": identity,
            "confirmed_options": options,
            "absent_options": absent,
            "buffs": buffs,
            "supplements": extras,
            "unsupported": unsupported,
            "weapon_level": contexts[0].weapon_level_map.get(slots["右手(武器)"]["slot"]),
        },
    )


def defenses(core, effects, damage):
    target = damage["monster"]
    trace = {}
    for name, category, limit in [
        ("mdef", "MD_Race_def", 100),
        ("mres", "MD_Race_res", 50),
    ]:
        parts = {
            "race": core._stage17_effect_multiplier(effects, category, target["race"]),
            "all_races": core._stage17_effect_multiplier(effects, category, 9999),
        }
        if name == "mdef":
            parts["class"] = core._stage17_effect_multiplier(effects, "MD_class_def", target["class"])
        raw = sum(parts.values())
        # Attribute using the same native selector on each distinct effect row.
        origins = []
        for (label, unit), entries in effects.items():
            if "無視" not in label:
                continue
            single = {(label, unit): entries}
            selectors = [(category, target["race"]), (category, 9999)]
            if name == "mdef":
                selectors.append(("MD_class_def", target["class"]))
            if any(core._stage17_effect_multiplier(single, kind, index) for kind, index in selectors):
                origins.append({"name": label, "entries": entries})
        trace[name] = {
            "sources": origins,
            **parts,
            "raw": raw,
            "effective": min(raw, limit),
            "overflow": max(0, raw - limit),
            "target": target[name],
            "multiplier": damage["base"][name + "_multiplier"],
        }
    return trace


def contributions(effects, source):
    return [
        {"name": key[0], "unit": key[1], "value": val}
        for key, rows in effects.items()
        for val, origin in rows
        if origin == source
    ]


def trace(core, rt, build, native, effects, context, details, available):
    from engine import client_skills

    damage = native.get("damage") or {}
    missing = []
    unsupported = details.pop("unsupported")
    enabled = {str(k): v for k, v in context.enabled_skill_levels.items()}
    levels = build.get("learned_skills", {})
    used = {str(k): v for k, v in context.used_skill_levels.items()}
    details["used_skills"] = used
    details.setdefault("confirmed_options", {})
    for slot in details["confirmed_options"]:
        native["build"][slot + "_note"] = ""
    details["weapon"] = {
        **details["items"].get("右手(武器)_equip", {}),
        "level": details.pop("weapon_level", None),
        "refine": build.get("右手(武器)", build.get("右手(武器)_refine", 0)),
        "grade": build.get("右手(武器)_階級", "N"),
    }
    details["combat_state"] = {
        **build.get("combat_state", {}),
        "ap_mode": "recorded_only",
        "automatic_activation": False,
    }
    for row in details["buffs"]:
        name = row["name"]
        row["contributions"] = contributions(effects, "技能：" + name)
        if "skill_id" in row:
            row["available_level"] = enabled.get(str(row["skill_id"]), 0)
        if row.get("timing") == "expired":
            row["actual_level"] = None
            row.pop("ignore_def_mdef_pct", None)
            native["warnings"].append(f"{name} 已到期，本次不計入。")
            continue
        if name == EXPIATIO and row.get("active"):
            row["active"] = bool(row["contributions"])
            if not row["active"]:
                row["reason"] = "贖罪沒有產生原版破防效果。"
        if row["mode"] == "skill_level":
            row["actual_level"] = enabled.get(str(row["skill_id"]), 0)
            if row["requested_level"] not in (None, row["actual_level"]):
                row["reason"] = "Requested BUFF level differs from native skill level."
        if row["mode"] == "active_flag":
            row["active"] = bool(used.get(str(row["skill_id"])))
            if name == RECOGNIZED and not rt.include_kro:
                row["condition"] = "UseSkill(2206) controls damage. Level only determines duration."
                if row["active"] and row.get("selected_level") and (
                    row.get("cast_item") or row["available_level"] >= row["selected_level"]
                ):
                    row["actual_level"] = row["selected_level"]
            elif row["requested_level"] is not None:
                if row["available_level"] < row["requested_level"]:
                    row["reason"] = "Requested active skill level is not present in the learned/granted map."
                unsupported.append(f"{name}: active flag only, native duration and level unavailable")
            if not row["active"]:
                row["reason"] = "Native UseSkill flag not active."
        if "reason" in row:
            unsupported.append(f"{name}: {row['reason']}")
    skills = {}
    nodes, groups = {}, []
    if "learned_skills" in build:
        nodes, groups = tree(native["stat_summary"]["JOB"], rt.include_kro)
    for key in sorted(levels.keys() | enabled.keys(), key=int):
        node = nodes.get(key, {})
        code = node.get("code", "")
        desc = client_skills()[1].get(code, "")
        native_name = rt.data.skill_map.get(int(key), f"技能ID {key}")
        level = enabled.get(key, 0)
        row = {
            "name": desc.splitlines()[0] if desc else native_name,
            "native_name": native_name,
            "code": code,
            "learned": levels.get(key, 0),
            "effective": level,
            "raised_by_grant": level > levels.get(key, 0),
            "contributions": contributions(effects, f"技能：{native_name} Lv.{level}"),
        }
        if key in details["supplements"]:
            row["source"] = details["supplements"][key]
        elif re.search(rf"\[{key}\]\s*=", rt.data.skillbuff_text):
            row["source"] = "skillbuff.lua"
        elif level and re.search(r"系列\s*[:：]\s*被動", desc):
            unsupported.append(f"{code}: no native standalone passive record")
        skills[key] = row
    # A matching declaration is evidence of an available source, not proof
    # that a conditional branch executed. The effective value comes from core.
    for field, record in details["items"].items():
        block = rt.data.equipment_data.get(record["id"], "")
        for key, level in re.findall(r"EnableSkill\(\s*(\d+)\s*,\s*(\d+)\s*\)", block):
            row = skills.get(key)
            if row and row["raised_by_grant"] and row["effective"] == int(level):
                row.setdefault("matching_grant_sources", []).append(field)
    details["skills"] = skills
    # Keep current grants separate from the player's explicitly selected effects.
    if not rt.include_kro:
        details["buff_status"] = buff_status(details["buffs"], enabled)
    rows = skill_budget(core, nodes, groups, levels) if nodes else []
    details["point_groups"] = rows
    if rows:
        details["point_budget"] = {
            "used": sum(row["used"] for row in rows),
            "total": sum(row["native_cap"] for row in rows),
            "shortfall": sum(row["shortfall"] for row in rows),
        }
    details["effective_skill_levels"] = enabled
    details["skill_readers"] = ["GetSkillLevel", "GSklv"]
    if available:
        skill = damage["skill"]
        if "learned_skills" in build and enabled.get(str(skill["skill_id"]), 0) < skill["level"]:
            missing.append("Selected skill level exceeds learned/granted level. Simulation only.")
        details["defenses"] = defenses(core, effects, damage)
        details["hits"] = {
            "signed": skill["hits"],
            "mode": "split_cast_total" if skill["hits"] < 0 else "repeated",
            "raw_segments": len(damage["raw_segments"]),
            "display_segments": len(damage["segments"]),
            "total_min": damage["total_damage_min"],
            "total_max": damage["total_damage"],
        }
    unresolved = [
        {"slot": k, "description": label}
        for k, labels in build.get("unresolved_enchants", {}).items()
        for label in labels
    ]
    for slot, lines in details.pop("absent_options", {}).items():
        unresolved.extend({"slot": slot, "line": line, "reason": "Unknown random option"} for line in lines)
    for field, row in details["items"].items():
        if (
            not row["script_source"]
            and row["id"] not in rt.data.equipment_data
            and not rt.data.parsed_items[row["id"]].get("is_rune_monument")
        ):
            unresolved.append({"slot": field, "id": row["id"], "reason": "missing native effect"})
    warnings = native["warnings"]
    missing.extend(
        w for w in warnings if any(x in w for x in ("omitted", "requires ", "exceed", "unavailable"))
    )
    warnings.extend(x for x in missing if x not in warnings)
    if unsupported:
        warnings.append("Some effects are unverified or unsupported. See unsupported_effects.")
    status = "complete"
    if warnings or missing or unresolved or unsupported:
        status = "partial"
    if not available:
        status = "insufficient_data" if missing or unresolved else "failed"
    native.update(
        calculation_status=status,
        missing_components=missing,
        unsupported_effects=unsupported,
        unresolved_items=unresolved,
        character_trace=details,
    )


def buff_status(rows, enabled):
    compact = []
    for name, meta in TIMED.items():
        row = next((r for r in rows if r["name"] == name), None)
        available = enabled.get(str(meta["skill_id"]), 0)
        if not row and not available:
            continue
        fields = ("selected_level", "actual_level", "cast_item", "duration_seconds", "remaining_seconds",
                  "timing", "ignore_def_mdef_pct", "reason")
        compact.append({
            "name": name, "id": meta["id"], "available_level": available,
            "active": bool(row and row.get("active")),
            **{k: row[k] for k in fields if row and k in row},
        })
    return compact


def learnable(job, mode, query, limit):
    import engine

    with engine.LOCK:
        _, rt, _ = engine.load_engine(mode)
        if job not in rt.data.job_dict:
            raise ValueError("Unknown job")
        descriptions = engine.client_skills()[1]
        found = []
        for node in tree(job, mode)[0].values():
            desc = descriptions.get(node["code"], "")
            name = desc.splitlines()[0] if desc else node["name"]
            if query.casefold() in f"{name} {node['name']} {node['code']} {node['skill_id']}".casefold():
                found.append(
                    {
                        k: node[k]
                        for k in (
                            "code",
                            "skill_id",
                            "name",
                            "max_level",
                            "region",
                            "requires",
                        )
                    }
                    | {"client_name": name}
                )
        return found[: max(1, min(100, limit))]
