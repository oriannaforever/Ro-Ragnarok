"""ROItemSearchApp adapter. Native engine owns all game formulas."""

import ast
import copy
import math
import subprocess
import sys
import tempfile
from functools import lru_cache
from threading import RLock

import character_state as state
import integrity
import validation
from integrity import UPSTREAM, UPSTREAM_SHA

VERSION = "0.6.0-alpha.4"
LOCK = RLock()
COMBAT = "_roitemsearch_combat"


def load_slots(source):
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "refine_parts" for t in node.targets
        ):
            slots = ast.literal_eval(node.value)
            if isinstance(slots, dict) and "頭上" in slots and "右手(武器)" in slots:
                return slots
    raise RuntimeError("Upstream refine_parts not found; refusing empty equipment slots.")


@lru_cache(maxsize=1)
def revision():
    if not (UPSTREAM / ".git").exists():
        return integrity.verify(UPSTREAM)
    try:
        return integrity.git("rev-parse", "HEAD")
    except (OSError, subprocess.CalledProcessError):
        return None


def provenance(include_kro=False):
    return dict(
        adapter_version=VERSION,
        upstream_commit=UPSTREAM_SHA,
        tree_sha256=integrity.TREE_SHA256,
        data_version=(UPSTREAM / "data/version.txt").read_text().strip(),
        data_tree=integrity.DATA_TREE,
        mode="TW + upstream KRO mix (not pure KRO)" if include_kro else "TW + pinned USER data",
    )


@lru_cache(maxsize=2)
def load_engine(include_kro=False):
    if not (UPSTREAM / "ro_core.py").is_file():
        raise RuntimeError("Upstream not installed. Run setup_upstream.py first.")
    if revision() != UPSTREAM_SHA:
        raise RuntimeError(
            "Upstream commit is missing or differs from the pinned revision. Run setup_upstream.py."
        )
    integrity.verify(UPSTREAM)
    if str(UPSTREAM) not in sys.path:
        sys.path.insert(0, str(UPSTREAM))
    # Ignore local bytecode, including ignored, stale or unverified caches.
    if not hasattr(load_engine, "_cache_dir"):
        load_engine._cache_dir = tempfile.TemporaryDirectory()
        sys.pycache_prefix = load_engine._cache_dir.name
        sys.dont_write_bytecode = True
    import ro_core as core

    runtime = core.build_production_core_runtime(UPSTREAM / "data", include_kro=include_kro)
    slots = load_slots((UPSTREAM / "ItemSearchApp.py").read_text(encoding="utf-8-sig"))
    return core, runtime, slots


def info(include_kro=False):
    with LOCK:
        core, rt, slots = load_engine(include_kro)
        return {
            **provenance(include_kro),
            "target_fields": validation.TARGET,
            "stats": validation.STATS,
            "optional_native_fields": sorted(validation.EXTRA),
            "allowed_overrides": sorted(
                validation.NUMBERS | validation.TOGGLES | {"special", "skill_weights"}
            ),
            "special_flags": sorted(validation.SPECIAL),
            "character_fields": sorted(state.FIELDS),
            "character_features": {
                "random_options": not include_kro,
                "later_points_for_earlier_skills": True,
                "timed_buffs": not include_kro,
                "precast_magic": not include_kro,
                "expiatio_level": not include_kro,
            },
            "data_snapshot": {
                "data_tree": integrity.DATA_TREE,
                "tw_items_date": "2026-12-15",
                "upstream_date": "2026-12-20",
                "cached_monsters": len(list((UPSTREAM / "data/monster").glob("*.json"))),
            },
            "combat_state_fields": sorted(state.SWITCHES | {"ap"}),
            "independent_engine_verified": False,
            "core_version": core.RO_CORE_VERSION,
            "include_kro": include_kro,
            "slots": slots,
            "stat_fields": core.STAGE21_9_FUNCTION_MAPS.get("stat_fields", {}),
            "item_count": len(rt.data.parsed_items),
            "upstream": "z2911902/ROItemSearchApp",
            "upstream_commit": revision(),
            "expected_commit": UPSTREAM_SHA,
            "revision_matches": revision() == UPSTREAM_SHA,
        }


