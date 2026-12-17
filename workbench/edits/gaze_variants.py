"""Three cumulative gaze studies on the current control rig. All controls at zero restore the input."""
import bpy
import numpy as np

obj=bpy.data.objects
head,gaze=obj['Head'],obj['Gaze']
controls={'IrisFit':1.,'LidEase':1.,'BrowFocus':1.}
if any(key in head for key in controls):raise ValueError('Study already installed')
for owner,props in [(gaze,['Yaw','Pitch','Blink','Blink.L','Blink.R']),(obj['Mouth'],['Smile','Open','Seal'])]:
    if any(owner[p]!=0 for p in props):raise ValueError('Start in neutral pose')
scale=np.array([1430.,1430.,-1430.])

def get(data):
    p=np.empty((len(data),3),'f')
    data.foreach_get('co',p.ravel())
    return p

def cage(ob):
    ks=ob.data.shape_keys.key_blocks
    p=get(ks[0].data).astype(float)
    for k in list(ks)[1:]:
        if k.value and not k.mute:
            if k.vertex_group:raise ValueError('Masked input')
            p+=k.value*(get(k.data)-get(k.relative_key.data))
    return p*scale+[0.,303.5,394.5]

def ramp(x,a,b):
    p=np.clip((x-a)/(b-a),0,1)
    return p*p*(3-2*p)

def bell(x,c,r):
    return np.exp(-((x-c)/r)**2)

def add(ob,control,delta,formula='strength',suffix=''):
    base=ob.data.shape_keys.reference_key
    key=ob.shape_key_add(name='Look / '+control+'.'+side+suffix,from_mix=False)
    key.relative_key=base
    key.data.foreach_set('co',(get(base.data)+delta.reshape(-1,3)/scale).astype('f').ravel())
    d=key.driver_add('value').driver
    for name,owner,prop in [('strength',head,control),('blink',gaze,'Blink'),('single',gaze,'Blink.'+side),('fit',head,'IrisFit')]:
        if name not in formula:continue
        v=d.variables.new()
        v.name=name
        v.type='SINGLE_PROP'
        v.targets[0].id=owner
        v.targets[0].data_path='["'+prop+'"]'
    d.expression=formula

def surface(x,h):
    return 134.3-26.3*np.sqrt(1-((x-50)/30.5)**2-((h-394.5)/26.)**2)

def iris(ob,sign):
    # 8 rings, 96 directions. Preserve each vertex's depth above the ellipsoid
    # and the existing colour bands. Match both endpoints of the blink.
    basis=get(ob.data.shape_keys.reference_key.data).astype(float)*scale+[0.,303.5,394.5]
    if basis.shape!=(768,3):raise ValueError('Iris layout')
    u=basis[:,0]-sign*51.45
    v=basis[:,2]-392.35
    r=np.hypot(u,v)
    radii=np.repeat([.01,4.18,4.45,4.81,7.13,10.85,12.14,12.95],96)
    x=52.02+sign*u/r*radii
    x+=.85*ramp(x,53,65)
    h=392.35+v/r*radii*1.025
    for rest,suffix,blend in [(cage(ob),'','(1-max(blink,single))'),(basis,' closed','max(blink,single)')]:
        old,d,z=rest.T
        delta=np.stack([sign*x-old,surface(x,h)-surface(sign*old,z),h-z],axis=1)
        # Preserve the profile's visible blue arc without widening the inner edge.
        if not suffix:delta[:,1]-=1.15*np.maximum(0,1-(radii/12.95)**2)**1.45
        add(ob,'IrisFit',delta,'strength*'+blend,suffix)
    # Small convergence and upward attention, without changing the animation pivots.
    xx=x-.39+sign*.24
    hh=h-.36
    aim=np.stack([sign*(xx-x),surface(xx,hh)-surface(x,h),hh-h],axis=1)
    add(ob,'BrowFocus',aim,'strength*fit*(1-max(blink,single))')

def ease(p,sign):
    x,d,h=p.T
    x=x*sign
    mask=ramp(x,23,40)*ramp(x,90,75)*ramp(d,153,126)*ramp(h,356,381)*ramp(h,399,390)
    dh=mask*(1.28*bell(x,51,19)+1.24*bell(x,69,11)-.25*bell(x,33,6))
    dd=.018*dh*(2*(h-394.5)+dh)*ramp(d,137,113)
    return np.stack([x*0,dd,dh],axis=1)

def brow(ob,sign):
    p=cage(ob).reshape(-1,12,3)
    x,d,h=p.mean(1).T
    a=x*sign
    dh=2.2*bell(a,32,21)-1.06*bell(a,68,17)-.60*sign*bell(a,57,23)
    # Move each cross-section together along the surface rather than floating the brow.
    shift=np.zeros_like(p)
    for j,(xx,hh) in enumerate(zip(x,h)):
        def depth(y):
            ok,pos,_,_=head.ray_cast((xx/1430.,-.30,(394.5-y)/1430.),(0,1,0))
            if not ok:raise ValueError('Missing brow contact')
            return pos.y*1430.
        shift[j,:,1]=depth(hh+dh[j])-depth(hh)
        shift[j,:,2]=dh[j]
    return shift

for key,desc in zip(controls,['A · 瞳孔和虹膜','B · 放松上眼睑','C · 眉形与视线']):
    val=float(args.get(key,controls[key]))
    if not 0<=val<=1:raise ValueError(key)
    head[key]=val
    head.id_properties_ui(key).update(min=0.,max=1.,default=val,description=desc)
skin=cage(head)
for side,sign in [('L',1),('R',-1)]:
    iris(obj['Iris.'+side],sign)
    weight='strength*(1-max(blink,single))**2'
    add(head,'LidEase',ease(skin,sign),weight)
    rim,lashes=obj['Upper rim.'+side],obj['Lashes upper.'+side]
    add(rim,'LidEase',np.repeat(ease(cage(rim).reshape(-1,12,3).mean(1),sign),12,axis=0),weight)
    roots=cage(lashes).reshape(-1,7,6,3)[:,0].mean(1)
    add(lashes,'LidEase',np.repeat(ease(roots,sign),42,axis=0),weight)
    brow_ob=obj['Brow.'+side]
    add(brow_ob,'BrowFocus',brow(brow_ob,sign))
bpy.context.view_layer.update()
__result__={k:head[k] for k in controls}
