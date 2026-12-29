"""Small rest-space edits for a five-toed foot. No Blender state or asset indices.

Use a level, unposed mesh in mm. +X is lateral, +Y runs from heel to toe,
+Z is up. Put the rear of the heel and support plane at zero and centre the
ankle on X. Supply five disjoint free-toe patches, big toe first, excluding
the shared web. Shapes are unit displacements, not absolute coordinates.
"""
import numpy as np


def _ease(x, a, b):
    q = np.clip((x-a)/(b-a), 0., 1.)
    return q*q*(3.-2.*q)


def _bell(x):
    return np.exp(-x*x)


def protected_controls(indices, probe):
    """Find cage vertices whose subdivision stencils touch a locked surface.

    probe(groups) tests up to three disjoint groups and returns a hit flag per
    group. Use independent XYZ pulses on an unposed, axis-separable linear
    surface with nonnegative weights. The callback must reset each trial.
    """
    ids = np.asarray(indices)
    if ids.ndim != 1 or (ids.size and (ids.dtype.kind not in 'iu' or ids.min() < 0)):
        raise ValueError('Expected nonnegative cage indices')
    pending = [np.unique(ids)] if ids.size else []
    blocked = []
    while pending:
        groups = [pending.pop() for _ in range(min(3, len(pending)))]
        hits = np.asarray(probe(groups))
        if hits.shape != (len(groups),) or hits.dtype.kind != 'b':
            raise ValueError('Each tested group needs one Boolean result')
        for part, hit in zip(groups, hits):
            if not hit:
                continue
            if len(part) == 1:
                blocked.append(part[0])
            else:
                pending.extend(np.array_split(part, 2))
    return np.asarray(sorted(blocked), dtype=np.intp)


def lateral_profiles(points, triangles, stations, offsets):
    """Cut the upper outer side of a level +X-out foot along its length.

    Rows are Y stations, columns are (X-Z)/sqrt(2) offsets. Interpolate
    triangles and return the outermost (X+Z)/sqrt(2) or NaN for a miss.
    Pick offsets on one surface, away from gaps and overlapping digits.
    """
    p, f = np.asarray(points, float), np.asarray(triangles)
    y, v = np.asarray(stations, float), np.asarray(offsets, float)
    if (p.ndim != 2 or p.shape[1] != 3 or f.ndim != 2 or f.shape[1] != 3
            or f.dtype.kind not in 'iu' or (f.size and (f.min() < 0 or f.max() >= len(p)))
            or y.ndim != 1 or v.ndim != 1 or not y.size or not v.size
            or not all(np.isfinite(a).all() for a in (p,y,v))):
        raise ValueError('Expected XYZ, triangle indices, stations and offsets')
    along = p[:,1]
    across = (p[:,0]-p[:,2])/np.sqrt(2.)
    height = (p[:,0]+p[:,2])/np.sqrt(2.)
    # Clipping in both axes avoids testing the whole mesh at every slice.
    for values, samples in [(along,y), (across,v)]:
        box = values[f]
        f = f[(box.max(1) >= samples.min()) & (box.min(1) <= samples.max())]
    # Find the ray hit by barycentric interpolation in the projected plane.
    # Edge-on triangles have zero projected area. Keep both sides of seams.
    y0,y1,y2 = along[f].T
    v0,v1,v2 = across[f].T
    h0,h1,h2 = height[f].T
    det = (y1-y0)*(v2-v0)-(y2-y0)*(v1-v0)
    lo,hi = along[f].min(1), along[f].max(1)
    result = np.full((len(y),len(v)), np.nan)
    for i, position in enumerate(y):
        use = (lo <= position) & (hi >= position) & (det != 0)
        dy, dv = position-y0[use], v[:,None]-v0[use]
        a = (dy*(v2[use]-v0[use])-dv*(y2[use]-y0[use]))/det[use]
        b = (dv*(y1[use]-y0[use])-dy*(v1[use]-v0[use]))/det[use]
        hit = (a >= -1.e-10) & (b >= -1.e-10) & (a+b <= 1.+1.e-10)
        h = h0[use]+a*(h1[use]-h0[use])+b*(h2[use]-h0[use])
        row = np.max(h, axis=1, where=hit, initial=-np.inf)
        result[i] = np.where(np.isfinite(row), row, np.nan)
    return result


