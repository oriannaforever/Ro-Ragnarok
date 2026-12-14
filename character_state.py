"""Validated, serializable adapter state for the pinned native calculator.

Only typed numeric values and reviewed, pinned data can enter the native effect
reader. Nothing in the public build can supply Lua or an expression.
"""

import copy
import re
from collections import Counter
from dataclasses import replace
from functools import lru_cache
from types import FunctionType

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


def skill_check(core, rt, build, mode):
    levels = build["learned_skills"]
    if not isinstance(levels, dict) or len(levels) > 512 or "JOB" not in build:
        raise ValueError("Supply JOB and a learned_skills object of numeric skill ID strings to levels")
    job = core._character_build_resolve_job_id(build["JOB"], rt.data.job_dict)
    nodes, groups = tree(job, mode)
    by_code = sources(mode)[2]
    points = Counter()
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
        if not node["quest_skill"]:
            points[node["region"]] += level
        for req in node["requires"]:
            parent = by_code.get(req["code"])
            if levels.get(str(parent), 0) < req["level"]:
                notes.append(
                    f"Skill {key} requires {parent or req['code']} Lv{req['level']}. No automatic allocation."
                )
    for group in groups:
        used = points[group["index"]]
        if group["max_points"] and used > group["max_points"]:
            notes.append(
                f"Skill points exceed native group {group['index']} cap ({used}/{group['max_points']})."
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
        validation.only(entry, {"name", "id", "level"}, "buff")
        if ("id" in entry) == ("name" in entry):
            raise ValueError("Each buff needs either an id or a name")
        if "id" in entry:
            validation.number("buff ID", entry["id"], 1)
            bid = str(entry["id"])
        else:
            name = entry["name"]
            if not isinstance(name, str) or name not in skills:
                raise ValueError("Unknown BUFF name")
            ids = core._character_build_parse_buff_ids(skills[name].get("buff"))
            if len(ids) != 1:
                raise ValueError(f"{name}: specify an exact BUFF ID")
            bid = next(iter(ids))
        matches = [n for n, v in skills.items() if bid in core._character_build_parse_buff_ids(v.get("buff"))]
        if len(matches) != 1 or matches[0] in used:
            raise ValueError(f"Unknown, duplicate or ambiguous BUFF ID {bid}: {matches[:8]}")
        used.add(matches[0])
        row = {"id": int(bid)}
        if "level" in entry:
            validation.number("buff level", entry["level"], 1)
            if entry["level"] > 100 or matches[0] == DEATH:
                raise ValueError("Invalid level for BUFF")
            row["level"] = entry["level"]
        out.append(row)
    return out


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
        if mode:
            raise ValueError("Confirmed random options require TW mode")
        confirmed = build["confirmed_options"]
        validation.only(confirmed, set(engine.load_engine(mode)[2]), "confirmed_options")
        for slot, entries in confirmed.items():
            field = slot + "_equip"
            if not build.get(field) or not isinstance(entries, list) or not 1 <= len(entries) <= 2:
                raise ValueError(f"{slot}: supply an equipped item and one or two observed options")
            item = build.get("item_ids", {}).get(field, validation.item_index(mode)[build[field]][0])
            if slot in build.get("unresolved_enchants", {}):
                raise ValueError(f"{slot}: resolve missing enchantments before applying confirmed options")
            seen = set()
            for entry in entries:
                validation.only(entry, {"source", "code", "value", "box"}, "confirmed option")
                if entry.get("source") not in ("game_ui", "replay") or not isinstance(entry.get("code"), str):
                    raise ValueError("Supply a confirmed game_ui or replay record")
                code = entry["code"]
                if code not in option_codes() or code in seen:
                    raise ValueError("Duplicate or unsupported random option")
                seen.add(code)
                validation.number("option value", entry.get("value"), 1)
                if entry["value"] > 100:
                    raise ValueError("Option value exceeds adapter limit")
                box = next(
                    (b for b in option_boxes(item, mode) if b["key"] == entry.get("box")),
                    None,
                )
                refine = build.get(slot, build.get(slot + "_refine", 0))
                if not box or not box["need_refine_min"] <= refine <= box["need_refine_max"]:
                    raise ValueError(f"{slot}: unsupported random option source or refine")
            notes.append(f"{slot}: user-confirmed random options. Roll legality unverified.")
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


def buff_effects(core, rt, build):
    from engine import client_skills

    records = rt.data.skill_entries.copy()
    levels = {str(b["id"]): b.get("level") for b in build.get("buffs", [])}
    names = core.character_build_enabled_skill_names(build.get("buff", ""), records)
    trace = []
    for name in names:
        e = records[name]
        bids = core._character_build_parse_buff_ids(e.get("buff"))
        level = next((levels[i] for i in bids if i in levels), None)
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
    for slot, entries in build.get("confirmed_options", {}).items():
        # Match the desktop Lapine note path. Only integer enum IDs and values
        # previously checked against the pinned table are emitted.
        clean[slot + "_note"] = "\n".join(
            f"AddExtParam(1, {option_codes()[e['code']]}, {e['value']})" for e in entries
        )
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
    details["confirmed_options"] = copy.deepcopy(build.get("confirmed_options", {}))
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
        if row["mode"] == "skill_level":
            row["actual_level"] = enabled.get(str(row["skill_id"]), 0)
            if row["requested_level"] not in (None, row["actual_level"]):
                row["reason"] = "Requested BUFF level differs from native skill level."
        if row["mode"] == "active_flag":
            if row["requested_level"] is not None and row["available_level"] < row["requested_level"]:
                row["reason"] = "Requested active skill level is not present in the learned/granted map."
            if row["requested_level"] is not None:
                unsupported.append(f"{name}: active flag only, native duration and level unavailable")
            row["active"] = bool(used.get(str(row["skill_id"])))
            if not row["active"]:
                row["reason"] = "Native UseSkill flag not active."
        if "reason" in row:
            unsupported.append(f"{name}: {row['reason']}")
    skills = {}
    nodes = {}
    if "learned_skills" in build:
        nodes, _ = tree(native["stat_summary"]["JOB"], rt.include_kro)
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
    details["point_groups"] = []
    if nodes:
        values = {node["code"]: levels.get(key, 0) for key, node in nodes.items()}
        used_by_group = core._stage19_skill_region_used(values, list(nodes.values()))
        details["point_groups"] = [
            {"group": g["index"], "used": used_by_group.get(g["index"], 0), "native_cap": g["max_points"]}
            for g in tree(native["stat_summary"]["JOB"], rt.include_kro)[1]
        ]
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


@lru_cache(maxsize=1)
def option_codes():
    from engine import UPSTREAM

    text = (UPSTREAM / "data" / "enumvar.lua").read_text(encoding="utf-8-sig")
    return {
        code: int(effect)
        for code, effect in re.findall(r"\b(VAR_PLUSASPD(?:PERCENT)?)\s*=\s*\{\s*\d+,\s*(\d+)\s*\}", text)
    }


@lru_cache(maxsize=128)
def option_boxes(item_id, mode):
    import engine

    with engine.LOCK:
        core, rt, _ = engine.load_engine(mode)
        info = core.get_stage13_lapine_item(rt.data_dir, rt.data.parsed_items, item_id, show_all=True)
        return [
            {
                k: b[k]
                for k in (
                    "key",
                    "source_item_id",
                    "source_name",
                    "need_refine_min",
                    "need_refine_max",
                )
            }
            | {"profile_available": bool((b.get("profile") or {}).get("rows"))}
            for b in info["boxes"]
        ]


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
