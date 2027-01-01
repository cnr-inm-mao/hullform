"""Fail-closed capability contract for HullForm round-bilge designs.

Stdlib only. A resolved assembly is accepted only inside the declared bounds of
the reference families ``round_bilge_monohull_v1`` and
``round_bilge_multihull_v2``; every other geometry field must keep its fixed
value. The returned point names the design; the digests below are part of the
design identity and must not change for an unchanged design.
"""

import copy
import hashlib
import json
import math
import re
from typing import Any

PROFILE = "displacement_terminal_v1"
KERNEL = "displacement_terminal_control_net_v1"
MONOHULL_FAMILY = "round_bilge_monohull_v1"
MULTIHULL_FAMILY = "round_bilge_multihull_v2"
SIDE_FIELDS = ("fullness", "deadrise_angle", "flare_angle")

# Ordered local coordinates and their bounds (metres, degrees, ratios).
MONOHULL_LOCAL_BOUNDS = {
    "principal_dimensions.length": (18.0, 32.0),
    "principal_dimensions.beam": (4.5, 7.0),
    "principal_dimensions.depth": (2.0, 2.6),
    "principal_dimensions.design_draft": (0.8, 1.6),
    "longitudinal_shape.fullness": (0.55, 0.75),
    "section.port.fullness": (1.8, 2.6),
    "section.port.deadrise_angle": (4.0, 12.0),
    "section.port.flare_angle": (4.0, 12.0),
    "bow.length_ratio": (0.25, 0.45),
    "bow.fullness": (0.8, 1.2),
    "stern.length_ratio": (0.25, 0.45),
    "stern.fullness": (0.8, 1.2),
    "stern.transom_width_ratio": (0.55, 0.9),
    "terminal_design.forefoot.run_m": (0.4, 1.0),
    "terminal_design.forefoot.rise_m": (0.35, 0.8),
    "terminal_design.transom_section.exponent": (2.0, 6.0),
}
MULTIHULL_LOCAL_BOUNDS = {
    "principal_dimensions.length": (9.3, 32.0),
    "principal_dimensions.beam": (1.008, 7.0),
    "principal_dimensions.depth": (1.254, 3.0),
    "principal_dimensions.design_draft": (0.758, 1.6),
    "longitudinal_shape.fullness": (0.55, 0.75),
    "section.port.fullness": (1.8, 2.6),
    "section.port.deadrise_angle": (4.0, 12.0),
    "section.port.flare_angle": (4.0, 12.0),
    "bow.length_ratio": (0.25, 0.5),
    "bow.fullness": (0.8, 1.2),
    "stern.length_ratio": (0.25, 0.5),
    "stern.fullness": (0.8, 1.2),
    "stern.transom_width_ratio": (0.55, 0.9),
    "terminal_design.forefoot.run_m": (0.4, 1.0),
    "terminal_design.forefoot.rise_m": (0.3135, 0.8),
    "terminal_design.transom_section.exponent": (2.0, 6.0),
}
MULTIHULL_PLACEMENT_BOUNDS = {
    "separation_m": (8.0, 14.0),
    "ama_offset_m": (4.5, 10.0),
    "aft_stagger_m": (-3.0, 5.7),
}
ASSEMBLY_SLOTS = {"catamaran": {"hull_1", "hull_2"}, "trimaran": {"hull_0", "hull_1", "hull_2"}}
_IDENTIFIER = r"[a-z][a-z0-9_-]*"
_IDENTITY_TRANSFORM = dict(x=0.0, y=0.0, z=0.0, yaw=0.0, pitch=0.0, roll=0.0, mirror_y=False)

# Fixed fields of every supported hull. Numeric values marked as bounded above
# are replaced by the actual design values before comparison.
_BASE_GEOMETRY = {
    "principal_dimensions": {
        "length": 25.0,
        "beam": 5.5,
        "depth": 2.2,
        "design_draft": 1.2,
        "baseline_z": 0.0,
        "longitudinal_origin": 0.0,
    },
    "longitudinal_shape": {
        "fullness": 0.65,
        "bow_fullness": None,
        "stern_fullness": None,
        "parallel_midbody_ratio": 0.0,
        "station_distribution": "cosine",
    },
    "section": {
        "type": "round",
        "port": {
            "fullness": 2.2,
            "deadrise_angle": 8.0,
            "flare_angle": 8.0,
            "tumblehome_ratio": 0.0,
            "deck_half_breadth_ratio": 1.0,
            "roundness": 1.0,
        },
        "starboard": {
            "fullness": 2.2,
            "deadrise_angle": 8.0,
            "flare_angle": 8.0,
            "tumblehome_ratio": 0.0,
            "deck_half_breadth_ratio": 1.0,
            "roundness": 1.0,
        },
        "chine_type": "none",
    },
    "bow": {"type": "conventional", "length_ratio": 0.5, "fullness": 1.0},
    "stern": {
        "type": "transom",
        "length_ratio": 0.5,
        "fullness": 1.0,
        "transom_width_ratio": 0.75,
        "transom_draft_ratio": 0.0,
        "transom_rake_angle": 0.0,
    },
    "bulb": {
        "enabled": False,
        "length": 0.0,
        "maximum_width": 0.0,
        "maximum_height": 0.0,
        "center_x": 0.0,
        "center_z": 0.0,
        "fullness": 1.0,
    },
    "discretization": {"number_of_stations": 19, "section_points_per_side": 30},
    "terminal_design": {
        "family": None,
        "forefoot": {"run_m": 0.7, "rise_m": 0.55, "type": "rounded_forefoot_v1"},
        "transom_section": {"exponent": 4.0, "type": "planar_superellipse_v1"},
        "deck": {"type": "horizontal_closure_v1"},
    },
}


