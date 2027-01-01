"""The monotone-transom family and its identity.

``round_bilge_monohull_v2`` and ``round_bilge_multihull_v4`` accept the same
coordinates as the reference family (``round_bilge_monohull_v1`` and
``round_bilge_multihull_v2``) and differ only in the transom fit. A design is
checked against the reference bounds through its projection onto the
reference family; the projection is recorded in the build provenance.
"""
from copy import deepcopy
from hullform.model.assembly import AssemblySpec
from hullform.model._utils import to_primitive
from hullform.geometry.displacement_contract import (
    MONOHULL_FAMILY, MULTIHULL_FAMILY, design_digest, digest, validate_assembly,
)

MONO_V2 = "round_bilge_monohull_v2"
MULTI_V4 = "round_bilge_multihull_v4"
SPACE_V4 = "round_bilge_assembly_space_v4"
COMMON_FAMILIES = (MONO_V2, MULTI_V4)
VERSIONED_FAMILIES = COMMON_FAMILIES
MONOTONE_TRANSOM_METHOD = "monotone_increment_nnls_v1"


def family(hull):
    return (hull.get("geometry", {}).get("terminal_design") or {}).get("family")


def versioned_family(hulls):
    families = [family(h) for h in hulls]
    selected = set(families).intersection(VERSIONED_FAMILIES)
    if not selected:
        return None
    if len(set(families)) != 1:
        raise ValueError("mixed versioned geometry families are not supported")
    return families[0]


def is_versioned(hulls):
    return versioned_family(hulls) is not None


def space_version(hulls):
    selected = versioned_family(hulls)
    return SPACE_V4 if selected in COMMON_FAMILIES else None


def assembly_point(identity):
    return "assembly_v4:" + identity["design_sha256"]


def projection_family(selected, configuration):
    if selected == MONO_V2 and configuration == "monohull":
        return MONOHULL_FAMILY
    if selected == MULTI_V4 and configuration in ("catamaran", "trimaran"):
        return MULTIHULL_FAMILY
    raise ValueError("geometry family incompatible with configuration")


def resolved(model):
    return [to_primitive(h) for h in model.resolve()]


def reference_projection(model):
    """Use v2 only for unchanged physical-domain checks and master source nets."""
    selected = versioned_family(resolved(model))
    if selected is None:
        return model
    reference = projection_family(selected, model.configuration.value)
    doc = model.to_dict()
    for h in doc["assembly"]["hulls"]:
        if h.get("geometry") is not None:
            h["geometry"]["terminal_design"]["family"] = reference
    return AssemblySpec.from_dict(doc)


def provenance(assembly, surface):
    """Compute identities from actual resolved intent and the validated projection."""
    hulls = assembly["resolved_hulls"]
    selected = versioned_family(hulls)
    if selected is None:
        raise ValueError("versioned provenance requires homogeneous versioned intent")
    reference = projection_family(selected, assembly["configuration"])
    projected = deepcopy(assembly)
    for h in projected["resolved_hulls"]:
        h["geometry"]["terminal_design"]["family"] = reference
    point = validate_assembly(projected)
    if digest(surface["source"]) != surface["source_sha256"]:
        raise ValueError("source control net identity mismatch")
    return {
        "family": selected,
        "design_sha256": design_digest(hulls),
        "reference_validation_point": point,
        "reference_projection_sha256": design_digest(projected["resolved_hulls"]),
        "source_sha256": surface["source_sha256"],
        "component_methods": {h["id"]: MONOTONE_TRANSOM_METHOD for h in hulls},
    }
