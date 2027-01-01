"""Read-only inspection of canonical OCP BReps; sections sampled for display."""
import math, sys, platform, importlib.metadata
from pathlib import Path
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.BRepAlgoAPI import BRepAlgoAPI_Section
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepTools import BRepTools_WireExplorer
from OCP.ShapeAnalysis import ShapeAnalysis_FreeBounds
from OCP.TopTools import TopTools_HSequenceOfShape
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_SOLID, TopAbs_REVERSED
from OCP.TopoDS import TopoDS
from OCP.TopLoc import TopLoc_Location
from OCP.gp import gp_Pnt, gp_Dir, gp_Pln, gp_Vec, gp_Trsf
from .topology import bounds, items
from .worker import PIN, require, read_brep, geometry_check, save, sha
from ...artifacts import inspection_contract as contract

VERSION='hullform-inspection-1.0'


def cut(shape, axis, value, *, interior, shift=(0.,0.,0.)):
    origin=[0.,0.,0.]; origin[axis]=1000*value
    direction=[0.,0.,0.]; direction[axis]=1.
    op=BRepAlgoAPI_Section(shape,gp_Pln(gp_Pnt(*origin),gp_Dir(*direction)),False)
    op.SetNonDestructive(True); op.SetRunParallel(False); op.Approximation(True); op.Build()
    require(op.IsDone() and not op.Shape().IsNull(),'section operator failed')
    edges=items(op.Shape(),TopAbs_EDGE,TopoDS.Edge_s)
    degenerate=sum(BRep_Tool.Degenerated_s(e) for e in edges)
    edges=[e for e in edges if not BRep_Tool.Degenerated_s(e)]
    seq=TopTools_HSequenceOfShape(); wires=TopTools_HSequenceOfShape()
    for e in edges: seq.Append(e)
    # Shared topological vertices only. No spatial merging or invented segments.
    if edges: ShapeAnalysis_FreeBounds.ConnectEdgesToWires_s(seq,0.,True,wires)
    lines=[]; used=[]; max_gap=0.; max_plane=0.
    for k in range(1,wires.Length()+1):
        wire=TopoDS.Wire_s(wires.Value(k)); closed=BRep_Tool.IsClosed_s(wire)
        explorer=BRepTools_WireExplorer(wire); points=[]
        while explorer.More():
            e=explorer.Current(); require(not any(e.IsSame(x) for x in used),'duplicate section edge'); used.append(e)
            c=BRepAdaptor_Curve(e); a,b=c.FirstParameter(),c.LastParameter()
            if e.Orientation()==TopAbs_REVERSED: a,b=b,a
            row=[tuple(x/1000+shift[j] for j,x in enumerate(c.Value(a+(b-a)*i/160).Coord())) for i in range(161)]
            if points:
                gap=math.dist(points[-1],row[0]); max_gap=max(max_gap,gap)
                require(gap<=1e-7,'sampled edge join mismatch')
            points.extend(row)
            explorer.Next()
        require(bool(points),'empty section wire')
        if closed:
            gap=math.dist(points[0],points[-1]); max_gap=max(max_gap,gap);require(gap<=1e-7,'sampled wire closure mismatch')
        for p in points:
            require(all(math.isfinite(x) for x in p),'nonfinite section point')
            max_plane=max(max_plane,abs(p[axis]-value-shift[axis]))
        lines.append({'closed':bool(closed),'points_m':points})
    require(len(used)==len(edges) and all(any(e.IsSame(u) for u in used) for e in edges),'unconsumed section edges')
    require(max_plane<=1e-7,'off-plane section sample')
    require(not interior or (lines and all(p['closed'] for p in lines)),'missing/open interior cut')
    return {'value_m':value+shift[axis],'extraction_method':'native_ocp_infinite_plane','edge_count':len(edges),'degenerate_edges':degenerate,
            'component_count':len(lines),'closed_component_count':sum(p['closed'] for p in lines),'polylines':lines,
            'max_sample_gap_m':max_gap,'max_plane_residual_m':max_plane}


