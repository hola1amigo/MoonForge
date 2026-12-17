"""Six reversible side-view corrections on the active, neutral MoonForge rig."""
import bpy
import numpy as np
obj=bpy.data.objects
head,gaze,mouth=obj['Head'],obj['Gaze'],obj['Mouth']
settings={'Ala':.90,'JawEdge':.86,'Forehead':.92,'BrowArc':.94,'EyeShape':.91,'LipVolume':.90}
if any(k in head for k in settings):raise ValueError('Profile study already installed')
for ob,keys in [(mouth,['Smile','Open','Seal']),(gaze,['Yaw','Pitch','Blink','Blink.L','Blink.R'])]:
    if any(ob[k]!=0 for k in keys):raise ValueError('Reset to a neutral pose before fitting')
def get(data):
    p=np.empty((len(data),3),'f')
    data.foreach_get('co',p.ravel())
    return p
def ramp(t,a,b):
    s=np.clip((t-a)/(b-a),0,1)
    return s*s*(3-2*s)
scale=np.array([1430.,1430.,-1430.])
# Sample the visible control cage without assuming a previous shape key index.
def cage(ob):
    if not ob.data.shape_keys:return get(ob.data.vertices).astype(float)*scale+[0.,303.5,394.5]
    ks=ob.data.shape_keys.key_blocks
    p=get(ks[0].data).astype(float)
    for k in list(ks)[1:]:
        if k.value and not k.mute:
            if k.vertex_group:raise ValueError('Masked input needs a fresh evaluation')
            p+=(get(k.data)-get(k.relative_key.data))*k.value
    return p*scale+[0.,303.5,394.5]

def drive(f,control,side=None,mult=1.):
    dr=f.driver
    fields=[('strength',head,control)]
    if side:fields.extend([('blink',gaze,'Blink'),('single',gaze,'Blink.'+side)])
    if control=='LipVolume':fields.extend([('seal',mouth,'Seal'),('smile',mouth,'Smile'),('opening',mouth,'Open')])
    for key,ob,prop in fields:
        v=dr.variables.new()
        v.name=key
        v.type='SINGLE_PROP'
        v.targets[0].id=ob
        v.targets[0].data_path='["'+prop+'"]'
    dr.expression='strength*'+repr(mult)+('*(1-max(blink,single))' if side else '')
    # Ease into the existing contact and articulation shapes at full expression.
    if control=='LipVolume':dr.expression+='*(1-max(seal,smile,opening))'
def add(ob,control,delta,side=None):
    if np.max(abs(delta))<.0001:return
    if ob.data.shape_keys is None:ob.shape_key_add(name='Basis',from_mix=False)
    base=ob.data.shape_keys.reference_key
    name='Profile / '+control+('.'+side if side else '')
    key=ob.shape_key_add(name=name,from_mix=False)
    key.relative_key=base
    key.data.foreach_set('co',(get(base.data)+delta/scale).astype('f').ravel())
    drive(key.driver_add('value'),control,side)
    added.append(ob.name)
def bell(t,c,w):
    return np.exp(-((t-c)/w)**2)
def offset(x,d,h):
    return np.stack(np.broadcast_arrays(x,d,h),axis=1)
def brow_support(p):
    sx,d,h=p.T
    return -9.7*bell(h,338,40)*bell(sx,0,55)*ramp(h,257,296)*ramp(h,390,357)*ramp(d,146,108)
def fair(p,w):
    # Redistribute the sharp turn at the alar base, with the nostril margins pinned.
    edges=np.empty((len(head.data.edges),2),'i')
    head.data.edges.foreach_get('vertices',edges.ravel())
    i,j=np.concatenate([edges,edges[:,::-1]]).T
    n=np.bincount(i)
    q=p.copy()
    for _ in range(9):
        avg=np.array([np.bincount(i,a[j])/n for a in q.T]).T
        q+=.50*w[:,None]*(avg-q)
    return q-p
def eyelid(points,sign):
    x,d,h=points.T
    x=x*sign
    w=ramp(x,12,33)*ramp(x,98,78)*ramp(d,171,145)*ramp(h,361,383)*ramp(h,433,406)
    up=ramp(h,395,385)
    low=ramp(h,396,404)
    dh=w*(.64*low-1.12*up)*ramp(x,28,44)*ramp(x,79,64)
    dd=w*3.0+.018*dh*(2*(h-394.5)+dh)*ramp(d,134,110)
    return offset(0,dd,dh)
def iris_surface(ob,sign):
    x,d,h=cage(ob).T
    X=x*sign
    y=51.46+(X-51.46)*1.12+.58
    z=392.35+(h-392.35)*1.063
    def globe(a,b):return 26.3*np.sqrt(1-((a-50)/30.5)**2-((b-394.5)/26.)**2)
    return offset(sign*(y-X),globe(X,h)-globe(y,z),z-h)
