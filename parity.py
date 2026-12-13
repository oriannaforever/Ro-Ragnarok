"""Compare independently produced native snapshots; does NOT execute Landgris."""

import math


def read_path(obj, path):
    for key in path.split("."):
        if not isinstance(obj, dict) or key not in obj:
            raise KeyError(path)
        obj = obj[key]
    return obj


def compare_snapshots(primary, reference, fields, tolerance=0.0):
    if not math.isfinite(tolerance) or tolerance < 0:
        raise ValueError("Tolerance must be finite and nonnegative")
    if not fields:
        raise ValueError("Specify at least one equivalent field pair")
    rows = []
    for pair in fields:
        a, b = pair["primary"], pair["reference"]
        row = {"primary_path": a, "reference_path": b}
        try:
            x, y = read_path(primary, a), read_path(reference, b)
            row.update(primary=x, reference=y)
            if x is None or y is None:
                row.update(match=False, error="Missing usable value (null)")
            elif (
                isinstance(x, (int, float))
                and isinstance(y, (int, float))
                and not isinstance(x, bool)
                and not isinstance(y, bool)
            ):
                if not math.isfinite(x) or not math.isfinite(y):
                    row.update(match=False, error="Non-finite numeric value")
                else:
                    row["absolute_difference"] = abs(x - y)
                    row["match"] = math.isclose(x, y, abs_tol=tolerance, rel_tol=0)
            else:
                row["match"] = type(x) is type(y) and x == y
        except KeyError as exc:
            row.update(match=False, error=f"Missing field: {exc}")
        rows.append(row)
    return {
        "mode": "snapshot comparison only; inputs and engine provenance must be verified independently",
        "all_match": all(r["match"] for r in rows),
        "fields": rows,
    }


def check_native(actual, fixture):
    import integrity
    from analysis_tools import damage_range

    damage_range(actual)
    source = fixture["source"]
    if (
        actual["upstream_commit"] != source["commit"]
        or source["commit"] != integrity.UPSTREAM_SHA
        or source["tree_sha256"] != integrity.TREE_SHA256
        or source["version"] != actual["core_version"]
        or source["data_tree"] != integrity.DATA_TREE
        or source["data_version"] != actual["source"]["data_version"]
    ):
        raise ValueError("Native source or data mismatch")
    required = {"damage.total_damage", "damage.total_damage_min"}
    if required - {p["primary"] for p in fixture["fields"]}:
        raise ValueError("Both min and max damage are required")
    return compare_snapshots(actual, fixture["reference"], fixture["fields"], fixture.get("tolerance", 0))
