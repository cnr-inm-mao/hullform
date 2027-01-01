"""Backend-neutral OCP topology helpers: shape inventory, closed-solid test, bounds."""
import math

from OCP.BRep import BRep_Tool
from OCP.BRepBndLib import BRepBndLib
from OCP.Bnd import Bnd_Box
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.TopAbs import TopAbs_SHELL, TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS


def items(shape, kind, cast):
    result = []
    e = TopExp_Explorer(shape, kind)
    while e.More():
        result.append(cast(e.Current()))
        e.Next()
    return result


def closed_solid(shape):
    if shape.IsNull() or not BRepCheck_Analyzer(shape).IsValid():
        return False
    solids = items(shape, TopAbs_SOLID, TopoDS.Solid_s)
    shells = items(shape, TopAbs_SHELL, TopoDS.Shell_s)
    return len(solids) == 1 and bool(shells) and all(BRep_Tool.IsClosed_s(s) for s in shells)


def bounds(shape):
    """Optimal bounding box in metres (xmin, xmax, ymin, ymax, zmin, zmax)."""
    box=Bnd_Box(); BRepBndLib.AddOptimal_s(shape,box,False,False)
    x,y,z,X,Y,Z=box.Get()
    result=[v/1000 for v in (x,X,y,Y,z,Z)]
    if not all(math.isfinite(v) for v in result):
        raise ValueError("nonfinite CAD bounds")
    return result
