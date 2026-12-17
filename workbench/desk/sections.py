"""Plane / triangle intersections in MoonForge's registered head coordinates."""
import json
import bpy
import numpy as np
from mathutils.bvhtree import BVHTree

def lower_face_scan(p,t):
    """Neutral MoonForge registration only. Use actual surfaces, independent of lighting."""
    tree=BVHTree.FromPolygons(p,t,all_triangles=True)
    def front(x,y):
        pt=tree.ray_cast((x,0.,y+.5),(0.,1.,0.),195.)[0]
        return pt.y if pt else None
    # Visible jaw landmarks measured on the registered front plate, clear of hair.
    widths=[]
    for y,ref in [(490,135),(496,125),(510,94),(515,81),(520,68),(525,54)]:
        hit=[x for x in range(-106,107) if front(x,y) is not None]
        if hit:widths.append([y,ref,hit[-1]-hit[0]+1])
    corners=[]
    for s in (-1,1):
        for y in (481,483,485,487,490):
            v=[front(s*x,y) for x in range(28,45)]
            if None in v:continue
            # Reversed depth along the cheek, outside the central slit.
            drop=max(v[i]-min(v[i:]) for i in range(len(v)))
            corners.append([s,y,round(drop/1.43,3)])
    # Parallel rays across both oblique views. Compare the central hit to a
    # chord on the same patch (5 mm either side), not to its rendered shadow.
    troughs=[]
    for s in (-1,1):
        az,el=np.radians([s*42.,17.])
        co,si=np.cos(az),np.sin(az)
        view=np.array([si*np.cos(el),-co*np.cos(el),-np.sin(el)])
        right=np.array([co,si,0.])
        down=np.cross(view,right)
        for u in range(16,92,4):
            ray=np.array([0.,165.,490.])+380.*view+s*u*right
            hits=[tree.ray_cast(ray+down*(i*1.43),-view,560.) for i in range(-72,58)]
            best=None
            for i in range(5,len(hits)-5):
                pos,n,_,d=hits[i]
                if not pos or not (46<abs(pos.x)<91 and 128<pos.y<211 and 434<pos.z<508):continue
                a,b=hits[i-5][3],hits[i+5][3]
                if a is None or b is None or max(abs(d-a),abs(d-b))>17:continue
                normal=abs(np.dot(n,view))
                if normal<.38:continue
                sag=(d-(a+b)/2)*normal/1.43
                if best is None or sag>best[1]:best=[s*u,round(float(sag),3),*[round(v,1) for v in pos]]
            if best:troughs.append(best)
    return dict(widths=widths,corners=corners,troughs=troughs)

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
    if 'BrowBlinkFit' in head:
        result['jaw']['scan']=lower_face_scan(p,t)
    return result

if 'args' in globals():
    data=sections()
    with open(mcp_output_path(args['file']),'x',encoding='utf8') as f:
        json.dump(data,f,separators=(',',':'))
    __result__={k:[len(line) for line in v['lines']] for k,v in data.items()}
