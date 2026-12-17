"""Follow the same upper-lid surface through a blink, in registered front-plate units."""
import hashlib
import os
import numpy as np

# Absolute x, row and half-span on the closed lid. Mirror x for the right eye.
BANDS = {'inner': (31,393,5), 'middle': (53,389,6), 'outer': (67,386,6)}


def bind(head, side):
    """Keep barycentric coordinates so an open eye never substitutes its rear wall."""
    points, faces, tree = head
    ids, weights = [], []
    for x,h,r in BANDS.values():
        for u in np.linspace(x-2,x+2,17):
            for row in (h-r,h,h+r):
                pos,_,idx,_ = tree.ray_cast((u if side=='L' else -u,0,row),(0,1,0),150.)
                if pos is None:
                    raise ValueError('Missing closed lid. Check registration and blink.')
                tri = faces[idx]
                a,b,c = points[tri][:,[0,2]]
                uv = np.linalg.solve(np.stack([a-c,b-c],axis=1),np.array([pos.x,pos.z])-c)
                ids.append(tri)
                weights.append([uv[0],uv[1],1-uv.sum()])
    return np.asarray(ids),np.asarray(weights)


def measure(head, eye, anchors):
    points,_,tree = head
    globe,_,ball = eye
    centre = float((globe[:,1].min()+globe[:,1].max())/2)
    ids,weights = anchors
    tracks = (points[ids]*weights[:,:,None]).sum(1).reshape(len(BANDS),17,3,3)
    result = {}
    for name,band in zip(BANDS,tracks):
        top,mid,low = band.transpose(1,0,2)
        # Interpolate on the current projected chord, even when the skin stretches.
        axis = (low-top)[:,[0,2]]
        scale = (axis*axis).sum(1)
        if (scale<1e-6).any():
            raise ValueError('Collapsed projected lid chord')
        t = (((mid-top)[:,[0,2]]*axis).sum(1)/scale)
        sag = mid[:,1]-(top[:,1]+t*(low[:,1]-top[:,1]))
        valid = (t>0)&(t<1)&(low[:,2]>top[:,2])
        gaps = []
        for x,d,h in mid[valid]:
            origin = (x,centre,h)
            inner = tree.ray_cast(origin,(0,-1,0))[0]
            front = ball.ray_cast(origin,(0,-1,0))[0]
            if inner and front and inner.y >= d-.01:
                gaps.append(front.y-inner.y)
        result[name] = dict(sag=round(float(sag[valid].mean()),4) if valid.any() else None,
                            valid=int(valid.sum()), gap=round(float(np.median(gaps)),4) if gaps else None,
                            gap_hits=len(gaps))
    return result


def scan(sample, sides):
    # Bind on the closed pose, then return results in opening-to-closure order.
    rows = [None]*9
    for step in (8,*range(8)):
        head,eyes,topology = sample(step)
        if step==8:
            signature = topology
            anchors = {s:bind(head,s) for s in sides}
        if topology!=signature:
            raise ValueError('Lid topology changed while tracking the blink')
        rows[step] = {s:measure(head,eyes[s],anchors[s]) for s in sides}
    return rows


def current():
    import bpy
    from metrics import geometry
    from scene import state
    from probe import head as snapshot
    initial = state()
    props = initial['controls']
    if initial['invalid_drivers'] or 'Gaze.Blink' not in props:
        raise ValueError('Requires a working Gaze.Blink control')
    if any(props.get('Gaze.'+k,{}).get('value',0) for k in ('Blink.L','Blink.R','Yaw','Pitch')):
        raise ValueError('Reset independent blinks and gaze before sampling')
    active = bpy.context.scene
    if active.frame_subframe:
        raise ValueError('Use an integer frame for blink sampling')
    original,signature = snapshot()
    def sample(step):
        if state({'Gaze.Blink':step/8})['invalid_drivers']:
            raise ValueError('Invalid blink driver')
        def socket(p):
            x,d,h = p.T
            return (abs(x)<100)&(d<185)&(h>340)&(h<440)
        head = geometry('Head',socket)
        mesh = bpy.data.objects['Head'].evaluated_get(bpy.context.evaluated_depsgraph_get()).data
        loops = np.empty(len(mesh.loops),'i')
        mesh.loops.foreach_get('vertex_index',loops)
        return head,{s:geometry('Eye.'+s) for s in 'LR'},(len(head[0]),hashlib.sha256(loops).digest())
    try:
        rows = scan(sample,'LR')
    finally:
        end = state({'Gaze.Blink':props['Gaze.Blink']['value']})
        final,key = snapshot()
        if end['invalid_drivers'] or props!=end['controls'] or key!=signature or not np.array_equal(original,final):
            raise RuntimeError('Blink check did not restore the starting pose')
    return dict(pid=os.getpid(),restored=True,frames=rows,bands=BANDS)


if 'args' in globals():
    __result__ = current()
