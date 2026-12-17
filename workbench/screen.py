"""Read-only screening of registered evaluated head snapshots, without a Blender launch."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time
import zlib

import numpy as np
from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parent))
import project
from regions import BOXES


def read_mesh(path):
    data=path.read_bytes()
    raw=zlib.decompress(data)
    end=4+int.from_bytes(raw[:4],'little')
    h=json.loads(raw[4:end])
    n=h['surface']['vertices']
    part,size=h['groups'][0]
    if part!='Head' or not 0<n<=h['count'] or size%3:raise ValueError('Missing head geometry')
    p=np.ndarray((n,3),'<i2',raw,end,(12,2))*[.0143,.0143,-.0143]+[0,303.5,394.5]
    t=np.frombuffer(raw,'<u4',size,end+12*h['count']).reshape(-1,3)
    if t.max()>=n:raise ValueError('Invalid head indices')
    return p,t,hashlib.sha256(data).hexdigest()


def released_mesh(tag):
    model=project.version_path(tag)
    path=model.with_name('orbit.bin')
    manifest=project.ROOT/'review'/(tag+'_sha256.json')
    checks=json.loads(manifest.read_text(encoding='utf-8-sig'))
    p,t,key=read_mesh(path)
    if checks.get(path.relative_to(project.ROOT).as_posix())!=key:
        raise ValueError('Unverified orbit for '+tag)
    return p,t,key


def motion(p,q,focus):
    # Use the baseline for membership. Tangential movement counts too.
    d=np.linalg.norm(p-q,axis=1)/1.43
    allowed=np.zeros(len(p),bool)
    moved=d>.05
    groups={}
    for name,box in BOXES.items():
        zone=np.ones(len(q),bool)
        for i in range(3):zone&=(q[:,i]>=box[2*i])&(q[:,i]<=box[2*i+1])
        groups[name]=[int((zone&moved).sum()),round(float(d[zone].max(initial=0)),3)]
        if name in focus:allowed|=zone
    spill=moved&~allowed
    worst=None
    if focus and spill.any():
        i=int(np.argmax(d*spill))
        worst=dict(vertex=i,mm=round(float(d[i]),3),location=q[i].round(2).tolist())
    return dict(focus=focus,moved=int(moved.sum()),peak=round(float(d.max()),3),groups=groups,
                outside=int(spill.sum()) if focus else None,worst=worst)


def depth(p,t):
    # Rasterize the frontmost triangle on a 1 px grid. Work in registered coordinates.
    a=p[t]
    a=a[(a[:,:,2].min(1)<540)&(a[:,:,2].max(1)>393)&(a[:,:,1].min(1)<215)]
    lo=np.ceil(a[:,:,[0,2]].min(1)).astype(int)
    hi=np.floor(a[:,:,[0,2]].max(1)).astype(int)
    lo=np.maximum(lo,[-110,394]);hi=np.minimum(hi,[110,539])
    w,h=(hi-lo+1).T
    count=np.where((w>0)&(h>0)&(a[:,:,1].min(1)<215),w*h,0)
    i=np.repeat(np.arange(len(a)),count)
    k=np.arange(len(i))-np.repeat(count.cumsum()-count,count)
    x=lo[i,0]+k%w[i];z=lo[i,1]+k//w[i]
    o,b,c=a[i].transpose(1,0,2)
    u,v=b-o,c-o
    den=u[:,0]*v[:,2]-u[:,2]*v[:,0]
    with np.errstate(divide='ignore',invalid='ignore'):
        r=((x-o[:,0])*v[:,2]-(z-o[:,2])*v[:,0])/den
        s=(u[:,0]*(z-o[:,2])-u[:,2]*(x-o[:,0]))/den
        y=o[:,1]+r*u[:,1]+s*v[:,1]
        ok=(r>=-1e-7)&(s>=-1e-7)&(r+s<=1.0000001)&(y<215)
    grid=np.full((146,221),np.inf)
    np.minimum.at(grid,(z[ok]-394,x[ok]+110),y[ok])
    grid[~np.isfinite(grid)]=np.nan
    return grid


def cheek(p,t,sign):
    # Level 45° view of each side. No image brightness enters these measurements.
    u=p[:,0]*sign;v=p[:,1]-150
    k=2**-.5
    g=depth(np.stack([(u+v)*k-42,(v-u)*k+150,p[:,2]],1),t)
    gz,gx=np.gradient(g)
    n=1/np.sqrt(1+gx*gx+gz*gz)
    row,col=np.mgrid[394:540,-110:111]
    x=(col+42-g+150)*k
    y=(col+42+g-150)*k+150
    valid=(x>46)&(x<91)&(row>438)&(row<501)&(n>.52)&(y>110)&(y<190)
    frontal=n*(1-gx)*k>.35
    samples=[]
    for radius in (5,10):
        best=np.zeros(g.shape)
        for angle in np.arange(0,180,15):
            phi=np.radians(angle)
            dx,dz=np.rint(radius*1.43*np.array([np.sin(phi),np.cos(phi)])).astype(int)
            a=np.roll(g,(dz,dx),(0,1));b=np.roll(g,(-dz,-dx),(0,1))
            # Drop grazing rays, wrap-around, background and depth discontinuities.
            ok=valid&(abs(col)+abs(dx)<110)&(abs(g-a)<3*radius)&(abs(g-b)<3*radius)&(a<185)&(b<185)
            for side in (1,-1):
                half=np.roll(g,(side*round(dz/2),side*round(dx/2)),(0,1))
                ok&=abs(half-(g+(a if side==1 else b))/2)<3.5
            best=np.maximum(best,np.where(ok,(g-(a+b)/2)*n/1.43,0.))
        if valid.sum()<100 or (valid&frontal).sum()<100:raise ValueError('Check cheek registration')
        i,j=np.unravel_index(best.argmax(),best.shape)
        samples.append(dict(span=radius*2,peak=round(float(best[i,j]),3),
            facing=round(float(best[frontal].max(initial=0)),3),support=int((best>.20).sum()),
            point=[round(sign*float(x[i,j]),2),round(float(y[i,j]),2),int(row[i,j])] if best[i,j]>0 else None))
    return samples


def cuts(p,t):
    # Intersect oriented mesh edges with the calibrated side plate at row centres.
    z=p[t,2]
    edges=t[(z.min(1)<528)&(z.max(1)>401)][:,[0,1,2,0]]
    a=p[edges[:,:-1].ravel()]
    b=p[edges[:,1:].ravel()]
    keep=(a[:,2]<b[:,2])&(a[:,2]<532)&(b[:,2]>390)&(np.minimum(a[:,1],b[:,1])<211)
    a,b=a[keep],b[keep]
    lo=np.ceil(a[:,2]-.5).astype(int)
    n=np.ceil(b[:,2]-.5).astype(int)-lo
    i=np.repeat(np.arange(len(n)),n)
    z=lo[i]+np.arange(len(i))-np.repeat(n.cumsum()-n,n)
    pt=a[i]+((z+.5-a[i,2])/(b[i,2]-a[i,2]))[:,None]*(b[i]-a[i])
    return z,pt[:,0],pt[:,1]

def profile(p,t,ref):
    z,x,y=cuts(p,t)
    keep=(z>=402)&(z<526)
    side=np.full(124,np.inf)
    np.minimum.at(side,z[keep]-402,y[keep])
    # The front plate's centre row is 425. The side reference centres at 423.
    grad=np.diff(ref[400:524,53:116],axis=1)
    guide=grad.argmax(1)+54
    out={}
    for name,lo,hi in [('bridge',400,430),('tip',440,448),('base',450,458),('philtrum',458,469),
                       ('upper',469,481),('lower',487,494),('fold',501,512),('chin',514,524)]:
        sl=slice(lo-400,hi-400)
        d=guide[sl]-side[sl]
        if not np.isfinite(d).all() or np.any(grad[sl].max(1)<10):
            raise ValueError('Incomplete side edge for '+name)
        peak=int(np.argmax(abs(d)))
        hit=np.flatnonzero(z==lo+peak+2)
        offset=x[hit[y[hit].argmin()]]
        runs=''.join('+' if v>1.5 else '-' if v< -1.5 else '.' for v in d)
        out[name]=dict(mean=round(float(d.mean()),3),mae=round(float(abs(d).mean()),3),
            peak=round(float(d[peak]),3),row=lo+peak,review='++' in runs or '--' in runs,
            lateral_px=round(float(offset),3),residual=d.round(3).tolist())
    return out


def measure(mesh,ref):
    p,t,key=mesh
    return dict(orbit_sha256=key,profile=profile(p,t,ref),
                cheeks={s:cheek(p,t,sign) for s,sign in [('L',1),('R',-1)]})


def compare(mesh,base,focus,ref,previous):
    p,t,key=mesh
    if not np.array_equal(t,base[1]) or p.shape!=base[0].shape:
        raise ValueError('Head topology changed. Register a compatible baseline first.')
    now=measure(mesh,ref) if key!=base[2] else previous
    changes=motion(p,base[0],focus)
    worse=[]
    for name,row in now['profile'].items():
        old=previous['profile'][name]
        if row['mae']-old['mae']>.30 or abs(row['peak'])-abs(old['peak'])>.75:
            worse.append(name)
    for name,scales in now['cheeks'].items():
        if any(a['peak']-b['peak']>.10 or a['facing']-b['facing']>.10
               for a,b in zip(scales,previous['cheeks'][name])):worse.append('cheek.'+name)
    review=[name for name,values in now['profile'].items() if values['review']]
    for name,scales in now['cheeks'].items():
        if any(s['peak']>=.25 and s['support']>=15 for s in scales):review.append('cheek.'+name)
    return dict(**now,motion=changes,regressions=worse,review=review)


def main():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('versions',nargs='*')
    a.add_argument('--base')
    a.add_argument('--focus',nargs='+',choices=BOXES)
    a.add_argument('--snapshot',type=Path)
    opt=a.parse_args()
    start=time.perf_counter()
    tags=opt.versions or [project.released()[-1]]
    base=opt.base or json.loads(project.version_path(tags[0]).with_name('checks.json').read_text(encoding='utf8'))['parent']
    if opt.snapshot and len(tags)!=1:a.error('Supply a single snapshot')
    ref=project.ROOT/'references/02_头部/03_头部左侧.png'
    guide=np.asarray(Image.open(ref).convert('RGB'),float)[:,:,0]
    baseline=released_mesh(base)
    before=measure(baseline,guide)
    report=dict(base=base,baseline=before,results={})
    for tag in tags:
        current=read_mesh(opt.snapshot) if opt.snapshot else released_mesh(tag)
        report['results'][tag]=compare(current,baseline,opt.focus or [],guide,before)
    report['seconds']=round(time.perf_counter()-start,3)
    print(json.dumps(report,allow_nan=False))

if __name__=='__main__':main()