def _web_fade(points, local):
    """Geodesic distance to the shared web, which can be strongly oblique."""
    border = local[(local >= 0).sum(axis=1) == 1]
    if not len(border):
        raise ValueError('Each free toe must attach to the shared forefoot')
    a,b = local[(local >= 0).all(axis=1)].T
    cost = np.linalg.norm(points[a]-points[b],axis=1)
    extent = np.ptp(points[:, 1])*.20
    d = np.full(len(points), extent)
    d[border[border >= 0]] = 0.
    while True:
        old = d.copy()
        np.minimum.at(d, a, old[b]+cost)
        np.minimum.at(d, b, old[a]+cost)
        if np.array_equal(old,d):
            return _ease(d, 0., extent)


def nail_width(points):
    """Change the width of a gently curved, dorsal nail in its local XYZ frame."""
    p = np.asarray(points, dtype=float)
    if p.ndim != 2 or p.shape[1] != 3 or len(p) < 6 or not np.isfinite(p).all():
        raise ValueError('Expected a finite nail patch')
    x,y,z = (p-p.mean(0)).T
    scale = np.ptp(x)
    if scale <= 0:
        raise ValueError('Nail has no width')
    x,y,z = x/scale,y/scale,z/scale
    basis = np.stack([x*x,y*y,x*y,x,y,np.ones(len(x))],1)
    coeff,_,rank,_ = np.linalg.lstsq(basis,z,rcond=None)
    if rank < 6:
        raise ValueError('Check the local nail axes')
    a,_,c,d,_,_ = coeff
    dx = .085*x
    return scale*np.stack([dx, np.zeros(len(p)), dx*(a*(2*x+dx)+c*y+d)],1)


def pair_weight(value, flex):
    """Positive widens a resting gap. Reserve less closing travel during curl."""
    return max(0., value) + .15*min(0., value)*(1.-.95*max(0., -flex))


def bend_angles(rest, edges, posed):
    """Estimate signed YZ bending for a corresponding pose key before skinning."""
    p,q = np.asarray(rest, float),np.asarray(posed, float)
    edges = np.asarray(edges)
    if (p.ndim != 2 or p.shape[1] != 3 or q.shape != p.shape or not np.isfinite(p).all()
            or not np.isfinite(q).all() or edges.ndim != 2 or edges.shape[1] != 2
            or not len(edges) or edges.dtype.kind not in 'iu' or edges.min() < 0 or edges.max() >= len(p)):
        raise ValueError('Expected corresponding points and valid edge indices')
    i,j = np.vstack([edges,edges[:,::-1]]).T
    y,z = (p[j,1:]-p[i,1:]).T
    v,u = (q[j,1:]-q[i,1:]).T
    def accum(a):
        return np.bincount(i, weights=a, minlength=len(p))
    w = 1/(.1+np.linalg.norm(p[j]-p[i],axis=1)**2)
    degree = accum(w)
    if (degree<=0).any():
        raise ValueError('Check unconnected vertices before estimating bends')
    sine,cosine = accum(w*(y*u-z*v)),accum(w*(y*v+z*u))
    for _ in range(3):
        sine = .45*sine+.55*accum(w*sine[j])/degree
        cosine = .45*cosine+.55*accum(w*cosine[j])/degree
    return np.arctan2(sine,cosine)


def rotation_correction(delta, angle):
    """Return only the extra offset for a design delta already added at rest."""
    s,c = np.sin(angle),np.cos(angle)-1
    x,y,z = np.asarray(delta).T
    return np.stack([0*x,c*y-s*z,s*y+c*z],1)


