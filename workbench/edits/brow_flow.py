"""Build a soft brow plane and a directionally brushed, packed density mask."""
import bpy
import numpy as np

objects=bpy.data.objects
head,gaze=objects['Head'],objects['Gaze']
settings={'BrowPlane':.88,'BrowGrain':.92}
if 'UpperRoll' not in head or any(k in head for k in settings):raise ValueError('Use the unmodified lid-roll rig')
if any(gaze[k] for k in ('Blink','Blink.L','Blink.R','Pitch','Yaw')):raise ValueError('Reset gaze')
for name,desc in zip(settings,['眉骨曲面与眉毛背面贴合','眉头虚实、眉中毛流与眉尾衰减']):
    value=float(args.get(name,settings[name]))
    if not 0<=value<=1:raise ValueError(name)
    head[name]=value
    head.id_properties_ui(name).update(min=0.,max=1.,default=value,description=desc)

def read(data):
    p=np.empty((len(data),3),'f')
    data.foreach_get('co',p.ravel())
    return p

def drive(f,prop):
    d=f.driver
    v=d.variables.new()
    v.name='amount'
    v.type='SINGLE_PROP'
    v.targets[0].id=head
    v.targets[0].data_path='["'+prop+'"]'
    d.expression='amount'

def ramp(x,a,b):
    u=np.clip((x-a)/(b-a),0.,1.)
    return u*u*(3-2*u)

def bell(x,w):return np.exp(-(x/w)**2)

keys=head.data.shape_keys.key_blocks
p=read(keys[0].data).astype(float)
for k in list(keys)[1:]:
    if not k.value or k.mute:continue
    if k.vertex_group:raise ValueError('Masked head key')
    p+=k.value*(read(k.data)-read(k.relative_key.data))
x,d,y=(p*[1430.,1430.,-1430.]+[0.,303.5,394.5]).T
x=abs(x)
height=365.3-.22*(x-49)+.007*(x-52)**2
lift=.16*bell(x-57,26)*bell(y-height,7.6)*ramp(d,169,129)*ramp(y,378,371)*ramp(x,6,25)
key=head.shape_key_add(name='Sculpt / BrowPlane',from_mix=False)
q=read(keys[0].data)
q[:,1]-=lift/1000.
key.data.foreach_set('co',q.ravel())
drive(key.driver_add('value'),'BrowPlane')

# The ring coordinates travel with the shape keys and remain independent of camera angle.
for side in 'LR':
    mesh=objects['Brow.'+side].data
    uv=np.zeros((100,12,3),'f')
    uv[:,:,0]=np.linspace(0.,1.,100)[:,None]
    uv[:,:,1]=.5-.5*np.cos(np.arange(12)*np.pi/6)
    # Only the outer wall carries pigment. The partly buried back would otherwise
    # add a second opaque silhouette at the hairline and at the brow tail.
    uv[:,:,2]=[.56,1,1,1,1,1,.56,0,0,0,0,0]
    attr=mesh.attributes.new('Brow flow UV','FLOAT_VECTOR','POINT')
    attr.data.foreach_set('vector',uv.ravel())

# Optical density on a thin base, with arcing, tapered, overlapping strands.
W,H=1280,192
rng=np.random.default_rng(4617)
u,v=np.meshgrid((np.arange(W)+.5)/W,(np.arange(H)+.5)/H)
edge=ramp(v,0,.22)*ramp(v,1,.77)
body=ramp(u,.009,.16)*ramp(u,1.,.81)
base=.73*body*(.73+.27*edge)
ink=np.zeros_like(base)
for i in range(440):
    start=rng.uniform(.02,.946)
    root=rng.uniform(.10,.87)
    arch=ramp(start,.06,.64)
    span=rng.uniform(.065,.169)*(.47+.53*ramp(start,.015,.27))
    end=min(.998,start+span)
    tip=root+(.59-.51*arch)*(.96-root)-.21*arch*root+rng.normal(0,.084)
    tip=np.clip(tip,.065,.97)
    cols=np.arange(int(start*W),int(end*W))
    if len(cols)<3:continue
    t=np.linspace(0.,1.,len(cols))
    mid=(root+(tip-root)*t+rng.uniform(.01,.115)*4*t*(1-t))*H
    radius=rng.uniform(1.05,2.3)*(.25+.75*np.sin(t*np.pi)**.6)
    stroke=np.exp(-((np.arange(H)[:,None]-mid)/radius)**2)
    ink[:,cols]+=rng.uniform(.32,.83)*stroke*np.sin(t*np.pi)**.45
density=base+(1-base)*(1-np.exp(-ink))*.78
density*=ramp(u,0.,.065)*ramp(u,1.,.933)*ramp(v,0.,.09)*ramp(v,1.,.91)
image=bpy.data.images.new('MF / Graphite flow',width=W,height=H,alpha=False)
image.colorspace_settings.name='Non-Color'
rgba=np.ones((H,W,4),'f')
rgba[:,:,:3]=density[:,:,None]
image.pixels.foreach_set(rgba.ravel())
image.update()
image.pack()
tree=objects['Brow.L'].active_material.node_tree
assert tree==objects['Brow.R'].active_material.node_tree
alpha=tree.nodes['Principled BSDF'].inputs['Alpha']
source=alpha.links[0].from_socket
attr=tree.nodes.new('ShaderNodeAttribute')
attr.attribute_name='Brow flow UV'
attr.location=(-920,-1100)
tex=tree.nodes.new('ShaderNodeTexImage')
tex.image=image
tex.extension='EXTEND'
tex.location=(-664,-1100)
tree.links.new(attr.outputs['Vector'],tex.inputs['Vector'])
split=tree.nodes.new('ShaderNodeSeparateXYZ')
split.location=(-650,-1450)
tree.links.new(attr.outputs['Vector'],split.inputs[0])
mask=tree.nodes.new('ShaderNodeMath')
mask.operation='MULTIPLY'
mask.location=(-400,-1270)
tree.links.new(tex.outputs['Color'],mask.inputs[0])
tree.links.new(split.outputs['Z'],mask.inputs[1])
mix=tree.nodes.new('ShaderNodeMixRGB')
mix.label='Graphite / BrowGrain'
mix.location=(-250,-1060)
tree.links.new(source,mix.inputs[1])
tree.links.new(mask.outputs[0],mix.inputs[2])
drive(mix.inputs[0].driver_add('default_value'),'BrowGrain')
tree.links.new(mix.outputs[0],alpha)
head.update_tag()
bpy.context.view_layer.update()
__result__=dict(controls={k:head[k] for k in settings},packed=bool(image.packed_file),peak_mm=float(lift.max()))
