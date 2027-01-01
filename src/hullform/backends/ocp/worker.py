"""Isolated OCP geometry build worker (subprocess of hullform.workflow.build)."""
import hashlib
import importlib.metadata
import json
import math
import platform
import struct
import sys
import time
from pathlib import Path

SCHEMA = 'hullform-build-1.0'
ARTIFACTS = ('hull.brep', 'hull.step', 'hull.iges', 'hull.stl', 'construction.json', 'validation.json')
PIN = '7.9.3.1.1'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, data):
    temp = path.with_suffix(path.suffix+'.tmp')
    temp.write_text(json.dumps(data, indent=2, allow_nan=False)+'\n', encoding='utf-8')
    temp.replace(path)


def code_hashes():
    root = Path(__file__).resolve().parents[2]
    return {p.relative_to(root).as_posix(): sha(p) for p in sorted(root.rglob('*.py'))}


def read_brep(path):
    from OCP.BRepTools import BRepTools
    from OCP.BRep import BRep_Builder
    from OCP.TopoDS import TopoDS_Shape
    shape = TopoDS_Shape()
    require(BRepTools.Read_s(shape, str(path), BRep_Builder()), 'BRep read failed')
    return shape


def geometry_check(shape, n):
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    from OCP.TopAbs import TopAbs_SOLID, TopAbs_FACE
    from OCP.TopoDS import TopoDS
    from .multihull import count
    from .topology import closed_solid, items
    require(not shape.IsNull() and BRepCheck_Analyzer(shape).IsValid(), 'invalid assembly')
    solids = items(shape, TopAbs_SOLID, TopoDS.Solid_s)
    require(len(solids)==n and all(closed_solid(s) for s in solids), 'invalid solid inventory')
    p = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, p, 1e-10, True, False)
    v = p.Mass()/1e9
    require(math.isfinite(v) and v>0, 'nonpositive volume')
    return {'solid_count':n, 'face_count':count(shape,TopAbs_FACE), 'closed_volume_m3':v}


def exports(shape, root, check):
    from OCP.STEPControl import STEPControl_Writer, STEPControl_Reader, STEPControl_AsIs
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.IGESControl import IGESControl_Writer, IGESControl_Reader
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.StlAPI import StlAPI_Writer
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.TopAbs import TopAbs_FACE
    from .multihull import count
    p = root/'hull.step'
    w = STEPControl_Writer()
    require(w.Transfer(shape,STEPControl_AsIs)==IFSelect_RetDone and w.Write(str(p))==IFSelect_RetDone, 'STEP write failed')
    r = STEPControl_Reader()
    require(r.ReadFile(str(p))==IFSelect_RetDone and r.TransferRoots()>0, 'STEP read failed')
    again = geometry_check(r.OneShape(),check['solid_count'])
    error = abs(again['closed_volume_m3']-check['closed_volume_m3'])/check['closed_volume_m3']
    require(error<=1e-7, 'STEP volume mismatch')
    p = root/'hull.iges'
    w = IGESControl_Writer('MM',0)
    require(w.AddShape(shape), 'IGES transfer failed')
    w.ComputeModel()
    require(w.Write(str(p)), 'IGES write failed')
    r = IGESControl_Reader()
    require(r.ReadFile(str(p))==IFSelect_RetDone and r.TransferRoots()>0, 'IGES read failed')
    iges = r.OneShape()
    require(not iges.IsNull() and BRepCheck_Analyzer(iges).IsValid() and count(iges,TopAbs_FACE)==check['face_count'], 'IGES face inventory mismatch')
    mesh_shape = read_brep(root/'hull.brep')
    mesh = BRepMesh_IncrementalMesh(mesh_shape,2.0,False,0.15,False)
    require(mesh.IsDone(), 'STL meshing failed')
    stl = StlAPI_Writer()
    stl.ASCIIMode = False
    p = root/'hull.stl'
    require(stl.Write(mesh_shape,str(p)), 'STL write failed')
    with p.open('rb') as stream:
        stream.seek(80)
        n = struct.unpack('<I',stream.read(4))[0]
    require(n>0 and p.stat().st_size==84+50*n, 'invalid binary STL inventory')
    return {'step_relative_volume_error':error,'iges_reimport_face_count':count(iges,TopAbs_FACE),
            'stl_triangle_count':n,'stl_linear_deflection_mm':2.0,'stl_angular_deflection_rad':0.15,
            'stl_manifold_certified':False}


def worker(root):
    import OCP
    from OCP.BRepTools import BRepTools
    from .monohull import build_monohull
    from .multihull import build_multihull, check_bop
    request = json.loads((root/'ocp_request.json').read_text(encoding='utf-8'))
    require(request['geometry_profile']=='displacement_terminal_v1','unsupported OCP profile')
    require(importlib.metadata.version('cadquery-ocp')==PIN,'unexpected OCP package version')
    require(request['code_sha256']==code_hashes(),'parent/worker code mismatch')
    from hullform.geometry.ocp_family import is_versioned, provenance, assembly_point
    versioned = is_versioned(request['assembly']['resolved_hulls'])
    request_sha = sha(root/'ocp_request.json')
    if versioned:
        identity = provenance(request['assembly'], request['surface_geometry'])
        require(identity == request.get('geometry_family_provenance'),'family provenance mismatch')
        require(request['surface_geometry']['point'] == assembly_point(identity) and request['surface_geometry']['design_sha256']==identity['design_sha256'],'family design identity mismatch')
    else:
        require('geometry_family_provenance' not in request,'unexpected family provenance')
    t = time.monotonic()
    def stage(name):
        save(root/'ocp_progress.json',{'stage':name,'elapsed_s':time.monotonic()-t})
    stage('geometry')
    if request['assembly']['configuration']=='monohull':
        shape,_,construction = build_monohull(request)
        check_bop(shape)
    else:
        shape,_,construction = build_multihull(request)
    if versioned:
        for name,method in identity['component_methods'].items():
            for side in ('port','starboard'):
                report = (construction if request['assembly']['configuration']=='monohull' else construction['components'][name]['local'])[side]['transom']
                require((report.get('method') == 'monotone_increment_nnls_v1') == (method == 'monotone_increment_nnls_v1'),'transom fitting dispatch mismatch')
        construction['geometry_family_provenance'] = identity
    check = geometry_check(shape,len(request['assembly']['resolved_hulls']))
    save(root/'construction.json',construction)
    require(BRepTools.Write_s(shape,str(root/'hull.brep')),'BRep write failed')
    digest = sha(root/'hull.brep')
    stage('exports')
    check.update(exports(read_brep(root/'hull.brep'),root,check))
    save(root/'validation.json',{'schema':SCHEMA,'success':True,**check})
    require(sha(root/'hull.brep')==digest,'canonical BRep changed')
    require(sha(root/'ocp_request.json') == request_sha,'request changed during build')
    stage('complete')
    result = {'schema':SCHEMA,'success':True,
         'runtime':{'python':platform.python_version(),'ocp':OCP.__version__,'distribution':PIN,'host':platform.platform()},
         'elapsed_s':time.monotonic()-t,'code_sha256':request['code_sha256'],
         'request_sha256':request_sha,'files':{n:sha(root/n) for n in ARTIFACTS}}
    if versioned:
        result['geometry_family_provenance'] = identity
    if 'scipy' in sys.modules:
        result['runtime']['scipy'] = importlib.metadata.version('scipy')
    save(root/'ocp_result.json',result)


if __name__=='__main__':
    worker(Path(sys.argv[1]))
