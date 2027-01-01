"""HullForm public Python API: input model, design vectors and sampling helpers."""

from hullform.geometry.design_space import (
    ParameterSpec,
    apply_assembly_vector,
    assembly_design_space,
    assembly_to_vector,
    full_factorial,
    latin_hypercube,
)
from hullform.io.yaml import dump_assembly, load_assembly, loads_assembly
from hullform.model.assembly import AssemblySpec, ResolvedHull
from hullform.model.conventions import CoordinateSystemSpec
from hullform.model.enums import (
    BowType,
    Configuration,
    HullRole,
    HullSide,
    HullSlot,
    RelationKind,
    SectionType,
    SternType,
)
from hullform.model.hull import (
    BowSpec,
    BulbSpec,
    DiscretizationSpec,
    HullSpec,
    LongitudinalShapeSpec,
    PrincipalDimensions,
    SectionFamilySpec,
    SectionSideSpec,
    SternSpec,
)
from hullform.model.instance import HullInstance
from hullform.model.relations import HullRelation
from hullform.model.terminal_design import (
    DisplacementTerminalSpec,
    FlatDeckSpec,
    PlanarTransomSectionSpec,
    RoundedForefootSpec,
)
from hullform.model.transforms import HullTransform


__all__ = [
    "AssemblySpec",
    "BowSpec",
    "BowType",
    "BulbSpec",
    "Configuration",
    "CoordinateSystemSpec",
    "DiscretizationSpec",
    "DisplacementTerminalSpec",
    "FlatDeckSpec",
    "HullInstance",
    "HullRelation",
    "HullRole",
    "HullSide",
    "HullSlot",
    "HullSpec",
    "HullTransform",
    "LongitudinalShapeSpec",
    "ParameterSpec",
    "PlanarTransomSectionSpec",
    "PrincipalDimensions",
    "RelationKind",
    "ResolvedHull",
    "RoundedForefootSpec",
    "SectionFamilySpec",
    "SectionSideSpec",
    "SectionType",
    "SternSpec",
    "SternType",
    "apply_assembly_vector",
    "assembly_design_space",
    "assembly_to_vector",
    "dump_assembly",
    "full_factorial",
    "latin_hypercube",
    "load_assembly",
    "loads_assembly",
]

__version__ = "1.0.0"
