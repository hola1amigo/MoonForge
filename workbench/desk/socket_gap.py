"""Sample the back of each globe in registered head coordinates, including the equator."""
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
    return report


if 'args' in globals():
    __result__ = current()
