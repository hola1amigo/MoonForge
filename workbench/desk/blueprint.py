"""Read widths in the silhouette of one form. Landmarks are (x, y) in pixels."""
import numpy as np


def profile(mask, start, end, fractions, half_span):
    """Sample the connected foreground through the axis, perpendicular to it.

    The caller supplies a 2-D boolean silhouette and two corresponding landmarks.
    Return None where clipped, ambiguous at the search limit, or missing.
    """
    mask = np.asarray(mask)
    if mask.ndim != 2 or mask.dtype != np.bool_:
        raise ValueError('Expected a 2-D boolean silhouette')
    axis = np.asarray([start, end], float)
    if axis.shape != (2, 2) or not np.isfinite(axis).all():
        raise ValueError('Expected two finite pixel coordinates')
    dx, dy = axis[1] - axis[0]
    length = np.hypot(dx, dy)
    if length < 1 or not isinstance(half_span, int) or half_span < 1:
        raise ValueError('Use distinct landmarks and a positive integer half_span')
    h, w = mask.shape
    normal = np.array([dy, -dx]) / length
    offsets = np.arange(-half_span, half_span + 1)[:, None] * normal
    rows = []
    for t in fractions:
        if not 0 <= t <= 1:
            raise ValueError('Fractions must lie in [0, 1]')
        xy = np.rint(axis[0] + t * (axis[1] - axis[0]) + offsets).astype(int)
        x, y = xy.T
        valid = (x >= 0) & (x < w) & (y >= 0) & (y < h)
        on = np.zeros(len(xy), bool)
        on[valid] = mask[y[valid], x[valid]]
        run = np.flatnonzero(np.diff(np.r_[False, on, False])).reshape(-1, 2)
        part = next(((a,b) for a,b in run if a <= half_span < b), None)
        if part is None or part[0] == 0 or part[1] == len(xy) or not (valid[part[0]-1] and valid[part[1]]):
            rows.append(None)
            continue
        a,b = part
        rows.append(dict(t=float(t), width=int(b-a), span=xy[[a,b-1]].tolist()))
    return rows
