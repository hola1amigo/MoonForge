"""A tapered lash fan with blink-aware rotations and a closer medial rim."""
import bpy
import numpy as np
from mathutils import Vector

objects=bpy.data.objects
head=objects['Head']
gaze=objects['Gaze']
controls={'LashFan':.95,'LowerFan':.92,'LidLine':.88}
if any(k in head for k in controls):raise ValueError('Eye study already installed')
for ob,keys in [(objects['Mouth'],['Smile','Open','Seal']),(gaze,['Yaw','Pitch','Blink','Blink.L','Blink.R'])]:
    if any(ob[k]!=0 for k in keys):raise ValueError('Reset to neutral before fitting')
scale=np.array([1430.,1430.,-1430.])

def get(data):
    p=np.empty((len(data),3),'f')
    data.foreach_get('co',p.ravel())
    return p

def cage(ob):
    keys=ob.data.shape_keys.key_blocks
    p=get(keys[0].data).astype(float)
    for k in list(keys)[1:]:
        if k.value and not k.mute:
            if k.vertex_group:raise ValueError('Masked shape')
            p+=k.value*(get(k.data)-get(k.relative_key.data))
    return p*scale+[0.,303.5,394.5]

def ramp(x,a,b):
    t=np.clip((x-a)/(b-a),0,1)
    return t*t*(3-2*t)

def bell(x,a,w):
    return np.exp(-((x-a)/w)**2)

def add(ob,name,delta,formula='1',suffix=''):
    keys=ob.data.shape_keys
    k=ob.shape_key_add(name='Fan / '+name+'.'+side+suffix,from_mix=False)
    k.relative_key=keys.reference_key
    k.data.foreach_set('co',(get(k.relative_key.data)+delta.reshape(-1,3)/scale).astype('f').ravel())
    drv=k.driver_add('value').driver
    for variable,owner,prop in [('amount',head,name),('both',gaze,'Blink'),('single',gaze,'Blink.'+side)]:
        v=drv.variables.new()
        v.name=variable
        v.type='SINGLE_PROP'
        v.targets[0].id=owner
        v.targets[0].data_path='["'+prop+'"]'
    drv.expression='amount*('+formula.replace('BL','max(both,single)')+')'

def rim_fit(p,sign):
    q=p.reshape(-1,12,3)
    centre=q.mean(1)
    x=sign*centre[:,0]
    radii=q-centre[:,None,:]
    delta=-radii*(.12*bell(x,69,16)+.20*ramp(x,38,26))[:,None,None]
    for i,r in enumerate(centre):
        if x[i]>43:break
        point=head.closest_point_on_mesh(tuple((r-[0,303.5,394.5])/scale))
        if not point[0]:raise ValueError('Missing inner lid')
        diff=point[1][:]*scale+[0,303.5,394.5]-r
        # Keep the ordered lateral coordinates. Adjacent rings can project onto
        # the same skin point along the tear duct and must not fold back.
        diff[0]=0.
        delta[i]+=1.04*ramp(x[i],44,33)*diff
        delta[i,:,0]-=sign*1.58*ramp(x[i],37,29)
        delta[i,:,1]+=.89*ramp(x[i],38,28)+2.15*ramp(x[i],31.5,27)
        delta[i]-=radii[i]*(.32*ramp(x[i],37,27))
    shift=delta.mean(1,keepdims=True)
    delta-=shift
    for _ in range(5):
        shift[1:-1]=.25*(shift[:-2]+2*shift[1:-1]+shift[2:])
    return delta+shift

def turn(delta,theta):
    out=delta.copy()
    c,s=np.cos(theta)[:,None,None],np.sin(theta)[:,None,None]
    out[:,:,:,1]=c*delta[:,:,:,1]+s*delta[:,:,:,2]
    out[:,:,:,2]=c*delta[:,:,:,2]-s*delta[:,:,:,1]
    return out

