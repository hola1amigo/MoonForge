"""Read-only screening of registered evaluated head snapshots, without a Blender launch."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time
import zlib

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parent))
import project
from regions import BOXES,PROTECT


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


def motion(p,q,focus,protect=None):
    # Use the baseline for membership. Tangential movement counts too.
    d=np.linalg.norm(p-q,axis=1)/1.43
    allowed=np.zeros(len(p),bool)
    moved=d>.05
    if protect is None:protect=PROTECT[focus[0]] if len(focus)==1 else ()
    groups={}
    zones={}
    for name,box in BOXES.items():
        zone=np.ones(len(q),bool)
        for i in range(3):zone&=(q[:,i]>=box[2*i])&(q[:,i]<=box[2*i+1])
        groups[name]=[int((zone&moved).sum()),round(float(d[zone].max(initial=0)),3)]
        zones[name]=zone
        if name in focus:allowed|=zone
    zones['front_cheeks']=(zones['cheek.L']|zones['cheek.R'])&(q[:,1]<=124)
    zones['chin_core']=zones['jaw']&(abs(q[:,0])<=22)
    protected={}
    for name in protect:
        zone=zones[name]
        if not zone.any():raise ValueError('Empty protected region: '+name)
        count=int((zone&moved).sum())
        guard=dict(count=count,peak=round(float(d[zone].max()),3))
        if count:
            i=int(np.argmax(np.where(zone,d,-1)))
            guard.update(vertex=i,point=q[i].round(2).tolist(),delta_mm=((p[i]-q[i])/1.43).round(3).tolist())
        protected[name]=guard
    spill=moved&~allowed
    worst=None
    if focus and spill.any():
        i=int(np.argmax(d*spill))
        worst=dict(vertex=i,mm=round(float(d[i]),3),location=q[i].round(2).tolist())
    return dict(focus=focus,moved=int(moved.sum()),peak=round(float(d.max()),3),groups=groups,
                outside=int(spill.sum()) if focus else None,worst=worst,protected=protected)


def depth(p,t):
    # Rasterize the frontmost triangle on a 1 px grid. Work in registered coordinates.
    # Reject triangles outside a common plane before gathering full coordinates.
    x,y,z=p.T
    code=((x< -110).astype('u1') | ((x>110).astype('u1')<<1) |
          ((z<394).astype('u1')<<2) | ((z>539).astype('u1')<<3) | ((y>=215).astype('u1')<<4))
    a,b,c=t.T
    ix=np.flatnonzero((code[a]&code[b]&code[c])==0)
    a,b,c=a[ix],b[ix],c[ix]
    def bounds(coord,lower,upper):
        u,v,w=coord[a],coord[b],coord[c]
        lo=np.maximum(np.ceil(np.minimum(np.minimum(u,v),w)),lower).astype(int)
        hi=np.minimum(np.floor(np.maximum(np.maximum(u,v),w)),upper).astype(int)
        return lo,hi-lo+1
    left,w=bounds(x,-110,110)
    top,h=bounds(z,394,539)
    count=np.where((w>0)&(h>0),w*h,0)
    i=np.repeat(np.arange(len(ix)),count)
    k=np.arange(len(i))-np.repeat(count.cumsum()-count,count)
    x=left[i]+k%w[i];z=top[i]+k//w[i]
    o,b,c=p[a[i]],p[b[i]],p[c[i]]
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


def project_depth(p,t,cache,view):
    if cache is None:return depth(p,t)
    # A batch owns one fixed topology, coordinate frame and set of projections.
    fixed,moving,plates=cache
    if view not in plates:plates[view]=depth(p,fixed)
    return np.fmin(plates[view],depth(p,moving))


def cheek(p,t,sign,cache=None):
    # Level 45° view of each side. No image brightness enters these measurements.
    u=p[:,0]*sign;v=p[:,1]-150
    k=2**-.5
    g=project_depth(np.stack([(u+v)*k-42,(v-u)*k+150,p[:,2]],1),t,cache,('cheek',sign))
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
    z=p[:,2]
    x,y,w=z[t].T
    edges=t[((x<528)|(y<528)|(w<528))&((x>401)|(y>401)|(w>401))]
    a=edges.ravel()
    b=edges[:,[1,2,0]].ravel()
    lo,hi=z[a],z[b]
    # Only ascending edges that cross at least one row centre can contribute.
    keep=(lo<532)&(hi>390)&(np.ceil(lo-.5)<np.ceil(hi-.5))&((p[a,1]<211)|(p[b,1]<211))
    a,b=p[a[keep]],p[b[keep]]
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


def jaw_turn(p,t,sign,field=False,cache=None):
    # Project across the lower border. u follows the jaw and w points outward.
    x,d,h=p.T
    u=.6*x*sign-.8*(h-510)
    w=.8*x*sign+.6*(h-510)
    g=-project_depth(np.stack([u,-w,d+300],1),t,cache,('turn',sign))
    angles=np.degrees(np.arctan((g[4:]-g[:-4])/4))[24:43,120:155]
    if not np.isfinite(angles).all():raise ValueError('Incomplete jaw cross sections')
    rise=angles-np.minimum.accumulate(angles,axis=0)
    if field:return rise
    i,j=np.unravel_index(rise.argmax(),rise.shape)
    return dict(peak_deg=round(float(rise[i,j]),3),section=int(j+10),depth=int(i+120),
                affected=int((rise.max(axis=0)>1).sum()))


def jaw_floor(p,t,cache=None):
    # At -20 degrees, a negative projected derivative means the surface doubles back.
    x,d,h=p.T
    g=-project_depth(np.stack([x,-h,d+300],1),t,cache,'floor')[30:74]
    a=np.radians(20)
    delta=np.diff(g,axis=0)*np.cos(a)+np.sin(a)
    result={}
    for side,sign in [('L',1),('R',-1)]:
        s=delta[:,110+np.arange(8,33)*sign]
        if not np.isfinite(s).all():raise ValueError('Incomplete chin underside')
        result[side]=dict(min_slope=round(float(s.min()),4),returns=int((s.min(axis=0)<0).sum()))
    return result

def jaw_field(p,t):
    """Orthographic -20 degree view. Calculate curvature in mm^-1, never from color."""
    x,d,h=p.T
    sn,cs=np.sin(np.radians(20)),np.cos(np.radians(20))
    z=(h-490)*cs+(d-165)*sn
    y=(d-165)*cs-(h-490)*sn
    # Match the 244 x 141.5 plate. Screen depth indices have a fixed offset.
    k=220./244
    a=depth(np.stack([k*x,k*y,467+k*z],1),t)
    r=3
    l,b=[np.roll(a,i,axis=1) for i in (r,-r)]
    up,dn=[np.roll(a,i,axis=0) for i in (r,-r)]
    ax,az=(b-l)/(2*r),(dn-up)/(2*r)
    scale=1.43*k/r**2
    xx,zz=(l+b-2*a)*scale,(up+dn-2*a)*scale
    xz=(np.roll(b-l,-r,axis=0)-np.roll(b-l,r,axis=0))*(scale/4)
    g=1+ax*ax+az*az
    mean=((1+ax*ax)*zz+(1+az*az)*xx-2*ax*az*xz)/(2*g**1.5)
    gauss=(xx*zz-xz*xz)/g**2
    small=mean-np.sqrt(np.maximum(0,mean*mean-gauss))
    bad=~np.isfinite(small)|(g>25)
    for i in (-r,0,r):
        for j in (-r,0,r):
            bad|=abs(a-np.roll(a,(i,j),axis=(0,1)))>r*4
    bad[:r]=bad[-r:]=True
    bad[:,:r]=bad[:,-r:]=True
    # Pack a shaded depth preview, signed lesser principal curvature and slope rise.
    shade=145+48*(-.5*ax-.55*az+.55)/np.sqrt(g)
    shade=np.where(np.isfinite(a),np.nan_to_num(shade,nan=132),0)
    yy,xx=np.mgrid[-73:73,-110:111]
    along=.6*abs(xx/k)-.8*(yy/k*cs-a/k*sn-20)
    at=165+yy/k*sn+a/k*cs
    signal=np.zeros_like(a)
    for sign in (-1,1):
        field=jaw_turn(p,t,sign,True)
        mask=(xx*sign>0)&(along>=10)&(along<=44)&(at>=120)&(at<=138)
        signal[mask]=1+np.clip(field[np.rint(at[mask]-120).astype(int),
                                      np.rint(along[mask]-10).astype(int)]*90,0,254)
    step=np.abs(np.diff(a,axis=0,append=a[-1:]))
    visible=(abs(xx/k)<=36)&(yy/k>=15)&(yy/k<=41)&np.isfinite(step)
    jump=np.where(visible,1+np.clip(step*11,0,254),0)
    values=np.stack([shade,np.where(bad,0,128+np.clip(small*4500,-127,127)),signal,jump],axis=2)
    return project.base64.b64encode(values.astype('u1').tobytes()).decode('ascii')


def lip_section(upper,lower,units_per_mm):
    """Measure corresponding radial samples running from the outer roll to the slit.

    Input columns are lateral position, depth away from camera, and height down.
    The chosen anchors describe a mesh band, not the boundary of applied colour.
    """
    if not np.isfinite(units_per_mm) or units_per_mm<=0:
        raise ValueError('Expected positive units per mm')
    def read_band(strip,sign):
        v=np.asarray(strip,dtype=float)/units_per_mm
        if v.ndim!=2 or v.shape[1]!=3 or len(v)<3 or not np.isfinite(v).all():
            raise ValueError('Expected at least three finite 3D lip samples')
        d,h=v[:,1:].T
        rise=sign*(h[-1]-h[0])
        if rise<=1e-6:raise ValueError('Check lip order and height axis')
        # A straight sloping section has zero bulge at any overall depth.
        chord=d[0]+(d[-1]-d[0])*(h-h[0])/(h[-1]-h[0])
        return dict(height_mm=float(rise),relief_mm=float(np.max(chord-d)),
                    front_mm=float(d.min())),h[-1]
    a,top=read_band(upper,1)
    b,bottom=read_band(lower,-1)
    return dict(upper=a,lower=b,gap_mm=float(bottom-top))


def front_checks(p,t,cache=None):
    # Same half-row sampling and reference widths as the full Blender study.
    g=project_depth(p-[0,0,.5],t,cache,'front')
    rows=np.array([481,483,485,487,490])
    drops=[]
    for sign in (-1,1):
        v=g[(rows-394)[:,None],110+sign*np.arange(28,45)]
        if not np.isfinite(v).all() or v.max()>195:raise ValueError('Check mouth registration')
        down=v-np.minimum.accumulate(v[:,::-1],axis=1)[:,::-1]
        drops.extend((down.max(axis=1)/1.43).round(3).tolist())
    widths=[]
    for row,ref in [(490,135),(496,125),(510,94),(515,81),(520,68),(525,54)]:
        hit=np.flatnonzero(g[row-394,4:217]<=195)
        if not len(hit):raise ValueError('Check jaw registration')
        widths.append(int(hit[-1]-hit[0]+1-ref))
    i=int(np.argmax(drops))
    return dict(corners=dict(peak=drops[i],row=int(rows[i%5]),side='R' if i<5 else 'L',
                             count=sum(v>.45 for v in drops),drops=drops),
                widths=dict(diff=widths,mae=round(float(np.mean(np.abs(widths))),3)))


def measure(mesh,ref,cache=None):
    p,t,key=mesh
    return dict(orbit_sha256=key,profile=profile(p,t,ref),jaw_floor=jaw_floor(p,t,cache),
                front=front_checks(p,t,cache),
                cheeks={s:cheek(p,t,sign,cache) for s,sign in [('L',1),('R',-1)]},
                jaw_turn={s:jaw_turn(p,t,sign,cache=cache) for s,sign in [('L',1),('R',-1)]})


def observations(stats):
    """Spot absolute trouble even when the identical baseline has no regressions."""
    notes={}
    for name,row in stats['profile'].items():
        if row['review']:notes[name]=dict(row=row['row'],signed_px=row['peak'])
    for side,scales in stats['cheeks'].items():
        flagged=[s for s in scales if s['peak']>=.25 and s['support']>=15]
        if flagged:notes['cheek.'+side]=max(flagged,key=lambda s:s['peak'])
    for side,row in stats['jaw_turn'].items():
        if row['peak_deg']>1 and row['affected']>=5:notes['jaw_turn.'+side]=row
    for side,row in stats['jaw_floor'].items():
        if row['returns']:notes['jaw_floor.'+side]=row
    corners=stats['front']['corners']
    if corners['count']>=3 or corners['peak']>.8:notes['corners']=corners
    widths=stats['front']['widths']
    if widths['mae']>4 or max(map(abs,widths['diff']))>6:notes['widths']=widths
    return notes


def compare(mesh,base,focus,ref,previous,protect=None,cache=None):
    p,t,key=mesh
    if not np.array_equal(t,base[1]) or p.shape!=base[0].shape:
        raise ValueError('Head topology changed. Register a compatible baseline first.')
    now=measure(mesh,ref,cache) if key!=base[2] else previous
    changes=motion(p,base[0],focus,protect)
    worse=[]
    for name,row in now['profile'].items():
        old=previous['profile'][name]
        if row['mae']-old['mae']>.30 or abs(row['peak'])-abs(old['peak'])>.75:
            worse.append(name)
    for name,scales in now['cheeks'].items():
        if any(a['peak']-b['peak']>.10 or a['facing']-b['facing']>.10
               for a,b in zip(scales,previous['cheeks'][name])):worse.append('cheek.'+name)
    for side,row in now['jaw_turn'].items():
        if row['peak_deg']>previous['jaw_turn'][side]['peak_deg']+.5:worse.append('jaw_turn.'+side)
    for side,row in now['jaw_floor'].items():
        if row['returns']>previous['jaw_floor'][side]['returns']:worse.append('jaw_floor.'+side)
    notes=observations(now)
    prior=observations(previous)
    worse.extend(k for k in ('corners','widths') if k in notes and k not in prior)
    return dict(**now,motion=changes,regressions=worse,review=list(notes),observations=notes)


def main():
    from PIL import Image
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('versions',nargs='*')
    a.add_argument('--base')
    a.add_argument('--focus',nargs='+',choices=BOXES)
    a.add_argument('--snapshot',type=Path)
    a.add_argument('--jaw-maps',action='store_true')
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
        if opt.jaw_maps:report['results'][tag]['maps']=[jaw_field(*m[:2]) for m in (baseline,current)]
    report['seconds']=round(time.perf_counter()-start,3)
    print(json.dumps(report,allow_nan=False))

if __name__=='__main__':main()
