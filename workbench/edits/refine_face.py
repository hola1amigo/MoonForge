"""Local, reversible proportion edits in registered reference coordinates."""
import bpy
import numpy as np

obj=bpy.data.objects
head=obj['Head']
gaze=obj['Gaze']
mouth=obj['Mouth']
scale=np.array([1430.,1430.,-1430.])
if 'BrowBlinkFit' not in head or any(gaze[k] for k in ('Blink','Blink.L','Blink.R','Pitch','Yaw')) or any(mouth[k] for k in ('Open','Smile','Seal')):
    raise ValueError('Start in the rest pose of the brow rig')
stage=args['stage']
result={}

def read(data):
    v=np.empty((len(data),3),'f')
    data.foreach_get('co',v.ravel())
    return v

def cage(ob):
    keys=ob.data.shape_keys.key_blocks
    p=read(keys[0].data).astype(float)
    for k in list(keys)[1:]:
        if k.value and not k.mute:
            if k.vertex_group:raise ValueError('Masked shape')
            p+=k.value*(read(k.data)-read(k.relative_key.data))
    return p*scale+[0.,303.5,394.5]

def ramp(x,a,b):
    t=np.clip((x-a)/(b-a),0.,1.)
    return t*t*(3.-2.*t)

def soft(x,c,r):
    return ramp(abs(x-c),r,0.)

def motion(dx,dd,dh):
    return np.column_stack(np.broadcast_arrays(dx,dd,dh))

def prop(k,value,desc):
    if k in head:raise ValueError('Control already present: '+k)
    amount=float(args.get(k,value))
    if not 0<=amount<=1:raise ValueError(k)
    head[k]=amount
    head.id_properties_ui(k).update(min=0.,max=1.,default=amount,description=desc)
    result[k]=dict(amount=amount,peak_mm=0.)

def add(ob,k,change,side=None,lip=False):
    delta=change.reshape(-1,3)
    peak=float(np.linalg.norm(delta,axis=1).max()/1430*1000)
    if not np.isfinite(delta).all() or peak>2.5:raise ValueError('Check displacement')
    result[k]['peak_mm']=max(peak,result[k]['peak_mm'])
    base=ob.data.shape_keys.reference_key
    key=ob.shape_key_add(name='Form / '+k+('.'+side if side else ''),from_mix=False)
    key.relative_key=base
    key.data.foreach_set('co',(read(base.data)+delta/scale).astype('f').ravel())
    d=key.driver_add('value').driver
    fields=[('a',head,k)]
    expr='a'
    if side:
        fields.extend([('b',gaze,'Blink'),('s',gaze,'Blink.'+side)])
        expr+='*(1-max(b,s))'
    if lip:
        fields.extend([('m',mouth,'Smile'),('o',mouth,'Open'),('c',mouth,'Seal')])
        expr+='*(1-max(m,o,c))**1.4'
    for name,owner,target in fields:
        v=d.variables.new()
        v.name=name
        v.type='SINGLE_PROP'
        v.targets[0].id=owner
        v.targets[0].data_path='["'+target+'"]'
    d.expression=expr

p=cage(head)
sx,d,h=p.T
x=abs(sx)
sign=np.sign(sx)
sides=[('L',1),('R',-1)]
if stage=='brow':
    prop('LidSweep',.86,'上睑弧线向外舒展，闭眼时让位给原有闭合')
    prop('BrowLine',.84,'眉头略低，眉峰顺眉骨外移')
    for side,s in sides:
        u=s*sx
        line=cage(obj['Upper rim.'+side]).reshape(-1,12,3).mean(1)
        y=np.interp(u,s*line[:,0],line[:,2])
        mask=soft(h,y,12.5)*ramp(d,143,125)*ramp(u,30,42)*ramp(u,80,71)
        drop=mask*(1.42*soft(u,48,22)+.41*soft(u,56,18)-.43*soft(u,69,12))
        # Lower the inner shoulder more than the crest. Keep the far corner still.
        add(head,'LidSweep',motion(s*.50*mask*soft(u,55,21),-.27*drop,drop),side)
    path=365.3-.23*(x-49)+.007*(x-52)**2
    band=soft(h,path,14.)*ramp(d,174,142)*ramp(x,6,18)*ramp(x,99,85)
    lift=band*(1.75*soft(x,27,29)+.65*soft(x,48,27)-.80*soft(x,73,18))
    slide=band*1.76*soft(x,66,29)
    depth=.50*slide-.23*band*soft(x,72,25)
    add(head,'BrowLine',motion(sign*slide,depth,lift))
elif stage=='nose':
    prop('NoseBridge',.86,'窄化鼻背两侧，缓和鼻根和鼻背转折')
    prop('WingTaper',.82,'鼻翼贴近中线，保持鼻底和鼻孔下缘')
    prop('TipShape',.76,'鼻尖两侧收束，保持中心投影')
    # Align the mid bridge to the side plate, with no excursion at the tip.
    upper=ramp(h,364,391)*ramp(h,445,424)*ramp(d,125,100)
    pinch=.153*sx*soft(x,0,22)*upper*(.50+.50*soft(h,416,30))
    dd=(1.67*soft(h,425,16)-.42*soft(h,387,14))*soft(x,0,15)*upper
    add(head,'NoseBridge',motion(-pinch,dd,0))
    wing=ramp(h,423,442)*ramp(h,462,452)*ramp(d,108,94)*ramp(d,73,84)
    weight=wing*soft(x,16.7,14.7)
    add(head,'WingTaper',motion(-1.56*sign*weight,.28*weight*soft(x,21,10),-.18*weight))
    tip=soft(h,442,13)*ramp(d,87,72)
    pinch=.17*sx*soft(x,0,15)*tip
    # A trace of paired convexity set back from the leading point.
    facet=soft(x,3.35,3.24)*soft(h,443,5.45)*tip
    add(head,'TipShape',motion(-pinch,-.205*facet+.18*tip*soft(x,8,5),-.23*tip*soft(x,4,5)))
