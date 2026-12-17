"""Bind the current rig's brow strips and lash roots to a new head correction."""
import re
import bpy
import numpy as np
from mathutils.bvhtree import BVHTree
from mathutils.interpolate import poly_3d_calc

PARTS={'brow':'Brow','rim':'Upper rim','upper':'Lashes upper','lower':'Lashes lower'}
objects=bpy.data.objects
head,gaze=objects['Head'],objects['Gaze']


def read(seq,field='co',dtype='f'):
    a=np.empty((len(seq),3),dtype)
    seq.foreach_get(field,a.ravel())
    return a


def world(ob,co):
    mat=np.asarray(ob.matrix_world)
    return (co@mat[:3,:3].T+mat[:3,3])*1000.


def skin():
    ob=head.evaluated_get(bpy.context.evaluated_depsgraph_get())
    ob.data.calc_loop_triangles()
    return world(ob,read(ob.data.vertices)),read(ob.data.loop_triangles,'vertices','i')


def roots(ob,part):
    keys=ob.data.shape_keys
    if not keys or not keys.use_relative:raise ValueError('Expected relative keys on '+ob.name)
    v=read(keys.reference_key.data).astype(float)
    for key in list(keys.key_blocks)[1:]:
        if key.mute or not key.value:continue
        if key.vertex_group:raise ValueError('Unexpected masked key on '+ob.name)
        v+=key.value*(read(key.data)-read(key.relative_key.data))
    count,width={'brow':(100,12),'rim':(100,12),'upper':(27,42),'lower':(62,42)}[part]
    if len(v)!=count*width:raise ValueError('Check root layout on '+ob.name)
    ring=world(ob,v).reshape(count,width,3)
    if part=='brow':return ring[:,9],width
    if part=='rim':return ring.mean(1),width
    return ring[:,:6].mean(1),width


def bind(p,tri,tree,pts):
    indices,weights,normals,gaps=[],[],[],[]
    for v in pts:
        hit,n,i,d=tree.find_nearest(v)
        if hit is None or d>6:raise ValueError('Missing nearby skin')
        ids=tri[i]
        w=poly_3d_calc(p[ids].tolist(),hit)
        if not np.isfinite(w).all() or abs(sum(w)-1)>.0001:raise ValueError('Bad anchor')
        indices.append(ids)
        weights.append(w)
        normals.append(tuple(n))
        gaps.append(float(np.dot(v-hit,n)))
    return np.array(indices),np.array(weights),np.array(normals),np.array(gaps)


def stats(gap):
    return dict(zip(('min','median','max'),np.percentile(gap,[0,50,100]).round(5).tolist()))


def pose(k,value,blink):
    if k:head[k]=value;head.update_tag()
    gaze['Blink']=blink
    gaze.update_tag()
    bpy.context.view_layer.update()


def install(ob,name,k,delta,sample):
    basis=ob.data.shape_keys.reference_key
    key=ob.shape_key_add(name=name,from_mix=False)
    key.relative_key=basis
    local=(delta/1000.)@np.linalg.inv(np.asarray(ob.matrix_world)[:3,:3]).T
    key.data.foreach_set('co',(read(basis.data)+local).astype('f').ravel())
    dr=key.driver_add('value').driver
    for var,owner,prop in [('a',head,k),('b',gaze,'Blink'),('s',gaze,'Blink.'+ob.name[-1])]:
        if sample is None and var!='a':continue
        v=dr.variables.new()
        v.name=var
        v.type='SINGLE_PROP'
        v.targets[0].id=owner
        v.targets[0].data_path='["'+prop+'"]'
    dr.expression='a' if sample is None else 'a*max(0,1-abs(2*max(b,s)-'+str(sample)+'))'
    return key


