"""Screen aligned head samples on the host, independent of rendering and material."""
import hashlib
import json
from pathlib import Path
import sys
import numpy as np
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parent))
import screen,project
from regions import BOXES


def batch_cache(mesh,t,data):
    if len(data)<3:return None
    # The same quantisation as probe.py. Even a single 0.01 mm step invalidates a triangle.
    origin=np.rint((mesh-[0,303.5,394.5])/[.0143,.0143,-.0143]).astype('<i2')
    different=np.zeros(origin.shape,bool)
    for sample in data:different|=sample!=origin
    dirty=different.any(axis=1)
    a,b,c=t.T
    active=dirty[a]|dirty[b]|dirty[c]
    return t[~active],t[active],{}


def fields(p,t,focus,cache=None):
    # Compare chords on visible skin. Camera depth increases away from the viewer.
    x,d,z=p.T
    left,right,near,far,top,bottom=BOXES[focus]
    shift=(top+bottom)/2-467
    for yaw in (0,45,-45):
        s,c=np.sin(np.radians(yaw)),np.cos(np.radians(yaw))
        u=c*x+s*(d-145)
        v=c*(d-145)-s*x
        depth=screen.project_depth(np.stack((u,v,z-shift),axis=1),t,cache,('field',shift,yaw))
        row,col=np.mgrid[394:540,-110:111]
        xx=c*col-s*depth
        dd=s*col+c*depth+145
        hh=row+shift
        valid=(xx>=left)&(xx<=right)&(dd>=near)&(dd<=far)&(hh>=top)&(hh<=bottom)
        if focus=='jaw':
            valid&=(hh>=501)|((abs(xx)>35)&(hh>=465))
        dz,dx=np.gradient(depth)
        normal=np.sqrt(1+dz**2+dx**2)
        valid&=np.isfinite(normal)&(normal<2.3)
        for dy,dx in ((0,7),(7,0),(5,5),(5,-5)):
            a,b=[np.roll(depth,(i*dy,i*dx),(0,1)) for i in (-1,1)]
            r=np.hypot(dx,dy)
            ok=valid&(abs(a-depth)<1.8*r)&(abs(b-depth)<1.8*r)
            ok[:7]=ok[-7:]=False
            ok[:,:7]=ok[:,-7:]=False
            # Exclude creases caused by depth discontinuities or a silhouette.
            for j in range(-7,8):
                yy,xxoff=round(dy*j/7),round(dx*j/7)
                ok&=np.roll(normal,(yy,xxoff),(0,1))<2.8
            sag=((a+b)/2-depth)/(1.43*normal)
            bend=np.degrees(np.arctan((b-depth)/r)-np.arctan((depth-a)/r))
            yield yaw,(dy,dx),ok,sag,bend,(xx,dd,hh)


def supported_peak(score,threshold):
    # An isolated extreme must not mask a second, spatially coherent defect.
    y,x=np.nonzero(score>threshold)
    if len(y)<12:return None
    counts=np.pad((score>threshold).astype(np.int32),((4,3),(4,3))).cumsum(0).cumsum(1)
    n=counts[y+7,x+7]-counts[y,x+7]-counts[y+7,x]+counts[y,x]
    if n.max()<12:return None
    i=int(np.where(n>=12,score[y,x],-np.inf).argmax())
    return (y[i],x[i]),int(n[i])


def local(current,prior,folder=None):
    best={}
    coverage=0
    maps={}
    for (yaw,axis,valid,sag,bend,xyz),old in zip(current,prior):
        ok=valid&old[2]
        coverage+=int(ok.sum())
        if folder is not None:
            a,b=maps.setdefault(yaw,[np.full(sag.shape,np.nan),np.full(sag.shape,np.nan)])
            for layer,values in ((a,sag),(b,sag-old[3])):
                use=ok&(~np.isfinite(layer)|(abs(values)>abs(layer)))
                layer[use]=values[use]
        if not ok.any():continue
        for name,val,prev in [('hollow',-sag,-old[3]),('bulge',sag,old[3]),('turn',abs(bend),abs(old[4]))]:
            # Rank increases in the indicated sign only. Keep the absolute peak too.
            change=np.maximum(val,0)-np.maximum(prev,0)
            score=np.where(ok,change,-np.inf)
            idx=np.unravel_index(score.argmax(),score.shape)
            peak=float(val[ok].max())
            entry=best.setdefault(name,dict(gain=-1,peak=0))
            if peak>entry['peak']:
                point=np.unravel_index(np.where(ok,val,-np.inf).argmax(),ok.shape)
                entry.update(peak=round(peak,3),peak_point=[round(float(v[point]),2) for v in xyz],peak_yaw=yaw)
            cluster=supported_peak(score,6 if name=='turn' else .25)
            if cluster:
                loc,count=cluster
                if score[loc]>entry.get('cluster',{}).get('gain',0):
                    entry['cluster']=dict(gain=float(score[loc]),nearby=count,yaw=yaw,axis=axis,
                                          point=[round(float(v[loc]),2) for v in xyz])
            if score[idx]>entry['gain']:
                entry.update(gain=float(score[idx]),before=round(float(prev[idx]),3),
                    after=round(float(val[idx]),3),yaw=yaw,axis=axis,
                    point=[round(float(v[idx]),2) for v in xyz],
                    nearby=int(np.count_nonzero(score[idx[0]-3:idx[0]+4,idx[1]-3:idx[1]+4]>(6 if name=='turn' else .25))))
    if not coverage:raise ValueError('No matching visible surface in focus')
    if folder is not None:
        folder.mkdir()
        for key,index,scale in [('shape',0,1.2),('delta',1,.35)]:
            grid=np.hstack([maps[y][index] for y in (-45,0,45)])
            value=np.clip(np.nan_to_num(grid)/scale,-1,1)[:,:,None]
            rgb=np.array([97,113,130])+np.maximum(value,0)*[149,45,-36]+np.maximum(-value,0)*[-42,105,102]
            rgb[~np.isfinite(grid)]=[16,23,32]
            Image.fromarray(rgb.astype('u1')).save(folder/(key+'.png'))
    for row in best.values():
        row['gain']=round(max(0,row['gain']),3)
        if 'cluster' in row:row['cluster']['gain']=round(row['cluster']['gain'],3)
    return dict(samples=coverage,**best)