elif stage=='corners':
    prop('CanthusEase',.82,'内眦收尖，眼尾顺着睑缘延伸，下睑柔和过渡')
    prop('FringeFlow',.85,'睫毛根部不动，梢部按疏密分组')
    for side,s in sides:
        u=s*sx
        inside=soft(u,29.4,7.5)*soft(h,402.,6.8)*ramp(d,136,118)
        outside=soft(u,78.9,8.2)*soft(h,393.,6.0)*ramp(d,153,135)
        water=ramp(d,139,121)*soft(h,404.7,6.5)
        pad=inside*soft(h,403.,2.6)
        dx=-.94*inside+.42*outside
        dy=-.29*inside*(h-402.6)-.25*outside*(h-393.2)
        dy+=water*(-.32*soft(u,44,14)+.22*soft(u,63,10))
        add(head,'CanthusEase',motion(s*dx,.77*inside-.24*pad+.86*outside,dy),side)
        for part,count in [('upper',27),('lower',20)]:
            ob=obj['Lashes '+part+'.'+side]
            q=cage(ob).reshape(-1,7,6,3)
            delta=np.zeros_like(q)
            top=part=='upper'
            t=np.linspace(0.,1.,7)
            weight=ramp(t,.12 if top else .30,.97)
            # Vary the fan by small families; each root ring and liner stay fixed.
            groups=([1,3,5,8,11,14,17,20,23,25] if top else [1,4,6,8,11,14,17,19])
            centers=q[:count].mean(2)
            for i,c in enumerate(centers):
                anchor=min(groups,key=lambda g:abs(i-g))
                u=i/(count-1)
                main=anchor==i
                offset=(centers[anchor,-1,0]-c[-1,0])*(.32 if top else .29)
                reach=(.86*soft(u,.70,.52)+.25 if top else -.14+.27*np.sin(i*1.7))
                turn=offset+s*reach
                length=(.74 if main else -.30) if top else (.31 if main else -.48)
                height=(-1 if top else 1)*(length+.24*np.sin(i*2.27)-.52*soft(u,.0,.23))
                curl=.43*4*t*(1-t)*ramp(t,0. if top else .28,.55)
                delta[i]=motion(turn*weight,(-.42 if main else .13)*weight-curl,
                                height*weight+(.68 if top else -.22)*curl)[:,None,:]
                thick=(.11 if main else -.16) if top else (.02 if main else -.22)
                delta[i]+=(q[i]-c[:,None,:])*(thick*ramp(t,.02 if top else .29,.59))[:,None,None]
            add(ob,'FringeFlow',delta,side)
elif stage=='lips':
    prop('CupidBow',.84,'轻提上唇两峰，保持中央体积')
    prop('LipTaper',.83,'下唇两侧收束，舒展嘴角交汇线')
    prop('Philtrum',.74,'人中两侧的浅脊')
    front=ramp(d,120,99)
    arch=soft(h,475.2,9.4)*front*ramp(h,484.,480.)
    high=soft(x,8.1,7.9)
    center=soft(x,0,6.2)
    add(head,'CupidBow',motion(.38*sign*arch*high,
             arch*(.16*center-.23*high),arch*(.36*center-1.07*high)),lip=True)
    ridge=soft(h,468.,10.8)*soft(x,4.9+.18*(h-466.),4.45)*front
    add(head,'Philtrum',motion(.036*sx*ridge,-.44*ridge,0),lip=True)
    low=soft(h,494.3,10.3)*ramp(h,486.,490.)*front
    taper=soft(x,15.,13.7)
    corner=soft(x,24.,9.)*soft(h,484.8,6.5)*ramp(d,120,105)
    # Tighten only the outer pad. Leave the lip opening and central projection intact.
    dx=-1.19*sign*low*taper-.28*sign*corner
    depth=.46*low*taper-.24*low*soft(x,0.,11.)+.35*corner
    height=.67*soft(x,0.,21.)*low-.16*corner*(h-484.5)+.23*corner
    add(head,'LipTaper',motion(dx,depth,height),lip=True)
elif stage=='rest_lips':
    prop('LipLine',1.,'放缓唇缝中央弧度，延长嘴角并保留唇珠')
    prop('LipProfile',1.,'微收上下唇前缘，保留正面的下唇厚度')
    # Keep both sides of the slit together while easing the central dip.
    seam=soft(h,485.,11.)*ramp(d,119.,106.)
    side=ramp(x,3.,13.)*ramp(x,37.,24.)
    corners=soft(h,485.,15.)*ramp(d,119.,107.)*ramp(x,10.,26.)*ramp(x,42.,27.)
    arch=soft(h,474.,9.6)*ramp(d,102.,90.)
    dy=((.79+.48*ramp(x,13.,21.))*side-.31*soft(x,0.,7.))*seam
    dy+=arch*(.33*soft(x,8.,6.)-.72*soft(x,0.,6.3))
    dx=sign*(2.11*corners-.67*soft(x,8.,7.)*arch)
    add(head,'LipLine',motion(dx,0.,dy),lip=True)
    # In profile the two projected peaks sit too far forward. Fade before the wet line.
    top=ramp(h,461.,473.)*ramp(h,486.,478.)*ramp(d,96.,84.)*ramp(x,24.,10.)
    bottom=ramp(h,485.,494.)*ramp(h,515.,497.)*ramp(d,111.,94.)*ramp(x,27.,10.)
    add(head,'LipProfile',motion(0.,1.90*top+2.67*bottom,0.),lip=True)
