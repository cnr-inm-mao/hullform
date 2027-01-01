"""Stdlib-only inspection contract shared by the host and the isolated OCP worker."""

import json
import math
from typing import Any

VERSION = "hullform-inspection-0.1"
START = "<<<HULLFORM_INSPECTION_START>>>"
END = "<<<HULLFORM_INSPECTION_END>>>"
FAMILIES = {
    "stations": ("station", 0),
    "waterlines": ("waterline", 2),
    "buttocks": ("buttock", 1),
}


def display_sampling() -> dict[str, Any]:
    """Fixed display settings, not design variables or CAD error bounds."""
    return {
        "mesh_preset": "inspection_balanced_v1",
        "intersection_points_per_edge": 161,
        "mesh_linear_deflection_mm": 2.0,
        "mesh_angular_deflection_rad": 0.06,
        "relative": False,
    }


def validate_display_sampling(value: Any) -> None:
    expected = display_sampling()
    if (
        not isinstance(value, dict)
        or value.keys() != expected.keys()
        or any(
            type(value[k]) is not type(v) or value[k] != v for k, v in expected.items()
        )
    ):
        raise ValueError("inspection display sampling mismatch")


def grids(hull: dict[str, Any]) -> dict[str, list[float]]:
    d, t = hull["geometry"]["principal_dimensions"], hull["transform"]
    return {
        "stations": [
            t["x"] - d["length"] / 2 + i * d["length"] / 24 for i in range(25)
        ],
        "waterlines": [
            t["z"] + d["depth"] * (0.025 + i * 0.95 / 11) for i in range(12)
        ],
        "buttocks": [t["y"] - d["beam"] / 2 + i * d["beam"] / 24 for i in range(25)],
    }


def coverage(hull: dict[str, Any], lines: dict[str, Any]) -> dict[str, Any]:
    """Retain the existing finite per-hull interior-coverage gate."""
    gates = {}
    for family, values in grids(hull).items():
        rows = lines.get(family, [])
        positions = len(rows) == len(values) and all(
            math.isclose(row["value_m"], value, rel_tol=0, abs_tol=1e-12)
            for row, value in zip(rows, values, strict=True)
        )
        interior = rows if family == "waterlines" else rows[1:-1]
        covered = bool(interior) and all(
            row.get("error") is None
            and row["component_count"] > 0
            and row["closed_component_count"] == row["component_count"]
            and len(row["polylines"]) == row["component_count"]
            and all(
                p["closed"] is True and len(p["points_m"]) >= 4
                for p in row["polylines"]
            )
            for row in interior
        )
        errors = [r["error"] for r in rows if r.get("error")]
        gates[family] = {
            "requested_count": len(values),
            "actual_count": len(rows),
            "physical_grid_matches": positions,
            "interior_nonempty_closed": covered,
            "supporting_end_planes_excluded": family != "waterlines",
            "errors": errors,
            "passed": positions and covered and not errors,
        }
    return {"families": gates, "passed": all(g["passed"] for g in gates.values())}


def parse_response(stdout: str) -> dict[str, Any]:
    if stdout.count(START) != 1 or stdout.count(END) != 1:
        raise ValueError("missing or duplicate inspection markers")
    start, end = stdout.index(START) + len(START), stdout.index(END)
    if end < start:
        raise ValueError("inspection markers out of order")
    result = json.loads(stdout[start:end])
    if (
        not isinstance(result, dict)
        or result.get("inspection_version") != VERSION
        or type(result.get("success")) is not bool
        or not isinstance(result.get("diagnostics"), list)
        or not all(isinstance(x, str) for x in result["diagnostics"])
    ):
        raise ValueError("invalid inspection response")
    if result["success"] and (
        result["diagnostics"] or not isinstance(result.get("data_sha256"), str)
    ):
        raise ValueError("incomplete successful inspection response")
    return dict(result)
