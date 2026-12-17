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