elif stage=='profile_flow':
    prop('NasalArc',1.,'放缓眉间到鼻背的坡面，轻抬鼻尖')
    prop('AlarTurn',1.,'略收鼻翼，提起鼻孔边缘与鼻小柱')
    prop('LipRoll',1.,'提起上唇缘，保留唇珠与人中脊')
    prop('InnerRim',1.,'将唇珠内侧的回勾铺回口内')
    prop('CornerArc',1.,'柔化唇缝两端的弧线')
    prop('LowerPad',1.,'调整下唇圆度与颏唇沟的过渡')
    if 'LipProfile' not in head:raise ValueError('Expected fitted neutral lips')
    # The registered tip is almost coincident. Shape the slope above it first.
    bridge=soft(x,0.,18.)*ramp(d,111.,92.)
    slope=(-.52*soft(h,390.,19.)+.90*soft(h,417.,24.)+1.47*soft(h,432.,11.7))*bridge
    tip=ramp(d,82.,69.)*soft(h,443.,13.)
    pinch=-.092*sx*tip*soft(x,0.,15.)
    add(head,'NasalArc',motion(pinch,slope-.22*tip,-.43*tip))
    # Lift the free rim in the middle of the opening, easing off at both ends.
    wing=soft(x,14.8,11.)*soft(h,445.,13.)*ramp(d,96.,86.)*ramp(d,69.,78.)
    rim=ramp(x,3.,9.)*ramp(x,19.,15.)*soft(d,82.,12.6)*soft(h,449.6,7.5)
    column=soft(x,0.,6.2)*soft(h,455.,6.5)*ramp(d,88.,78.)
    return_plane=soft(x,0.,9.4)*soft(h,453.3,8.)*ramp(d,86.,74.)
    add(head,'AlarTurn',motion(-.68*sign*wing,.38*wing-.63*column-1.07*return_plane,
                              -.94*rim-.24*wing-.66*column+.68*return_plane))
    # The bow and central bead turn out separately from the two lateral lobes.
    arch=soft(h,474.8,10.2)*ramp(x,21.,8.)*ramp(d,102.,88.)
    ridge=soft(x,4.2+.19*(h-463.),4.5)*soft(h,464.7,8.5)*ramp(d,94.,87.)
    side=soft(h,477.,8.8)*soft(x,10.,9.)*ramp(d,100.,89.)
    bead=soft(x,0.,7.8)*soft(h,480.6,6.2)*ramp(d,95.,88.)
    roll=ramp(h,473.,480.7)*ramp(h,486.,482.1)*ramp(d,96.,87.)*ramp(x,16.,3.)
    dd=-.44*ridge+.50*side-.69*bead+1.91*roll+.28*soft(h,470.,5.)*soft(x,0.,10.)
    dd-=.65*soft(h,466.4,5.8)*soft(x,0.,10.)*ramp(d,90.,86.)
    add(head,'LipRoll',motion(0.,dd,-1.15*arch+.17*bead),lip=True)
    # The two sides of the folded lip sit almost on top of each other.
    # Walk the V57 quad strips so the inner wall can recede independently.
    quad=np.empty((len(head.data.polygons),4),'i')
    head.data.loops.foreach_get('vertex_index',quad.ravel())
    around={}
    for face in quad[(x[quad]<22).all(1)&(abs(h[quad]-482)<11).all(1)]:
        for j,u in enumerate(face):
            around.setdefault(u,{})[face[j-1]]=face[(j+1)%4]
    offset=np.zeros_like(p)
    for mid,across,back,up in [(24114,48638,.12,.08),(24113,48635,.52,.24),
            (24112,48632,1.36,.57),(3249,8083,2.38,1.06),(6949,59674,3.26,.46),
            (6948,59675,3.14,.21),(6947,59676,2.42,.10),(3248,17150,1.53,0.),
            (7950,59629,.66,0.)]:
        if x[mid]>.5 or across not in around[mid]:raise ValueError('Unexpected lip topology')
        for nxt in (across,around[mid][around[mid][across]]):
            u,v=mid,nxt
            while x[u]<15.5:
                offset[u]=np.array([0.,back,-up])*ramp(x[u],15.5,2.)
                u,v=v,around[v][around[v][u]]
    offset[:,2]+=.34*soft(x,10.5,7.8)*soft(h,483.45,2.9)*ramp(d,105.,98.)
    add(head,'InnerRim',offset,lip=True)
    seam=soft(h,485.,8.5)*ramp(d,120.,106.)
    turn=.38*soft(x,25.,7.8)-.34*soft(x,17.,8.4)
    corner=seam*soft(x,26.,7.2)
    add(head,'CornerArc',motion(.26*sign*corner,.84*corner,turn*seam),lip=True)
    # Round the upper part of the pad, then soften the abrupt change below it.
    front=ramp(d,112.,100.)
    pad=soft(h,492.9,7.4)*ramp(x,25.,12.)*front
    base=soft(h,499.1,9.2)*ramp(x,26.,12.)*front
    fold=(.57*soft(h,501.5,11.5)-.19*soft(h,508.,9.))*ramp(x,32.,14.)*ramp(d,122.,105.)
    lobe=soft(x,13.,9.5)*soft(h,495.,7.8)*front
    dd=1.01*base+(.15-1.09*soft(x,10.8,9.6))*pad+fold
    tip=ramp(h,485.1,489.8)*ramp(h,498.5,492.)*ramp(d,98.,93.)
    dd-=1.28*tip*ramp(x,16.,4.)
    add(head,'LowerPad',motion(.98*sign*lobe,dd,-.69*base-.32*pad+.74*lobe),lip=True)
