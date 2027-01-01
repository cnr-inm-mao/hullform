"""Ordered design vectors for the supported assemblies, and sampling helpers.

A monohull has 16 local coordinates. A catamaran has the 16 coordinates of
its independent port demihull, the centreline separation and three inboard
section values. A trimaran has 16 centre-hull and 16 port-ama coordinates,
the ama offset and aft stagger, and three inboard ama section values. The
opposite demihull or ama is resolved from its explicit mirror relation.
"""

from __future__ import annotations

import itertools
import math
import random
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any

from hullform.geometry.displacement_contract import (
    MONOHULL_FAMILY,
    MONOHULL_LOCAL_BOUNDS,
    MULTIHULL_FAMILY,
    MULTIHULL_LOCAL_BOUNDS,
    MULTIHULL_PLACEMENT_BOUNDS,
    SIDE_FIELDS,
    validate_assembly,
)
from hullform.geometry.ocp_family import reference_projection, resolved, space_version
from hullform.model._utils import to_primitive
from hullform.model.assembly import AssemblySpec

REFERENCE_SPACE = "round_bilge_assembly_space_v2"


@dataclass(frozen=True, slots=True)
class ParameterSpec:
    """One continuous design coordinate with its bounds."""

    name: str
    path: str
    unit: str
    lower: float
    upper: float
    category: str = "continuous"

    def __post_init__(self) -> None:
        if not self.name or not self.path:
            raise ValueError("parameter name and path are required")
        if not math.isfinite(self.lower) or not math.isfinite(self.upper):
            raise ValueError(f"non-finite bounds for {self.name}")
        if self.lower >= self.upper:
            raise ValueError(f"lower bound must be below upper for {self.name}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "path": self.path,
            "unit": self.unit,
            "lower": self.lower,
            "upper": self.upper,
            "category": self.category,
        }


# (name, path below the hull geometry, unit), in vector order.
_LOCAL = (
    ("length_m", "principal_dimensions.length", "m"),
    ("beam_m", "principal_dimensions.beam", "m"),
    ("depth_m", "principal_dimensions.depth", "m"),
    ("draft_m", "principal_dimensions.design_draft", "m"),
    ("longitudinal_fullness", "longitudinal_shape.fullness", "ratio"),
    ("section_fullness", "section.port.fullness", "ratio"),
    ("deadrise_deg", "section.port.deadrise_angle", "deg"),
    ("flare_deg", "section.port.flare_angle", "deg"),
    ("bow_length_ratio", "bow.length_ratio", "ratio"),
    ("bow_fullness", "bow.fullness", "ratio"),
    ("stern_length_ratio", "stern.length_ratio", "ratio"),
    ("stern_fullness", "stern.fullness", "ratio"),
    ("transom_width_ratio", "stern.transom_width_ratio", "ratio"),
    ("forefoot_run_m", "terminal_design.forefoot.run_m", "m"),
    ("forefoot_rise_m", "terminal_design.forefoot.rise_m", "m"),
    ("transom_exponent", "terminal_design.transom_section.exponent", "ratio"),
)


def _local_parameters(bounds: dict[str, tuple[float, float]]) -> tuple[ParameterSpec, ...]:
    return tuple(
        ParameterSpec(name, "geometry." + path, unit, *bounds[path]) for name, path, unit in _LOCAL
    )


def parameters(configuration: str) -> tuple[ParameterSpec, ...]:
    """The ordered design coordinates of one configuration."""
    if configuration == "monohull":
        return tuple(
            replace(p, name="hull_0." + p.name, path="hull_0." + p.path)
            for p in _local_parameters(MONOHULL_LOCAL_BOUNDS)
        )
    local = _local_parameters(MULTIHULL_LOCAL_BOUNDS)
    if configuration == "catamaran":
        components, placement = ["hull_1"], ["separation_m"]
    elif configuration == "trimaran":
        components, placement = ["hull_0", "hull_1"], ["ama_offset_m", "aft_stagger_m"]
    else:
        raise ValueError("expected monohull, catamaran or trimaran")
    result = [
        replace(p, name=slot + "." + p.name, path=slot + "." + p.path)
        for slot in components
        for p in local
    ]
    result.extend(
        ParameterSpec(k, "assembly." + k, "m", *MULTIHULL_PLACEMENT_BOUNDS[k]) for k in placement
    )
    result.extend(
        replace(p, name="inboard_" + p.name, path="hull_1." + p.path.replace(".port.", ".starboard."))
        for p in local
        if ".section.port." in p.path
    )
    return tuple(result)


def _check(model: AssemblySpec) -> None:
    hulls = resolved(reference_projection(model))
    expected = MONOHULL_FAMILY if model.configuration.value == "monohull" else MULTIHULL_FAMILY
    if any((h["geometry"].get("terminal_design") or {}).get("family") != expected for h in hulls):
        raise ValueError("expected a round-bilge assembly")
    validate_assembly(
        dict(
            configuration=model.configuration.value,
            schema_version=model.schema_version,
            resolved_hulls=hulls,
        )
    )


