"""Sample three blink poses and fit the interior, keeping the lid seam stationary."""
import bpy
import numpy as np
from mathutils.bvhtree import BVHTree
from metrics import coordinates, geometry
from scene import state

head, gaze, mouth = (bpy.data.objects[n] for n in ('Head','Gaze','Mouth'))
if (head.get('SocketRoom')!=1. or 'LidLining' in head
        or any(gaze[k] for k in ('Blink','Blink.L','Blink.R','Yaw','Pitch'))
        or any(mouth[k] for k in ('Smile','Open','Seal'))):
    raise ValueError('Expected neutral pose, expanded socket, and no existing liner fit')
m = head.data
keys = m.shape_keys.key_blocks
base = coordinates(keys[0].data).astype(float)
scale = np.array([1430.,1430.,-1430.])
fs = np.empty(len(m.polygons),'i')
m.attributes['.sculpt_face_set'].data.foreach_get('value',fs)
q = np.empty((len(fs),4),'i')
m.loops.foreach_get('vertex_index',q.ravel())
mask = (fs==2)|(fs==3)
if len(np.unique(q[mask]))!=7282 or any(np.count_nonzero(fs==n)!=3600 for n in (2,3)):
    raise ValueError('Check registered eye socket face sets and topology')

# Smoothly fade to zero over the three rings next to the shared lid seam.
ring = np.zeros(len(base),'i')
ring[q[mask]] = 4
ring[q[~mask]] = 0
a,b = q[mask].ravel(),np.roll(q[mask],-1,axis=1).ravel()
for _ in range(3):
    old = ring.copy()
    np.minimum.at(ring,a,old[b]+1)
    np.minimum.at(ring,b,old[a]+1)

def ramp(x,lo,hi):
    s = np.clip((x-lo)/(hi-lo),0.,1.)
    return s*s*(3.-2.*s)

def mixed():
    v = base.copy()
    for k in list(keys)[1:]:
        if k.value and not k.mute:
            if k.vertex_group:
                raise ValueError('Masked shape requires explicit sampling')
            v += k.value*(coordinates(k.data).astype(float)-coordinates(k.relative_key.data))
    return v*scale+[0.,303.5,394.5]

def lining(v,side,exterior):
    eye = geometry('Eye.'+side)[0]
    c = (eye.min(0)+eye.max(0))/2
    radii = (eye.max(0)-eye.min(0))/2
    sign = 1 if side=='L' else -1
    if (not np.allclose(radii,[30.5,26.3,26.],atol=.01)
            or not np.allclose(c[[0,2]],[sign*50,394.5],atol=.01)):
        raise ValueError('Check eye registration before fitting')
    ids = np.where((ring>0)&(sign*v[:,0]>0))[0]
    x,d,h = v[ids].T
    vec = v[ids]-c
    r = np.linalg.norm(vec/radii,axis=1)
    length = np.linalg.norm(vec,axis=1)
    # Keep less clearance near the separate curved iris disc.
    offset = .19+.46*ramp(np.hypot(abs(x)-52.35,h-392.2),15.,20.)
    deficit = (1/r-1)*length+offset
    z = np.clip((deficit+.65)/1.3,0,1)
    move = np.where(deficit>.65,deficit,.65*z*z)
    w = ramp(ring[ids],0,2.8)*ramp(d,c[1]+.1,c[1]-3.)
    # Ease off before reaching the exterior. Leave already thin points alone.
    use = np.flatnonzero(w*move>0.)
    space = np.array([exterior.find_nearest(pt)[3] for pt in v[ids[use]]])/1.43
    target = w[use]*move[use]/1.43
    limit = np.maximum(0.,space-.46)
    step = np.minimum(target,limit)-.065*np.maximum(0.,1.-abs(target-limit)/.26)**2
    delta = np.zeros_like(v)
    delta[ids[use]] = vec[use]*(1.43*np.maximum(0.,step)/length[use])[:,None]
    peak = np.linalg.norm(delta,axis=1).max()/1.43
    if not 0.<peak<6.3 or np.any(delta[q[~mask]]):
        raise ValueError('Unexpected lining displacement')
    return delta

samples = {}
try:
    for i in range(3):
        if state({'Gaze.Blink':i/2})['invalid_drivers']:
            raise ValueError('Invalid driver while sampling blink')
        v = mixed()
        exterior = BVHTree.FromPolygons(v,q[~mask])
        for side in 'LR':
            samples[i,side] = lining(v,side,exterior)
finally:
    state({'Gaze.Blink':0.})

head['LidLining'] = 1.
head.id_properties_ui('LidLining').update(min=0.,max=1.,default=1.,
    description='睁眼、半闭、闭眼的眼睑内面修正，归零回到原有眼窝')
for (i,side),delta in samples.items():
    k = head.shape_key_add(name='Lining / '+('Open','Half','Closed')[i]+'.'+side,from_mix=False)
    k.relative_key = keys[0]
    k.data.foreach_set('co',(base+delta/scale).astype('f').ravel())
    dr = k.driver_add('value').driver
    for name,ob,prop in [('a',head,'LidLining'),('b',gaze,'Blink'),('s',gaze,'Blink.'+side)]:
        var = dr.variables.new()
        var.name = name
        var.type = 'SINGLE_PROP'
        var.targets[0].id = ob
        var.targets[0].data_path = '["'+prop+'"]'
    dr.expression = f'a*max(0,1-abs(2*max(b,s)-{i}))'
head.update_tag()
bpy.context.view_layer.update()
__result__ = dict(control='Head.LidLining',keys=len(samples),
                  peak_mm=[round(float(np.linalg.norm(v,axis=1).max()/1.43),4) for v in samples.values()])
