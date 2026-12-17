"""Reshape the lid rolls and medial canthus on the existing animated eyelid rings."""
import bpy
import numpy as np

objects=bpy.data.objects
head=objects['Head']
gaze=objects['Gaze']
settings={'UpperRoll':.92,'LowerRoll':.88,'TearPad':.87,'RimTint':.78}
if 'Canthi' not in head or any(key in head for key in settings):raise ValueError('Expected the neutral eye-detail rig')
if any(gaze[k] for k in ('Blink','Blink.L','Blink.R','Yaw','Pitch')):raise ValueError('Reset gaze first')
scale=np.array([1430.,1430.,-1430.])

def read(data):
    v=np.empty((len(data),3),'f')
    data.foreach_get('co',v.ravel())
    return v

def current(ob):
    keys=ob.data.shape_keys.key_blocks
    p=read(keys[0].data).astype(float)
    for k in list(keys)[1:]:
        if k.value and not k.mute:
            if k.vertex_group:raise ValueError('Unexpected mask')
            p+=k.value*(read(k.data)-read(k.relative_key.data))
    return p*scale+[0.,303.5,394.5]

def ramp(x,a,b):
    v=np.clip((x-a)/(b-a),0,1)
    return v*v*(3-2*v)

def g(x,w):return np.exp(-(x/w)**2)

def control(f,k,formula):
    dr=f.driver
    for name,ob,prop in [('amt',head,k),('both',gaze,'Blink'),('one',gaze,'Blink.'+side)]:
        if name not in formula:continue
        v=dr.variables.new()
        v.name=name
        v.type='SINGLE_PROP'
        v.targets[0].id=ob
        v.targets[0].data_path='["'+prop+'"]'
    dr.expression=formula

def relief(name,depth,expr,lateral=0.,vertical=0.):
    k=head.shape_key_add(name='Sculpt / '+name+'.'+side,from_mix=False)
    k.relative_key=head.data.shape_keys.reference_key
    delta=np.zeros_like(p)
    delta[:,0]=lateral*sign
    delta[:,1]=depth
    delta[:,2]=vertical
    k.data.foreach_set('co',(read(k.relative_key.data)+delta/scale).astype('f').ravel())
    control(k.driver_add('value'),name,expr)

for prop,desc in zip(settings,['调整上睑褶与睑缘的体积过渡','下睑缘宽度和过渡','内眦泪阜起伏','泪阜与下睑内缘的暖色']):
    initial=float(args.get(prop,settings[prop]))
    if not 0<=initial<=1:raise ValueError(prop)
    head[prop]=initial
    head.id_properties_ui(prop).update(min=0.,max=1.,default=initial,description=desc)
p=current(head)
tone=np.zeros((len(p),4),'f')
for side,sign in [('L',1),('R',-1)]:
    x,d,h=p.T
    x=x*sign
    line=current(objects['Upper rim.'+side]).reshape(-1,12,3).mean(1)
    u=np.interp(x,sign*line[:,0],line[:,2])
    l=np.interp(x,[26,29,33,39,46,52,58,64,68,71,74,77,79,81],
                  [403.5,404,404.8,405.35,405.6,405.33,404.78,404.28,403.5,402.25,399.98,396.7,394.15,392])
    a=u-h
    b=h-l
    surface=np.interp(x,[20,30,40,51,60,67,74,81,94],[125,120,115,113,116,120,127,139,153])
    front=ramp(d,surface+7,surface-1)
    # Recede the sharp lip slightly, fill the abrupt groove above it, then
    # distribute the transition into the orbital plane. Protect the lash line.
    t=front*ramp(x,27,39)*ramp(x,84,71)*ramp(a,.18,1.98)
    fold=4.15+2.22*g(x-57,19)+.95*ramp(x,56,75)
    upper=t*(.65*g(a-2.74,2.31)-.95*g(a-fold,1.55)-1.15*g(a-8.65,4.04)+.46*g(a-fold-.53,.99)-.49*g(a-6.5,2.18)*g(x-53,11))
    upper-=t*.78*g(x-43.5,9.5)*g(a-5.85,3.12)
    upper+=t*.28*g(a-fold-.45,1.02)*ramp(x,48,66)
    upper-=t*.44*g(a-7.65,2.94)*g(x-56,11)
    relief('UpperRoll',upper,'amt*(1-max(both,one))**1.5')
    # Round the waterline into the cheek, with a thinner return at the temple.
    band=front*ramp(x,25,35)*ramp(x,82,71)
    lower=band*(.37*g(b-2.88,2.11)-.48*g(b-5.55,2.58)-.50*g(b-.83,1.35))*ramp(b,-.38,.56)
    rise=-band*ramp(b,-1.7,-.12)*g(b,4.55)*(.96+.29*g(x-46,13)+.23*g(x-68,9))
    relief('LowerRoll',lower,'amt*(1-max(both,one))**1.35',vertical=rise)
    # The short overlapping liner strips must retain their relative depths
    # during closure. Carry them and the lash roots as one unit.
    bottom=objects['Lashes lower.'+side]
    if bottom.parent or bottom.delta_location.length:raise ValueError('Unexpected lash parent or offset')
    control(bottom.driver_add('delta_location',1),'LowerRoll','-.66/1430*amt*(1-max(both,one))**1.35')
    # Pull a tiny teardrop from the inner rim itself, continuous with both lids.
    pad=g(x-30.6,4.55)*g(h-403.0+.18*(x-29),1.66)*ramp(d,128,119)*ramp(d,111,117)
    relief('TearPad',-1.97*pad,'amt*(1-max(both,one))**2',lateral=2.93*pad,vertical=-.75*pad)
    wet=.72*band*g(b-.56,1.15)
    rose=.94*g(x-30,3.85)*g(h-403+.18*(x-29),1.86)*ramp(d,127,119)*ramp(d,110,115)
    weight=wet+rose
    tone[:,:3]+=((wet[:,None]*[.83,.27,.22]+rose[:,None]*[.81,.21,.164])/np.maximum(weight[:,None],1e-8)).astype('f')*(x>0)[:,None]
    tone[:,3]+=np.clip(weight,0,1)

attr=head.data.color_attributes.new(name='Lid margin',type='FLOAT_COLOR',domain='POINT')
attr.data.foreach_set('color',tone.ravel())
tree=head.data.materials[0].node_tree
target=tree.nodes['Principled BSDF'].inputs['Base Color']
source=target.links[0].from_socket
layer=tree.nodes.new('ShaderNodeVertexColor')
layer.layer_name=attr.name
layer.location=(-580,-1030)
opacity=tree.nodes.new('ShaderNodeMath')
opacity.operation='MULTIPLY'
opacity.location=(-350,-1020)
tree.links.new(layer.outputs['Alpha'],opacity.inputs[0])
control(opacity.inputs[1].driver_add('default_value'),'RimTint','amt')
blend=tree.nodes.new('ShaderNodeMixRGB')
blend.label='Lid margin'
blend.location=(-75,-810)
tree.links.new(opacity.outputs[0],blend.inputs[0])
tree.links.new(source,blend.inputs[1])
tree.links.new(layer.outputs['Color'],blend.inputs[2])
tree.links.new(blend.outputs[0],target)
bpy.context.view_layer.update()
__result__={key:head[key] for key in settings}
