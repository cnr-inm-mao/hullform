"""Shared stem of an asymmetric hull: one stem edge fitted for both sides within the G0 budget."""
import math
from OCP.gp import gp_Pnt, gp_Vec, gp_Pnt2d
from OCP.Geom2d import Geom2d_BSplineCurve
from OCP.GCE2d import GCE2d_MakeSegment
from OCP.TColgp import TColgp_Array1OfPnt2d
from OCP.TColStd import TColStd_Array1OfReal, TColStd_Array1OfInteger
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire, BRepBuilderAPI_MakeFace
from OCP.BRepLib import BRepLib
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_VERTEX
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS
from .monohull import arr, require


def parameter_at_height(curve, height):
    lo, hi = 0., 1.
    for _ in range(52):
        mid = (lo + hi) / 2
        if curve.Value(mid).Z() < height:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def height_spline(reference, target, budget):
    for c in (reference, target):
        z = [c.Pole(i).Z() for i in range(1, c.NbPoles()+1)]
        require(z == sorted(z) and z[0] < z[-1], 'nonmonotone stem height controls')
    require(all(reference.Value(t).Distance(target.Value(t)) <= budget for t in (0., 1.)), 'stem endpoint mismatch')
    def node(t):
        v = t if t in (0., 1.) else parameter_at_height(target, reference.Value(t).Z())
        derivatives = []
        for c, u in ((reference, t), (target, v)):
            p, d1, d2 = gp_Pnt(), gp_Vec(), gp_Vec()
            c.D2(u, p, d1, d2)
            derivatives.append((d1.Z(), d2.Z()))
        (dz, d2z), (dv, d2v) = derivatives
        if dv == 0:
            require(dz == 0 and d2z*d2v > 0, 'singular stem height tangent')
            slope = math.sqrt(d2z/d2v)
        else:
            slope = dz/dv
        return t, v, slope
    heights, knots = [0.], [0.]
    def fit(left, right, depth):
        t0,v0,s0 = left
        t1,v1,s1 = right
        dt = t1-t0
        h0,h1 = v0+dt*s0/3, v1-dt*s1/3
        if v0 <= h0 <= h1 <= v1:
            for i in range(1,8):
                k=i/8; j=1-k
                v=j**3*v0+3*j*j*k*h0+3*j*k*k*h1+k**3*v1
                if reference.Value(t0+k*dt).Distance(target.Value(v)) > budget:
                    break
            else:
                require(len(knots)<4097,'stem fit exceeds 4096 spans')
                heights.extend((h0,h1)); knots.append(t1); return
        require(depth<24,'stem fit subdivision exhausted')
        mid=node((t0+t1)/2)
        fit(left,mid,depth+1); fit(mid,right,depth+1)
    fit(node(0.),node(1.),0)
    heights.append(1.)
    return heights,knots


def trim_stem(reference_surface, target_surface, reference_face, target_face):
    ref=reference_surface.UIso(1.); target=target_surface.UIso(1.)
    budget=min(BRep_Tool.Tolerance_s(reference_face), BRep_Tool.Tolerance_s(target_face))/32
    h,k=height_spline(ref,target,budget)
    c=Geom2d_BSplineCurve(arr(TColgp_Array1OfPnt2d,[gp_Pnt2d(1.,v) for v in h]),arr(TColStd_Array1OfReal,k),arr(TColStd_Array1OfInteger,[4]+[2]*(len(k)-2)+[4]),3,False)
    def line(a,b):
        return GCE2d_MakeSegment(gp_Pnt2d(*a),gp_Pnt2d(*b)).Value()
    wire=BRepBuilderAPI_MakeWire()
    for pc in (line((0,0),(1,0)),c,line((1,1),(0,1)),line((0,1),(0,0))):
        edge=BRepBuilderAPI_MakeEdge(pc,target_surface).Edge()
        require(BRepLib.BuildCurves3d_s(edge),'pcurve 3D construction failed')
        wire.Add(edge)
        require(wire.IsDone(),'stem wire failed')
    w=wire.Wire(); require(BRep_Tool.IsClosed_s(w),'stem wire open')
    maker=BRepBuilderAPI_MakeFace(target_surface,w,True)
    require(maker.IsDone(),'stem face construction failed')
    face=maker.Face(); require(BRepCheck_Analyzer(face).IsValid(),'trimmed stem face invalid')
    return face,ref,{'fit_budget_mm':budget,'span_count':len(k)-1}


def items(shape, kind, cast):
    e=TopExp_Explorer(shape,kind)
    while e.More():
        yield cast(e.Current()); e.Next()


def check_sewn_stem(solid,ref,tolerance=1e-6):
    endpoints=[ref.Value(t) for t in (0.,1.)]; matches=[]
    for edge in items(solid,TopAbs_EDGE,TopoDS.Edge_s):
        if any(edge.IsSame(e) for e in matches): continue
        vertices=list(items(edge,TopAbs_VERTEX,TopoDS.Vertex_s))
        if len(vertices)==2 and all(min(BRep_Tool.Pnt_s(v).Distance(p) for v in vertices)<=tolerance for p in endpoints):
            matches.append(edge)
    require(len(matches)==1,'expected one shared stem edge')
    e=matches[0]; faces=[f for f in items(solid,TopAbs_FACE,TopoDS.Face_s) if any(q.IsSame(e) for q in items(f,TopAbs_EDGE,TopoDS.Edge_s))]
    require(len(faces)==2,'expected two stem incident faces')
    curve=BRepAdaptor_Curve(e); maximum=0.
    for face in faces:
        a,b=BRep_Tool.Range_s(e,face); pc=BRep_Tool.CurveOnSurface_s(e,face,a,b)
        require(pc is not None,'missing sewn stem pcurve')
        require(abs(a-curve.FirstParameter())<=1e-12 and abs(b-curve.LastParameter())<=1e-12,'stem pcurve range differs')
        surface=BRepAdaptor_Surface(face)
        for i in range(101):
            t=a+(b-a)*i/100; uv=pc.Value(t)
            maximum=max(maximum,curve.Value(t).Distance(surface.Value(uv.X(),uv.Y())))
    tol=BRep_Tool.Tolerance_s(e)
    require(max(maximum,tol)<=tolerance,'shared stem exceeds G0 budget: '+str((maximum,tol)))
    return {'method':'shared_stem_height_pcurve_v1','sample_count_per_face':101,'max_residual_mm':maximum,'edge_tolerance_mm':tol,'g0_tolerance_mm':tolerance}
