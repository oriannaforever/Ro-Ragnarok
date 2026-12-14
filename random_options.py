"""Resolve observed TW random options independently of the physical card slots."""

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlencode

import validation

# Only use numeric effect calls from the pinned native mapping. Never interpret
# text from an item description, a web page, or a player as a script.
FUNCTIONS = frozenset(
    """
    AddExtParam AddAttrTolerace AddRaceTolerace RaceAddDamage AddMdamage_Race
    AddDamage_Property AddMDamage_Property SubDamage_Property SubMDamage_Property
    AddDamage_Size AddMDamage_Size SubDamage_Size SubMDamage_Size AddSkillMDamage
    AddDamage_CRI AddRangeAttackDamage SubRangeAttackDamage AddMeleeAttackDamage
    SubMeleeAttackDamage AddHealValue AddHealModifyPercent SubSpellCastTime
    SubSpellDelay SubSPconsumption ClassAddDamage ClassSubDamage AddMdamage_Class
    SetIgnoreDefClass_Percent SetIgnoreDefRace_Percent SetIgnoreMdefClass SetIgnoreMdefRace
""".split()
)
ALIASES = {
    "VAR_PLUSASPDPERCENT": ["攻擊後延遲-%d%%", "攻速+%d%%", "ASPD+%d%%"],
    "DEC_SPELL_CAST_TIME": ["變詠-%d%%"],
    "VAR_MAXHPAMOUNT": ["MaxHP+%d"],
    "VAR_MAXSPAMOUNT": ["MaxSP+%d"],
}


def compact(s):
    s = unicodedata.normalize("NFKC", s).casefold()
    s = re.sub(r"\s+|\^[0-9a-f]{6}", "", s).rstrip("。.")
    return (
        s.replace("−", "-")
        .replace("攻击后延迟", "攻擊後延遲")
        .replace("攻击速度增加", "攻擊速度增加")
        .replace("变咏", "變詠")
        .replace("变动咏唱", "變動詠唱")
        .replace("技能后延迟", "技能後延遲")
        .replace("治癒量", "治療量")
        .replace("治愈量", "治療量")
        .replace("型(玩家除外)怪", "型魔物")
        .replace("型怪", "型魔物")
        .replace("無形型", "無型")
        .replace("無形魔物", "無型魔物")
        .replace("龍族型", "龍族")
        .replace("龍族怪", "龍族魔物")
    )


@lru_cache(maxsize=1)
def catalog():
    import engine

    core, rt, _ = engine.load_engine(False)
    data = core.build_stage13_lapine_runtime(rt.data_dir, rt.data.parsed_items)
    entries = {}
    for code, name in data["option_names"].items():
        template = data["enchant_names"].get(code, "").strip()
        # A single known call with constant numeric arguments and one number slot.
        m = re.fullmatch(r"([A-Za-z_]+)\((?:[0-9]+,\s*)*%d0?\)", template)
        if not m or m[1] not in FUNCTIONS or name.count("%d") != 1:
            continue
        labels = [name, *ALIASES.get(code, [])]
        tokens = [compact(label.replace("%%", "%")).split("%d") for label in labels]
        entries[code] = (name, template, tokens)
    return entries


def read_option(entry):
    validation.only(entry, {"line", "source", "box", "text", "code", "value"}, "random option")
    if entry.get("source", "player") not in ("player", "game_ui", "replay"):
        raise ValueError("Invalid random option source")
    if "text" not in entry:
        code, value = entry.get("code"), entry.get("value")
        if not isinstance(code, str) or code not in catalog():
            raise ValueError("Unknown or unsupported TW random option code")
    else:
        text = entry["text"]
        if "code" in entry or "value" in entry or not isinstance(text, str) or not 1 <= len(text) <= 160:
            raise ValueError("Supply either the complete option text or code and value")
        text = compact(text)
        matches = set()
        for code, (_, _, tokens) in catalog().items():
            for before, after in tokens:
                if text.startswith(before) and text.endswith(after):
                    raw = text[len(before) : len(text) - len(after)]
                    if re.fullmatch(r"[1-9][0-9]{0,5}", raw):
                        matches.add((code, int(raw)))
        if len(matches) != 1:
            raise ValueError(
                "Unknown or ambiguous option. Keep the sign, value and unit or use unresolved_enchants."
            )
        code, value = matches.pop()
    validation.number("option value", value, 1)
    if value > 999999:
        raise ValueError("Random option exceeds input limit")
    return code, value