def search(
    query,
    part=None,
    limit=20,
    include_kro=False,
    offset=0,
    field_type="裝備",
    equipped_item_id=None,
):
    with LOCK:
        core, rt, slots = load_engine(include_kro)
        if part is not None and part not in slots:
            raise ValueError("Unknown equipment slot")
        if field_type not in {"裝備", "卡片", "卡片1", "卡片2", "卡片3", "卡片4"}:
            raise ValueError("Unsupported search field")
        term = state.item_term(query)
        page = core.stage21_search_equipment_items(
            rt.data.parsed_items,
            rt.data.equipment_data,
            term,
            part_name=part,
            limit=max(1, min(100, limit)),
            offset=max(0, offset),
            field_type=field_type,
            equipped_item_id=equipped_item_id,
        )
        if term != query:
            page["original_query"] = query
        return page


def item(item_id, include_kro=False):
    with LOCK:
        core, rt, _ = load_engine(include_kro)
        item_id = int(item_id)
        raw = rt.data.parsed_items.get(item_id) or rt.data.parsed_items.get(str(item_id))
        if not raw:
            return None
        summary = core.stage21_get_equipment_item(rt.data.parsed_items, rt.data.equipment_data, item_id)
        return {
            "item_id": item_id,
            "effect_record_available": item_id in rt.data.equipment_data,
            **({"buff_grant": state.item_buff(item_id)} if not include_kro and item_id in (state.HAT, state.RING) else {}),
            "summary": summary,
            "name": raw.get("name"),
            "description": raw.get("description", []),
            "effect_script": rt.data.equipment_data.get(item_id, rt.data.equipment_data.get(str(item_id))),
        }


def skills(query="", job_id=0, limit=30, include_kro=False):
    with LOCK:
        core, rt, _ = load_engine(include_kro)
        if job_id and job_id not in rt.data.job_dict:
            raise ValueError("Unknown job")
        rows = core.search_stage17_damage_skills(
            rt.data_dir, rt.data.job_dict, job_id=job_id, query=query, limit=1000
        )
        if job_id and query:
            prefixes = rt.data.job_dict[job_id]["selectskill"].split("/")
            rows = [row for row in rows if row["code"].split("_")[0] in prefixes]
        return rows[: max(1, min(100, limit))]


@lru_cache(maxsize=1)
def client_skills():
    from skill_client_data import parse_skill_descriptions, parse_skill_info

    data = UPSTREAM / "data"
    return (
        parse_skill_info((data / "SkillInfoList.lub").read_text(encoding="utf-8-sig")),
        parse_skill_descriptions((data / "SkillDescript.lub").read_text(encoding="utf-8-sig")),
    )


def buffs(query="", limit=30, include_kro=False):
    with LOCK:
        _, rt, _ = load_engine(include_kro)
        term, requested = state.buff_term(query)
        catalog = {} if include_kro else state.buff_catalog()
        for name, meta in catalog.items():
            if term.casefold() in (str(meta["skill_id"]), meta["code"].casefold()):
                term = name
        return [
            dict(
                name=k,
                ids=v.get("buff"),
                kind=v.get("type"),
                exclusive=v.get("exclusive"),
                **catalog.get(k, {}),
                **({"requested_level": requested} if requested is not None and k == term else {}),
            )
            for k, v in rt.data.skill_entries.items()
            if term.casefold() in f"{k} {v.get('buff', '')}".casefold()
        ][: max(1, min(100, limit))]


def skill(skill_id, include_kro=False):
    with LOCK:
        core, rt, _ = load_engine(include_kro)
        row = core.stage17_get_skill_row(rt.data_dir, int(skill_id))
        buff = next(((n, r) for n, r in state.TIMED.items() if r["skill_id"] == int(skill_id)), None)
        if buff and not include_kro:
            name, meta = buff
            row = {**(row or {}), "Code": meta["code"], "skill_id": int(skill_id),
                   "buff": {"name": name, **state.buff_catalog()[name]}}
        if not row:
            return None
        meta, descriptions = client_skills()
        return {
            **row,
            "client_max_level": meta.get(row["Code"], {}).get("MaxLv"),
            "description": descriptions.get(row["Code"]),
            "formula_available": bool(row.get("Slv") and row.get("Calculation", "").strip() not in ("", "0")),
        }