elif stage=='lip_overlap':
    if 'InnerRim' not in head:raise ValueError('Expected the fitted inner rim')
    prop('LipContact',1.,'调整唇珠与下唇上缘的前后遮挡')
    prop('LipCushion',1.,'托起下唇两侧，留住中央圆度')
    prop('CornerWrap',1.,'让口角顺着口轮廓向后收束')
    # Use the original lip face sets to separate adjacent, unconnected surfaces.
    faces=np.empty((len(head.data.polygons),4),'i')
    head.data.loops.foreach_get('vertex_index',faces.ravel())
    groups=np.empty(len(faces),'i')
    head.data.attributes['.sculpt_face_set'].data.foreach_get('value',groups)
    up,lo=np.zeros((2,len(p)),bool)
    up[faces[groups==7]]=True
    lo[faces[groups==22]]=True
    if not up.any() or not lo.any():raise ValueError('Missing lip face sets')
    top=up*soft(h,484.5,4.9)*ramp(d,88.,93.)*ramp(d,103.,97.)*ramp(x,19.,6.)
    rim=lo*soft(h,485.6,4.7)*ramp(d,90.,94.)*ramp(d,112.,105.)*ramp(x,23.,16.)
    crest=.22+.71*soft(x,13.,10.)
    flank=up*soft(h,484.,4.5)*soft(x,17.,9.)*ramp(d,111.,103.)
    roll=up*soft(h,484.,5.5)*ramp(d,88.,97.)*ramp(d,105.,99.)*ramp(x,10.,3.)
    add(head,'LipContact',motion(0.,1.27*top+1.52*roll-.31*rim,
                                 .52*top+.22*roll+.24*flank-crest*rim),lip=True)
    pad=soft(h,494.9,8.4)*ramp(x,25.,13.)*ramp(d,111.,100.)
    wing=soft(x,12.5,11.)*soft(h,492.5,8.7)*ramp(d,110.,100.)
    ledge=soft(h,490.8,6.8)*ramp(d,97.,93.)*ramp(x,14.,7.)
    add(head,'LipCushion',motion(.91*sign*wing,.92*ledge-.35*wing,
                                 (1.29-.73*ramp(x,2.,16.))*pad),lip=True)
    corner=soft(x,27.,18.)*soft(h,485.4,17.)*ramp(d,138.,117.)
    add(head,'CornerWrap',motion(-.46*sign*corner,2.37*corner,-.24*corner),lip=True)
elif stage=='form_turn':
    if 'LipContact' not in head:raise ValueError('Expected fitted lip overlap')
    prop('BrowTurn',1.,'顺着眉弓放缓眉峰转折，保留眉头厚度')
    prop('LateralLid',1.,'眼尾沿眼眶向后转，眉下与颧上缘衔接')
    prop('AlarCurl',1.,'鼻翼绕过鼻孔后缘，柔和接回面颊')
    prop('MouthTurn',1.,'让口角随口周曲面后转，保持唇缝中央遮挡')
    prop('ChinBlend',1.,'缓和下唇两侧至颏唇沟的前后落差')
    # Use the same field for the skin and the brows, and a separate one
    # for the outer rim and lash roots. The eyeballs keep their rest pose.
    def brow(q):
        u,v,w=q.T
        t=abs(u)
        band=soft(w,365.-.13*(t-54),18.)*ramp(v,168.,143.)*ramp(t,8.,21.)
        shift=band*(1.7*soft(t,57.,32.)+.64*soft(t,81.,16.))
        height=band*(1.63*soft(t,60.,25.)-.49*soft(t,29.,17.))
        return motion(np.sign(u)*shift,shift*ramp(t,16.,90.)*.83,height)
    def turn(q,s):
        u,v,w=q.T
        outer=ramp(s*u,76.,88.)*ramp(s*u,102.,90.)*soft(w,388.,17.)*ramp(v,165.,142.)
        outer*=ramp(w,393.,387.)
        return motion(.42*s*outer,2.39*outer,.41*outer)
    for side,s in sides:
        ob=obj['Brow.'+side]
        add(head,'BrowTurn',brow(p)*(s*sx>0)[:,None],side)
        add(ob,'BrowTurn',brow(cage(ob)),side)
        u=s*sx
        shade=soft(h,375.8,8.6)*soft(u,56.,32.)*ramp(d,134.,113.)
        cheek=soft(h,416.-.15*(u-54.),12.)*soft(u,58.,36.)*ramp(d,146.,119.)
        add(head,'LateralLid',turn(p,s)+motion(0.,.77*shade-.47*cheek,0.),side)
        for name in ('Upper rim.','Lashes upper.'):
            ob=obj[name+side]
            add(ob,'LateralLid',turn(cage(ob),s),side)
    # Round the shoulder behind the nostril without widening the bridge.
    wing=soft(h,445.3,10.2)*soft(x,15.4,8.7)*ramp(d,96.,84.)*ramp(d,70.,77.)
    turnback=soft(x,19.8,9.8)*soft(h,442.6,15.1)*ramp(d,106.,91.)
    rim=soft(x,11.,7.6)*soft(h,450.1,5.5)*soft(d,82.5,10.4)
    base=soft(x,0.,6.5)*soft(h,454.5,6.8)*ramp(d,88.,78.)
    shoulder=soft(x,14.4,6.7)*soft(h,442.1,7.4)*ramp(d,89.,80.)
    add(head,'AlarCurl',motion(sign*(.73*wing+.21*rim),.96*wing+.71*turnback-.66*base-1.01*shoulder,
                               .89*wing-.46*rim+.23*base))
    # Keep the central seam and pad full. Turn the corners in depth over a
    # broader area than the visible vermilion to avoid punching a dimple.
    corner=soft(x,26.8,21.)*soft(h,484.3,19.5)*ramp(d,139.,116.)
    cheek=soft(x,40.,32.)*soft(h,471.,42.)*ramp(d,158.,121.)
    add(head,'MouthTurn',motion(-.39*sign*corner,1.82*corner+.68*cheek,-.24*corner),lip=True)
    pad=ramp(d,113.,100.)*ramp(x,26.,10.)*ramp(h,485.,491.)
    roll=pad*(.71*soft(h,490.8,8.8)+1.38*soft(h,505.,13.))
    sidepad=soft(x,13.,13.)*soft(h,497.,9.3)*ramp(d,113.,99.)
    add(head,'ChinBlend',motion(-.49*sign*sidepad,roll-.22*sidepad,
                                .48*pad*soft(h,496.3,8.)-.31*sidepad),lip=True)
