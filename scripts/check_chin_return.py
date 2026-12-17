"""Measure the turn of the submental silhouette on the subdivided head."""
import sys, json, bpy
from pathlib import Path
import numpy as np
root=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(root/'workbench'),str(root/'workbench/desk')]
import project, scene, metrics
source=project.resolve()
candidate=Path(sys.argv[-1]).resolve(strict=True)
bpy.ops.wm.open_mainfile(filepath=str(candidate),load_ui=False,use_scripts=False)
bpy.context.view_layer.update()
control='Head.ChinReturn'
value=scene.state()['controls'][control]['value']
def jaw(p):
    x,d,h=p.T
    return (abs(x)<91)&(d<197)&(h>476)&(h<560)
def contour(p,t,yaw,side):
    angle=np.deg2rad(yaw)
    x,d,h=p.T
    u=side*x*np.cos(angle)+(d-120.)*np.sin(angle)
    edges=t.reshape(-1),np.roll(t,-1,axis=1).reshape(-1)
    i,j=edges
    i,j=i[u[i]<u[j]],j[u[i]<u[j]]
    heights=[]
    for sample in np.arange(0,45.1,.5):
        sel=(u[i]<=sample)&(u[j]>sample)
        a,b=i[sel],j[sel]
        f=(sample-u[a])/(u[b]-u[a])
        xx=x[a]+(x[b]-x[a])*f
        depth=d[a]+(d[b]-d[a])*f
        y=h[a]+(h[b]-h[a])*f
        # Stop ahead of the neck. Use 3-unit chords on the registered plate.
        heights.append(float(y[depth<155.+.38*abs(xx)].max()))
    slopes=np.degrees(np.arctan(-np.diff(heights[::6])/3.))
    backtrack=np.maximum.accumulate(slopes)-slopes
    return dict(heights=np.round(heights,4).tolist(),angles_deg=slopes.round(3).tolist(),
                max_drop_deg=round(float(backtrack.max()),3))
rows=[]
for amount in [0.,.55,value]:
    assert not scene.state({control:amount})['invalid_drivers']
    p,t,b=metrics.geometry('Head',jaw)
    if not amount:base=p.copy()
    delta=np.linalg.norm(p-base,axis=1)/1.43
    changed=delta>1.e-5
    fixed=((abs(base[:,0])<.75)|(base[:,2]<500)|(base[:,1]>178))
    assert not changed[fixed].any()
    assert np.array_equal(p[:,:2],base[:,:2])
    row=dict(weight=amount,peak_mm=round(float(delta.max()),5),moved=int(changed.sum()),
             self_crossings=metrics.crossings(t,b),profiles={})
    for angle in [0,13,26,41]:
        for side,k in [(1,'L'),(-1,'R')]:
            row['profiles'][str(angle)+k]=contour(p,t,angle,side)
    print(amount,row['peak_mm'],{k:r['max_drop_deg'] for k,r in row['profiles'].items()})
    rows.append(row)
assert all(v['max_drop_deg']<rows[0]['profiles'][key]['max_drop_deg'] for key,v in rows[-1]['profiles'].items())
assert all(r['self_crossings']==0 for r in rows)
out=dict(parent_sha256=source['sha256'],sha256=project.digest(candidate),axis='vertical',chord_guide_units=3.,sample_step=.5,tests=rows)
with (candidate.parent/'chin.json').open('x',encoding='utf8') as f:json.dump(out,f,indent=2)