@lru_cache(maxsize=1)
def supplements():
    return json.loads(Path(__file__).with_name("tw_random_options.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=128)
def profiles(item):
    import engine

    core, rt, _ = engine.load_engine(False)
    native = core.get_stage13_lapine_item(rt.data_dir, rt.data.parsed_items, item, show_all=True)
    boxes = []
    for b in native["boxes"]:
        box = {
            k: b[k] for k in ("key", "source_item_id", "source_name", "need_refine_min", "need_refine_max")
        }
        profile = b.get("profile") or {}
        box.update(
            rows=profile.get("rows", []),
            required=[],
            origin="lapine_random_options.json" if profile.get("rows") else None,
        )
        boxes.append(box)
    for table in supplements():
        source = table["targets"].get(str(item))
        if not source:
            continue
        box = next((b for b in boxes if b["source_item_id"] == source), None)
        if not box:
            box = {
                "source_item_id": source,
                "source_name": rt.data.parsed_items[source]["name"],
                "key": None,
                "need_refine_min": None,
                "need_refine_max": None,
            }
            boxes.append(box)
        elif box["rows"]:
            continue
        box.update(origin=table["source"], required=table["required"], rows=table["rows"])
    return boxes


def resolve(core, rt, slots, build):
    """Return structured records, unresolved lines and warnings without mutating the build."""
    records, missing, notes = {}, {}, []
    if "confirmed_options" not in build:
        return records, missing, notes
    if rt.include_kro:
        raise ValueError("Confirmed random options require TW mode")
    confirmed = build["confirmed_options"]
    validation.only(confirmed, set(slots), "confirmed_options")
    for slot, entries in confirmed.items():
        field = slot + "_equip"
        if not build.get(field) or not isinstance(entries, list) or not 1 <= len(entries) <= 5:
            raise ValueError(f"{slot}: supply an equipped item and up to five observed options")
        item = build.get("item_ids", {}).get(field) or validation.item_index(False)[build[field]][0]
        if core.iteminfo_restriction(rt.data.parsed_items[item])[0] != "equipment":
            raise ValueError(f"{slot}: random options require equipment")
        options = []
        for i, raw in enumerate(entries, 1):
            if raw is None:
                continue
            entry = {"text": raw} if isinstance(raw, str) else raw
            code, value = read_option(entry)
            if "box" in entry and not isinstance(entry["box"], str):
                raise ValueError("Invalid option source key")
            options.append((i, entry, code, value))
        if not options:
            raise ValueError("Missing random option values")
        keys = {e["box"] for _, e, _, _ in options if "box" in e}
        boxes = profiles(item)
        if len(keys) > 1 or keys and not any(b["key"] in keys for b in boxes):
            raise ValueError(f"{slot}: unknown or conflicting random option sources")
        if len(boxes) > 1 and not keys:
            raise ValueError(f"{slot}: choose a random option source from get_enchants")
        box = next((b for b in boxes if not keys or b["key"] in keys), {})
        refine = build.get(slot, build.get(slot + "_refine", 0))
        if (
            box.get("need_refine_min") is not None
            and not box["need_refine_min"] <= refine <= box["need_refine_max"]
        ):
            raise ValueError(f"{slot}: refine outside option source limits")
        rows = box.get("rows", [])
        taken = set()
        records[slot] = []
        for i, entry, code, value in options:
            possible = [r for r in rows if r["option_code"] == code]
            line = entry.get("line", i)
            if (
                "line" not in entry
                and len(entries) == 1
                and possible
                and len({r["group"] for r in possible}) == 1
            ):
                line = int(possible[0]["group"])
            validation.number("option line", line, 1)
            if line > 5 or line in taken:
                raise ValueError(f"{slot}: invalid or duplicate random option line")
            taken.add(line)
            if rows:
                candidates = [r for r in possible if str(r["group"]) == str(line)]
                if not candidates:
                    raise ValueError(f"{slot}: {code} unavailable on line {line}")
                if not any(
                    value in r["value_choices"]
                    if r.get("value_choices")
                    else r["min_value"] <= value <= r["max_value"]
                    for r in candidates
                ):
                    raise ValueError(f"{slot}: {code} outside listed range on line {line}")
            elif ("%%" in catalog()[code][0] or code == "VAR_PLUSASPD") and value > 100:
                raise ValueError("Option value exceeds adapter limit for unverified rolls")
            records[slot].append(
                {
                    "line": line,
                    "code": code,
                    "value": value,
                    "source": entry.get("source", "player"),
                    "box": box.get("key"),
                    "range_source": box.get("origin"),
                    "display": core._stage13_replace_percent_tokens(catalog()[code][0], str(value)),
                }
            )
        if not rows:
            notes.append(f"{slot}: player-supplied random effects. Item eligibility and ranges unverified.")
        absent = sorted(set(box.get("required", [])) - taken)
        if absent:
            missing[slot] = absent
            notes.append(f"{slot}: random option lines {absent} omitted. No values assumed.")
    return records, missing, notes


def render(core, entries):
    # Only catalogued numeric templates are allowed here, never user text.
    return "\n".join(
        core._stage13_replace_percent_tokens(catalog()[e["code"]][1], str(e["value"])) for e in entries
    )


def describe(item, query, offset, limit):
    import engine

    with engine.LOCK:
        _, rt, _ = engine.load_engine(False)
        record = rt.data.parsed_items.get(item)
        if not record:
            return [], None
        name = record.get("base_name") or record["name"]
        search = "https://www.google.com/search?" + urlencode({"q": f"{name} 附魔 site:ro.gnjoy.com.tw"})
        result = []
        start = max(0, offset)
        for box in profiles(item):
            visible = []
            for row in box["rows"]:
                code = row["option_code"]
                label = catalog().get(code, (row.get("display_preview") or code,))[0]
                if compact(query) not in compact(label + code + " ".join(ALIASES.get(code, []))):
                    continue
                visible.append(
                    {
                        "line": row["group"],
                        "code": code,
                        "label": label.replace("%%", "%").replace("%d", "N"),
                        "min": row["min_value"],
                        "max": row["max_value"],
                        "choices": row.get("value_choices", []),
                        "supported": code in catalog(),
                    }
                )
            result.append(
                {k: v for k, v in box.items() if k != "rows"}
                | {
                    "profile_available": bool(box["rows"]),
                    "total": len(visible),
                    "options": visible[start : start + max(1, min(limit, 100))],
                }
            )
        return result, search