elif stage=='perioral':
    if 'MouthTurn' not in head:raise ValueError('Expected the fitted neutral face')
    prop('CornerSupport',1.,'减轻口角外侧的凹陷，保留唇缝末端的小折口')
    prop('LipPetal',1.,'减小上下唇高度，淡化两侧唇瓣的台阶')
    prop('CheekEase',1.,'收顺颊侧体积，保留颧部和耳前过渡')
    prop('JawTaper',1.,'下颌沿两侧逐渐内收，颏尖位置不变')
    prop('JawSurface',1.,'沿下颌体补顺颊部至下缘的浅凹')
    # Ease the broad hollow first. Leave a short fold at the slit itself.
    hollow=soft(x,28.,18.)*soft(h,485.1,18.8)*ramp(d,136.,117.)
    fold=soft(h,485.1,3.1)*soft(x,25.,6.8)
    add(head,'CornerSupport',motion(0.,-3.46*hollow*(1.-.15*fold),0.),lip=True)
    # Compress the outer lip around the seam, fading out on the inner lining.
    band=ramp(x,29.,15.)*ramp(d,122.,102.)
    above=soft(h,474.,13.3)*band
    below=soft(h,497.,12.3)*band
    sidepad=soft(x,13.,11.)*soft(h,494.,9.8)*ramp(d,109.,98.)
    edge=soft(x,23.,17.)*soft(h,485.,16.)*ramp(d,131.,112.)
    protect=1.-soft(h,485.2,5.)*ramp(x,23.,13.)
    height=(1.69*above-1.59*below-.41*sidepad)*protect
    depth=(.49*above+.10*below+1.53*sidepad)*protect
    add(head,'LipPetal',motion(-sign*(.29*edge+.34*sidepad),depth,height),lip=True)
    cheek=ramp(x,37.,79.)*ramp(x,106.,95.)*soft(h,452.,58.)*ramp(d,216.,157.)
    turn=soft(x,53.,28.)*soft(h,473.,39.)*ramp(d,164.,123.)
    add(head,'CheekEase',motion(-sign*2.37*cheek,.92*turn,0.))
    # A small rise on the oblique edge also narrows the front silhouette.
    lower=ramp(h,450.,503.)*ramp(h,538.,517.)*ramp(x,10.,37.)*ramp(x,93.,65.)
    lower*=ramp(d,102.,135.)*ramp(d,225.,170.)
    add(head,'JawTaper',motion(-2.68*sign*lower,0.,-1.82*lower))
    # Follow the sloping body of the mandible, leaving the neck and ear fixed.
    path=484.-.57*(d-172.)-.004*(d-172.)**2
    surface=np.exp(-.5*((h-path)/11.8)**2)*ramp(x,40.,64.)*ramp(x,101.,89.)
    surface*=ramp(d,122.,157.)*ramp(d,232.,208.)
    rear=np.exp(-.5*(((d-197.)/22.)**2+((h-path+12.)/16.)**2))
    rear*=ramp(x,56.,76.)*ramp(x,105.,91.)*ramp(d,233.,208.)
    ledge=soft(d,178.,61.)*soft(h,path+16.,24.)*ramp(x,48.,69.)*ramp(x,98.,84.)
    sweep=1.33*surface+1.97*rear-1.05*ledge
    sweep+=.71*soft(d,206.,25.)*soft(h,path+5.7,17.)*ramp(x,61.,77.)*ramp(x,99.,88.)
    add(head,'JawSurface',motion(sign*sweep,-.21*sweep,.43*sweep))
elif stage=='alar_turn':
    if 'JawSurface' not in head:raise ValueError('Expected the supported lower face')
    prop('NoseUnder',1.,'微调鼻小柱转向人中的弧度，不改鼻尖')
    prop('CheekTurn',1.,'舒缓颊侧至下颌后缘的转折')
    central=ramp(x,8.6,2.1)*ramp(h,447.,453.)*ramp(h,461.3,456.6)
    under=central*np.exp(-.5*((d-75.9)/3.35)**2)
    apex=central*soft(d,67.3,4.1)
    add(head,'NoseUnder',motion(0.,.86*apex-.26*under,.77*under))
    # The rear lip of the shallow hollow is carried by the plane behind it.
    body=ramp(x,48.,63.)*ramp(x,93.,84.)*ramp(h,450.,465.)*ramp(h,509.,498.)
    sweep=soft(h,484.-.42*(d-184.),23.)*body
    seat=soft(d,177.,25.)
    rim=soft(d,201.,16.)*ramp(d,214.,209.)
    add(head,'CheekTurn',motion(sign*sweep*(.55*seat-.85*rim),0.,.21*sweep*seat))
