"""Analysis of native results, never a replacement RO damage formula."""

from __future__ import annotations

import copy
import itertools
import math
from collections import defaultdict

import engine

MAX_EVALUATIONS = 256


def finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def damage_range(result):
    damage = result.get("damage")
    if not isinstance(damage, dict):
        raise ValueError("Native damage unavailable: " + str(result.get("warnings", [])))
    lo, hi = damage.get("total_damage_min"), damage.get("total_damage")
    if not (finite(lo) and finite(hi) and 0 <= lo <= hi):
        raise ValueError("Native damage range missing or invalid")
    return lo, hi


def same_scenario(a, b):
    # Compare resolved inputs, not merely defaults in the user JSON.
    da, db = a.get("damage"), b.get("damage")
    if not isinstance(da, dict) or not isinstance(db, dict):
        return False
    sa, sb = da.get("skill"), db.get("skill")
    if not isinstance(sa, dict) or not isinstance(sb, dict):
        return False
    keys = ("skill_id", "level", "attack_element", "attack_type")
    return (
        sa.get("skill_id") is not None
        and sa.get("level") is not None
        and all(sa.get(k) == sb.get(k) for k in keys)
        and isinstance(da.get("monster"), dict)
        and da["monster"] == db.get("monster")
    )


def trace_delta(base, candidate):
    """Show original core breakdown values, plus original effect source rows.
    Some native rows are display-rounded or not independent multipliers.
    """

    def indexed(result):
        rows = ((result.get("damage") or {}).get("breakdown") or {}).get("rows", [])
        out = {}
        for row in rows:
            key = row.get("key")
            if key is None or key in out:
                raise ValueError("Native breakdown has missing or duplicate row keys")
            out[key] = row
        return out

    def effects(result):
        out = defaultdict(list)
        for row in result.get("effect_trace", []):
            out[(row["name"], row["unit"])].extend(row["entries"])
        return out

    a, b = indexed(base), indexed(candidate)
    rows = []
    for key in sorted(a.keys() | b.keys()):
        x, y = a.get(key), b.get(key)
        xv, yv = (x or {}).get("value"), (y or {}).get("value")
        r = {"key": key, "baseline": x, "candidate": y}
        if x and y and x.get("unit") == y.get("unit") and finite(xv) and finite(yv):
            r["difference"] = yv - xv
        rows.append(r)
    ae, be = effects(base), effects(candidate)
    changes = [
        {"name": k[0], "unit": k[1], "baseline": ae[k], "candidate": be[k]}
        for k in sorted(ae.keys() | be.keys())
        if ae[k] != be[k]
    ]
    out = {
        "warnings": {
            "baseline": base.get("warnings", []),
            "candidate": candidate.get("warnings", []),
        },
        "calculation_status": {
            "baseline": base.get("calculation_status"),
            "candidate": candidate.get("calculation_status"),
        },
        "same_resolved_scenario": same_scenario(base, candidate),
        "native_breakdown": rows,
        "changed_effect_sources": changes,
        "note": "Original display rows may be rounded or overlap. Do not multiply them as independent factors.",
    }
    if out["same_resolved_scenario"]:
        alo, ahi = damage_range(base)
        blo, bhi = damage_range(candidate)
        out["damage_change_percent"] = {
            "min": engine.relative(alo, blo),
            "max": engine.relative(ahi, bhi),
        }
    return out