def jaw_arc(p,t,cache=None):
    # Support curves at 22.5 degrees. Follow the registered middle jaw, not the neck.
    x,d,h=p.T
    a=np.radians(22.5)
    c,s=np.cos(a),np.sin(a)
    results=[]
    u=np.arange(48,97)
    v=np.arange(80,226)[:,None]
    for sign in (1,-1):
        horizontal=sign*x*c+(d-125)*s
        depth=(d-125)*c-sign*x*s+125
        g=-screen.project_depth(np.stack((horizontal-32,-h,depth+314),axis=1),t,cache,('arc',sign))[:,u+78]
        g[(v>np.minimum(201,150+.46*u))|(v<98)|~np.isfinite(g)]=-np.inf
        for k in (.23,.50):
            q=(g-(v-140)*k).max(0)
            if not np.isfinite(q).all():raise ValueError('Incomplete oblique jaw')
            results.append(round(float(abs(q-np.linspace(q[0],q[-1],len(q))).max()/1.43),3))
    return results


def objective(report,goal):
    if goal=='inspect':return 0
    if goal=='jaw_arc':return max(report['arc_mm'])
    if goal=='jaw_floor':return sum(s['returns'] for s in report['jaw_floor'].values())
    if goal=='cheeks':return max(row['peak'] for side in report['cheeks'].values() for row in side)
    if goal.startswith('profile.') and goal[8:] in report['profile']:
        return report['profile'][goal[8:]]['mae']
    raise ValueError('Choose jaw_arc, jaw_floor, cheeks or profile.<landmark>')


def stop_reasons(report,delta):
    """Use identical protection and surface rules for a grid, a fit and an archived trial."""
    reasons=list(report['regressions'])
    if report['motion']['outside']:reasons.append('outside')
    reasons.extend('protect.'+k for k,v in report['motion']['protected'].items() if v['count'])
    for name in ('hollow','bulge','turn'):
        if 'cluster' in delta[name]:reasons.append('local.'+name)
    return reasons


def screen_batch(folder):
    job=json.loads((folder/'job.json').read_text(encoding='utf8'))
    tag,focus,goal=job['base'],job['focus'],job['goal']
    base=screen.released_mesh(tag)
    mesh,t,_=base
    if job['topology']!=hashlib.sha256(t).hexdigest() or len(mesh)!=job['vertices']:
        raise ValueError('Registration mismatch, check head topology')
    with Image.open(project.ROOT/'references/02_头部/03_头部左侧.png') as im:
        ref=np.asarray(im.convert('RGB'),float)[:,:,0]
    data=np.memmap(folder/'points.bin',mode='r',dtype='<i2',shape=(len(job['rows']),len(mesh),3))
    cache=batch_cache(mesh,t,data)
    before=screen.measure(base,ref,cache)
    if goal=='jaw_arc':before['arc_mm']=jaw_arc(mesh,t,cache)
    initial=objective(before,goal)
    existing=screen.observations(before)
    prior=list(fields(mesh,t,focus,cache))
    results=[]
    for i,values in enumerate(job['rows']):
        p=data[i]*[.0143,.0143,-.0143]+[0,303.5,394.5]
        key=hashlib.sha256(data[i]).hexdigest()
        same=np.array_equal(p,mesh)
        report=screen.compare((p,t,base[2] if same else key),base,[focus],ref,before,job.get('protect'),cache)
        if goal=='jaw_arc':report['arc_mm']=before['arc_mm'] if same else jaw_arc(p,t,cache)
        delta=local(prior if same else fields(p,t,focus,cache),prior,folder/f'{i:02d}')
        reasons=stop_reasons(report,delta)
        guard=report['motion']['protected']
        score=objective(report,goal)
        if score>initial+1e-6:reasons.append('goal')
        results.append(dict(id=i,values=values,score=score,skip=reasons,local=delta,protected=guard,
                            reference=same and job['action']=='sweep',observations=report['observations'],
                            peak_mm=report['motion']['peak'],geometry=key,review=report['review']))
        (folder/f'{i:02d}.json').write_text(json.dumps(report,allow_nan=False),encoding='utf8')
    return dict(baseline=initial,existing=existing,rows=results,
                shared_faces=len(cache[0]) if cache else 0,total_faces=len(t))


if __name__=='__main__':
    print(json.dumps(screen_batch(Path(sys.argv[1])),allow_nan=False))
