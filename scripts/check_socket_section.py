import bpy,numpy as np,sys,json
from pathlib import Path
root=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(root/'workbench'),str(root/'workbench/desk')]
import project,metrics,scene
from socket_gap import rear_gap
import hashlib
src=project.resolve()
candidate=Path(sys.argv[-1]).resolve(strict=True)
bpy.ops.wm.open_mainfile(filepath=str(candidate),load_ui=False,use_scripts=False)
bpy.context.view_layer.update()
head=bpy.data.objects['Head']
props=scene.state()['controls']
# Use the control list from the reopened candidate, not a fixed version or pose.
checks=json.loads((candidate.parent/'checks.json').read_text(encoding='utf8'))
assert checks['passed'] and checks['sha256']==project.digest(candidate)
if checks['parent_sha256']!=src['sha256']:
    src=project.resolve(checks['parent'])
assert checks['parent_sha256']==src['sha256'] and checks['disabled_same']>0
controls={'Head.'+k:v for k,v in checks['controls'].items()}
assert controls and all(props[k]['value']==v for k,v in controls.items())
def cut(p,t,axis,v):
    s=p[t][:,:,axis]-v
    a=(s.min(1)<=0)&(s.max(1)>0)
    f=p[t[a]]
    u=s[a]
    m=(u>0)!=(np.roll(u,-1,axis=1)>0)
    f,g=f[m],np.roll(f,-1,axis=1)[m]
    return (f+(g-f)*((v-f[:,axis])/(g[:,axis]-f[:,axis]))[:,None]).reshape(-1,2,3)
def socket(p):
    x,d,h=p.T
    return (abs(x)<99)&(d<185)&(h>348)&(h<442)
m=head.data
assert all(len(f.vertices)==4 and f.use_smooth for f in m.polygons)
loops=np.empty(len(m.loops),'i')
m.loops.foreach_get('vertex_index',loops)
data=dict(parent=src['sha256'],sha256=project.digest(candidate),controls=controls,quads=len(m.polygons),
          loops_sha256=hashlib.sha256(loops.tobytes()).hexdigest(),poses=[],chin=[],sections=[])
for blink in [0,.25,.5,.75,1]:
    for enabled in (False,True):
        assert not scene.state({**(controls if enabled else dict.fromkeys(controls,0.)),'Gaze.Blink':blink})['invalid_drivers']
        p,t,b=metrics.geometry('Head',socket)
        row=dict(blink=blink,enabled=enabled)
        if blink==0.:
            skin=head.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
            edge=np.empty((len(skin.edges),2),'i')
            skin.edges.foreach_get('vertices',edge.ravel())
            length=np.linalg.norm(p[edge[:,0]]-p[edge[:,1]],axis=1)
            if not enabled:
                old_edge=edge
                old_length=length
                initial=p
            else:
                assert np.array_equal(edge,old_edge)
                data['edge_ratios']=np.percentile(length/old_length,[0,1,50,99,100]).tolist()
                delta=np.linalg.norm(p-initial,axis=1)/1.43
                for name,mask in [('chin',(p[:,2]>495)&(p[:,1]<162)),('cavity',(p[:,2]<440)&(p[:,1]<180))]:
                    data[name+'_peak_mm']=float(delta[mask].max())
            mid=metrics.geometry('Head',lambda a:(abs(a[:,0])<68)&(a[:,1]<174)&(a[:,2]>477))[2]
            depths={str(y):round(mid.ray_cast((0.,0.,y),(0,1,0))[3]/1.43,4) for y in (494,498,502,505,508,513,520,524,530,534)}
            data['chin'].append(dict(enabled=enabled,midline_depth_mm=depths))
        for s,side in [(1,'L'),(-1,'R')]:
            ep,et,eb=metrics.geometry('Eye.'+side)
            ip,it,ib=metrics.geometry('Iris.'+side)
            centre=(ep.min(0)+ep.max(0))/2
            # Measure exact depth along a ray from the eye centre to the back.
            back=b.ray_cast(centre,(0,1,0))[3]
            eye=eb.ray_cast(centre,(0,1,0))[3]
            row[side]=dict(wall_mm=round(back/1.43,4),globe_mm=round(eye/1.43,4),
                     posterior=rear_gap(b,eb,centre,p,t),
                     rear_deficit_mm=round((eye-back)/1.43,4),
                     eye_pairs=len(b.overlap(eb)),iris_pairs=len(b.overlap(ib)))
            if s==1 and blink in (0.,.5,1.):
                sec=dict(blink=blink,enabled=enabled)
                for name,v,f in [('wall',p,t),('eye',ep,et),('iris',ip,it)]:
                    seg=cut(v,f,0,50.015)
                    sec[name]=seg[:,:,1:].round(4).tolist()
                data['sections'].append(sec)
        data['poses'].append(row)
        print(blink,enabled,row['L'],row['R'])
report=candidate.parent/'socket_section.json'
if report.exists():
    assert data==json.loads(report.read_text(encoding='utf8')), 'Different results at this location'
else:
    with report.open('x',encoding='utf8') as f:json.dump(data,f,separators=(',',':'))
print('results',{k:v for k,v in data.items() if k not in ('sections','poses','controls')})

