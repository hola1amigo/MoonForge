"""Conservative 2-D contour registration for paired open silhouettes. NumPy only."""
import numpy as np

EPS = 1e-8


def _points(xy, *, edge=False):
    a = np.asarray(xy, dtype=float)
    if a.ndim != 2 or a.shape[1] != 2 or len(a) < (2 if edge else 4):
        raise ValueError("Expected an N x 2 edge (N >= 2) or anchor set (N >= 4)")
    finite = np.isfinite(a).all(axis=1)
    if edge:
        if not (finite | np.isnan(a).all(axis=1)).all() or not (finite[1:] & finite[:-1]).any():
            raise ValueError("Edges need a finite segment. Use [NaN, NaN] to split runs")
    elif not finite.all() or len(np.unique(a, axis=0)) != len(a):
        raise ValueError("Anchors must be finite and unique")
    return a[:, 0] + 1j * a[:, 1]


def _fit(p, q, error):
    pc, qc = p - p.mean(), q - q.mean()
    denom = np.vdot(pc, pc).real
    a = np.vdot(pc, qc) / denom
    b = q.mean() - a*p.mean()
    if abs(a) < EPS:
        raise ValueError("Degenerate fitted scale")

    def radius(z):
        # Complex linear weights propagate a bounded target-space residual
        # at each anchor, including rotations far from the centroid.
        w = 1/len(p) + (np.asarray(z)[..., None] - p.mean()) * pc.conj() / denom
        return error * np.abs(w).sum(axis=-1)

    return a, b, radius


def _cross(z, rows, radius):
    """Bounds of x where the uncertain polyline can intersect each scanline."""
    lo = np.full(len(rows), np.inf)
    hi = -lo
    complete = np.zeros(len(rows), bool)
    for run in np.split(np.arange(len(z)), np.flatnonzero(~np.isfinite(z))):
        run = run[np.isfinite(z[run])]
        if len(run) < 2:
            continue
        x, y, r = z[run].real, z[run].imag, radius[run]
        # At least one continuous run must span y even after perturbation.
        complete |= (rows >= min(y+r)-EPS) & (rows <= max(y-r)+EPS)
        pad = np.maximum(r[:-1], r[1:])
        begin = np.searchsorted(rows, np.minimum(y[:-1], y[1:])-pad-EPS)
        end = np.searchsorted(rows, np.maximum(y[:-1], y[1:])+pad+EPS, side="right")
        n = end-begin
        seg = np.repeat(np.arange(len(n)), n)
        i = np.arange(len(seg)) + np.repeat(end - np.cumsum(n), n)
        dy = np.diff(y)[seg]
        u = rows[i]-y[seg]
        d = pad[seg]
        # Horizontal segments cover the whole interval, not one arbitrary end.
        t0 = np.divide(u-d, dy, out=np.zeros_like(u), where=np.abs(dy) > EPS).clip(0, 1)
        t1 = np.divide(u+d, dy, out=np.ones_like(u), where=np.abs(dy) > EPS).clip(0, 1)
        xx = x[seg] + np.diff(x)[seg] * t0
        yy = x[seg] + np.diff(x)[seg] * t1
        np.minimum.at(lo, i, np.minimum(xx, yy)-d)
        np.maximum.at(hi, i, np.maximum(xx, yy)+d)
    return lo, hi, complete


def _slice(z, rows):
    lo, hi, covered = _cross(z, rows, np.zeros(len(z)))
    multi = covered & (hi-lo > EPS)
    return np.where(covered & ~multi, lo, np.nan), multi


def assess(source_anchors, target_anchors, source_edge, target_edge, rows, *,
           anchor_error, edge_error, visible):
    """Return signed horizontal residuals in target pixels and conservative bounds.

    Edges are open XY polylines. Insert [NaN, NaN] between disconnected runs.
    anchor_error is the combined match tolerance per anchor, in target pixels.
    edge_error is combined horizontal localization error (scalar or per row).
    visible must attest that the same boundary is visible on both sides.
    """
    p, q = _points(source_anchors), _points(target_anchors)
    s, t = _points(source_edge, edge=True), _points(target_edge, edge=True)
    y = np.asarray(rows, float)
    visible = np.asarray(visible)
    if p.shape != q.shape or y.ndim != 1 or not y.size or not np.isfinite(y).all() or (np.diff(y) <= 0).any():
        raise ValueError("Need paired anchors and strictly increasing finite rows")
    if visible.shape != y.shape or visible.dtype != bool:
        raise ValueError("A boolean visibility mask is required for every row")
    e = np.broadcast_to(np.asarray(edge_error, float), y.shape)
    if not np.isfinite(e).all() or (e < 0).any() or not np.isfinite(anchor_error) or anchor_error < 0:
        raise ValueError("Uncertainties must be finite and nonnegative")

    tx, multi = _slice(t, y)
    source, low, high, matrices, held, limits = [], [], [], [], [], []
    for j in range(-1, len(p)):
        keep = np.arange(len(p)) != j
        a, b, radius = _fit(p[keep], q[keep], anchor_error)
        matrices.append([a.real, a.imag, b.real, b.imag])
        if j >= 0:
            held.append(abs(a*p[j]+b-q[j]))
            limits.append(anchor_error + radius(p[j]))
        z = a*s+b
        sx, many = _slice(z, y)
        source.append(sx)
        multi |= many
        if anchor_error:
            left, right, complete = _cross(z, y, radius(s))
            left[~complete] = right[~complete] = np.nan
        else:
            left = right = sx
        low.append(tx-right-e)
        high.append(tx-left+e)

    source = np.array(source)
    delta = tx-source
    lo, hi = np.min(low, axis=0), np.max(high, axis=0)
    held, limits = np.array(held), np.array(limits)
    conflict = bool((held > limits+EPS).any())
    flip = (delta[1:].min(axis=0) < -EPS) & (delta[1:].max(axis=0) > EPS)
    absent = ~np.isfinite(delta).all(axis=0) | ~np.isfinite(lo) | ~np.isfinite(hi)
    reason = np.select(
        [~visible, multi, absent, np.full(len(y), conflict), flip,
         np.max(abs(delta), axis=0) <= EPS, (lo <= EPS) & (hi >= -EPS)],
        ["occluded", "multiple_crossings", "unsupported", "anchor_conflict",
         "unstable_direction", "unchanged", "below_error"], default="accepted")
    lo[multi | absent] = hi[multi | absent] = np.nan
    return dict(rows=y, dx=delta[0], low=lo, high=hi, ok=reason == "accepted",
                reason=reason, loo_flip=flip, held_error=held, held_limit=limits,
                matrices=np.array(matrices), source_x=source, target_x=tx)

