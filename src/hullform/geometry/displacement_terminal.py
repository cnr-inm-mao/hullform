"""Host-side surface payload of a build request (master control nets and identity)."""

from __future__ import annotations

import hashlib
from copy import deepcopy
from importlib.resources import files
from typing import Any

from hullform.geometry.displacement_contract import (
    KERNEL,
    construction_name,
    design_digest,
    digest,
    uses_semantic_longitudinal,
)
from hullform.geometry.surface_fairing import production_surface_payload

GEOMETRY_CODE = (
    "geometry/bspline.py",
    "geometry/fairing_worker.py",
    "geometry/surface_fairing.py",
    "geometry/displacement_terminal.py",
    "geometry/displacement_contract.py",
    "geometry/longitudinal_law.py",
    "backends/ocp/monohull.py",
    "backends/ocp/multihull.py",
    "backends/ocp/asymmetric_stem.py",
    "backends/ocp/constrained_transom.py",
)


def displacement_surface_payload(
    hulls: list[dict[str, Any]], point: str
) -> dict[str, Any]:
    source_hulls = deepcopy(hulls)
    longitudinal_hulls = [
        h
        for h in source_hulls
        if uses_semantic_longitudinal(h["geometry"])
    ]
    for hull in longitudinal_hulls:
        # Only the reference section is taken from this unchanged solver. The
        # new retained longitudinal law consumes the original design exponent.
        hull["geometry"]["longitudinal_shape"]["fullness"] = 0.65
    source = production_surface_payload(source_hulls)
    result: dict[str, Any] = {
        # Version 2 (HullForm 1.0): code_sha256 lists the geometry modules that
        # actually construct the OCP solid, keyed by package-relative path. The
        # data identities (point, source_sha256, design_sha256) are unchanged.
        "schema_version": 2,
        "kernel": KERNEL,
        "point": point,
        "source": source,
        "source_sha256": digest(source),
        "design_sha256": design_digest(hulls),
        "code_sha256": {
            name: hashlib.sha256(files("hullform").joinpath(name).read_bytes()).hexdigest()
            for name in GEOMETRY_CODE
        },
    }
    if longitudinal_hulls:
        result["longitudinal_construction"] = construction_name(longitudinal_hulls[0]["geometry"])
        result["master_source_fullness"] = 0.65
    return result