def optimize(
    base,
    groups,
    overrides=None,
    include_kro=False,
    top=10,
    objective="maximum",
    max_evaluations=MAX_EVALUATIONS,
):
    """Exhaustively compare explicitly supplied candidate groups, not all possible RO builds.
    Every group must correspond to one independent equipment slot; combinations are
    evaluated by the upstream engine so set bonuses are recalculated.
    """
    if objective not in {"minimum", "maximum", "midrange"}:
        raise ValueError("objective must be minimum, maximum or midrange (not expected value)")
    if (
        not isinstance(groups, dict)
        or not groups
        or any(not isinstance(g, list) or not g for g in groups.values())
    ):
        raise ValueError("groups must map slot names to nonempty lists of whole-slot replacement specs")
    if not isinstance(top, int) or isinstance(top, bool) or not 1 <= top <= 50:
        raise ValueError("top must be 1–50")
    if (
        not isinstance(max_evaluations, int)
        or isinstance(max_evaluations, bool)
        or not 1 <= max_evaluations <= MAX_EVALUATIONS
    ):
        raise ValueError(f"max_evaluations must be 1–{MAX_EVALUATIONS}")
    count = math.prod(map(len, groups.values()))
    if count > max_evaluations:
        raise ValueError(
            f"{count} combinations exceeds requested budget {max_evaluations}; narrow the candidates. No partial ranking returned."
        )
    baseline = engine.calculate(base, overrides, include_kro)
    base_range = damage_range(baseline)

    def metric(r):
        return r[0] if objective == "minimum" else r[1] if objective == "maximum" else (r[0] + r[1]) / 2

    base_score = metric(base_range)
    valid, errors, flagged = [], [], []
    for index, specs in enumerate(itertools.product(*groups.values()), 1):
        choices = dict(zip(groups, specs))
        try:
            build = engine.prepare_build(base, choices, include_kro)
            result = engine.calculate(build, overrides, include_kro)
            r = damage_range(result)
            if not same_scenario(baseline, result):
                raise ValueError("Resolved skill/target/attack element differs from baseline")
            row = {
                "index": index,
                "equipment": choices,
                "minimum": r[0],
                "maximum": r[1],
                "score": metric(r),
                "change_pct": engine.relative(base_score, metric(r)),
                "warnings": result.get("warnings", []),
                **{k: result[k] for k in engine.state.STATUS if k in result},
                "equipment_warnings": (result.get("equipment") or {}).get("warnings", []),
            }
            # Upstream warnings are retained and excluded from the clean ranking, not declared illegal.
            if row["warnings"] or row["equipment_warnings"]:
                flagged.append(row)
            else:
                valid.append(row)
        except Exception as exc:
            errors.append(
                {
                    "index": index,
                    "equipment": choices,
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
    valid.sort(key=lambda r: (-r["score"], r["index"]))
    flagged.sort(key=lambda r: (-r["score"], r["index"]))
    return {
        "objective": objective,
        "candidate_count": count,
        "evaluated": count,
        "clean_count": len(valid),
        "flagged_count": len(flagged),
        "error_count": len(errors),
        "baseline": {
            "minimum": base_range[0],
            "maximum": base_range[1],
            "score": base_score,
            "warnings": baseline.get("warnings", []),
            **{k: baseline[k] for k in engine.state.STATUS if k in baseline},
        },
        "ranked": valid[:top],
        "flagged_not_ranked": flagged[:top],
        "errors": errors,
        "coverage": "Only supplied candidate combinations; no claim of global optimum or in-game legality. Midrange is not statistical expected damage.",
    }


def candidate_page(
    slot,
    query="",
    offset=0,
    limit=30,
    refine=0,
    grade="N",
    cards=None,
    include_kro=False,
):
    """Generate explicit specs from a native slot-filtered search. No auto assumption that all jobs may equip them."""
    info = engine.search(query, slot, limit, include_kro, offset)
    if not isinstance(info, dict) or not isinstance(info.get("items"), list):
        raise ValueError("Unexpected native equipment search shape")
    candidates = [
        {
            "item": item["item_id"],
            "refine": refine,
            "grade": grade,
            "cards": copy.deepcopy(cards or []),
        }
        for item in info["items"]
    ]
    return {
        "slot": slot,
        "offset": info.get("offset", offset),
        "total": info.get("total"),
        "candidates": candidates,
        "items": info["items"],
        "warning": "Search only filters slot; check job, grade/refine, card/enchant eligibility. Requested refine/grade/cards are not inferred to be legal.",
    }
