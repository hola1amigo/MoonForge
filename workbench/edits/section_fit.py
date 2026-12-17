"""Small additive changes fitted against the registered plates and local sections."""
import bpy
import numpy as np
obj=bpy.data.objects
head,gaze,mouth=obj['Head'],obj['Gaze'],obj['Mouth']
settings={'JawReturn':.82,'AlaBlend':.90,'LipArc':.91,'LipFullness':.90,'OuterLid':.85,'IrisArc':.84}
if any(k in head for k in settings):raise ValueError('Section corrections already present')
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

def drive(f,control,side):
    dr=f.driver
    fields=[('strength',head,control)]
    if side:fields.extend([('blink',gaze,'Blink'),('single',gaze,'Blink.'+side)])
    if control in ('LipArc','LipFullness'):fields.extend([('seal',mouth,'Seal'),('smile',mouth,'Smile'),('opening',mouth,'Open')])
    for key,ob,prop in fields:
        v=dr.variables.new()
        v.name=key
        v.type='SINGLE_PROP'
        v.targets[0].id=ob
        v.targets[0].data_path='["'+prop+'"]'
    dr.expression='strength'+('*(1-max(blink,single))' if side else '')
    # Ease into the existing contact and articulation shapes at full expression.
    if control in ('LipArc','LipFullness'):dr.expression+='*(1-max(seal,smile,opening))'
def add(ob,control,delta,side=None):
    if np.max(abs(delta))<.0001:return
    if ob.data.shape_keys is None:ob.shape_key_add(name='Basis',from_mix=False)
    base=ob.data.shape_keys.reference_key
    name='Study / '+control+('.'+side if side else '')
    key=ob.shape_key_add(name=name,from_mix=False)
    key.relative_key=base
    key.data.foreach_set('co',(get(base.data)+delta/scale).astype('f').ravel())
    drive(key.driver_add('value'),control,side)
    added.append(ob.name)
def bell(t,c,w):
    return np.exp(-((t-c)/w)**2)
def offset(x,d,h):
    return np.stack(np.broadcast_arrays(x,d,h),axis=1)

added=[]
for k,desc in zip(settings,['耳下的下颌转折','鼻翼外缘与面颊过渡','下唇与嘴角','上下唇的厚度与外弧','外眼角和睑缘','虹膜外弧']):
    val=float(args.get(k,settings[k]))
    if not 0<=val<=1:raise ValueError(k)
    head[k]=val
    head.id_properties_ui(k).update(min=0.,max=1.,default=val,description=desc+'。0 恢复输入轮廓。')
p=cage(head)
sx,d,h=p.T
x=np.abs(sx)
sign=np.sign(sx)

# Run the angle of the jaw into the region just below the ear. Feather the
# underside separately so the chin pad and the front of the throat stay still.
u=d-150
z=h-(520-.37*u-.0033*u*u)
w=ramp(d,136,181)*ramp(d,249,216)*ramp(x,13,39)*ramp(x,97,76)*ramp(h,445,470)*ramp(h,552,529)
w*=.70+.32*ramp(d,186,224)
roll=3.15*bell(z,-5,15)-3.45*bell(z,12,17)
add(head,'JawReturn',offset(sign*w*roll,w*3.1*bell(z,12,20),w*1.9*bell(z,-4,15)))

# Open up the tight return at the root of the ala. The rim of the nostril
# and the central bridge stay outside the relaxation mask.
w=ramp(x,10,16)*ramp(x,38,24)*ramp(d,79,89)*ramp(d,109,96)*ramp(h,415,436)*ramp(h,460,451)
edges=np.empty((len(head.data.edges),2),'i')
head.data.edges.foreach_get('vertices',edges.ravel())
i,j=np.concatenate([edges,edges[:,::-1]]).T
n=np.bincount(i)
q=p.copy()
for _ in range(12):
    mean=np.array([np.bincount(i,a[j])/n for a in q.T]).T
    q+=.51*w[:,None]*(mean-q)
