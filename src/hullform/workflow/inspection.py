"""Read-only inspection of a saved build: lines plan, views and an HTML viewer."""
import json, math, sys, subprocess
from pathlib import Path
from hullform.artifacts.manifest import utc_now
from hullform.artifacts.inspection import render_inspection
from hullform.backends.ocp.worker import ARTIFACTS, SCHEMA, sha, save, code_hashes, require
from hullform.artifacts import inspection_contract as contract
from hullform.model.assembly import AssemblySpec
from hullform.model._utils import to_primitive
from hullform.artifacts.ocp_viewer import render_viewer

VERSION='hullform-inspection-1.0'


def read(path):
    obj=json.loads(path.read_text(encoding='utf-8'));json.dumps(obj,allow_nan=False);return obj


def validate_data(data,hulls,digest):
    require(data['inspection_version']==VERSION and data['brep_sha256']==digest,'inspection identity mismatch')
    contract.validate_display_sampling(data['display_sampling'])
    require(set(data['components'])=={h['id'] for h in hulls},'component identity mismatch')
    coverage={}
    for h in hulls:
        c=data['components'][h['id']];s=c['shape'];m=c['mesh']
        require(s['is_valid'] is True and s['is_closed'] is True and s['solid_count']==1 and s['volume_m3']>0,'invalid component')
        require(bool(m['vertices']) and bool(m['triangles']),'empty display mesh')
        require(all(len(p)==3 and all(type(x) in (int,float) and math.isfinite(x) for x in p) for p in m['vertices']),'invalid mesh vertex')
        require(all(len(t)==3 and len(set(t))==3 and all(type(i) is int and 0<=i<len(m['vertices']) for i in t) for t in m['triangles']),'invalid triangle')
        for f,(_,axis) in contract.FAMILIES.items():
            for row in c['lines'][f]:
                for line in row['polylines']:
                    require(all(len(p)==3 and abs(p[axis]-row['value_m'])<=1e-7 and all(math.isfinite(x) for x in p) for p in line['points_m']),'off-plane point')
                    if line['closed']:require(math.dist(line['points_m'][0],line['points_m'][-1])<=1e-7,'sampled closure failed')
        actual=contract.coverage(h,c['lines']);require(actual==c['coverage'],'coverage mismatch');coverage[h['id']]=actual
    return coverage


def inspect_build(source,destination,*,timeout=900.0):
    source=Path(source).expanduser().resolve();destination=Path(destination).expanduser().resolve()
    manifest=read(source/'geometry_manifest.json');result=read(source/'ocp_result.json')
    require(manifest['schema']==result['schema']==SCHEMA and manifest['backend']=='ocp' and manifest['success'] is True and result['success'] is True,'successful OCP build required')
    require(manifest['output_files']==result['files'],'source artifact identity mismatch')
    expected=set(ARTIFACTS)
    require(set(result['files'])==expected,'unexpected artifact inventory')
    from hullform.geometry.ocp_family import is_versioned, provenance, resolved
    versioned = is_versioned(resolved(AssemblySpec.from_dict(manifest['normalized_input'])))
    request = read(source/'ocp_request.json')
    require(sha(source/'ocp_request.json') == manifest['request_sha256'] == result['request_sha256'],'request digest mismatch')
    if versioned:
        identity = provenance(request['assembly'],request['surface_geometry'])
        require(request['assembly']['resolved_hulls'] == resolved(AssemblySpec.from_dict(manifest['normalized_input'])),'manifest/request intent mismatch')
        require(identity == manifest.get('geometry_family_provenance') == result.get('geometry_family_provenance') == request.get('geometry_family_provenance'),'geometry family provenance mismatch')
    else:
        require('geometry_family_provenance' not in manifest and 'geometry_family_provenance' not in result,'unexpected geometry family provenance')
    names=sorted(expected|{'ocp_request.json','geometry_manifest.json','ocp_result.json','build_diagnostic.json'})
    hashes={}
    for n in names:
        p=source/n;require(p.is_file() and not p.is_symlink() and p.stat().st_size>0,'missing or linked source file: '+n);hashes[n]=sha(p)
        if n in expected:require(hashes[n]==result['files'][n],'source digest mismatch: '+n)
    require(read(source/'validation.json')['success'] is True and read(source/'build_diagnostic.json')['success'] is True,'invalid source validation')
    hulls=[to_primitive(h) for h in AssemblySpec.from_dict(manifest['normalized_input']).resolve()]
    require(len(hulls)==len(manifest['hull_instances']) and all({k:h[k] for k in m}==m for h,m in zip(hulls,manifest['hull_instances'],strict=True)),'resolved hull mismatch')
    destination.mkdir(parents=True,exist_ok=False);snap=destination/'source';snap.mkdir()
    for n in names:
        (snap/n).write_bytes((source/n).read_bytes());require(sha(snap/n)==hashes[n],'source changed during snapshot')
    request={'inspection_version':VERSION,'brep_sha256':hashes['hull.brep'],'resolved_hulls':hulls,'display_sampling':contract.display_sampling()}
    save(destination/'inspection_request.json',request)
    report={'inspection_version':VERSION,'backend':'ocp','source_build':str(source),'source_files':hashes,'started_at':utc_now(),'success':False,'complete':False,'code_sha256':code_hashes(),'diagnostics':[]}
    try:
        command=[sys.executable,'-m','hullform.backends.ocp.inspection',str(destination)]
        with (destination/'worker.stdout.log').open('wb') as stdout,(destination/'worker.stderr.log').open('wb') as stderr:
            p=subprocess.run(command,stdout=stdout,stderr=stderr,timeout=timeout,check=False)
        require(p.returncode==0,'OCP inspection worker failed; see worker.stderr.log')
        data=read(destination/'inspection_data.json');report['coverage']=validate_data(data,hulls,hashes['hull.brep'])
        report['runtime']=data['runtime'];report['display_sampling']=data['display_sampling'];report['display_mesh_counts']={k:{'vertices':len(c['mesh']['vertices']),'triangles':len(c['mesh']['triangles'])} for k,c in data['components'].items()}
        report['presentation']=render_inspection(data,hulls,destination)
        report['success']=all(c['passed'] for c in report['coverage'].values())
        if not report['success']:report['diagnostics'].append('incomplete interior section coverage')
        render_viewer(destination,data,report)
    except (ValueError,OSError,KeyError,TypeError,IndexError,subprocess.TimeoutExpired) as e:
        report['diagnostics'].append(str(e));report['success']=False
    report['source_unchanged']=all((source/n).is_file() and sha(source/n)==digest for n,digest in hashes.items())
    if not report['source_unchanged']:report['success']=False;report['diagnostics'].append('source changed during inspection')
    report.update(complete=True,finished_at=utc_now())
    # The viewer's status follows the final host decision, not worker status.
    if (destination/'index.html').exists() and not report['success']:
        (destination/'index.html').unlink()
    if not (destination/'index.html').exists():
        import html
        (destination/'index.html').write_text('<!doctype html><meta charset="utf-8"><h1>HullForm inspection failed</h1><pre>'+html.escape(json.dumps(report['diagnostics']))+'</pre>',encoding='utf-8')
    report['artifacts']={p.relative_to(destination).as_posix():{'sha256':sha(p),'bytes':p.stat().st_size} for p in sorted(destination.rglob('*')) if p.is_file() and p.name!='inspection_report.json'}
    save(destination/'inspection_report.json',report);return report