elif stage=='ala_relief':
    if 'NoseUnder' not in head:raise ValueError('Expected the supported nasal base')
    prop('AlarPad',1.,'鼻孔外缘向下回转，保留鼻尖和鼻小柱')
    prop('PhiltrumArc',1.,'鼻底至唇峰上方的浅弧')
    # Carry the outer rim into a rounded pad before it turns into the cheek.
    side=ramp(x,8.,14.)*ramp(x,27.,21.)*ramp(d,73.,80.)*ramp(d,99.,93.)
    pad=side*soft(h,447.2,10.8)*soft(d,87.5,12.3)
    rim=side*soft(h,448.5,7.4)*soft(d,85.,10.8)
    root=side*soft(h,447.,9.)*soft(x,21.9,6.2)*ramp(d,85.,91.)
    lobe=side*soft(h,450.6,5.9)*soft(x,16.3,6.4)*soft(d,90.,9.)
    add(head,'AlarPad',motion(sign*(.92*pad+.43*lobe),1.15*root-1.32*lobe,.94*rim+.56*lobe))
    arc=ramp(h,455.,461.)*ramp(h,468.2,464.6)*ramp(d,99.,90.)*ramp(d,74.,80.)
    u=4.6+.19*(h-462.)
    rail=arc*soft(x,u,4.25)
    flank=arc*soft(x,u+4.4,5.6)
    bow=soft(h,465.,4.8)*arc*soft(x,0.,10.)
    add(head,'PhiltrumArc',motion(.68*sign*rail,.38*arc*soft(x,0.,4.4)-.25*rail+.72*flank+.34*bow,0.))
elif stage=='jaw_roll':
    prop('JawRoll',1.,'顺接下巴两侧和下颌底面，保留颏尖与口周')
    # u runs along the mandibular border, w points out across its sloping edge.
    u=.6*x-.8*(h-510.)
    w=.8*x+.6*(h-510.)
    def bell(a,c,r):
        return np.exp(-.5*((a-c)/r)**2)
    band=ramp(u,-5.,14.)*ramp(u,88.,36.)*ramp(h,457.,488.)*ramp(h,538.,525.)
    band*=ramp(d,108.,121.)*ramp(d,198.,159.)*ramp(w,15.,26.)
    band*=ramp(x,15.,26.)*ramp(d,155.+.64*x,132.+.64*x)
    turn=band*(.60*bell(d,128.,9.5)-.65*bell(d,147.,13.)-.51*bell(d,157.,21.))
    add(head,'JawRoll',motion(.8*sign*turn,0.,.6*turn))
    prop('ChinUnderside',1.,'颏下两侧后移过渡，减轻仰视下的重叠')
    rim=bell(x,20.5,10.5)*ramp(x,1.,14.)*ramp(x,44.,31.)*ramp(h,495.,518.)*ramp(h,546.,534.)
    rim*=ramp(d,107.,125.)*ramp(d,183.,168.)*ramp(u,24.,5.)
    lift=rim*(-1.45*bell(d,140.,11.8)+.84*bell(d,164.,10.5))
    # Ease the remaining two narrow saddles outside the central chin pad.
    join=.76*bell(x,31.4+.10*(d-127.),6.1)*bell(d,129.,13.)
    join*=ramp(h,488.,507.)*ramp(h,538.,525.)*ramp(d,111.,121.)*ramp(d,168.,151.)
    add(head,'ChinUnderside',motion(.70*sign*join,-.25*join,lift+.65*join))
    prop('CheekCushion',1.,'恢复口角外侧至下颌上方的软组织，保留颏尖')
    mass=ramp(x,28.5,51.)*ramp(x,99.,68.)*ramp(h,441.,472.)*ramp(h,533.,510.)
    mass*=1.-ramp(x,37.,31.)*ramp(h,475.,465.)
    mass*=ramp(d,98.,111.)*ramp(d,211.,119.)
    core=mass*bell(h,484.5-.32*(d-124.),23.)*bell(x,51.,25.)
    arc=mass*bell(h,501.-.38*(d-143.),15.7)*bell(x,49.,25.)
    under=mass*bell(h,502.-.47*(d-147.),17.)*bell(d,143.,24.)
    corner=1.-.73*bell(h,485.5,6.4)*ramp(x,51.,36.)
    add(head,'CheekCushion',motion(sign*(1.14*core+.97*arc),(-2.46*core-.34*arc)*corner,
                                   .50*core+.95*under))
elif stage=='jaw_glide':
    if 'CheekCushion' not in head:raise ValueError('Expected the supported cheek')
    prop('JawGlide',1.,'顺平颏旁至耳前的下缘，保留前颊体积')
    def lobe(v,c,w):return np.exp(-.5*((v-c)/w)**2)
    # Ease the long lower edge, leaving the front cheek and central chin alone.
    line=501.-.36*(d-182.)-.38*(x-55.)
    band=ramp(x,27.,54.)*ramp(x,88.,68.)*ramp(d,124.,172.)*ramp(d,215.,188.)
    band*=ramp(h,452.,481.)*ramp(h,528.,514.)
    roll=band*lobe(h,line,16.)*lobe(x,58.,22.)
    ease=lobe(x,68.,11.)*lobe(d,190.,11.5)*lobe(h,488.,10.5)*ramp(d,215.,203.)*ramp(h,446.,457.)
    add(head,'JawGlide',motion(sign*(-.19*roll+.76*ease),0.,-1.50*roll))
