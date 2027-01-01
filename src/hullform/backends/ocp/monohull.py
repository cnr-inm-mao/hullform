"""OCP construction of the symmetric round-bilge monohull (ten faces, one solid).

Lengths are in millimetres inside OCCT and metres in the YAML. Lateral patches
come from the host master control nets and the longitudinal laws; the transom
is a planar fitted curve and the deck a horizontal closure.
"""
import math
import numpy as np
from OCP.gp import gp_Pnt, gp_Vec
from OCP.TColgp import TColgp_Array1OfPnt, TColgp_Array2OfPnt
from OCP.TColStd import TColStd_Array1OfReal, TColStd_Array1OfInteger, TColStd_Array2OfReal
from OCP.Geom import Geom_BSplineSurface
from OCP.GeomAPI import GeomAPI_PointsToBSpline, GeomAPI_ProjectPointOnCurve
from OCP.GeomAbs import GeomAbs_C2
from OCP.Approx import Approx_ChordLength
from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire, BRepBuilderAPI_Sewing, BRepBuilderAPI_MakeSolid)
from OCP.BRepFill import BRepFill
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepLib import BRepLib
from OCP.TopoDS import TopoDS
from OCP.BRep import BRep_Tool
from hullform.geometry import longitudinal_law as law


def require(ok, message):
    if not ok: raise ValueError(message)


def arr(cls, vals):
    a=cls(1,len(vals))
    for i,x in enumerate(vals,1): a.SetValue(i,x)
    return a


def xyz(p): return np.array([p.X(),p.Y(),p.Z()])
def knots(c): return [c.Knot(i) for i in range(1,c.NbKnots()+1)]
def mults(c): return [c.Multiplicity(i) for i in range(1,c.NbKnots()+1)]
def poles(c): return np.array([xyz(c.Pole(i)) for i in range(1,c.NbPoles()+1)])
def normalize(c):
    k=knots(c); c.SetKnots(arr(TColStd_Array1OfReal,[(v-k[0])/(k[-1]-k[0]) for v in k])); return c


def surface(rows, uk, um, vk, vm, ud, vd, weights=None):
    rows=np.asarray(rows,dtype=float); n,m,_=rows.shape
    p=TColgp_Array2OfPnt(1,n,1,m)
    for i in range(n):
        for j in range(m): p.SetValue(i+1,j+1,gp_Pnt(*rows[i,j]))
    args=(arr(TColStd_Array1OfReal,uk),arr(TColStd_Array1OfReal,vk),arr(TColStd_Array1OfInteger,um),arr(TColStd_Array1OfInteger,vm),ud,vd,False,False)
    if weights is None: return Geom_BSplineSurface(p,*args)
    w=TColStd_Array2OfReal(1,n,1,m)
    for i in range(n):
        for j in range(m): w.SetValue(i+1,j+1,float(weights[i,j]))
    return Geom_BSplineSurface(p,w,*args)


