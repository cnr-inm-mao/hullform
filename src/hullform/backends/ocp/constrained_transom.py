"""Monotone transom fit of the monotone-transom family (monohull v2, multihull v4).

The quintic B-spline poles are cumulative sums of nonnegative increments found
by nonnegative least squares on a chord-length parameterization, so breadth
and height never decrease. Every fit is accepted only against the exact
superellipse target (see the manual, Section "Transom, deck and intentional edges").
"""
import numpy as np
from scipy.interpolate import BSpline
from scipy.optimize import nnls
from OCP.gp import gp_Pnt, gp_Vec
from OCP.Geom import Geom_BSplineCurve
from OCP.TColgp import TColgp_Array1OfPnt
from OCP.TColStd import TColStd_Array1OfReal,TColStd_Array1OfInteger
from OCP.GeomAPI import GeomAPI_ProjectPointOnCurve
from hullform.backends.ocp.monohull import arr,require

def fit_transom(g,sign):
    d=g['principal_dimensions']; L,B,D,T=[1000*d[k] for k in ('length','beam','depth','design_draft')]
    half=.5*B*g['stern']['transom_width_ratio']; n=g['terminal_design']['transom_section']['exponent']; power=2/n
    a=np.linspace(0,np.pi/2,257); pts=np.column_stack((half*np.sin(a)**power,(D-T)*(1-np.cos(a)**power)));pts[0]=[0,0];pts[-1]=[half,D-T]
    # Smooth exact analytic curve in a regular parameter, with dense chord
    # accumulation. This approximates arc-length, not the original 257-point
    # chord correspondence; downstream hull shape parity is NOT implied.
    v=np.linspace(0,1,16385); den=(v**n+(1-v)**n)**(1/n)
    q=np.column_stack((half*v/den,(D-T)*(1-(1-v)/den)))
    ss=np.r_[0,np.cumsum(np.linalg.norm(np.diff(q,axis=0),axis=1))]; ss/=ss[-1]
    vfit=np.linspace(0,1,1025); xyz=np.column_stack([np.interp(vfit,ss,q[:,i]) for i in range(2)])
    degree=5; best=None
    for spans in (12,20,32,48,64,96,128):
        k=np.linspace(0,1,spans+1); t=np.r_[np.zeros(degree),k,np.ones(degree)]; m=len(t)-degree-1
        A=BSpline.design_matrix(vfit,t,degree).toarray(); H=np.cumsum(A[:,::-1],axis=1)[:,::-1][:,1:]
        controls=[]
        for axis,extent in enumerate((half,D-T)):
            idx=np.arange(m-1);idx=idx[1:] if axis==1 else idx[:-1]
            mat=H[:,idx]; floor=1e-12; target=xyz[:,axis]/extent-mat.sum(axis=1)*floor
            v,_=nnls(np.vstack((mat,np.ones((1,len(idx)))*100)),np.r_[target,100*(1-floor*len(idx))],maxiter=20*m)
            delta=np.zeros(m-1);delta[idx]=v+floor;delta/=delta.sum(); cp=np.clip(np.r_[0,np.cumsum(delta)]*extent,0,extent);cp[-1]=extent
            if axis==0: cp[-2]=extent
            else: cp[1]=0.
            controls.append(cp)
        P=np.column_stack((np.full(m,-L/2),sign*controls[0],T+controls[1]));P[0,1:]=[0,T];P[-1,1:]=[sign*half,D]
        resid=float(np.linalg.norm((A@P)[:,1:]-np.column_stack((sign*xyz[:,0],T+xyz[:,1])),axis=1).max());best=resid
        if resid>0.0007:continue
        c=Geom_BSplineCurve(arr(TColgp_Array1OfPnt,[gp_Pnt(*row) for row in P]),arr(TColStd_Array1OfReal,k),arr(TColStd_Array1OfInteger,[degree+1]+[1]*(spans-1)+[degree+1]),degree,False)
        require(np.all(np.diff(sign*P[:,1])>=0) and np.all(np.diff(P[:,2])>=0) and P[1,2]==P[0,2],'nonmonotone fit')
        for lo,hi in zip(k,k[1:]):
            pt,dv=gp_Pnt(),gp_Vec();c.D1((lo+hi)/2,pt,dv);require(dv.Z()>0 and sign*dv.Y()>0,'flat span')
        u=np.linspace(0,1,8193); xy=BSpline(t,P[:,1:],degree)(u); yy=sign*xy[:,0]/half; zz=(D-xy[:,1])/(D-T)
        F=yy**n+zz**n-1; grad=np.hypot(n*yy**(n-1)/half,n*zz**(n-1)/(D-T)); implicit=float(np.max(np.abs(F)/grad))
        # Radial projection onto the exact superellipse gives an explicit
        # point-to-curve upper bound at each sampled parameter.
        rad=(yy**n+zz**n)**(-1/n); radial=float(np.max(np.hypot(half*yy*(rad-1),(D-T)*zz*(rad-1))))
        if radial>.001:continue
        if implicit>0.0008:continue
        errs=[]
        for y,z in pts:
            q=gp_Pnt(-L/2,sign*y,T+z);proj=GeomAPI_ProjectPointOnCurve(q,c);ds=[q.Distance(c.StartPoint()),q.Distance(c.EndPoint())];
            if proj.NbPoints():ds.append(proj.LowerDistance())
            errs.append(min(ds))
        require(max(errs)<=.001,'original geometric budget exceeded')
        return c,{'method':'monotone_increment_nnls_v1','pole_count':m,'degree':degree,'max_residual_mm':max(errs),'max_parameter_matched_residual_mm':resid,'max_dense_implicit_normal_estimate_mm':implicit,'max_dense_radial_distance_bound_mm':radial,'tangent_displacement_mm':0.,'sampled_reversal_mm':0.,'inserted_knot':None}
    raise ValueError(f'constrained fitting did not pass; last parameter residual {best}')