def brow_curve(ob):
    p=cage(ob).reshape(-1,12,3)
    q=p.mean(1)
    x,d,h=q.T
    x=np.abs(x)
    lift=363.1+.0054*(x-61)**2+1.2*ramp(x,65,87)-h
    # Ease the outer arc back down, retain a tapered tail and soften the inner edge.
    delta=np.zeros_like(p)
    w=ramp(x,18,34)*ramp(x,87,70)
    delta[:,:,2]=lift[:,None]+(p[:,:,2]-h[:,None])*(.28*w[:,None])
    delta[:,:,2]+=w[:,None]*(.19*np.sin(x*2.75)+.11*np.sin(x*1.12))[:,None]*np.abs(p[:,:,2]-h[:,None])*.38
    # Fit the brow ribbon to the original curved skin, then inherit forehead motion.
    moved=p+delta
    for i,(xx,dd,hh) in enumerate(moved.reshape(-1,3)):
        ok,hit,_,_=head.ray_cast((xx/1430,-.30,(394.5-hh)/1430),(0,1,0))
        if not ok:raise ValueError('No brow contact')
        delta.reshape(-1,3)[i,1]=hit.y*1430+303.5-d[i//12]-.30-.21*(dd-d[i//12])
    delta[:,:,1]+=(brow_support(moved.reshape(-1,3))-brow_support(p.reshape(-1,3))).reshape(-1,12)
    return delta.reshape(-1,3)
added=[]
for control,desc in zip(settings,['鼻翼侧面过渡','下颌缘与颈部','前额弧面','眉弓与刘海','眼裂与虹膜','唇部前后体积']):
    value=float(args.get(control,settings[control]))
    if not 0<=value<=1:raise ValueError(control)
    head[control]=value
    head.id_properties_ui(control).update(min=0.,max=1.,default=value,description=desc+'。0 恢复原状。')
curves={side:brow_curve(obj['Brow.'+side]) for side in 'LR'}
p=cage(head)
sx,d,h=p.T
x=np.abs(sx)
sign=np.sign(sx)
nose=ramp(x,7,15)*ramp(x,42,26)*ramp(d,79,92)*ramp(d,118,101)*ramp(h,403,421)*ramp(h,463,449)
a=fair(p,nose)
pad=bell(d,85.6,6.7)*bell(h,445.8,6.2)*ramp(x,6,14)*ramp(x,25,18)
turn=bell(d,94,5)*bell(h,444,9)*ramp(x,8,16)*ramp(x,28,18)
a[:,0]+=sign*(2.81*pad-.25*turn)
a[:,1]-=2.85*bell(x,22,12)*bell(h,429,19)*ramp(d,114,100)*ramp(h,405,419)
a[:,1]-=1.15*turn+1.45*bell(x,28,12)*bell(h,447,13)*ramp(d,115,98)
a[:,1]+=ramp(d,75,88)*ramp(d,101,92)*ramp(x,6,14)*ramp(x,26,18)*(1.12*bell(h,445,6)-1.36*bell(h,436,7.5)-.88*bell(h,453,5))
a[:,2]-=1.40*bell(d,82,6.8)*bell(h,452,5)*ramp(x,2,7)*ramp(x,22,14)
a*= (ramp(h,402,410)*ramp(h,466,457)*ramp(d,65,76)*ramp(d,120,106)*ramp(x,1,5)*ramp(x,45,35))[:,None]
add(head,'Ala',a)
line=532.5-.083*(d-120)-.00455*(d-120)**2
z=h-line
weight=ramp(d,116,147)*ramp(d,241,207)*ramp(x,6,30)*ramp(x,100,76)*ramp(h,445,467)*ramp(h,558,538)
ridge=(3.44*bell(z,-10,15.0)-4.1*bell(z,10,15.5))*weight
add(head,'JawEdge',offset(sign*ridge,5.15*bell(z,12,19)*weight,2.3*bell(z,-7,15)*weight))
add(head,'Forehead',offset(0,brow_support(p),0))
w=ramp(x,31,11)*ramp(h,458,471)*ramp(h,507,498)*ramp(d,107,95)
upper=bell(h,477,7.3)
lower=bell(h,492,7.9)
add(head,'LipVolume',offset(.037*sx*w*(upper+lower),-w*(2.0*upper+3.54*lower),w*(1.20*bell(h,496,5.8)-.56*bell(h,472,5))))
for side,s in [('L',1),('R',-1)]:
    ob=obj['Brow.'+side]
    add(ob,'Forehead',offset(0,brow_support(cage(ob)),0))
    add(ob,'BrowArc',curves[side])
    add(head,'EyeShape',eyelid(p,s),side)
    for part in ['Upper rim','Lashes upper','Lashes lower']:
        ob=obj[part+'.'+side]
        q=cage(ob)
        if part=='Upper rim':
            roots=q.reshape(-1,12,3).mean(1)
            delta=np.repeat(eyelid(roots,s),12,axis=0)
        else:
            roots=q.reshape(-1,7,6,3)[:,0].mean(1)
            if part=='Lashes lower':
                # The lower liner uses overlapping segments. Warp each vertex with
                # the lid and taper the tips slightly towards their own roots.
                delta=eyelid(q,s)+.02*(np.repeat(roots,42,axis=0)-q)
            else:
                delta=np.repeat(eyelid(roots,s),42,axis=0)
        add(ob,'EyeShape',delta,side)
    iris=obj['Iris.'+side]
    add(iris,'EyeShape',iris_surface(iris,s),side)
    drive(obj['Eye.'+side].driver_add('delta_location',1),'EyeShape',side,3./1430)
# Move the parent locks and their own fine strands using the same local field.
for ob in obj:
    if ob.type!='MESH' or not ob.name.startswith(('Sweep  /  tip.','Sweep  /  brow.','Wisp  /  brow.','Center  /  ','Part  /  thread','Part  /  flick')):continue
    x,d,h=cage(ob).T
    w=ramp(h,292,377)
    if ob.name.startswith('Center  /  narrow'):
        delta=offset(-2.4*w,1.0*w,-5*w)
    elif ob.name.startswith(('Center','Part  /  ')):
        depth=8.4*ramp(h,276,348)+2.75*ramp(h,359,389)
        if 'stray' in ob.name:depth*=.35
        delta=offset(0,depth,0)
    else:
        lift=16 if 'tip.' in ob.name else 11
        delta=offset(np.sign(x)*4.2*w,5.5*w,-lift*w)
    # Remove the tiny folds at the tapered end caps exposed by the lifted fringe.
    if ob.name.startswith(('Sweep  /  tip.', 'Wisp  /  brow.', 'Center  /  main')) and 'silk' not in ob.name:
        count=60 if ob.name.startswith('Wisp') else 160
        q=np.stack([x,d,h],1)+delta
        cap=q[-count:]
        origin=cap.mean(0)
        axis=origin-q[-count*2:-count].mean(0)
        axis/=np.linalg.norm(axis)
        across=(cap-origin)-np.outer((cap-origin)@axis,axis)
        theta=np.arange(count)*2*np.pi/count
        basis=np.array([np.cos(theta),np.sin(theta)]).T
        delta[-count:]+=origin+basis@(basis.T@across)*(2./count)-cap
    add(ob,'BrowArc',delta)
# Shade a few narrow brow fibres along the ribbon. Keep its original edge mask at zero.
for side in 'LR':
    ob=obj['Brow.'+side]
    p=cage(ob).reshape(-1,12,3)
    x=np.abs(p[:,:,0])
    z=p[:,:,2]-p[:,:,2].mean(1,keepdims=True)
    phase=6.7*x+z*(1.56+5.2*ramp(x,22,72))+.094*z*z+1.5*np.sin(x*1.2)+.8*np.sin(x*2.3+z*.75)
    attr=ob.data.attributes.new('Brow strand direction','FLOAT','POINT')
    attr.data.foreach_set('value',phase.astype('f').ravel())
nt=obj['Brow.L'].data.materials[0].node_tree
nodes=nt.nodes
def node(typ,x,y):
    n=nodes.new(typ)
    n.location=(x,y)
    return n
strand=node('ShaderNodeAttribute',-1170,-480)
strand.attribute_name='Brow strand direction'
wave=node('ShaderNodeMath',-940,-480)
wave.operation='SINE'
nt.links.new(strand.outputs['Fac'],wave.inputs[0])
tint=node('ShaderNodeMath',-720,-480)
tint.operation='MULTIPLY_ADD'
tint.inputs[1].default_value=.145
tint.inputs[2].default_value=.86
nt.links.new(wave.outputs[0],tint.inputs[0])
mix=node('ShaderNodeMixRGB',-450,-410)
mix.blend_type='MULTIPLY'
drive(mix.inputs[0].driver_add('default_value'),'BrowArc')
nt.links.new(nodes['Color Attribute'].outputs['Alpha'],mix.inputs[1])
nt.links.new(tint.outputs[0],mix.inputs[2])
nt.links.new(mix.outputs[0],nodes['Principled BSDF'].inputs['Alpha'])
bpy.context.view_layer.update()
__result__=dict(changed=len(set(added)),controls={k:head[k] for k in settings})

