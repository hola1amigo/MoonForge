"""Probe a few coupled controls, remeasure one bounded suggestion, leave the source at rest."""
from math import isclose, isfinite


def contour(projected, edges, rows, span):
    """Horizontal intersections and signed turning angles on both outer silhouettes.

    Supply projected (x, y) points in equal units, mesh edges and increasing row
    positions. span is the number of rows on each side of a measurement.
    """
    import numpy as np
    p, e, r = map(np.asarray, (projected, edges, rows))
    if (p.ndim != 2 or p.shape[1] != 2 or e.ndim != 2 or e.shape[1] != 2
            or e.dtype.kind not in 'iu' or not e.size or e.min()<0 or e.max()>=len(p)
            or r.ndim != 1 or not np.isfinite(p).all() or not np.isfinite(r).all()
            or type(span) != int or span<1 or len(r)<=2*span or (np.diff(r)<=0).any()):
        raise ValueError('Check mesh, projected points and row window')
    # Allocate only the rows crossed by an edge. A shared endpoint belongs to one interval.
    x,y = p.T
    a,b = e.T
    i,j = np.searchsorted(r,y).take(e).T
    lo,hi = np.minimum(i,j),np.maximum(i,j)
    use = hi>lo
    n = (hi-lo)[use]
    ids = np.repeat(np.flatnonzero(use),n)
    line = np.repeat(lo[use]-(n.cumsum()-n),n)+np.arange(len(ids))
    a,b = a[ids],b[ids]
    cross = x[a]+(r[line]-y[a])*(x[b]-x[a])/(y[b]-y[a])
    bounds = np.full((2,len(r)),-np.inf)
    np.maximum.at(bounds[0],line,-cross)
    np.maximum.at(bounds[1],line,cross)
    if not np.isfinite(bounds).all():
        raise ValueError('Missing silhouette rows. Check the crop and camera.')
    angles = np.degrees(np.arctan2(bounds[:,span:]-bounds[:,:-span],r[span:]-r[:-span]))
    return bounds, angles[:,span:]-angles[:,:-span]


def _number(v):
    if type(v) not in (int, float) or not isfinite(v):
        raise ValueError('Expected a finite measurement')
    return v


def assess(base, measured, goals, protect):
    """Goals are (target, tolerance) pairs. Protection limits are absolute changes."""
    if not goals or goals.keys() & protect.keys():
        raise ValueError('Specify distinct goals and protected measurements')
    errors, drift = {}, {}
    for k in [*goals, *protect]:
        a, b = _number(base[k]), _number(measured[k])
        target, tol = goals[k] if k in goals else (a, protect[k])
        if _number(tol) <= 0:
            raise ValueError('Expected a positive tolerance for '+k)
        errors[k] = (b - _number(target)) / tol
        drift[k] = b - a
    missed = [k for k in goals if abs(errors[k]) > 1]
    worse = [k for k in goals if abs(measured[k]-goals[k][0]) > abs(base[k]-goals[k][0])+1e-9]
    blocked = [k for k in protect if abs(errors[k]) > 1]
    return dict(missed=missed, worse=worse, blocked=blocked, delta=drift,
                within=not (missed or worse or blocked))


def refine(sample, start, trials, goals, protect):
    """sample(absolute_values) sets ALL knobs and reads the evaluated model in fixed units.

    Caller supplies legal trial endpoints on a disposable copy. Treat 'review' as a
    prompt to check unseen views, never as permission to publish.
    """
    if not trials or not trials.keys() <= start.keys():
        raise ValueError('Expected trial endpoints for known controls')
    for v in [*start.values(), *trials.values()]:
        _number(v)
    if any(v == start[k] for k, v in trials.items()):
        raise ValueError('A trial must change its control')
    keys = [*goals, *protect]
    def read(values):
        measurements = sample(dict(values))
        return {k: _number(measurements[k]) for k in keys}

    base = read(start)
    initial = assess(base, base, goals, protect)
    report = dict(start=dict(start), baseline=base, goals=goals, protect=protect,
                  initial=initial, probes={}, inactive=[], status='within')
    if initial['within']:
        return report

    def restored():
        back = read(start)
        if any(not isclose(back[k], base[k], rel_tol=1e-9, abs_tol=1e-9) for k in keys):
            raise RuntimeError('Baseline did not restore. Discard this batch.')

    # Columns are measured displacements in tolerance units. Never extrapolate.
    scales = {k: goals[k][1] if k in goals else protect[k] for k in keys}
    columns = {}
    for k, value in trials.items():
        try:
            row = read({**start, k: value})
        finally:
            restored()
        report['probes'][k] = dict(value=value, measured=row, check=assess(base, row, goals, protect))
        col = [(row[i]-base[i])/scales[i] for i in keys]
        if max(map(abs, col)) < 1e-8:
            report['inactive'].append(k)
        else:
            columns[k] = col

    residual = [(goals[i][0]-base[i])/scales[i] if i in goals else 0. for i in keys]
    weights = dict.fromkeys(columns, 0.)
    for _ in range(150):
        peak = 0.
        for k, col in columns.items():
            step = sum(x*r for x,r in zip(col,residual)) / sum(x*x for x in col)
            step = min(1.-weights[k], max(-weights[k], step))
            weights[k] += step
            residual = [r-step*x for x,r in zip(col,residual)]
            peak = max(peak, abs(step))
        if peak < 1e-7:
            break
    values = {k: v+(trials[k]-v)*weights[k] if k in weights else v for k,v in start.items()}
    predicted = {i: base[i]+scales[i]*sum(weights[k]*c[j] for k,c in columns.items())
                 for j,i in enumerate(keys)}
    check = assess(base, predicted, goals, protect)
    report.update(values=values, predicted=predicted, forecast=check)
    if not check['within']:
        report['status'] = 'stop_prediction'
        return report
    try:
        measured = read(values)
    finally:
        restored()
    check = assess(base, measured, goals, protect)
    report.update(measured=measured, check=check, status='review' if check['within'] else 'stop_measured')
    return report