def _sections(p, edges):
    """Locate slice centres from interpolated edge crossings, even on uneven loops."""
    length = np.ptp(p[:, 1])
    if length <= 0 or not len(edges):
        raise ValueError('Missing longitudinal span or free toe edges')
    t = (p[:, 1]-p[:, 1].min())/length
    levels = np.linspace(.14, .94, 17)
    a, b = edges.T
    rows = []
    for level in levels:
        i = (t[a] < level) != (t[b] < level)
        if i.sum() < 4:
            continue
        lo, hi = a[i], b[i]
        w = (level-t[lo])/(t[hi]-t[lo])
        hits = p[lo]+w[:, None]*(p[hi]-p[lo])
        low, high = np.min(hits, axis=0), np.max(hits, axis=0)
        if min((high-low)[[0, 2]]) > .01:
            rows.append([level, low[0], high[0], low[2], high[2]])
    rows = np.asarray(rows)
    if len(rows) < 10 or rows[0, 0] > .3 or rows[-1, 0] < .8:
        raise ValueError('Check the toe patch, section coverage or orientation')
    left, right, bottom, top = [np.interp(t, rows[:, 0], col) for col in rows.T[1:]]
    u = np.clip((2*p[:, 0]-left-right)/(right-left), -1., 1.)
    v = np.clip((2*p[:, 2]-bottom-top)/(top-bottom), -1., 1.)
    return t, u, v, rows


