"""Soften the outer lid sweep and liner on the neutral rig, with independent iris curvature."""
import bpy
import numpy as np

obj=bpy.data.objects
head,gaze,mouth=obj['Head'],obj['Gaze'],obj['Mouth']
settings={'Contour':float(args.get('amount',.85)),'Cornea':float(args.get('cornea',.75))}
if any(k in gaze for k in settings):raise ValueError('Profile controls already installed')
if any(not 0<=v<=1 for v in settings.values()):raise ValueError('Expected 0..1')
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
    ks=ob.data.shape_keys.key_blocks
    p=get(ks[0].data).astype(float)
    for k in list(ks)[1:]:
        if k.value and not k.mute:
            if k.vertex_group:raise ValueError('Masked input needs a fresh evaluation')
            p+=(get(k.data)-get(k.relative_key.data))*k.value
    return p*scale+[0.,303.5,394.5]
def contour(p,sign):
    x,d,h=p.T
    x=x*sign
    # Carry the lateral canthus down with its surrounding skin. Ease the lower lid
    # closer to horizontal under the iris before it starts turning up.
    w=ramp(x,55,78)*ramp(x,102,83)*ramp(d,162,133)*ramp(h,362,383)*ramp(h,428,407)
    lower=ramp(x,26,43)*ramp(h,389,402)*ramp(h,422,405)*ramp(d,143,119)
    down=3.2*w-.64*np.exp(-((x-51)/9.5)**2)*lower
    depth=.017*(2*(h-394.5)+down)*down*ramp(d,128,113)-.45*w
    return np.stack([x*0,depth,down],axis=1)
def liner(ob,sign):
    p=cage(ob).reshape(-1,12,3)
    q=p.mean(1)
    x,d,h=q.T
    x=x*sign
    # Slide the tail along the original arc, retaining a fine lifted tip.
    u=x-4.5*ramp(x,75,89)
    end=np.stack([sign*u,np.interp(u,x,d),np.interp(u,x,h)-.40*ramp(x,80,89)],axis=1)
    delta=(end-q+contour(end,sign))[:,None,:]-(p-q[:,None,:])*(.19*ramp(x,66,84))[:,None,None]
    return delta.reshape(-1,3)
def cornea(ob):
    p=get(ob.data.vertices)*scale+[0.,303.5,394.5]
    r2=np.sum(((p[:,[0,2]]-p[:96,[0,2]].mean(0))/13.2)**2,axis=1)
    delta=np.zeros_like(p)
    delta[:,1]=-1.6*np.maximum(1-r2,0)**1.45
    return delta
def contact(ob):
    # Extend just the skin-facing half of the liner at the last part of closure.
    a=cage(ob).reshape(-1,12,3)
    dr=a[:,:,1]-a[:,:,1].mean(1,keepdims=True)
    delta=np.zeros_like(a)
    delta[:,:,1]=.94*np.exp(-((np.abs(a[:,:,0])-65)/9)**4)*np.clip(dr,0,1)
    return delta.reshape(-1,3)
def install(ob,side,delta,control):
    if ob.data.shape_keys is None:ob.shape_key_add(name='Basis',from_mix=False)
    base=ob.data.shape_keys.reference_key
    k=ob.shape_key_add(name=control+'.'+side,from_mix=False)
    k.relative_key=base
    k.data.foreach_set('co',(get(base.data)+delta/scale).astype('f').ravel())
    driver=k.driver_add('value').driver
    for key,attr in [('amount','Contour' if control=='Contact' else control),('bl','Blink'),('eye','Blink.'+side)]:
        v=driver.variables.new()
        v.name=key
        v.type='SINGLE_PROP'
        v.targets[0].id=gaze
        v.targets[0].data_path='["'+attr+'"]'
    driver.expression='amount*max(bl,eye)**6' if control=='Contact' else 'amount*(1-max(bl,eye))'
    return k.name
neutral=cage(head)
plans=[]
for sign,side in ((1,'L'),(-1,'R')):
    rim=obj['Upper rim.'+side]
    iris=obj['Iris.'+side]
    plans.extend([(head,side,contour(neutral,sign),'Contour'),
                  (rim,side,liner(rim,sign),'Contour'),
                  (rim,side,contact(rim),'Contact'),
                  (iris,side,cornea(iris),'Cornea')])
    for part in ['upper','lower']:
        lash=obj['Lashes '+part+'.'+side]
        roots=cage(lash).reshape(-1,7,6,3)[:,0].mean(1)
        plans.append((lash,side,np.repeat(contour(roots,sign),42,axis=0),'Contour'))
for key,value in settings.items():
    gaze[key]=value
    desc='眼尾与下睑弧度，闭眼末段补足眼线内缘' if key=='Contour' else '虹膜前表面的弧度，闭眼时退出'
    gaze.id_properties_ui(key).update(min=0.,max=1.,default=value,description=desc+'，0 恢复原形。')
added=[(ob.name,install(ob,side,delta,c)) for ob,side,delta,c in plans]
bpy.context.view_layer.update()
__result__=dict(added=added,controls=settings)