def _set_path(document: dict[str, Any], path: str, value: float) -> None:
    cursor: Any = document
    parts = path.split(".")
    for part in parts[:-1]:
        if not isinstance(cursor, dict) or part not in cursor:
            raise ValueError(f"unknown parameter path component: {part}")
        cursor = cursor[part]
    if not isinstance(cursor, dict) or parts[-1] not in cursor:
        raise ValueError(f"unknown parameter path: {path}")
    cursor[parts[-1]] = float(value)


def validate_vector(values: Sequence[float], specs: Sequence[ParameterSpec]) -> None:
    if len(values) != len(specs):
        raise ValueError(f"expected {len(specs)} values, got {len(values)}")
    for value, parameter in zip(values, specs, strict=True):
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise ValueError(f"{parameter.name} must be numeric")
        if not math.isfinite(float(value)) or not parameter.lower <= float(value) <= parameter.upper:
            raise ValueError(
                f"{parameter.name}={value!r} outside [{parameter.lower}, {parameter.upper}]"
            )


def assembly_to_vector(model: AssemblySpec) -> tuple[float, ...]:
    """Encode a supported assembly as its ordered design vector."""
    _check(model)
    hulls = {h["slot"]: h for h in map(to_primitive, model.resolve())}
    placements: dict[str, float] = {}
    if "hull_1" in hulls:
        pos = hulls["hull_1"]["transform"]
        placements.update(separation_m=2 * pos["y"], ama_offset_m=pos["y"], aft_stagger_m=-pos["x"])
    values = []
    for p in parameters(model.configuration.value):
        slot, path = p.path.split(".", 1)
        if slot == "assembly":
            values.append(placements[path])
        else:
            node = hulls[slot]
            for part in path.split("."):
                node = node[part]
            values.append(float(node))
    return tuple(values)


def assembly_design_space(model: AssemblySpec) -> dict[str, Any]:
    """Describe the design space of a template assembly."""
    _check(model)
    params = parameters(model.configuration.value)
    return dict(
        design_space_version=space_version(resolved(model)) or REFERENCE_SPACE,
        configuration=model.configuration.value,
        dimension=len(params),
        parameters=[p.to_dict() for p in params],
        placement={
            "monohull": "single centre hull at the assembly baseline",
            "catamaran": "demihull centreline offset = half the separation",
            "trimaran": "ama baseline = centre design draft minus local ama draft",
        }[model.configuration.value],
        longitudinal_domains="Both terminal ratios in [0.25, 0.45]."
        if model.configuration.value == "monohull"
        else (
            "Both terminal ratios in [0.25, 0.45], or both 0.5 with unit terminal "
            "fullness and longitudinal fullness 0.65."
        ),
    )


def apply_assembly_vector(template: AssemblySpec, values: Sequence[float]) -> AssemblySpec:
    """Rebuild the complete assembly from a vector, keeping its component identities."""
    _check(template)
    params = parameters(template.configuration.value)
    validate_vector(values, params)
    document = template.to_dict()
    hulls = {h["slot"]: h for h in document["assembly"]["hulls"]}
    placement = {}
    for p, value in zip(params, values, strict=True):
        slot, path = p.path.split(".", 1)
        if slot == "assembly":
            placement[path] = float(value)
        else:
            _set_path(hulls[slot], path, float(value))
    if "hull_0" in hulls:
        main = hulls["hull_0"]["geometry"]
        for field in SIDE_FIELDS:
            main["section"]["starboard"][field] = main["section"]["port"][field]
    if "hull_1" in hulls:
        port, opposite = hulls["hull_1"], hulls["hull_2"]
        if template.configuration.value == "catamaran":
            x, y, z = 0.0, placement["separation_m"] / 2, 0.0
        else:
            draft = hulls["hull_0"]["geometry"]["principal_dimensions"]["design_draft"]
            z = draft - port["geometry"]["principal_dimensions"]["design_draft"]
            x, y = -placement["aft_stagger_m"], placement["ama_offset_m"]
        for h, sign in ((port, 1), (opposite, -1)):
            h["transform"].update(x=x, y=sign * y, z=z)
    result = AssemblySpec.from_dict(document)
    _check(result)
    return result


def full_factorial(specs: Sequence[ParameterSpec], *, levels: int = 3) -> list[tuple[float, ...]]:
    """A deterministic Cartesian plan with ``levels`` equally spaced values per coordinate."""
    if levels < 2:
        raise ValueError("full-factorial DOE requires at least two levels")
    axes = [
        tuple(p.lower + (p.upper - p.lower) * index / (levels - 1) for index in range(levels))
        for p in specs
    ]
    return [tuple(values) for values in itertools.product(*axes)]


def latin_hypercube(
    specs: Sequence[ParameterSpec], *, samples: int, seed: int = 0
) -> list[tuple[float, ...]]:
    """A reproducible Latin-hypercube plan (one point per stratum and coordinate)."""
    if samples < 1:
        raise ValueError("LHS requires at least one sample")
    rng = random.Random(seed)
    dimensions: list[list[float]] = []
    for p in specs:
        fractions = [(index + rng.random()) / samples for index in range(samples)]
        rng.shuffle(fractions)
        dimensions.append([p.lower + f * (p.upper - p.lower) for f in fractions])
    return [tuple(column[row] for column in dimensions) for row in range(samples)]
