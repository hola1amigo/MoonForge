"""Plane / triangle intersections in MoonForge's registered head coordinates."""
import json
import bpy
import numpy as np

def sections():
    bpy.context.view_layer.update()
    head=bpy.data.objects['Head'].evaluated_get(bpy.context.evaluated_depsgraph_get())
    m=head.data
    m.calc_loop_triangles()
    p=np.empty((len(m.vertices),3),'f')
    t=np.empty((len(m.loop_triangles),3),'i')
    m.vertices.foreach_get('co',p.ravel())
    m.loop_triangles.foreach_get('vertices',t.ravel())
    mat=np.asarray(head.matrix_world)
    p=(p@mat[:3,:3].T+mat[:3,3])*[1430,1430,-1430]+[0,303.5,394.5]
    result={}
    # Each window uses the two remaining axes, in their original order.
    for name,axis,levels,box in [
        ('jaw',1,[150,170,190,210,230],[-8,457,98,110]),
        ('nose',2,[430,436,442,448,454],[-42,59,84,55]),
        ('lips',0,[0,6,12,18,24],[72,458,52,55]),
        ('eye',2,[388,391,394.5,398,402],[16,99,79,47])]:
        x,y,w,h=box
        plane=np.delete(p,axis,axis=1)
        group=[]
        for level in levels:
            # Half-open crossings avoid duplicated hits at a vertex on the plane.
            below=p[:,axis]<level
            flags=below[t]
            ids=t[flags.any(1)&~flags.all(1)]
            nxt=np.roll(ids,-1,axis=1)
            mask=below[ids]!=below[nxt]
            a,b=ids[mask],nxt[mask]
            frac=(level-p[a,axis])/(p[b,axis]-p[a,axis])
            ends=(plane[a]+(plane[b]-plane[a])*frac[:,None]).reshape(-1,2,2)
            lo,hi=ends.min(1),ends.max(1)
            ends=ends[((hi>=[x,y])&(lo<=[x+w,y+h])).all(1)]
            if not len(ends) or not np.isfinite(ends).all():raise ValueError('Empty section '+name)
            group.append(ends.reshape(-1,4).round(3).tolist())
        result[name]=dict(axis=axis,levels=levels,box=box,lines=group)
    return result

if 'args' in globals():
    data=sections()
    with open(mcp_output_path(args['file']),'x',encoding='utf8') as f:
        json.dump(data,f,separators=(',',':'))
    __result__={k:[len(line) for line in v['lines']] for k,v in data.items()}