def jobs(query="", include_kro=False):
    with LOCK:
        _, rt, _ = load_engine(include_kro)
        q = query.casefold()
        return [{"id": k, "data": v} for k, v in rt.data.job_dict.items() if q in f"{k} {v}".casefold()][:100]


def enchant(item_id, include_kro=False):
    with LOCK:
        core, rt, _ = load_engine(include_kro)
        return core.get_stage13_enchant_item(rt.data_dir, rt.data.parsed_items, int(item_id))


def monsters(query="", limit=30, include_kro=False):
    with LOCK:
        core, rt, _ = load_engine(include_kro)
        rows = core.stage18_load_monster_presets(rt.data_dir)
        by_id = {row["id"]: row for row in rows}
        for f in sorted((UPSTREAM / "data/monster").glob("*.json")):
            if not f.stem.isdecimal():
                continue
            mid = int(f.stem)
            detail = monster(mid, include_kro)
            if detail["available"]:
                label = detail["data"]["name"]
                if mid not in by_id:
                    by_id[mid] = {"id": mid, "name": label}
                    rows.append(by_id[mid])
                by_id[mid]["cached_name"] = label
        return [
            {**r, "cached": "cached_name" in r}
            for r in rows
            if query.casefold() in f"{r['id']} {r['name']} {r.get('cached_name', '')}".casefold()
        ][: max(1, min(100, limit))]


def monster(monster_id, include_kro=False):
    with LOCK:
        core, rt, _ = load_engine(include_kro)
        raw = core.stage18_load_cached_monster_payload(rt.data_dir, int(monster_id))
        if not raw:
            return {
                "available": False,
                "monster_id": monster_id,
                "reason": "No upstream cached monster payload; supply explicit target stats.",
            }
        parsed = core.stage18_parse_monster_payload(raw)
        if parsed.get("monster_id") != int(monster_id):
            raise ValueError("Monster ID does not match cached record")
        return {"available": True, "data": parsed}


def calculate(build, overrides=None, include_kro=False):
    if not isinstance(build, dict):
        raise ValueError("build must be an upstream CharacterBuild JSON object")
    with LOCK:
        core, rt, slots = load_engine(include_kro)
        notes = validation.validate_build(
            build, {} if overrides is None else overrides, core, rt, slots, include_kro
        )
        result, context, details = state.run(core, rt, slots, build, overrides or {})
        native = result.to_dict()
        native["build"].update({key: copy.deepcopy(build[key]) for key in state.FIELDS if key in build})
        native["warnings"] = [*native.get("warnings", []), *notes]
        # Original effect dict: preserve each value and source; convert tuple keys to rows for JSON.
        effect_dict = getattr(result.effect_result, "legacy_effect_dict", {}) or {}
        trace = [{"name": k[0], "unit": k[1], "entries": v} for k, v in effect_dict.items()]
        available = summary(native)["available"]
        state.trace(core, rt, build, native, effect_dict, context, details, available)
        return {
            "source": provenance(include_kro),
            "eligibility": "Slot/data checks only. Verify job, level, points, grade, refine and enchant conditions in game.",
            "adapter_version": VERSION,
            "upstream_commit": revision(),
            "core_version": core.RO_CORE_VERSION,
            "include_kro": include_kro,
            "damage_available": available,
            "effect_trace": trace,
            **native,
        }


def resolve_name(value, items, ids=None, field=None):
    if value is None or value == "":
        return ""
    if isinstance(value, bool):
        raise ValueError("Item must be an ID or exact name")
    if isinstance(value, int) or isinstance(value, str) and value.isdecimal():
        data = items.get(int(value)) or items.get(str(value))
        if not data or not data.get("name"):
            raise ValueError(f"Unknown item ID {value}")
        name = data["name"]
        matches = [k for k, v in items.items() if v.get("name") == name]
        if len(matches) != 1:
            if ids is None:
                raise ValueError(f"Ambiguous native name {name}: {matches}")
            ids[field] = int(value)
        return name
    if not isinstance(value, str):
        raise ValueError("Item must be an ID or exact name")
    value = state.item_term(value)
    matches = [k for k, v in items.items() if v.get("name") == value or v.get("base_name") == value]
    if len(matches) != 1:
        raise ValueError(f"Missing or ambiguous item {value!r}. Candidate IDs {matches[:12]}. Supply an ID.")
    return items[matches[0]]["name"]