def forms(rest, edges, toes):
    """Return (base, on_spread) dictionaries. Add the latter with s*(2-s), s in [0,1].

    Weight gap12 ... gap45 by pair_weight(value, flex), other fields directly.
    The fields assume a roughly forward-pointing foot. They do not solve
    collisions, retarget a skeleton or predict ground pressure. Recheck
    range and support on the final, subdivided mesh of each character.
    """
    p = np.asarray(rest, dtype=float)
    edges = np.asarray(edges)
    groups = [np.asarray(i) for i in toes]
    if (p.ndim != 2 or p.shape[1] != 3 or not np.isfinite(p).all()
            or edges.ndim != 2 or edges.shape[1] != 2 or not len(edges)
            or edges.dtype.kind not in 'iu' or edges.min() < 0 or edges.max() >= len(p)):
        raise ValueError('Expected finite XYZ points and valid edge indices')
    if len(groups) != 5 or any(g.ndim != 1 or g.dtype.kind not in 'iu' or len(g) < 12 for g in groups):
        raise ValueError('Provide five indexed toe patches, big toe first')
    ids = np.concatenate(groups)
    if (ids.min() < 0 or ids.max() >= len(p) or len(np.unique(ids)) != len(ids)
            or min(np.diff([np.median(p[g, 0]) for g in groups])) <= 0):
        raise ValueError('Check toe order, overlap and index bounds')
    length = p[ids, 1].max()
    if length <= 0 or min(p[g, 1].min() for g in groups) < length*.5:
        raise ValueError('Check heel origin and forward axis')
    scale = length/240.
    x, y, z = p.T/scale
    trunk = np.ones(len(p), bool)
    trunk[ids] = False
    base, opening = {}, {}

    def put(name, axis, values, selection=None, out=base):
        disp = np.zeros_like(p)
        if selection is None:
            disp[trunk, axis] = scale*values[trunk]
        else:
            disp[selection, axis] = scale*values
        out[name] = disp

    # The outer border stays low. Vary vault, top volume and side outline separately.
    free = _ease(z, 1.1, 4.8)
    mid = _bell((y-99)/42)*_ease(y, 46, 75)*_ease(y, 159, 133)
    side = np.tanh(x/16)*_ease(abs(x), 6, 25)
    put('arch', 2, 4.3*mid*free*_ease(-x, -10, 23)*_ease(z, 40, 13))
    put('waist', 0, 2.85*side*mid*_ease(z, 62, 27))
    put('instep', 2, 3.6*_bell((x+7)/25)*_bell((y-120)/37)*_ease(y, 73, 101)
        *_ease(y, 182, 150)*_ease(z, 19, 37)*_ease(z, 85, 58))
    put('heel', 0, 2.35*side*_bell((y-29)/31)*_ease(y, 85, 60)*_ease(z, 60, 27))
    put('ball', 0, 2.45*side*_bell((y-159+.14*x)/27)*_ease(y, 104, 137)
        *_ease(y+.2*x, 188, 170)*_ease(z, 53, 23))
    relief = np.zeros(len(p))
    for i, g in enumerate(groups):
        index = np.full(len(p), -1, int)
        index[g] = np.arange(len(g))
        local = index[edges]
        q = p[g]
        t, u, v, rows = _sections(q, local[(local >= 0).all(axis=1)])
        free_toe = _web_fade(q,local)
        cx = np.mean(rows[2:7, 1:3])/scale
        root = q[:, 1].min()/scale
        half = np.median(rows[:, 2]-rows[:, 1])/(2*scale)
        d = root-y
        path = cx*(.36+.64*_ease(y, 85., root-3.))
        shoulder = _bell((x-path)/(.95*half))*_bell((d-13)/13)
        ray = _bell((x-path)/(.34*half+1.12))*_bell((d-43+3*i)/27)
        # Leave the fold at the metatarsal heads free for opposing flexion.
        relief += (1.-.115*i)*(.84*shoulder+1.25*ray)*_ease(d, 9., 24.)
        if i == 4:
            # Blend a short diagonal turn into the little-toe side, not the web.
            outside = _ease(x, cx-.24*half, cx+.93*half)
            roll = _bell((d-4.)/15.)*_bell((z-10.+.32*d)/7.5)
            turn = 1.6*outside*roll*free*_ease(y, root+14, root+3)
            put('outer', 0, turn)
            base['outer'][g, 0] = scale*turn[g]
        # The pad is wider on its underside. Give the facing sidewalls room
        # only when neighbours separate. Never scale the nail bed with the pad.
        factor = min(1., half/9.)
        clear = _ease(z[g], .9, 3.)
        inside = _ease(abs(u), .54, .94)
        if i == 0:
            inside *= _ease(u, -.2, .56)
        if i == 4:
            inside *= _ease(-u, -.2, .56)
        under = _ease(v, .28, -.36)
        taper = _ease(t, .04, .255)*_ease(t, .993, .86)*free_toe
        root_mass = _bell((t-.30)/.173)*_ease(t, .59, .43)*taper*factor
        tip_mass = _bell((t-.707)/.202)*_ease(t, .34, .57)*taper*factor
        for name, mass, depth in [('root', root_mass, .73), ('pad', tip_mass, .92)]:
            key = name+str(i+1)
            lateral = mass*u*(.32+1.02*under)*_ease(v, .57, .08)
            reserve = .97*inside*_ease(v, -.88, -.34)
            put(key, 0, lateral*(1.-reserve), g)
            # The web near the joint opens less than the free tip.
            put(key, 0, lateral*reserve*_ease(t, .18, .67), g, opening)
            base[key][g, 2] = -scale*depth*mass*under*clear*(1.-.53*inside)
        cap = _ease(v, .06, .76)*_bell((t-.31)/.157)*_ease(t, .025, .2)*_ease(t, .575, .413)*free_toe
        put('joint'+str(i+1), 2, 1.24*factor*cap, g)
        put('tilt'+str(i+1), 2, -1.85*factor*cap*u, g)
        # Do not slide one facing wall along a tapering neighbour. Move the
        # central axis and nail bed first, release the sides when spread.
        length = .056*np.ptp(q[:, 1])/scale*_ease(t, .13, .54)*free_toe
        hold = inside*_ease(t, .965, .755)*_ease(v, .74, .45)
        put('length'+str(i+1), 1, length*(1.-hold), g)
        put('length'+str(i+1), 1, length*hold*_ease(t, .21, .62), g, opening)
        # Adjust only the two opposing sidewalls. Preserve the distal axis,
        # the nail surface, neighbouring gaps and the shared commissure.
        for sense in (-1, 1):
            if not 0 <= i+sense < len(groups):
                continue
            n = min(i, i+sense)+1
            gap = base.setdefault('gap'+str(n)+str(n+1),np.zeros_like(p))
            wall = _ease(sense*u, .38, .94)*_ease(v, .67, .21)*_ease(v, -.96, -.44)
            ramp = free_toe*_ease(t, .18, .5)*_ease(t, .99, .84)
            gap[g, 0] = -sense*scale*.57*wall*ramp*min(1.,half/7.)
    put('relief', 2, relief*_ease(y, 94., 126.)*_ease(z, 10., 20.)*_ease(abs(x), 44., 35.))
    return base, opening
