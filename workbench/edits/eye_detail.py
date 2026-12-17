"""Periocular relief and tint on the neutral gaze study; all edits remain independently adjustable."""
import bpy
import numpy as np

obj=bpy.data.objects
head,gaze=obj['Head'],obj['Gaze']
settings={'UpperFold':.93,'LowerLid':.9,'SocketDepth':.9,'BrowWeight':.95,'LashDetail':.9,'EyeMakeup':.84,'Canthi':.96,'LashWing':.9}
if any(k in head for k in settings) or head.get('LidEase')!=1:raise ValueError('Start from the C study')
if any(gaze[k] for k in ('Blink','Blink.L','Blink.R','Pitch','Yaw')):raise ValueError('Reset gaze')
scale=np.array([1430.,1430.,-1430.])
def get(items,name='co',width=3):
    a=np.empty((len(items),width),'f')
    items.foreach_get(name,a.ravel())
    return a

def cage(ob):
    keys=ob.data.shape_keys.key_blocks
    p=get(keys[0].data).astype(float)
    for k in list(keys)[1:]:
        if k.value and not k.mute:
            if k.vertex_group:raise ValueError('Unexpected mask')
            p+=k.value*(get(k.data)-get(k.relative_key.data))
    return p*scale+[0,303.5,394.5]

def ramp(x,a,b):
    t=np.clip((x-a)/(b-a),0,1)
    return t*t*(3-2*t)
def g(x,w):return np.exp(-(x/w)**2)

def drive(f,control,formula='amount'):
    dr=f.driver
    for key,owner,prop in [('amount',head,control),('both',gaze,'Blink'),('one',gaze,'Blink.'+side)]:
        if key not in formula:continue
        v=dr.variables.new()
        v.name=key
        v.type='SINGLE_PROP'
        v.targets[0].id=owner
        v.targets[0].data_path='["'+prop+'"]'
    dr.expression=formula

def add(ob,control,delta,expr='amount'):
    base=ob.data.shape_keys.reference_key
    key=ob.shape_key_add(name='Lids / '+control+'.'+side,from_mix=False)
    key.relative_key=base
    key.data.foreach_set('co',(get(base.data)+delta.reshape(-1,3)/scale).astype('f').ravel())
    drive(key.driver_add('value'),control,expr)

def brow_fit(ob,sign):
    q=cage(ob).reshape(-1,12,3)
    center=q.mean(1)
    x=sign*center[:,0]
    # Keep the broad medial body, extend the outer third before tapering.
    xx=x+6.9*ramp(x,56,88)-1.75*ramp(x,35,18)
    yy=center[:,2]+.96*g(x-49,15)-.12*g(x-69,9)-.28*ramp(x,70,88)
    thickness=1.18+.23*g(x-56,30)+.29*ramp(x,66,86)
    moved=q.copy()
    moved[:,:,0]=sign*xx[:,None]
    moved[:,:,2]=yy[:,None]+(q[:,:,2]-center[:,None,2])*thickness[:,None]
    def surface(a,h):
        ok,hit,_,_=head.ray_cast((a/1430.,-.30,(394.5-h)/1430.),(0,1,0))
        if not ok:raise ValueError('Brow exceeds skin')
        return hit.y*1430.+303.5
    for i,ring in enumerate(moved):
        for j,p in enumerate(ring):
            p[1]=surface(p[0],p[2])-.29+.95*(q[i,j,1]-surface(q[i,j,0],q[i,j,2])+.29)
    # Feather the thin ends and lessen the old stripe pattern without erasing the body.
    colors=ob.data.color_attributes
    fill=get(colors['Brow edge'].data,'color',4).reshape(len(q),12,4)
    t=np.arange(len(q))[:,None]
    flow=.022*np.sin(2.41*t+.89*np.arange(12))+.015*np.cos(1.21*t)
    fill[:,:,3]=np.clip(fill[:,:,3]*(1.13+flow-.14*g(x[:,None]-24,10)),0,1)
    color=colors.new(name='Brow powder',type='FLOAT_COLOR',domain='POINT')
    color.data.foreach_set('color',fill.ravel())
    return moved-q

def fringe(ob,upper):
    q=cage(ob).reshape(-1,7,6,3)
    count=27 if upper else 20
    # Keep every root and all 42 lower liner segments. Only shape the free end.
    delta=np.zeros_like(q)
    for i in range(count):
        c=q[i].mean(1)
        u=i/(count-1)
        f=np.linspace(0,1,7)
        if upper:
            w=ramp(f,.08,.38)*(.17+.14*np.sin(1.62*i)**2)
            delta[i]=(q[i]-c[:,None,:])*w[:,None,None]
        else:
            w=ramp(f,.33,.59)
            width=(1.04+.60*np.cos(1.88*i)**2)*w
            delta[i]=(q[i]-c[:,None,:])*width[:,None,None]
            length=(.09+.13*g(u-.6,.33)+.08*np.cos(2.89*i))*w
            delta[i]+=((c-c[0])*length[:,None])[:,None,:]
    return delta