sweep=ramp(d,79,95)*bell(x,18,9.8)
a=q-p+offset(sign*w*(3.85*sweep-.13*bell(d,85,4)), -w*(1.63*bell(d,92,6)*bell(x,18,9)+.83*bell(x,26,10)),0)
q=p+a
# Smooth the newly exposed inflection as well as the original crease.
for _ in range(24):
    mean=np.array([np.bincount(i,a[j])/n for a in q.T]).T
    q+=.48*w[:,None]*(mean-q)
add(head,'AlaBlend',q-p)

# Keep the lip opening, soften the sharp lower projection and let the
# commissure turn further into the cheek. Fade out during articulation.
w=ramp(h,458,470)*ramp(h,512,501)*ramp(d,132,111)*ramp(x,54,31)
corner=bell(x,27,14)*bell(h,484,12)
low=ramp(h,481,489)*ramp(h,505,497)*ramp(x,24,8)
upper=bell(h,477,5.5)*ramp(x,20,7)
seam=(485-h)*.26*bell(h,485,5.8)*ramp(d,105,94)*ramp(x,21,10)
# Small offset between the central upper lip and the lateral lower rim in profile.
seam+=(.86*bell(x,0,10)-.82*bell(x,14,8)+.79*bell(x,0,9)*ramp(h,485.6,483.4))*bell(h,485,6)*ramp(d,103,94)
add(head,'LipArc',offset(w*sign*1.26*corner,w*(3.75*low+.75*upper+4.85*corner),
    w*(.59*corner-.40*low+.14*upper+seam)))

# Roll out the vermilion in two lobes, keeping the contact line and corners.
# The upper peak sits a little off-centre. The lower pad is broader.
body=ramp(x,28,11)*ramp(d,111,97)*ramp(h,456,467)*ramp(h,515,504)
above=bell(h,478.2,7.9)*ramp(h,485,481)
below=bell(h,491.7,8.6)*ramp(h,484,490)
volume=above*(.97+1.70*bell(x,13,8))+below*(1.88+1.67*bell(x,13,8))
height=-2.36*bell(h,474,8.8)*ramp(h,484,478)+3.40*bell(h,496,10)*ramp(h,485,492)*bell(x,0,23)
add(head,'LipFullness',offset(.033*sx*body*(above+below),-body*volume,body*height))

def lid(q,s):
    x,d,h=q.T
    x=x*s
    w=ramp(x,44,77)*ramp(x,103,84)*ramp(d,164,138)*ramp(h,361,382)*ramp(h,429,405)
    arc=bell(h,394,16)
    drop=w*(1.55*bell(h,395,9)+.55*bell(h,403,10)-.28*bell(h,385,6))
    return offset(s*w*1.55*arc,w*(2.35+4.1*ramp(x,73,85))*arc,drop)

def iris_shift(ob,s):
    x,d,h=cage(ob).T
    x=x*s
    # Fit the new lateral extent to the same ellipsoid. Preserve the
    # central sightline, increasing the visible arc towards the outer rim.
    xx=x+2.64*ramp(x,52,67)
    def globe(a):return 26.3*np.sqrt(1-((a-50)/30.5)**2-((h-394.5)/26.)**2)
    return offset(s*(xx-x),globe(x)-globe(xx),0)

for side,s in [('L',1),('R',-1)]:
    add(head,'OuterLid',lid(p,s),side)
    for part in ['Upper rim','Lashes upper','Lashes lower']:
        ob=obj[part+'.'+side]
        q=cage(ob)
        if part=='Upper rim':
            delta=np.repeat(lid(q.reshape(-1,12,3).mean(1),s),12,axis=0)
        elif part=='Lashes upper':
            delta=np.repeat(lid(q.reshape(-1,7,6,3)[:,0].mean(1),s),42,axis=0)
        else:
            delta=lid(q,s)
            delta[:,0]+=s*.58*ramp(s*q[:,0],56,72)
        add(ob,'OuterLid',delta,side)
    iris=obj['Iris.'+side]
    add(iris,'IrisArc',iris_shift(iris,s),side)
bpy.context.view_layer.update()
__result__=dict(changed=len(set(added)),controls={k:head[k] for k in settings})

