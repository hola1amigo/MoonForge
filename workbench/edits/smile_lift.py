"""Lower-lid support with smile. Run in a neutral copy through the desk's edit action."""
import bpy
import numpy as np

obj=bpy.data.objects
head,gaze,mouth=obj['Head'],obj['Gaze'],obj['Mouth']
control='CheekLift'
if control in mouth:raise ValueError('CheekLift is already installed')
for ob,keys in [(mouth,['Smile','Open','Seal']),(gaze,['Yaw','Pitch','Blink','Blink.L','Blink.R'])]:
    if any(ob[k]!=0 for k in keys):raise ValueError('Reset to a neutral pose before fitting')
lift=float(args.get('amount',.70))
if not 0<=lift<=1:raise ValueError('Expected 0..1')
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
    ks=ob.data.shape_keys.key_blocks
    p=get(ks[0].data).astype(float)
    for k in list(ks)[1:]:
        if k.value and not k.mute:
            if k.vertex_group:raise ValueError('Masked input needs a fresh evaluation')
            p+=(get(k.data)-get(k.relative_key.data))*k.value
    return p*scale+[0.,303.5,394.5]
def shift(p,sign,lash=False):
    x,d,h=p.T
    x=x*sign
    rim=np.interp(x,[25,30,34,40,46,50,54,58,62,66,70,74,78,85],
                      [402,403,405,405.3,405.6,405.5,405.1,404.4,403.55,402.1,399.86,395.8,393.3,390])
    z=h-rim
    # Keep the canthi seated. Distribute the lift down the cheek, away from the nose.
    edge=ramp(x,28,46)*ramp(x,78,63)
    w=edge*(.83+.22*ramp(x,43,62))
    if lash:
        z=np.zeros_like(z)
    else:
        w*=ramp(z,-5,-.3)*ramp(d,147,119)
    up=2.84*w*np.exp(-(z/13)**2)
    lid=up.copy()
    if not lash:
        pad=ramp(z,0,16)*ramp(z,58,20)*ramp(d,163,124)
        up+=1.80*pad*np.exp(-((x-55)/21)**2)*ramp(x,17,33)
    # Trace the globe at the lid margin. Ease into a shallow fullness below it.
    depth=((h-lid-394.5)**2-(h-394.5)**2)*(.0195+.009*ramp(abs(x-50),10,29))
    depth=depth*ramp(z,13,2)-.49*up*ramp(z,1,10)
    return np.stack([.115*up*sign*ramp(z,0,11),depth,-up],axis=1)
def install(ob,side,delta):
    base=ob.data.shape_keys.reference_key
    k=ob.shape_key_add(name='Smile support.'+side,from_mix=False)
    k.relative_key=base
    k.data.foreach_set('co',(get(base.data)+delta/scale).astype('f').ravel())
    driver=k.driver_add('value').driver
    for key,target,attr in [('sm',mouth,'Smile'),('lift',mouth,control),('bl',gaze,'Blink'),('eye',gaze,'Blink.'+side)]:
        v=driver.variables.new()
        v.name=key
        v.type='SINGLE_PROP'
        v.targets[0].id=target
        v.targets[0].data_path='["'+attr+'"]'
    driver.expression='sm*lift*(1-max(bl,eye))'
    return k.name
neutral=cage(head)
plans=[]
for sign,side in ((1,'L'),(-1,'R')):
    lash=obj['Lashes lower.'+side]
    p=cage(lash).reshape(-1,7,6,3)
    roots=p[:,0].mean(1)
    plans.extend([(head,side,shift(neutral,sign)),
                  (lash,side,np.repeat(shift(roots,sign,True),42,axis=0))])
mouth[control]=lift
mouth.id_properties_ui(control).update(min=0.,max=1.,default=lift,description='随微笑抬起下眼睑和脸颊。0 恢复原有表情，闭眼自动退出。')
added=[(ob.name,install(ob,side,delta)) for ob,side,delta in plans]
bpy.context.view_layer.update()
__result__=dict(added=added,amount=lift)