elif stage=='socket':
    prop('SocketBlend',.82,'眉下至上睑的浅弧与外眼窝过渡')
    prop('EyeSeat',.60,'眼球与虹膜共同后移，闭合时退出')
    for side,s in sides:
        u=s*sx
        surface=ramp(d,157,129)*ramp(u,22,37)*ramp(u,96,76)
        arch=soft(h,374.9+.0025*(u-57)**2,9.25)*ramp(h,383,378)
        recess=.71*soft(u,55,36)*arch+.47*soft(u,81,15)*soft(h,383,11)
        # Keep the margin, inner corner and cheek clear of the socket mask.
        recess*=surface*ramp(h,368.,373.)*ramp(h,393.,383.)
        add(head,'SocketBlend',motion(0.,recess,0.),side)
        # Orbit follows the globe through its existing constraint. Use a single
        # location driver, leaving the existing eyelid delta and sightline intact.
        globe=obj['Eye.'+side]
        base=float(globe.location.y)
        if any(f.data_path=='location' and f.array_index==1 for f in globe.animation_data.drivers):
            raise ValueError('Eye location is already driven')
        dr=globe.driver_add('location',1).driver
        for name,owner,target in [('a',head,'EyeSeat'),('b',gaze,'Blink'),('s',gaze,'Blink.'+side)]:
            v=dr.variables.new()
            v.name=name
            v.type='SINGLE_PROP'
            v.targets[0].id=owner
            v.targets[0].data_path='["'+target+'"]'
        dr.expression=repr(base)+'+a*.0007*(1-max(b,s))'
        result['EyeSeat']['peak_mm']=.70
elif stage=='cavity':
    prop('OrbitalWall',.94,'内壁向后及两侧扩展，眼缘交界线固定')
    prop('OrbitalTurn',.78,'眉下与眼下的浅层转折，留出睑缘体积')
    m=head.data
    faces=np.empty(len(m.polygons),'i')
    m.attributes['.sculpt_face_set'].data.foreach_get('value',faces)
    quads=np.empty((len(faces),4),'i')
    m.loops.foreach_get('vertex_index',quads.ravel())
    inner=(faces==2)|(faces==3)
    ids=np.unique(quads[inner])
    if len(ids)!=7282 or np.any(abs(h[ids]-395)>25) or np.any(abs(x[ids]-52)>30):
        raise ValueError('Check socket face sets on this mesh')
    # Count rings from the join, preventing displacement from leaking onto the lids.
    ring=np.zeros(len(p),'i')
    ring[ids]=100
    ring[quads[~inner]]=0
    a,b=quads[inner].ravel(),np.roll(quads[inner],-1,axis=1).ravel()
    for _ in range(18):
        old=ring.copy()
        np.minimum.at(ring,a,old[b]+1)
        np.minimum.at(ring,b,old[a]+1)
    centre=motion(50*sign,134.,395.)
    vec=p-centre
    norm=np.linalg.norm(vec,axis=1)
    weight=ramp(ring,0,7)*ramp(d,110,130)*(.35+.65*ramp(d,117,143))
    # Fade before the moving contact seam. Avoid cutting a second intersection arc.
    radius=np.linalg.norm((p-motion(50*sign,137.63,394.5))/[30.5,26.3,26.],axis=1)
    weight*=ramp(radius,.91,.70)
    shift=vec/np.maximum(norm,1.)[:,None]*(weight*2.34)[:,None]
    add(head,'OrbitalWall',shift)
    surface=np.ones(len(p))
    surface[ids]=0.
    for side,s in sides:
        u=s*sx
        band=ramp(u,21,39)*ramp(u,92,74)*ramp(d,148,128)*surface
        top=soft(h,374.5+.004*(u-56)**2,9.5)*ramp(h,384,379)
        lower=soft(h,411.3-.14*(u-54),7.5)*ramp(h,404,409)
        outer=soft(u,80,13)*soft(h,387,13)
        depth=band*(.76*top+.37*outer*ramp(h,391,381)-.37*lower-.12*soft(h,420,8))
        add(head,'OrbitalTurn',motion(0.,depth,0.),side)