def apply_slots(build, changes, items, slots):
    """Whole-slot replacement. Absent cards/notes/refine/grade mean empty/zero, never retained."""
    out = copy.deepcopy(build)
    if not isinstance(changes, dict):
        raise ValueError("equipment must be a mapping of slot names to objects")
    ids = out.get("item_ids", {})
    unresolved = out.get("unresolved_enchants", {})
    confirmed = out.get("confirmed_options", {})
    if not all(isinstance(x, dict) for x in (ids, unresolved, confirmed)):
        raise ValueError("Invalid equipment metadata")
    for part, spec in changes.items():
        if part not in slots:
            raise ValueError(f"Unknown slot {part}; inspect engine_info")
        if spec is None:
            spec = {"item": None}
        if not isinstance(spec, dict) or "item" not in spec:
            raise ValueError(f"{part}: replacement requires item (or null)")
        if "random_options" in spec:
            if "confirmed_options" in spec:
                raise ValueError(f"{part}: supply random_options or confirmed_options only once")
            spec = dict(spec)
            spec["confirmed_options"] = spec.pop("random_options")
        unknown = set(spec) - {
            "item",
            "refine",
            "grade",
            "cards",
            "note",
            "unresolved_enchants",
            "confirmed_options",
        }
        if unknown:
            raise ValueError(f"{part}: unknown fields {sorted(unknown)}")
        if spec.get("note", "") != "":
            raise ValueError("Custom notes disabled")
        cards = spec.get("cards", [])
        if not isinstance(cards, list) or len(cards) > 4:
            raise ValueError(f"{part}: native core supports at most four card/enchant fields")
        refine = spec.get("refine", 0)
        if not isinstance(refine, int) or isinstance(refine, bool) or refine < 0:
            raise ValueError(f"{part}: refine must be a nonnegative integer")
        grade = spec.get("grade", "N")
        if not validation.valid_grade(part, grade):
            raise ValueError(f"{part}: invalid native grade")
        if spec["item"] in (None, "") and (
            cards or refine or str(grade).upper() not in {"N", "0"} or spec.get("note")
        ):
            raise ValueError(f"{part}: cannot attach effects to empty slot")
        for suffix in ("_equip", "_card1", "_card2", "_card3", "_card4"):
            ids.pop(part + suffix, None)
        for key, values in (
            ("unresolved_enchants", unresolved),
            ("confirmed_options", confirmed),
        ):
            values.pop(part, None)
            if key in spec:
                values[part] = copy.deepcopy(spec[key])
        out.update(
            {
                part + "_equip": resolve_name(spec["item"], items, ids, part + "_equip"),
                part: refine,
                part + "_階級": grade,
                part + "_note": spec.get("note", ""),
            }
        )
        # Old alternate field is removed; native reads part first.
        out.pop(part + "_refine", None)
        for i in range(1, 5):
            field = f"{part}_card{i}"
            out[field] = resolve_name(cards[i - 1], items, ids, field) if i <= len(cards) else ""
    for key, metadata in (
        ("item_ids", ids),
        ("unresolved_enchants", unresolved),
        ("confirmed_options", confirmed),
    ):
        if metadata:
            out[key] = metadata
        else:
            out.pop(key, None)
    return out


def prepare_build(native, equipment, include_kro=False):
    with LOCK:
        core, rt, slots = load_engine(include_kro)
        out = apply_slots(native, equipment, rt.data.parsed_items, slots)
        validation.validate_build(out, {}, core, rt, slots, include_kro, complete=False)
        return out


