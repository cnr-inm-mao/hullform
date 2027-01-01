"""OCP construction of catamaran and trimaran components and their assembly.

Supports the multihull families (v2 and v4) in the half-length and ordinary
terminal regimes,
asymmetric local sections and translation-only resolved placements.
All geometry is rebuilt from the host control nets; no CAD import.
"""
import math
from itertools import combinations
import numpy as np
from OCP.gp import gp_Pnt, gp_Vec, gp_Trsf
from OCP.GeomAPI import GeomAPI_PointsToBSpline, GeomAPI_ProjectPointOnCurve
from OCP.GeomAbs import GeomAbs_C2
from OCP.Approx import Approx_ChordLength
from OCP.TColgp import TColgp_Array1OfPnt
from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeEdge,
    BRepBuilderAPI_MakeWire, BRepBuilderAPI_Sewing, BRepBuilderAPI_MakeSolid,
    BRepBuilderAPI_Transform)
from OCP.BRepFill import BRepFill
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepLib import BRepLib
from OCP.BRep import BRep_Builder, BRep_Tool
from OCP.TopoDS import TopoDS, TopoDS_Compound
from OCP.TopAbs import TopAbs_SOLID, TopAbs_FACE
from OCP.TopExp import TopExp_Explorer
from OCP.BOPAlgo import BOPAlgo_ArgumentAnalyzer
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from .monohull import require, arr, poles, normalize, knots, compatible, piece, surface, join, xyz
from .monohull import build_side as semantic_side, fit_transom as planar_transom
from .asymmetric_stem import trim_stem, check_sewn_stem


def _mul(a,b):
    out=[0.0]*(len(a)+len(b)-1)
    for i,x in enumerate(a):
        for j,y in enumerate(b): out[i+j]+=x*y
    return out


def _power(a,n):
    out=[1.0]
    for _ in range(n): out=_mul(out,a)
    return out


def _combine(terms):
    out=[0.0]*max(len(v) for _,v in terms)
    for scale,values in terms:
        for i,v in enumerate(values): out[i]+=scale*v
    return out


def _bernstein(a,n):
    a=[*a,*([0.0]*(n+1-len(a)))]
    return [sum(a[k]*math.comb(i,k)/math.comb(n,k) for k in range(i+1)) for i in range(n+1)]


def fit_transom(g,sign):
    d=g['principal_dimensions']; L,B,D,T=[d[k] for k in ('length','beam','depth','design_draft')]
    half=.5*(B*g['stern']['transom_width_ratio']); power=2./g['terminal_design']['transom_section']['exponent']; x=1000*(-.5*L)
    points=[]
    for i in range(257):
        q=i/256.; angle=.5*math.pi*q
        y=sign*half*math.sin(angle)**power; z=D-(D-T)*math.cos(angle)**power
        if i==0: y,z=0.,T
        elif i==256: y,z=sign*half,D
        points.append(gp_Pnt(x,1000*y,1000*z))
    fit=GeomAPI_PointsToBSpline(arr(TColgp_Array1OfPnt,points),Approx_ChordLength,3,5,GeomAbs_C2,.001)
    require(fit.IsDone(),'transom fit failed'); c=normalize(fit.Curve()); p=poles(c)
    before=p[1,2]-p[0,2]; inserted=None
    if abs(before)>.0005:
        k=knots(c); inserted=k[0]+(k[1]-k[0])*min(.5,.0005/abs(before)); c.InsertKnot(inserted,1,1e-12,True)
    p=poles(c); displacement=math.hypot(p[1,2]-p[0,2],p[1,0]-p[0,0]); require(displacement<=.0005+1e-10 and abs(p[1,0]-p[0,0])<=1e-9,'transom tangent bound exceeded')
    c.SetPole(2,gp_Pnt(p[0,0],p[1,1],p[0,2]))
    errors=[]
    for query in points:
        proj=GeomAPI_ProjectPointOnCurve(query,c); distances=[query.Distance(c.StartPoint()),query.Distance(c.EndPoint())]
        if proj.NbPoints(): distances.append(proj.LowerDistance())
        errors.append(min(distances))
    samples=np.array([xyz(c.Value(i/5000)) for i in range(5001)])
    reversal=max(0.,-float(np.diff(samples[:,1]*sign).min()),-float(np.diff(samples[:,2]).min()))
    require(max(errors)<=.001 and reversal<=.001,'transom fit/monotonicity gate failed')
    return c,{'max_residual_mm':max(errors),'tangent_displacement_mm':displacement,'sampled_reversal_mm':reversal,'inserted_knot':inserted,'pole_count':c.NbPoles()}