def run(parts=None,control=None,fit_mm=None):
    parts=list(PARTS) if parts is None else parts
    if not isinstance(parts,list) or not parts or any(x not in PARTS for x in parts) or len(set(parts))!=len(parts):
        raise ValueError('Choose distinct parts: brow, rim, upper, lower')
    if fit_mm is not None and (not control or 'brow' not in parts or not 0<=fit_mm<=.5):
        raise ValueError('fit_mm requires brow and a control, range 0 to 0.5')
    k=None
    if control is not None:
        if not re.fullmatch(r'Head\.[A-Za-z][A-Za-z0-9_]{0,30}',control):raise ValueError('Expected Head.control')
        k=control[5:]
        if not isinstance(head.get(k),float) or not 0<=head[k]<=1:raise ValueError('Missing unit control')
        ui=head.id_properties_ui(k).as_dict()
        if ui['min']!=0 or ui['max']!=1:raise ValueError('Control must have range 0 to 1')
        if any(gaze[x] for x in ('Blink','Blink.L','Blink.R','Pitch','Yaw')):raise ValueError('Reset gaze before binding')
    targets=[(part,objects[PARTS[part]+'.'+side]) for part in parts for side in 'LR']
    original=head[k] if k else None
    result={'control':control,'fit_mm':fit_mm,'units':'mm','samples':{}}
    pending=[]
    try:
        for i in (range(3) if k and parts!=['brow'] else [0]):
            if k:pose(k,0.,i*.5)
            active=[(part,ob) for part,ob in targets if not i or part!='brow']
            p,t=skin()
            tree=BVHTree.FromPolygons(p,t,all_triangles=True)
            row=result['samples'][str(i) if k else 'current']={}
            base={ob.name:roots(ob,part) for part,ob in active}
            if k:
                pose(k,1.,i*.5)
                q,u=skin()
                if q.shape!=p.shape or not np.array_equal(t,u):raise ValueError('Skin topology changed')
            for part,ob in active:
                pts,width=base[ob.name]
                ids,w,n,gap=bind(p,t,tree,pts)
                detail=row[ob.name]=dict(anchors=len(pts),gap=stats(gap),above_010=int(sum(gap>.1)))
                if part=='brow':detail['profile']=gap.round(5).tolist()
                if not k:continue
                if not np.allclose(roots(ob,part)[0],pts,atol=.0001,rtol=0):
                    raise ValueError(ob.name+' already follows this control')
                delta=np.einsum('ijk,ij->ik',(q-p)[ids],w)
                if fit_mm is not None and part=='brow':
                    # Pull only floating backing points inward. Keep the artist's embedded areas.
                    delta-=np.maximum(gap-fit_mm,0.)[:,None]*n
                if part=='lower':
                    # The 20 roots sit on the overlapping 42-segment liner. Keep
                    # their offsets together even during a smile and partial blink.
                    delta[:]=np.median(delta[20:],axis=0)
                step=np.linalg.norm(delta,axis=1)
                detail['travel']=stats(step)
                if not np.isfinite(step).all() or max(step)>2:raise ValueError('Inspect displacement above 2 mm')
                name='MF follow / '+k+' / '+str(i)
                if ob.data.shape_keys.key_blocks.get(name):raise ValueError('Already bound: '+name)
                if max(step)>.0001:
                    pending.append((ob,name,k,np.repeat(delta,width,axis=0),None if part=='brow' else i))
    finally:
        if k:pose(k,original,0.)
    if k and not pending:raise ValueError('No displacement under these roots')
    created=[]
    try:
        for item in pending:created.append((item[0],install(*item)))
        bpy.context.view_layer.update()
    except Exception:
        for ob,key in reversed(created):
            key.driver_remove('value')
            ob.shape_key_remove(key)
        raise
    result['keys']=len(created)
    return result


def brow_blink():
    # A separate additive correction. Preserve both the neutral gap and the rig's
    # tangential brow motion, fitting only normal displacement at two poses.
    k='BrowBlinkFit'
    if k in head:raise ValueError('Brow blink fit already exists')
    if any(gaze[x] for x in ('Blink','Blink.L','Blink.R','Pitch','Yaw')):raise ValueError('Reset gaze')
    neutral,steps,pending={},{},[]
    try:
        for i in range(3):
            pose(None,None,i*.5)
            p,t=skin()
            tree=BVHTree.FromPolygons(p,t,all_triangles=True)
            for s in 'LR':
                ob=objects['Brow.'+s]
                pts,width=roots(ob,'brow')
                _,_,normal,gap=bind(p,t,tree,pts)
                if i==0:
                    neutral[s]=gap
                    continue
                adjust=neutral[s]-gap
                # Smooth the normal correction over neighbouring cross sections.
                move=np.column_stack([np.convolve(np.pad(col,2,mode='edge'),
                       [.0625,.25,.375,.25,.0625],'valid') for col in (normal*adjust[:,None]).T])
                peak=float(np.linalg.norm(move,axis=1).max())
                if peak>.75:raise ValueError('Review large blink correction first')
                name='MF seat / '+s+' / '+str(i)
                steps[name]=peak
                pending.append((ob,name,k,np.repeat(move,width,axis=0),i))
    finally:pose(None,None,0.)
    head[k]=1.
    head.id_properties_ui(k).update(min=0.,max=1.,default=1.,description='眨眼时保持眉背与皮肤的静止间隙')
    head.update_tag()
    created=[]
    try:
        for item in pending:created.append((item[0],install(*item)))
        bpy.context.view_layer.update()
    except Exception:
        for ob,key in reversed(created):
            key.driver_remove('value')
            ob.shape_key_remove(key)
        del head[k]
        raise
    return dict(control='Head.'+k,peak_mm=steps,keys=len(created))


if 'args' in globals():
    __result__=brow_blink() if args.get('blink_fit') else run(**args)