def section(shape,axis,value,interior):
    try: return cut(shape,axis,value,interior=interior)
    except ValueError as error:
        bb=bounds(shape); shift=((bb[0]+bb[1])/2,(bb[2]+bb[3])/2,0.)
        if not any(shift): raise
        t=gp_Trsf();t.SetTranslation(gp_Vec(*(-1000*x for x in shift)))
        local=BRepBuilderAPI_Transform(shape,t,False).Shape()
        r=cut(local,axis,value-shift[axis],interior=interior,shift=shift)
        r.update(extraction_method='rigid_local_frame_ocp_section',global_frame_error=str(error),frame_origin_m=shift)
        return r


def display_mesh(shape,sampling):
    m=BRepMesh_IncrementalMesh(shape,sampling['mesh_linear_deflection_mm'],False,sampling['mesh_angular_deflection_rad'],False)
    require(m.IsDone(),'mesh failed'); vertices=[]; triangles=[]
    for face in items(shape,TopAbs_FACE,TopoDS.Face_s):
        loc=TopLoc_Location(); mesh=BRep_Tool.Triangulation_s(face,loc)
        require(mesh is not None and mesh.NbTriangles()>0,'missing face triangulation')
        base=len(vertices)
        vertices.extend(tuple(x/1000 for x in mesh.Node(i).Transformed(loc.Transformation()).Coord()) for i in range(1,mesh.NbNodes()+1))
        for i in range(1,mesh.NbTriangles()+1):
            a,b,c=mesh.Triangle(i).Get()
            if face.Orientation()==TopAbs_REVERSED: b,c=c,b
            triangles.append((base+a-1,base+b-1,base+c-1))
    return {'vertices':vertices,'triangles':triangles}


def inspect(root,request):
    require(request['inspection_version']==VERSION,'unsupported inspection contract')
    require(importlib.metadata.version('cadquery-ocp')==PIN,'unexpected OCP runtime')
    sampling=request['display_sampling'];contract.validate_display_sampling(sampling)
    path=root/'source'/'hull.brep';require(sha(path)==request['brep_sha256'],'BRep checksum mismatch')
    shape=read_brep(path); hulls=request['resolved_hulls']; geometry_check(shape,len(hulls))
    solids=items(shape,TopAbs_SOLID,TopoDS.Solid_s); components={}; used=set()
    for hull in hulls:
        d,t=hull['geometry']['principal_dimensions'],hull['transform']; matches=[]
        for i,s in enumerate(solids):
            bb=bounds(s)
            if all(bb[2*j]>=lo-1e-7 and bb[2*j+1]<=hi+1e-7 for j,(lo,hi) in enumerate(((t['x']-d['length']/2,t['x']+d['length']/2),(t['y']-d['beam']/2,t['y']+d['beam']/2),(t['z'],t['z']+d['depth'])))):matches.append(i)
        require(len(matches)==1 and matches[0] not in used,'ambiguous or missing component envelope'); idx=matches[0];used.add(idx);solid=solids[idx]
        lines={}
        for family,values in contract.grids(hull).items():
            axis=contract.FAMILIES[family][1]; rows=[]
            for i,value in enumerate(values):
                try: r=section(solid,axis,value,family=='waterlines' or 0<i<len(values)-1)
                except Exception as error: r={'value_m':value,'error':str(error),'component_count':0,'closed_component_count':0,'polylines':[]}
                rows.append(r)
            lines[family]=rows
        check=geometry_check(solid,1)
        components[hull['id']]={'shape':{'is_null':False,'is_valid':True,'is_closed':True,'solid_count':1,'volume_m3':check['closed_volume_m3'],'bounds_m':bounds(solid)},'lines':lines,'coverage':contract.coverage(hull,lines),'mesh':display_mesh(solid,sampling)}
        save(root/'inspection_partial.json',{'components':components})
    require(sha(path)==request['brep_sha256'],'BRep changed')
    return {'inspection_version':VERSION,'brep_sha256':request['brep_sha256'],'runtime':{'ocp':PIN,'python':platform.python_version(),'platform':platform.platform()},'components':components,'display_sampling':sampling}


if __name__=='__main__':
    import json
    root=Path(sys.argv[1]);request=json.loads((root/'inspection_request.json').read_text());data=inspect(root,request)
    save(root/'inspection_data.json',data)