def build_side(master,target,g):
    d=g['principal_dimensions']; L=d['length']; D=d['depth']; fp=.5*L
    run=g['terminal_design']['forefoot']['run_m']; rise=g['terminal_design']['forefoot']['rise_m']; start=fp-run; split=start/fp
    first,last=compatible(master.Copy(),target.Copy()); P=poles(first); Q=poles(last)
    rows=[np.column_stack((np.full(len(P),1000*(-fp)*f),P[:,1]+w*(Q[:,1]-P[:,1]),P[:,2]+w*(Q[:,2]-P[:,2]))) for f,w in ((0.,0.),(.5,0.),(1.,1.))]
    aft=piece(rows,first)
    P=poles(master); rows=[[] for _ in range(4)]
    for _,y,z in P:
        h=z/(1000*D); scales=_bernstein([1.,0.,-(1-h)*split**2,-h*split**3],3)
        for i,(x,s) in enumerate(zip(_bernstein([0.,start],3),scales,strict=True)): rows[i].append((1000*x,s*y,z))
    main=piece(rows,master)
    cw=math.sqrt(.5); den=[1.,2*(cw-1),2*(1-cw)]; nx=[0.,2*cw,1-2*cw]; nz=[0.,0.,1.]
    u=_combine(((split,den),(run/fp,nx))); d2=_power(den,2); d3=_power(den,3); u2d=_mul(_power(u,2),den); u3=_power(u,3)
    weights=_bernstein(d3,6); xs=_bernstein(_mul(_combine(((start,den),(run,nx))),d2),6); rows=[[] for _ in range(7)]
    for _,y,z in P:
        h=z/(1000*D); ys=_bernstein([y*v for v in _combine(((1.,d3),(-(1-h),u2d),(-h,u3)))],6)
        zs=_bernstein(_combine(((z,d3),((1-h)*1000*rise,_mul(nz,d2)))),6)
        for i,w in enumerate(weights):
            require(w>0,'nonpositive rational weight'); rows[i].append((1000*xs[i]/w,ys[i]/w,zs[i]/w))
    # Retain the original half-length polynomial transcription, including
    # its endpoint arithmetic, rather than substituting the semantic law.
    return aft,main,piece(rows,master,weights)


def count(shape,kind):
    e=TopExp_Explorer(shape,kind); n=0
    while e.More(): n+=1; e.Next()
    return n


def check_bop(shape):
    a=BOPAlgo_ArgumentAnalyzer(); a.SetShape1(shape); a.SelfInterMode=True; a.SetRunParallel(False); a.Perform()
    require(not a.HasFaulty() and not a.HasErrors(),'BOP self-interference failed')