def summary(result):
    damage = result.get("damage")
    if not isinstance(damage, dict):
        return {
            **{k: result[k] for k in state.STATUS if k in result},
            "available": False,
            "warnings": result.get("warnings", []),
        }
    lo, hi = damage.get("total_damage_min"), damage.get("total_damage")
    if (
        not all(
            isinstance(n, (int, float)) and not isinstance(n, bool) and math.isfinite(n) for n in (lo, hi)
        )
        or not 0 <= lo <= hi
    ):
        return {
            "available": False,
            "warnings": [
                *result.get("warnings", []),
                "Native damage range invalid or missing",
            ],
        }
    return {
        **{k: result[k] for k in state.STATUS if k in result},
        "available": True,
        **({"buff_status": result["character_trace"]["buff_status"]}
           if result.get("character_trace", {}).get("buff_status") else {}),
        "minimum": damage.get("total_damage_min"),
        "maximum": damage.get("total_damage"),
        "skill": damage.get("skill"),
        "target": damage.get("monster"),
        "base": damage.get("base"),
        "skill_timing": damage.get("skill_timing"),
        "warnings": result.get("warnings", []),
    }


def relative(a, b):
    if (
        isinstance(a, (int, float))
        and isinstance(b, (int, float))
        and not isinstance(a, bool)
        and not isinstance(b, bool)
        and math.isfinite(a)
        and math.isfinite(b)
        and a != 0
    ):
        return (b / a - 1) * 100
    return None


def compare(base, variants, overrides=None, include_kro=False, detailed=False):
    if not 1 <= len(variants) <= 24:
        raise ValueError("Provide 1–24 variants per request.")
    if any(
        not isinstance(v, dict) or not isinstance(v.get("label"), str) or not v["label"] for v in variants
    ):
        raise ValueError("Each variant needs a nonempty string label")
    labels = [v["label"] for v in variants]
    if len(set(labels)) != len(labels) or "baseline" in labels:
        raise ValueError("Variant labels must be unique and not baseline")
    baseline = calculate(base, overrides, include_kro)
    base_summary = summary(baseline)
    rows = []
    for v in variants:
        try:
            build = copy.deepcopy(base)
            validation.only(v, {"patch", "equipment", "label"}, "variant")
            patch = v.get("patch", {})
            if any(
                k
                in {
                    "item_ids",
                    "confirmed_options",
                    "unresolved_enchants",
                    "calculation_source",
                }
                or k.endswith(
                    (
                        "_equip",
                        "_note",
                        "_階級",
                        "_refine",
                        "_card1",
                        "_card2",
                        "_card3",
                        "_card4",
                    )
                )
                or k + "_equip" in base
                for k in patch
            ):
                raise ValueError("Use whole-slot equipment changes")
            build.update(copy.deepcopy(patch))
            if "equipment" in v:
                build = prepare_build(build, v["equipment"], include_kro)
            result = calculate(build, overrides, include_kro)
            s = summary(result)
            row = {"label": v["label"], "summary": s}
            # Only compare the same skill and target; no misleading relative figures.
            if (
                s.get("available")
                and base_summary.get("available")
                and isinstance(s.get("target"), dict)
                and (s.get("skill") or {}).get("level") is not None
                and s.get("target") == base_summary.get("target")
                and (s.get("skill") or {}).get("skill_id") is not None
                and all(
                    (s.get("skill") or {}).get(k) == (base_summary.get("skill") or {}).get(k)
                    for k in ("skill_id", "level", "attack_element", "attack_type")
                )
                and all(
                    build.get(k) == base.get(k)
                    for k in (
                        "size",
                        "race",
                        "class",
                        "element",
                        "element_lv",
                        "def",
                        "defc",
                        "res",
                        "mdef",
                        "mdefc",
                        "mres",
                        "monster_luk",
                        "damage_multiplier_percent",
                        "damage_reduction",
                    )
                )
            ):
                row["minimum_change_pct"] = relative(base_summary["minimum"], s["minimum"])
                row["maximum_change_pct"] = relative(base_summary["maximum"], s["maximum"])
            else:
                row["comparison_warning"] = "Damage unavailable or skill/target differs."
            if detailed:
                row["result"] = result
        except Exception as exc:
            row = {"label": v["label"], "error": f"{type(exc).__name__}: {exc}"}
        rows.append(row)
    out = {"baseline": base_summary, "variants": rows}
    if detailed:
        out["baseline_result"] = baseline
    return out