def fit_transom(g,sign):
    d=g['principal_dimensions']; L,B,D,T=[d[k]*1000 for k in ('length','beam','depth','design_draft')]
    half=B*g['stern']['transom_width_ratio']/2; power=2/g['terminal_design']['transom_section']['exponent']
    points=[gp_Pnt(0,sign*half*math.sin(math.pi*q/2)**power,D-(D-T)*math.cos(math.pi*q/2)**power) for q in np.linspace(0,1,257)]
    points[0]=gp_Pnt(0,0,T);points[-1]=gp_Pnt(0,sign*half,D)
    fit=GeomAPI_PointsToBSpline(arr(TColgp_Array1OfPnt,points),Approx_ChordLength,3,5,GeomAbs_C2,.001)
    require(fit.IsDone(),'transom fit failed'); c=normalize(fit.Curve())
    p=poles(c); require(np.all(p[:,0]==0),'transom fit lost plane')
    for i,v in enumerate(p,1): c.SetPole(i,gp_Pnt(-L/2,v[1],v[2]))
    before=p[1,2]-p[0,2]; inserted=None
    if abs(before)>.0005:
        k=knots(c); inserted=k[0]+(k[1]-k[0])*min(.5,.0005/abs(before)); c.InsertKnot(inserted,1,1e-12,True)
    p=poles(c); displacement=abs(p[1,2]-p[0,2]); require(displacement<=.0005+1e-10,'transom tangent bound exceeded')
    c.SetPole(2,gp_Pnt(p[0,0],p[1,1],p[0,2]))
    errors=[]
    for point in points:
        query=gp_Pnt(-L/2,point.Y(),point.Z()); proj=GeomAPI_ProjectPointOnCurve(query,c)
        distances=[query.Distance(c.StartPoint()),query.Distance(c.EndPoint())]
        if proj.NbPoints(): distances.append(proj.LowerDistance())
        errors.append(min(distances))
    samples=np.array([xyz(c.Value(i/5000)) for i in range(5001)])
    reversal=max(0.,-float(np.diff(samples[:,1]*sign).min()),-float(np.diff(samples[:,2]).min()))
    require(max(errors)<=.001 and reversal<=.001,'transom fit or monotonicity gate failed')
    return c,{'max_residual_mm':max(errors),'tangent_displacement_mm':float(displacement),'sampled_reversal_mm':reversal,'inserted_knot':inserted}


def compatible(a,b):
    degree=max(a.Degree(),b.Degree()); a.IncreaseDegree(degree); b.IncreaseDegree(degree)
    target={}
    for c in (a,b):
        for k,m in zip(knots(c),mults(c)): target[round(k,12)]=max(m,target.get(round(k,12),0))
    ks=sorted(target); ms=[target[k] for k in ks]
    for c in (a,b): c.InsertKnots(arr(TColStd_Array1OfReal,ks),arr(TColStd_Array1OfInteger,ms),1e-10,False)
    require(a.NbPoles()==b.NbPoles() and mults(a)==mults(b) and max(abs(x-y) for x,y in zip(knots(a),knots(b)))<1e-10,'incompatible section basis')
    return a,b


def piece(rows,c,weights=None):
    n=len(rows); w=None if weights is None else np.repeat(np.array(weights)[:,None],c.NbPoles(),axis=1)
    return surface(rows,[0.,1.],[n,n],knots(c),mults(c),n-1,c.Degree(),w)


def join(a,b,ua,ub,keel=False):
    gaps=[]; angles=[]
    for i in range(101):
        t=i/100; uv=(t,0.) if keel else (ua,t); vv=(t,0.) if keel else (ub,t)
        gaps.append(a.Value(*uv).Distance(b.Value(*vv)))
        if keel and i in (0,100): continue
        normals=[]
        for s,q in ((a,uv),(b,vv)):
            p=gp_Pnt(); du=gp_Vec(); dv=gp_Vec(); s.D1(*q,p,du,dv); n=du.Crossed(dv); require(n.Magnitude()>1e-20,'undefined normal'); normals.append(n)
        dot=abs(normals[0].Dot(normals[1])/(normals[0].Magnitude()*normals[1].Magnitude()))
        angles.append(math.degrees(math.acos(min(1.,dot))))
    result={'max_gap_mm':max(gaps),'max_normal_angle_deg':max(angles)}
    require(result['max_gap_mm']<=1e-6 and result['max_normal_angle_deg']<=1e-3,'G0/G1 gate failed '+str(result))
    return result


