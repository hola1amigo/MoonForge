"""Fit the interior of a registered two-socket quad cage, keeping both globes fixed."""
import bpy
import numpy as np

head = bpy.data.objects['Head']
gaze = bpy.data.objects['Gaze']
mouth = bpy.data.objects['Mouth']
if ('OrbitalWall' not in head or 'SocketRoom' in head
        or any(gaze[k] for k in ('Blink','Blink.L','Blink.R','Yaw','Pitch'))
        or any(mouth[k] for k in ('Smile','Open','Seal'))):
    raise ValueError('Expected neutral pose and an unmodified deep socket control')

def coords(key):
    data = np.empty((len(key.data), 3), 'f')
    key.data.foreach_get('co', data.ravel())
    return data.astype(float)

def ramp(x, lo, hi):
    t = np.clip((x-lo)/(hi-lo), 0., 1.)
    return t*t*(3.-2.*t)

m = head.data
keys = m.shape_keys.key_blocks
base = coords(keys[0])
p = base.copy()
for k in list(keys)[1:]:
    if k.value and not k.mute:
        if k.vertex_group:
            raise ValueError('Masked shape requires explicit sampling')
        p += k.value*(coords(k)-coords(k.relative_key))
scale = np.array([1430.,1430.,-1430.])
p = p*scale+[0.,303.5,394.5]
fs = np.empty(len(m.polygons), 'i')
m.attributes['.sculpt_face_set'].data.foreach_get('value', fs)
q = np.empty((len(fs),4), 'i')
m.loops.foreach_get('vertex_index', q.ravel())
mask = (fs==2)|(fs==3)
ids = np.unique(q[mask])
if (len(ids)!=7282 or any(np.count_nonzero(fs==n)!=3600 for n in (2,3))
        or np.any(abs(p[ids,2]-395)>25) or np.any(abs(abs(p[ids,0])-52)>30)):
    raise ValueError('Check the registered interior face sets before applying this fit')

# Freeze the shared perimeter. Count edge rings from that boundary on both sides.
ring = np.zeros(len(p),'i')
ring[ids] = 100
ring[q[~mask]] = 0
a, b = q[mask].ravel(), np.roll(q[mask],-1,axis=1).ravel()
for _ in range(10):
    old = ring.copy()
    np.minimum.at(ring,a,old[b]+1)
    np.minimum.at(ring,b,old[a]+1)
x,d,h = p.T
u = abs(x)-50.
# The temple has less room than the medial wall. Blend them before the equator.
dy = 10.7*ramp(d,118,152)*ramp(ring,0,10)
weight = ramp(d,114,131)*ramp(ring,0,6.4)
dx = u*(.46-.245*ramp(u,5.,26.))*weight
dz = (h-394.5)*(.51-.12*ramp(h,395,414))*weight
delta = np.column_stack((np.sign(x)*dx,dy,dz))
peak = float(np.linalg.norm(delta,axis=1).max()/1.43)
if not 0.<peak<10. or np.any(delta[q[~mask]]):
    raise ValueError('Unexpected socket displacement or affected exterior')

head['SocketRoom'] = 1.
head.id_properties_ui('SocketRoom').update(min=0.,max=1.,default=1.,
    description='眼窝后壁与两侧内壁同步扩容，归零回到原始眼窝')
key = head.shape_key_add(name='Form / SocketRoom',from_mix=False)
key.relative_key = keys[0]
key.data.foreach_set('co',(base+delta/scale).astype('f').ravel())
driver = key.driver_add('value').driver
driver.type = 'AVERAGE'
var = driver.variables.new()
var.type = 'SINGLE_PROP'
var.targets[0].id = head
var.targets[0].data_path = '["SocketRoom"]'
head.update_tag()
bpy.context.view_layer.update()
__result__ = dict(control='Head.SocketRoom',peak_mm=peak,interior_vertices=int(np.count_nonzero(np.any(delta,axis=1))))