def upper(p,sign):
    q=p.reshape(27,7,6,3)
    center=q.mean(2)
    root=center[:,0]
    xx=sign*root[:,0]
    t=np.linspace(0,1,7)[:,None]
    # Group neighbouring strands by length, then let the tips fan laterally.
    lengths=[.45,.54,.66,.52,.75,.87,.62,.79,1,.76,.72,1.08,.84,.68,1,.87,.73,1.07,.85,.78,1.08,.77,.91,1.03,.82,.96,.66]
    out=q.copy()
    # Aim adjacent tips toward a common arc while keeping the roots in place.
    clump=[.2,-.32,.38,-.53,.45,.03,-.61,.76,.12,-.85,.47,-.25,.75,-.11,-.69,.54,-.47,.55,.02,-.86,.57,-.55,.72,-.12,-.67,.45,-.26]
    for i,length in enumerate(lengths):
        u=i/26.
        tip=np.array([sign*((-.88+7.85*u**1.25)*length+clump[i]),
                      (-7.35-2.66*np.sin(np.pi*u)-1.06*bell(u,.36,.19))*length,(-5.35-1.67*np.sin(np.pi*u)+.72*u)*length])
        arc=np.array([sign*(.36-1.09*u-.14*clump[i]),-1.66+.30*np.sin(i*1.65),1.04+.27*np.sin(i*3.4)])*length
        new=root[i]+t*tip+4*t*(1-t)*arc
        # Rotate each tapered cross-section into its new tangent frame.
        tangent=np.gradient(new,axis=0)
        old=np.gradient(center[i],axis=0)
        for j in range(7):
            rot=Vector(old[j]).rotation_difference(Vector(tangent[j])).to_matrix()
            thick=(.56+.48*length)*(.97+.03*u)*(1-.19*j/6+.075*np.sin(j*np.pi/6))
            out[i,j]=new[j]+(q[i,j]-center[i,j])@np.asarray(rot).T*thick
    delta=out-q
    # Match the existing blink arc at open, halfway and closed.
    angle=ramp(xx,89,77)*(1.43+.1*ramp(xx,43,67))
    end=turn(delta,angle)
    arc_delta=turn(delta,.5*angle)-.5*(delta+end)
    # As the lids meet, the upper fan sweeps in front of the lower tips.
    # The root stays pinned. Linear end weight minus BL*(1-BL) gives BL².
    clearance=np.zeros_like(end)
    clearance[:,:,:,1]=-3.4*(np.linspace(0,1,7)**.86)[None,:,None]
    return delta,end+clearance,arc_delta-.25*clearance

def lower(p,sign):
    q=p.reshape(62,7,6,3)
    delta=np.zeros_like(q)
    # Keep the liner segments and the first three rings of each lash intact.
    lengths=[.76,1.14,.83,1.08,1.39,.94,1.15,.82,1.46,.96,1.19,1.43,.78,1.12,1.5,.89,1.23,1.39,1.05,.77]
    for i,length in enumerate(lengths):
        u=i/19
        t=np.linspace(0,1,7)[:,None]
        center=q[i].mean(1)
        tip=np.array([sign*(-1.34+4.92*u+.48*np.cos(i*2.7)),-2.61-.84*u,3.24+.72*np.sin(u*np.pi)])*length
        arc=np.array([sign*(.18-.56*u),-.49,-.18])
        target=center[0]+t*tip+4*t*(1-t)*arc
        weight=ramp(t,.35,.85)
        delta[i]=((target-center)*weight)[:,None,:]-(q[i]-center[:,None,:])*weight[:,None,:]*.035
    return delta

for key,description in zip(controls,['上睫毛扇形与卷翘','下睫毛长短与疏密','内眼角贴合与上眼线粗细']):
    val=float(args.get(key,controls[key]))
    if not 0<=val<=1:raise ValueError(key)
    head[key]=val
    head.id_properties_ui(key).update(min=0.,max=1.,default=val,description=description)
for side,sign in [('L',1),('R',-1)]:
    top=objects['Lashes upper.'+side]
    bottom=objects['Lashes lower.'+side]
    rim=objects['Upper rim.'+side]
    a,b,c=upper(cage(top),sign)
    add(top,'LashFan',a,'1-BL')
    add(top,'LashFan',b,'BL',' closed')
    add(top,'LashFan',c,'4*BL*(1-BL)',' arc')
    bottom_points=cage(bottom)
    add(bottom,'LowerFan',lower(bottom_points,sign))
    add(rim,'LidLine',rim_fit(cage(rim),sign),'1-BL')
bpy.context.view_layer.update()
__result__=dict(controls={key:head[key] for key in controls})