def canthi(q,sign):
    # Compress the two short round ends of the opening along the lid tangent.
    # Correct the depth for movement across the ellipsoid at each end.
    xx,d,h=q.T
    x=xx*sign
    inner=ramp(d,138,121)*ramp(x,19,26)*ramp(x,41,36)*g(h-401,9.3)
    outer=ramp(d,154,136)*ramp(x,67,73)*ramp(x,90,84)*g(h-394,10.)
    u=inner*g(x-29.05,3.2)
    v=outer*g(x-79.8,3.6)
    dx=-1.04*u+.26*v
    dh=3.10*inner*g(x-28.65,4.8)-.82*u*(h-400.9)-1.74*outer*g(x-80,4.6)-.80*v*(h-394)
    # Ease the two changes of curvature on the way from each corner to the iris.
    upper=.58*g(x-34.1,3.8)+.21*g(x-41,3.2)-.35*g(x-72,3.8)+.235*g(x-76,2.65)
    lower=-.51*g(x-33.25,4.15)-.43*g(x-64.4,6.2)-.64*g(x-72.8,4.1)
    band=ramp(x,26,31)*ramp(x,81,77)*ramp(d,145,125)
    dh+=band*(upper*g(h-392,8.3)*ramp(h,403,397)+lower*g(h-403,7.7)*ramp(h,392,399))
    dd=(-1.10*dx+.32*dh)*ramp(x,42,36)+(2.32*dx+.04*dh)*ramp(x,66,74)
    return np.stack([sign*dx,dd,dh],axis=1)

def corners(sign):
    fade='amount*(1-max(both,one))**1.7'
    add(head,'Canthi',canthi(p,sign),fade)
    liner=obj['Upper rim.'+side]
    line=cage(liner).reshape(-1,12,3).mean(1)
    offset=canthi(line,sign)
    x=sign*line[:,0]
    # The liner tip should touch the upper bank of the tear duct.
    offset[:,2]-=1.36*ramp(x,32,26)
    offset[:,1]+=1.38*ramp(x,35,28)
    offset[:,2]+=.62*g(x-37.5,4.3)-.22*g(x-44,4.4)
    offset[:,1]+=.42*g(x-37.5,4.5)
    add(liner,'Canthi',np.repeat(offset,12,axis=0),fade)
    top=obj['Lashes upper.'+side]
    q=cage(top).reshape(-1,7,6,3)
    root=q[:,0].mean(1)
    lift=canthi(root,sign)
    lift[:,2]+=.62*g(sign*root[:,0]-37.5,4.3)-.22*g(sign*root[:,0]-44,4.4)
    lift[:,1]+=.42*g(sign*root[:,0]-37.5,4.5)
    add(top,'Canthi',np.repeat(lift,42,axis=0),fade)
    bottom=obj['Lashes lower.'+side]
    # Shift the lower lash roots and the segmented waterline with one continuous
    # curve. Blend the free tips back to their root offset to preserve their curl.
    base=cage(bottom).reshape(-1,7,6,3)
    t=sign*base[:,:,:,0]
    def margin(x):
        return -.13*g(x-64,4.6)-.98*g(x-73,3.9)-3.69*g(x-79.8,3.95)
    lower=np.zeros_like(base)
    lower[:,:,:,2]=margin(t)
    tips=ramp(np.linspace(0,1,7),.05,.42)[None,:,None]
    lower[:20,:,:,2]+=tips*(margin(t[:20,:1].mean(2,keepdims=True))-margin(t[:20]))
    strips=base[20:]
    taper=.17*ramp(t[20:],73,79)
    lower[20:]-=(strips-strips.mean(2,keepdims=True))*taper[:,:,:,None]
    # Return to the native sliding contact before the liner meets the upper fan.
    add(bottom,'Canthi',lower,'amount*max(0,1-max(both,one)/.6)**1.45')
    # Only the free length of the last few upper lashes fans past the corner.
    wing=np.zeros_like(q)
    for i,reach in enumerate([.24,.72,.98,1.62,2.32,2.85],21):
        t=np.linspace(0,1,7)
        wing[i]=(t**1.55)[:,None,None]*[sign*reach,-.08*reach,-(.48 if i==25 else .13)*reach]
    add(top,'LashWing',wing,'amount*(1-max(both,one)**2)')