def combine(pieces,c,positions):
    rows=[]; previous=None; interfaces=[]
    for controls in pieces:
        controls=np.asarray(controls)
        while len(controls)<6:
            n=len(controls);controls=np.array([controls[0],*[controls[i-1]*(i/n)+controls[i]*(1-i/n) for i in range(1,n)],controls[-1]])
        s=piece(controls,c)
        if previous is not None: interfaces.append(join(previous,s,1.,0.))
        rows.extend(controls[1:] if previous is not None else controls);previous=s
    uk=[x/positions[-1] for x in positions];um=[6]+[5]*(len(uk)-2)+[6]
    s=surface(rows,uk,um,knots(c),mults(c),5,c.Degree()); original=s.Copy()
    for i in range(2,len(uk)): require(s.RemoveUKnot(i,4,1e-9),'C1 knot removal failed')
    refined=s.Copy()
    for k in uk[1:-1]: refined.InsertUKnot(k,5,1e-12,False)
    require(refined.NbUPoles()==original.NbUPoles(),'C1 common basis mismatch')
    err=max(original.Pole(i,j).Distance(refined.Pole(i,j)) for i in range(1,original.NbUPoles()+1) for j in range(1,original.NbVPoles()+1))
    require(err<=1e-9,'C1 common basis displacement exceeded')
    return s,{'common_basis_mm':err,'interfaces':interfaces}


def build_side(master,transom,g):
    master,transom=compatible(master,transom); P=poles(master); T=poles(transom)
    d=g['principal_dimensions']; L=d['length']; D=d['depth']; half=L/2; f=g['longitudinal_shape']['fullness']; j=law.regions(g)
    reports={}; results=[]
    for sign,extent in ((-1,-j['stern_join_x_m']),(1,j['bow_join_x_m'])):
        pieces=[]; pos=[0.]; residual=0.
        for i in range(law.CENTRAL_SEGMENTS):
            a,b=extent*i/law.CENTRAL_SEGMENTS,extent*(i+1)/law.CENTRAL_SEGMENTS
            w=law.hermite_controls(a/half,b/half,f)
            pieces.append([np.column_stack((np.full(len(P),sign*1000*(a+(b-a)*k/5)),v*P[:,1],P[:,2])) for k,v in enumerate(w)]);pos.append(b)
            residual=max(residual,max(abs(law.central_jet((a+(b-a)*q/100)/half,f)[0]-law.evaluate(w,q/100)) for q in range(101)))
        require(residual*max(abs(P[:,1]))<=law.SOURCE_APPROXIMATION_MM,'central law approximation exceeded')
        end='stern' if sign<0 else 'bow';r=g[end]['length_ratio']; full=g[end]['fullness']
        if sign<0:
            v,dv,_=law.central_jet(1-2*r,f);y0=v*P[:,1];y1=(v+dv*2*r/3)*P[:,1];ret=1-(2/3)**full
            yz=[(y0,P[:,2]),(y1,P[:,2]),(T[:,1]+ret*(y0-T[:,1]),P[:,2]+2/3*(T[:,2]-P[:,2])),(T[:,1],T[:,2])]
            pieces.append([np.column_stack((np.full(len(P),1000*(j['stern_join_x_m']-L*r*i/3)),y,z)) for i,(y,z) in enumerate(yz)]);pos.append(half)
        else:
            ctl=law.terminal_controls(r,f,full);run=g['terminal_design']['forefoot']['run_m'];partial=law.split_left(ctl,1-run/(L*r));start,stop=j['bow_join_x_m'],j['forefoot_start_x_m']
            pieces.append([np.column_stack((np.full(len(P),1000*(start+(stop-start)*i/3)),v*P[:,1],P[:,2])) for i,v in enumerate(partial)]);pos.append(stop)
        s,rep=combine(pieces,master,pos); results.append(s);reports[end]=rep
    foot=g['terminal_design']['forefoot'];run,rise=foot['run_m'],foot['rise_m'];weights,distance,yy,zz=law.forefoot_homogeneous(run/(L*g['bow']['length_ratio']),ctl)
    rows=[]
    for w,x,y,z in zip(weights,distance,yy,zz):
        rows.append(np.column_stack((np.full(len(P),1000*(half-run*x/w)),P[:,1]*y/w,P[:,2]+(1-P[:,2]/(1000*D))*1000*rise*z/w)))
    rows[-1]=np.column_stack((np.full(len(P),1000*half),np.zeros(len(P)),P[:,2]+(1-P[:,2]/(1000*D))*1000*rise)); weights[-1]=1.
    return (*results,piece(rows,master,weights)),reports


