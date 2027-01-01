"""Pure-Python geometry: design contract, design vectors, section nets and laws."""

from hullform.geometry.bspline import BSplineBasis, TensorBSplineSurface
from hullform.geometry.design_space import (
    ParameterSpec,
    apply_assembly_vector,
    assembly_design_space,
    assembly_to_vector,
    full_factorial,
    latin_hypercube,
)

__all__ = [
    "BSplineBasis",
    "ParameterSpec",
    "TensorBSplineSurface",
    "apply_assembly_vector",
    "assembly_design_space",
    "assembly_to_vector",
    "full_factorial",
    "latin_hypercube",
]