for k,desc in zip(settings,['重睑褶与上睑缘','下眼睑厚度','眉弓下的眼窝','眉身厚度与眉尾','睫毛粗细和下睫毛长度','渐变红妆','内外眼角收尖','上睫毛眼尾延伸']):
    val=float(args.get(k,settings[k]))
    if not 0<=val<=1:raise ValueError(k)
    head[k]=val
    head.id_properties_ui(k).update(min=0.,max=1.,default=val,description=desc)
p=cage(head)
skin=head.data.color_attributes
tint=get(skin['Rose wash'].data,'color',4)
for side,sign in [('L',1),('R',-1)]:
    corners(sign)
    x,d,h=p.T
    x=x*sign
    rim=cage(obj['Upper rim.'+side]).reshape(-1,12,3).mean(1)
    upper=np.interp(x,rim[:,0]*sign,rim[:,2])
    lower=np.interp(x,[26,32,40,49,57,65,70,74,78,81],[403,404.6,405.4,405.6,405.15,404.65,403.25,401.65,398.1,395])
    a=upper-h
    b=h-lower
    depth=np.interp(x,[20,30,40,52,61,67,74,81,92],[126,119,115,115,117,121,128,138,150])
    front=ramp(d,depth+7,depth-2)
    w=front*ramp(x,25,38)*ramp(x,84,72)
    crease=4.15+2.22*g(x-57,19)+.95*ramp(x,56,75)
    fold=w*(1.48*g(a-crease,1.31)-.93*g(a-2.92,1.86)-.35*g(a-crease-2.8,2.3))*ramp(a,.35,2.35)
    low=w*(-1.04*g(b-2.55,1.73)+.46*g(b-5.12,1.76)-.34*g(b-7.45,2.9))*ramp(b,.14,1.6)
    socket=front*ramp(x,18,40)*ramp(x,94,76)*ramp(a,2.9,7.6)*ramp(h,360,375)*g(a-10.5,8.6)*(1.63+.78*g(x-72,13))
    for k,delta,formula in [('UpperFold',fold,'amount*(1-max(both,one))**1.5'),('LowerLid',low,'amount*(1-.82*max(both,one))'),('SocketDepth',socket,'amount*(1-.4*max(both,one))')]:
        add(head,k,np.stack([x*0,delta,x*0],axis=1),formula)
    add(obj['Brow.'+side],'BrowWeight',brow_fit(obj['Brow.'+side],sign))
    for part in ['upper','lower']:
        lashes=obj['Lashes '+part+'.'+side]
        add(lashes,'LashDetail',fringe(lashes,part=='upper'),'amount*(1-max(both,one)**4)')
    makeup=front*ramp(x,19,32)*ramp(x,96,80)
    def glaze(amount,color):
        t=(amount*makeup)[:,None]
        tint[:,:3]+=t*(np.array(color)-tint[:,:3])
    glaze(.32*g(a-4.4,8.5)*ramp(x,31,70),(.47,.075,.091))
    glaze(.50*g(x-76,12.4)*g(h-389,9.35),(.38,.039,.051))
    glaze(.37*g(a-1.05,2.85)*ramp(x,28,64),(.27,.027,.028))
    glaze(.45*g(a-crease,1.08)*ramp(x,29,52)*ramp(x,85,74),(.24,.042,.039))
    edge=ramp(x,26,37)*ramp(x,82,73)
    glaze(.32*g(b-3.3,5.3)*edge,(.68,.148,.166))
    glaze(.61*g(b-.65,1.46)*edge,(.55,.059,.053))
    glaze(.19*g(b-2.66,1.16)*edge,(.96,.44,.38))
    glaze(.17*g(x-30,4.85)*g(h-402,3.15),(.58,.11,.095))

attr=skin.new(name='Eye makeup',type='FLOAT_COLOR',domain='POINT')
attr.data.foreach_set('color',tint.ravel())
def mix(ob,socket,control,src,mix_mode,weight):
    tree=ob.data.materials[0].node_tree
    dest=tree.nodes['Principled BSDF'].inputs[socket]
    old=dest.links[0].from_socket
    blend=tree.nodes.new('ShaderNodeMixRGB')
    blend.blend_type=mix_mode
    blend.label=control
    blend.location=(-295,-760)
    tree.links.new(old,blend.inputs[1])
    if isinstance(src,str):
        node=tree.nodes.new('ShaderNodeVertexColor')
        node.layer_name=src
        node.location=(-585,-760)
        tree.links.new(node.outputs['Alpha' if socket=='Alpha' else 'Color'],blend.inputs[2])
    else:blend.inputs[2].default_value=src
    drive(blend.inputs[0].driver_add('default_value'),control,weight)
    tree.links.new(blend.outputs[0],dest)
mix(head,'Base Color','EyeMakeup','Eye makeup','MIX','amount')
mix(obj['Brow.L'],'Alpha','BrowWeight','Brow powder','MIX','amount*.81')
bpy.context.view_layer.update()
__result__={k:head[k] for k in settings}