def build_local(h,src):
    g=h['geometry']; t=src['topology']
    from hullform.geometry.ocp_family import MULTI_V4
    family = g['terminal_design']['family']
    require(family in ('round_bilge_multihull_v2', MULTI_V4),'unsupported family')
    semantic=g['bow']['length_ratio']!=.5
    require((semantic and .25<=g['bow']['length_ratio']<=.45 and .25<=g['stern']['length_ratio']<=.45) or (not semantic and (g['bow']['length_ratio'],g['stern']['length_ratio'],g['bow']['fullness'],g['stern']['fullness'],g['longitudinal_shape']['fullness'])==(.5,.5,1.,1.,.65)),'unsupported terminal law')
    asymmetric=g['section']['port']!=g['section']['starboard']
    surfaces={}; faces={}; diagnostics={}
    for side,sign in (('port',1.),('starboard',-1.)):
        body=surface(1000*np.array(src['hulls'][h['id']][side]['poles_m']),t['u_knots'],t['u_multiplicities'],t['v_knots'],t['v_multiplicities'],t['u_degree'],t['v_degree'])
        transom_fit = planar_transom if semantic else fit_transom
        if family == MULTI_V4:
            from .constrained_transom import fit_transom as monotone_transom
            transom_fit = monotone_transom
        target,rep=transom_fit(g,sign)
        master=normalize(body.UIso(.5))
        if semantic:
            sections, longitudinal=semantic_side(master,target,g)
        else:
            sections=build_side(master,target,g); longitudinal={}
        surfaces[side]=sections
        diagnostics[side]={'transom':rep,'longitudinal':longitudinal,'master_join':join(sections[0],sections[1],0.,0.),'forefoot_join':join(sections[1],sections[2],1.,0.)}
        for name,s in zip(('aft','main','forefoot'),sections): faces[name+'_'+side]=BRepBuilderAPI_MakeFace(s,1e-7).Face()
    for name,p,s in zip(('aft','main','forefoot'),surfaces['port'],surfaces['starboard']):
        diagnostics[name+'_keel']=join(p,s,0.,0.,keel=True)
        faces[name+'_deck']=BRepFill.Face_s(BRepBuilderAPI_MakeEdge(p.VIso(1.)).Edge(),BRepBuilderAPI_MakeEdge(s.VIso(1.)).Edge())
    p=surfaces['port'][0].UIso(1.); s=surfaces['starboard'][0].UIso(1.)
    wire=BRepBuilderAPI_MakeWire(); wire.Add(BRepBuilderAPI_MakeEdge(p).Edge()); wire.Add(BRepBuilderAPI_MakeEdge(p.EndPoint(),s.EndPoint()).Edge()); wire.Add(TopoDS.Edge_s(BRepBuilderAPI_MakeEdge(s).Edge().Reversed())); require(wire.IsDone(),'transom wire failed')
    faces['transom']=BRepBuilderAPI_MakeFace(wire.Wire(),True).Face()
    if asymmetric:
        faces['forefoot_starboard'],ref,fit=trim_stem(surfaces['port'][2],surfaces['starboard'][2],faces['forefoot_port'],faces['forefoot_starboard'])
    sew=BRepBuilderAPI_Sewing(1e-6)
    for f in faces.values(): require(BRepCheck_Analyzer(f).IsValid(),'invalid face'); sew.Add(f)
    sew.Perform(); require(sew.NbFreeEdges()==0 and sew.NbMultipleEdges()==0,'open/nonmanifold shell'); shell=TopoDS.Shell_s(sew.SewedShape()); require(BRep_Tool.IsClosed_s(shell) and BRepCheck_Analyzer(shell).IsValid(),'invalid shell')
    solid=BRepBuilderAPI_MakeSolid(shell).Solid(); require(BRepLib.OrientClosedSolid_s(solid) and BRepCheck_Analyzer(solid).IsValid() and count(solid,TopAbs_FACE)==10,'invalid solid or face inventory')
    if asymmetric:
        diagnostics['stem_parameterization']={**fit,**check_sewn_stem(solid,ref)}
    check_bop(solid)
    return solid,diagnostics


def build_multihull(request):
    a=request['assembly']; hulls=a['resolved_hulls']; expected={'catamaran':2,'trimaran':3}.get(a['configuration'])
    require(expected is not None and len(hulls)==expected,'unsupported assembly')
    src=request['surface_geometry']['source']; builder=BRep_Builder(); compound=TopoDS_Compound(); builder.MakeCompound(compound); solids={}; reports={}
    for h in hulls:
        tr=h['transform']; require(all(tr[k]==0 for k in ('yaw','pitch','roll')) and not tr['mirror_y'],'translation-only resolved placements required')
        s,report=build_local(h,src); transform=gp_Trsf(); transform.SetTranslation(gp_Vec(*(1000*tr[k] for k in ('x','y','z')))); placed=BRepBuilderAPI_Transform(s,transform,False).Shape()
        require(BRepCheck_Analyzer(placed).IsValid(),'invalid placement'); builder.Add(compound,placed); solids[h['id']]=placed; reports[h['id']]={'local':report,'transform':tr}
    separation={}
    for (n1,s1),(n2,s2) in combinations(solids.items(),2):
        common=BRepAlgoAPI_Common(s1,s2); common.SetRunParallel(False); common.Build(); require(common.IsDone() and count(common.Shape(),TopAbs_SOLID)==0,'overlap or unresolved common')
        dist=BRepExtrema_DistShapeShape(s1,s2); require(dist.IsDone() and dist.Value()>1e-6,'touching or unresolved clearance'); separation[n1+' / '+n2]=dist.Value()/1000
    require(BRepCheck_Analyzer(compound).IsValid() and count(compound,TopAbs_SOLID)==expected,'invalid assembly')
    return compound,solids,{'components':reports,'minimum_clearances_m':separation}