def digest(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def _match(actual: Any, expected: Any, path: str) -> None:
    if isinstance(expected, dict):
        if not isinstance(actual, dict) or set(actual) != set(expected):
            raise ValueError(f"{path}: unsupported or missing fields")
        for key, value in expected.items():
            _match(actual[key], value, f"{path}.{key}")
    elif isinstance(expected, int | float) and not isinstance(expected, bool):
        if (
            isinstance(actual, bool)
            or not isinstance(actual, int | float)
            or not math.isfinite(actual)
            or actual != expected
        ):
            raise ValueError(f"{path}: supports only {expected!r}, got {actual!r}")
    elif type(actual) is not type(expected) or actual != expected:
        raise ValueError(f"{path}: requires {expected!r}, got {actual!r}")


def _bounded(value: Any, bounds: tuple[float, float], name: str) -> None:
    if type(value) not in (int, float) or not bounds[0] <= value <= bounds[1]:
        raise ValueError(f"{name} outside {bounds}")


def nominal_monohull_geometry() -> dict[str, Any]:
    """The monohull reference point (the packaged monohull example)."""
    result = copy.deepcopy(_BASE_GEOMETRY)
    result["principal_dimensions"].update(beam=5.75, depth=2.3)
    result["bow"]["length_ratio"] = 0.35
    result["stern"].update(length_ratio=0.35, transom_width_ratio=0.725)
    result["terminal_design"]["family"] = MONOHULL_FAMILY
    return result


def _bounded_geometry(geometry: dict[str, Any], family: str, bounds: dict[str, tuple[float, float]]) -> None:
    """Check bounded coordinates, then require every other field at its fixed value."""
    expected = copy.deepcopy(_BASE_GEOMETRY)
    expected["terminal_design"]["family"] = family
    full = dict(bounds)
    for field in SIDE_FIELDS:
        full["section.starboard." + field] = full["section.port." + field]
    for path, interval in full.items():
        actual, target = geometry, expected
        *parts, key = path.split(".")
        for part in parts:
            if not isinstance(actual, dict) or part not in actual:
                raise ValueError(f"{path}: missing field")
            actual, target = actual[part], target[part]
        _bounded(actual.get(key), interval, path)
        target[key] = actual[key]
    _match(geometry, expected, "geometry")
    dimensions = geometry["principal_dimensions"]
    if dimensions["design_draft"] >= dimensions["depth"]:
        raise ValueError("local design draft must be below deck")
    if not geometry["terminal_design"]["forefoot"]["run_m"] < geometry["bow"]["length_ratio"] * dimensions["length"]:
        raise ValueError("forefoot run must be shorter than the bow region")


def _monohull_local_point(geometry: dict[str, Any]) -> str:
    _bounded_geometry(geometry, MONOHULL_FAMILY, MONOHULL_LOCAL_BOUNDS)
    if geometry["section"]["port"] != geometry["section"]["starboard"]:
        raise ValueError("the monohull section must be port/starboard symmetric")
    if geometry == nominal_monohull_geometry():
        return MONOHULL_FAMILY + ":nominal"
    return MONOHULL_FAMILY + ":" + digest(geometry)


def _multihull_local_point(geometry: dict[str, Any]) -> str:
    _bounded_geometry(geometry, MULTIHULL_FAMILY, MULTIHULL_LOCAL_BOUNDS)
    bow, stern = geometry["bow"], geometry["stern"]
    if bow["length_ratio"] <= 0.45 and stern["length_ratio"] <= 0.45:
        regime = "semantic"
    elif (
        bow["length_ratio"],
        stern["length_ratio"],
        bow["fullness"],
        stern["fullness"],
        geometry["longitudinal_shape"]["fullness"],
    ) == (0.5, 0.5, 1.0, 1.0, 0.65):
        regime = "half_length"
    else:
        raise ValueError("terminal proportions between the two supported regimes")
    return MULTIHULL_FAMILY + ":" + regime + ":" + digest(geometry)


def local_point(geometry: dict[str, Any]) -> str:
    family = (geometry.get("terminal_design") or {}).get("family")
    if family == MONOHULL_FAMILY:
        return _monohull_local_point(geometry)
    if family == MULTIHULL_FAMILY:
        return _multihull_local_point(geometry)
    raise ValueError(f"unsupported geometry family {family!r}")


def uses_semantic_longitudinal(geometry: dict[str, Any]) -> bool:
    if geometry["terminal_design"]["family"] == MULTIHULL_FAMILY:
        return geometry["bow"]["length_ratio"] != 0.5
    return True


def construction_name(geometry: dict[str, Any]) -> str:
    return "semantic_longitudinal_v2"


def design_digest(hulls: list[dict[str, Any]]) -> str:
    # A monohull is identified by its local geometry; a multihull by all its
    # resolved hulls, including placement, role and relationship provenance.
    return digest(hulls[0]["geometry"] if len(hulls) == 1 else hulls)


def _check_hull(hull: Any, *, role: str, side: str, relation: str, source: str | None, xyz: tuple) -> None:
    if not isinstance(hull, dict) or not re.fullmatch(_IDENTIFIER, str(hull.get("id", ""))):
        raise ValueError("invalid hull identity")
    for key, value in dict(
        active=True, role=role, side=side, relation_kind=relation, relation_source=source
    ).items():
        _match(hull.get(key), value, key)
    _match(hull.get("transform"), dict(_IDENTITY_TRANSFORM, x=xyz[0], y=xyz[1], z=xyz[2]), "transform")


def _multihull_assembly(configuration: str, hulls: list[dict[str, Any]]) -> str:
    slots = {h.get("slot"): h for h in hulls if isinstance(h, dict)}
    if set(slots) != ASSEMBLY_SLOTS[configuration] or len(slots) != len(hulls):
        raise ValueError(f"a {configuration} requires one hull in each of {sorted(ASSEMBLY_SLOTS[configuration])}")
    ids = [h.get("id") for h in hulls]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate hull identities")
    for hull in hulls:
        local_point(hull.get("geometry") or {})
        if hull["geometry"]["terminal_design"]["family"] != MULTIHULL_FAMILY:
            raise ValueError("a multihull requires the multihull family on every hull")
    port, opposite = slots["hull_1"], slots["hull_2"]
    tri = configuration == "trimaran"
    role = "ama" if tri else "demihull"
    x, y, z = (port["transform"].get(k) for k in ("x", "y", "z"))
    if any(type(v) not in (int, float) or not math.isfinite(v) for v in (x, y, z)):
        raise ValueError("invalid placement translation")
    if tri:
        centre = slots["hull_0"]
        a = port["geometry"]["principal_dimensions"]
        c = centre["geometry"]["principal_dimensions"]
        if centre["geometry"]["section"]["port"] != centre["geometry"]["section"]["starboard"]:
            raise ValueError("centre hull requires a symmetric section")
        _bounded(-x, MULTIHULL_PLACEMENT_BOUNDS["aft_stagger_m"], "aft stagger")
        _bounded(y, MULTIHULL_PLACEMENT_BOUNDS["ama_offset_m"], "ama offset")
        if y <= (a["beam"] + c["beam"]) / 2:
            raise ValueError("insufficient lateral clearance")
        if not math.isclose(z + a["design_draft"], c["design_draft"], rel_tol=0, abs_tol=1e-12):
            raise ValueError("local design drafts must define the same global waterline")
    else:
        _bounded(2 * y, MULTIHULL_PLACEMENT_BOUNDS["separation_m"], "separation")
        if x != 0 or z != 0 or 2 * y <= port["geometry"]["principal_dimensions"]["beam"]:
            raise ValueError("unsupported catamaran placement")
    _check_hull(port, role=role, side="port", relation="independent", source=None, xyz=(x, y, z))
    _check_hull(opposite, role=role, side="starboard", relation="mirrored", source=port["id"], xyz=(x, -y, z))
    if tri:
        _check_hull(centre, role="main_hull", side="center", relation="independent", source=None, xyz=(0, 0, 0))
    mirrored = copy.deepcopy(port["geometry"])
    sides = mirrored["section"]
    sides["port"], sides["starboard"] = sides["starboard"], sides["port"]
    _match(opposite["geometry"], mirrored, "opposite hull")
    return "assembly_v1:" + digest(hulls)


def validate_assembly(assembly: dict[str, Any]) -> str:
    """Return the design point of a resolved assembly, or raise ValueError."""
    configuration = assembly.get("configuration")
    if configuration not in ("monohull", "catamaran", "trimaran"):
        raise ValueError("unsupported assembly configuration")
    if assembly.get("schema_version") != "hullform-0.1":
        raise ValueError("unsupported assembly schema")
    hulls = assembly.get("resolved_hulls")
    if not isinstance(hulls, list):
        raise ValueError("resolved hulls are required")
    if configuration != "monohull":
        return _multihull_assembly(configuration, hulls)
    if len(hulls) != 1:
        raise ValueError("a monohull requires exactly one hull")
    hull = hulls[0]
    _check_hull(hull, role="main_hull", side="center", relation="independent", source=None, xyz=(0.0, 0.0, 0.0))
    if hull.get("slot") != "hull_0":
        raise ValueError("the monohull occupies slot hull_0")
    point = local_point(hull.get("geometry") or {})
    if not point.startswith(MONOHULL_FAMILY + ":"):
        raise ValueError("a monohull requires the monohull family")
    return point