def build_monohull(request):
    hulls=request['assembly']['resolved_hulls']; require(len(hulls)==1,'only symmetric monohull supported')
    from hullform.geometry.ocp_family import MONO_V2
    h=hulls[0];g=h['geometry'];require(g['terminal_design']['family'] in ('round_bilge_monohull_v1', MONO_V2) and g['section']['port']==g['section']['starboard'],'unsupported family')
    require(all(h['transform'][k]==0 for k in ('x','y','z','yaw','pitch','roll')) and not h['transform']['mirror_y'],'nonidentity placement unsupported')
    src=request['surface_geometry']['source'];t=src['topology'];surfaces={};diagnostics={}; faces={}
    for side,sign in (('port',1),('starboard',-1)):
        body=surface(1000*np.array(src['hulls'][h['id']][side]['poles_m']),t['u_knots'],t['u_multiplicities'],t['v_knots'],t['v_multiplicities'],t['u_degree'],t['v_degree'])
        transom_fit=fit_transom
        if g['terminal_design']['family']==MONO_V2:
            from .constrained_transom import fit_transom as monotone_transom
            transom_fit=monotone_transom
        target,rep=transom_fit(g,sign); sections,report=build_side(normalize(body.UIso(.5)),target,g)
        diagnostics[side]={'transom':rep,'longitudinal':report};surfaces[side]=sections
        for name,s in zip(('aft','main','forefoot'),sections):
            face=BRepBuilderAPI_MakeFace(s,1e-7).Face(); require(BRepCheck_Analyzer(face).IsValid(),'invalid lateral face');faces[name+'_'+side]=face
        diagnostics[side]['master_join']=join(sections[0],sections[1],0.,0.);diagnostics[side]['forefoot_join']=join(sections[1],sections[2],1.,0.)
    for name,p,s in zip(('aft','main','forefoot'),surfaces['port'],surfaces['starboard']):
        diagnostics[name+'_keel']=join(p,s,0.,0.,keel=True)
        faces[name+'_deck']=BRepFill.Face_s(BRepBuilderAPI_MakeEdge(p.VIso(1.)).Edge(),BRepBuilderAPI_MakeEdge(s.VIso(1.)).Edge())
    p=surfaces['port'][0].UIso(1.);s=surfaces['starboard'][0].UIso(1.)
    # oriented continuous wire: keel -> port deck -> starboard deck -> keel
    wire=BRepBuilderAPI_MakeWire();wire.Add(BRepBuilderAPI_MakeEdge(p).Edge());wire.Add(BRepBuilderAPI_MakeEdge(p.EndPoint(),s.EndPoint()).Edge());wire.Add(TopoDS.Edge_s(BRepBuilderAPI_MakeEdge(s).Edge().Reversed()));require(wire.IsDone(),'transom wire failed')
    faces['transom']=BRepBuilderAPI_MakeFace(wire.Wire(),True).Face()
    sew=BRepBuilderAPI_Sewing(1e-6)
    for f in faces.values(): require(BRepCheck_Analyzer(f).IsValid(),'invalid closure face');sew.Add(f)
    sew.Perform();require(sew.NbFreeEdges()==0 and sew.NbMultipleEdges()==0,'open or nonmanifold shell');shell=TopoDS.Shell_s(sew.SewedShape());require(BRep_Tool.IsClosed_s(shell) and BRepCheck_Analyzer(shell).IsValid(),'invalid shell')
    solid=BRepBuilderAPI_MakeSolid(shell).Solid();require(BRepLib.OrientClosedSolid_s(solid) and BRepCheck_Analyzer(solid).IsValid(),'invalid solid')
    return solid,faces,diagnostics
