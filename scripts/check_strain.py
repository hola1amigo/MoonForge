"""Read-only Blender preflight. Compare the current MoonForge head with its parent."""
from pathlib import Path
import json,sys
import bmesh,bpy,numpy as np

root=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(root/'workbench'),str(root/'workbench/desk')]
import project
from scene import state
from metrics import coordinates

names=['Gaze.Blink','Gaze.Blink.L','Gaze.Blink.R','Gaze.Yaw','Gaze.Pitch','Mouth.Smile','Mouth.Seal','Mouth.Open']
def audit(source,poses):
    bpy.ops.wm.open_mainfile(filepath=source['source'],load_ui=False,use_scripts=False)
    head=bpy.data.objects['Head']
    bm=bmesh.new()
    bm.from_mesh(head.data)
    counts=dict(vertices=len(bm.verts),faces=len(bm.faces),nonquads=sum(len(f.verts)!=4 for f in bm.faces),
                loose_vertices=sum(not v.link_edges for v in bm.verts),wire=sum(e.is_wire for e in bm.edges),
                boundary=sum(e.is_boundary for e in bm.edges),multi_face=sum(len(e.link_faces)>2 for e in bm.edges),
                winding=sum(e.is_manifold and not e.is_contiguous for e in bm.edges))
    bm.free()
    def frame(values):
        controls=dict(zip(names,list(values)+[0.]*(len(names)-len(values))))
        if state(controls)['invalid_drivers']:raise ValueError('Invalid driver')
        mesh=head.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
        p=coordinates(mesh.vertices).astype(float)*1000
        e=np.empty((len(mesh.edges),2),'i')
        mesh.edges.foreach_get('vertices',e.ravel())
        if not np.isfinite(p).all():raise ValueError('Nonfinite coordinates')
        return p,e
    p,edges=frame([])
    def lengths(q):return np.linalg.norm(q[edges[:,0]]-q[edges[:,1]],axis=1)
    rest=lengths(p)
    if rest.min()<1.e-6:raise ValueError('Collapsed neutral edge')
    samples=[]
    for pose in poses:
        q,e=frame(pose)
        if not np.array_equal(edges,e):raise ValueError('Evaluated topology changed')
        samples.append(lengths(q)/rest)
    if not np.array_equal(p,frame([])[0]):raise ValueError('Neutral pose not restored')
    return counts,edges,p,np.array(samples)

def describe(values,idx):
    n=int(values.argmin())
    m=int(values.argmax())
    return dict(min_ratio=round(float(values.flat[n]),5),max_ratio=round(float(values.flat[m]),5),
                short_edge=int(idx[n%len(idx)]),long_edge=int(idx[m%len(idx)]),
                short_pose=n//len(idx),long_pose=m//len(idx),
                collapsed=int((values<1.e-5).sum()))
args=sys.argv[sys.argv.index('--')+1:]
if args and args[0].endswith('.blend'):
    trial=Path(args[0]).resolve(strict=True)
    if not trial.is_relative_to(root/'workbench/trials'):raise ValueError('Expected a workbench checkpoint')
    current=dict(source=str(trial),version='trial',sha256=project.digest(trial))
else:
    current=project.resolve(args[0] if args else None)
checks=json.loads(Path(current['source']).with_name('checks.json').read_text())
parent=project.resolve(checks['parent'])
if not checks['passed'] or checks['sha256']!=current['sha256'] or checks['parent_sha256']!=parent['sha256']:
    raise ValueError('Need a checked candidate and matching parent')
poses=[row['pose'] for row in checks['poses']]
a,e,p,s=audit(parent,poses)
b,f,q,t=audit(current,poses)
if a!=b or not np.array_equal(e,f):raise ValueError('Different topology. Re-register before comparing edge IDs.')
diff=np.linalg.norm(p-q,axis=1)
idx=np.where((diff[e]>.001).any(1))[0]
all_edges=np.arange(len(e))
report=dict(version=current['version'],parent=parent['version'],sha256=current['sha256'],cage=b,poses=poses,
            edges=len(e),changed_edges=len(idx),previous=describe(s,all_edges),current=describe(t,all_edges))
if len(idx):
    report['local_previous']=describe(s[:,idx],idx)
    report['local_now']=describe(t[:,idx],idx)
    delta=np.abs(t[:,idx]-s[:,idx])
    row,col=np.unravel_index(delta.argmax(),delta.shape)
    report['peak_change']=dict(ratio=round(float(delta.max()),5),pose=int(row),edge=int(idx[col]),
                               midpoint_mm=q[e[idx[col]]].mean(0).round(3).tolist())
for name,k in [('short','short_edge'),('long','long_edge')]:
    i=report['current'][k]
    report[name+'_at_rest']=dict(midpoint_mm=q[e[i]].mean(0).round(4).tolist(),
                                 length_mm=round(float(np.linalg.norm(q[e[i,0]]-q[e[i,1]])),5))
report['neutral_restored']=True
out=root/'workbench/trials'/('strain-'+current['version']+'-'+current['sha256'][:10]+'.json')
out.write_text(json.dumps(report,indent=2),encoding='utf8')
print(out, {k:v for k,v in report.items() if k!='poses'},flush=True)
if b['wire'] or b['multi_face'] or b['winding'] or b['loose_vertices'] or report['current']['collapsed']:
    raise ValueError('Review mesh defects in '+str(out))
