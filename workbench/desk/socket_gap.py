"""Sample rear clearance and anterior overlap in registered head coordinates."""
import math
import numpy as np


def directions():
    yield (0., 1., 0.)
    for i in range(128):
        a = 2*math.pi*i/128
        yield (math.cos(a), 0., math.sin(a))
    for i in range(1024):
        a = math.pi*(3.-math.sqrt(5.))*i
        y = (i+.5)/1024
        r = math.sqrt(1.-y*y)
        yield (r*math.cos(a), y, r*math.sin(a))


def rear_gap(head, eye, centre, points, triangles):
    """Signed distance along matched rays in mm. Not a closest-point clearance."""
    samples = []
    for ray in directions():
        back = head.ray_cast(centre, ray)[3]
        globe = eye.ray_cast(centre, ray)[3]
        if back is None or globe is None:
            raise ValueError('Incomplete rear hemisphere. Check the region and eye centre.')
        samples.append((back-globe)/1.43)
    # Conservative bound: an intersecting head triangle whose furthest point
    # is still anterior cannot intersect the rear half of the globe.
    overlaps = head.overlap(eye)
    ids = [i for i, _ in overlaps]
    possible = int((points[triangles[ids], 1].max(axis=1) >= centre[1]).sum())
    low = int(np.argmin(samples))
    return dict(samples=len(samples), negative=sum(x < 0. for x in samples),
                min_mm=round(samples[low], 5), axis_mm=round(samples[0], 5),
                weakest_direction=np.round(list(directions())[low], 5).tolist(),
                posterior_pair_upper_bound=possible, all_pairs=len(ids))


def front_overlap(points, triangles, globe):
    """Estimate head surface inside the anterior ellipsoid by triangle centroid."""
    centre = (globe.min(0)+globe.max(0))/2
    radii = (globe.max(0)-globe.min(0))/2
    if np.any(radii<=0) or np.max(abs(np.linalg.norm((globe-centre)/radii,axis=1)-1))>.001:
        raise ValueError('Anterior estimate requires a registered, axis-aligned ellipsoid')
    faces = points[triangles]
    vec = faces.mean(1)-centre
    r = np.linalg.norm(vec/radii,axis=1)
    inside = (vec[:,1]<0)&(r<1)
    f = faces[inside]
    area = np.linalg.norm(np.cross(f[:,1]-f[:,0],f[:,2]-f[:,0]),axis=1)/2/1.43**2
    depth = (1/r[inside]-1)*np.linalg.norm(vec[inside],axis=1)/1.43
    # Fixed projected bands, independent of blink. These are not anatomical face sets.
    x = abs(vec[inside,0]+centre[0])
    mid = (x>=35)&(x<=68)
    up = vec[inside,2]<0
    bands = dict(nasal=x<35,temporal=x>68,upper=mid&up,lower=mid&~up)
    def sample(mask):
        return dict(area_mm2=round(float(area[mask].sum()),2),
                    over_half_mm2=round(float(area[mask&(depth>.5)].sum()),2),
                    peak_mm=round(float(depth[mask].max(initial=0.)),4))
    return dict(**sample(np.ones(len(f),bool)),bands={k:sample(v) for k,v in bands.items()})


def current():
    from metrics import geometry
    def socket(p):
        x,d,h = p.T
        return (abs(x)<99)&(d<185)&(h>348)&(h<442)
    points, triangles, head = geometry('Head', socket)
    report = {}
    for side in 'LR':
        ep, _, eye = geometry('Eye.'+side)
        centre = (ep.max(0)+ep.min(0))/2
        report[side] = rear_gap(head, eye, centre, points, triangles)
        report[side]['front'] = front_overlap(points, triangles, ep)
        report[side]['iris_pairs'] = len(head.overlap(geometry('Iris.'+side)[2]))
    return report


if 'args' in globals():
    __result__ = current()