elif stage=='margins':
    prop('MarginRound',.81,'上下睑圆转与眼尾收束，内侧眼窝保持独立')
    m=head.data
    sets=np.empty(len(m.polygons),'i')
    m.attributes['.sculpt_face_set'].data.foreach_get('value',sets)
    quads=np.empty((len(sets),4),'i')
    m.loops.foreach_get('vertex_index',quads.ravel())
    outer=np.ones(len(p))
    outer[quads[(sets==2)|(sets==3)]]=0.
    for side,s in sides:
        u=s*sx
        path=cage(obj['Upper rim.'+side]).reshape(-1,12,3).mean(1)
        top=np.interp(u,s*path[:,0],path[:,2])
        lower=np.interp(u,[28,34,43,52,60,66,71,75,78,81],
                          [403,404.75,405.3,405.24,404.77,403.85,402.35,398.35,394,392])
        margin=np.interp(u,[23,31,40,51,60,67,74,81,94],[125,118,113,110,113,117,124,135,152])
        band=ramp(d,margin+5,margin-.3)*ramp(u,24,32)*ramp(u,82,75)*outer
        a=top-h
        b=h-lower
        # Reduce the inner shoulder while keeping the existing wing angle.
        high=band*soft(a,.6,6.3)*ramp(u,30,39)*ramp(u,78,70)
        slide=.43*high*soft(u,59,18)
        drop=high*(.36*soft(u,50,15)-.18*soft(u,66,9))
        bevel=soft(a,1.75,3.8)*(.56+.24*soft(u,51,17))*ramp(u,29,39)*ramp(u,79,69)
        low=soft(b,1.35,3.9)*(.43+.24*soft(u,42,13))*ramp(u,29,38)*ramp(u,77,62)
        inner=soft(u,29.8,6.7)*soft(h,402,5.1)
        outer_tip=soft(u,77.6,6.5)*soft(h,393.5,5.4)
        dx=slide+band*(.35*outer_tip-.28*inner)
        dy=drop-band*(.095*inner*(h-402)+.105*outer_tip*(h-393.5))
        add(head,'MarginRound',motion(s*dx,-band*(bevel+low),dy),side)
elif stage=='tufts':
    prop('LashRhythm',.87,'上睫毛分出主副束，下睫毛轻弯、缩短间隔毛，保留根部')
    for side,s in sides:
        for name,count in [('upper',27),('lower',20)]:
            ob=obj['Lashes '+name+'.'+side]
            q=cage(ob).reshape(-1,7,6,3)
            delta=np.zeros_like(q)
            upper=name=='upper'
            t=np.linspace(0.,1.,7)
            w=ramp(t,.12 if upper else .32,1.)
            curl=4*t*(1-t)*ramp(t,.14 if upper else .32,.65)
            c=q[:count].mean(2)
            leads=[1,3,5,8,11,14,17,20,23,25] if upper else [1,4,7,10,13,16,18]
            for i,row in enumerate(c):
                u=i/(count-1)
                hero=i in leads
                if upper:
                    # Match the directions of the existing tufts. Spread the
                    # outer fan without dragging short hairs across long ones.
                    fan=s*(.56*u*u+.10*np.sin(i*1.73))
                    tilt=.44*soft(u,.85,.27)-.09+.16*np.cos(i*1.4)
                    dy=-tilt*w+.16*curl
                    dd=-.28*curl-.16*w
                else:
                    # Scale a curved strand along its own chord; guard short tips.
                    chord=row[-1]-row[0]
                    reach=.06 if hero else -.115-.035*np.sin(i*2.1)
                    fan=chord[0]*reach+s*(.27*np.sin(i*2.05)+.19*u)
                    dy=chord[2]*reach*w
                    dd=chord[1]*reach*w-.09*curl
                delta[i]=motion(fan*w,dd,dy)[:,None,:]
                slender=(-.055 if hero else -.26 if upper else -.22)
                delta[i]+=(q[i]-row[:,None,:])*(slender*ramp(t,.14 if upper else .32,.7))[:,None,None]
            add(ob,'LashRhythm',delta,side)
elif stage=='mentum':
    prop('ChinCushion',.82,'柔化颏唇沟并保留唇下转折，随表情释放')
    prop('ChinArc',.84,'颏尖轻前移，两侧内收，颏下缘向下颌渐隐')
    front=ramp(d,132,105)
    pad=soft(x,0,28)*soft(h,505.5,9.)*ramp(h,499,504)*front
    add(head,'ChinCushion',motion(0.,-1.28*pad,.24*pad),lip=True)
    mask=ramp(d,161,118)*ramp(h,500,513)*ramp(h,545,535)
    taper=soft(x,24,23)*soft(h,524,24)*mask
    tip=soft(x,0,23)*soft(h,520.5,18)*mask
    bottom=ramp(h,512,532)*ramp(d,161,124)
    dy=bottom*(.52*soft(x,0,18)-.43*soft(x,28,23))
    add(head,'ChinArc',motion(-sign*1.22*taper,-.97*tip-.26*taper,dy))
elif stage=='chin_return':
    prop('ChinReturn',.94,'补顺颏尖两侧至下颌下缘的短凹段，保留颏尖与嘴唇')
    # The visible border sweeps backward from the tip into a wider band.
    # Vary its width with depth so the oblique view has no second ridge.
    def bell(q,r):
        return np.exp(-.5*(q/r)**2)
    width=5.4+1.65*ramp(d,128.,147.)
    root=2.07*bell(x-21.45+.02*(d-131.),width)*bell(d-131.,16.)
    turn=.53*bell(x-13.,6.5)*bell(d-146.,8.3)
    under=-.19*bell(x-9.,4.1)*bell(d-120.,12.)
    m=head.data
    fs=np.empty(len(m.polygons),'i')
    m.attributes['.sculpt_face_set'].data.foreach_get('value',fs)
    q=np.empty((len(fs),4),'i')
    m.loops.foreach_get('vertex_index',q.ravel())
    skin=np.zeros(len(p))
    skin[q[fs==22]]=1.
    skin[q[fs!=22]]=0.
    blend=skin*ramp(x,3.,9.)*ramp(x,47.,38.)*ramp(h,505.,519.)
    blend*=ramp(d,100.,113.)*ramp(d,171.,151.)*ramp(h,551.,537.)
    if not np.any(blend>.95):raise ValueError('Check the chin face set')
    add(head,'ChinReturn',motion(0.,0.,(root+turn+under)*blend))
else:
    raise ValueError('Unknown study')
head.update_tag()
bpy.context.view_layer.update()
__result__=result
