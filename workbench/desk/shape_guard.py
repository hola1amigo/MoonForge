"""Keep a chosen region in a registered mesh. Inputs are index-matched millimetres."""
import numpy as np


def _selection(mask, size):
    selected = np.asarray(mask)
    if selected.dtype.kind != 'b' or selected.shape != (size,) or not selected.any():
        raise ValueError('Expected a non-empty boolean selection on the baseline')
    return selected


def expand(mask, polygons):
    """Include the vertices of every incident face, exactly one ring per call."""
    original = _selection(mask, len(mask))
    padded = original.copy()
    for face in polygons:
        ids = np.asarray(getattr(face, 'vertices', face))
        if (ids.ndim != 1 or ids.dtype.kind not in 'iu' or len(ids) < 3
                or ids.min() < 0 or ids.max() >= len(original)):
            raise ValueError('Polygon does not match the baseline cage')
        if original[ids].any():
            padded[ids] = True
    return padded


def protect_delta(delta, locked):
    """Suppress proposed cage edits on a prepared selection without mutating input."""
    change = np.asarray(delta)
    if (change.ndim != 2 or change.shape[1] != 3 or change.dtype.kind != 'f'
            or not np.isfinite(change).all()):
        raise ValueError('Expected finite floating point N x 3 displacements')
    allowed = change.copy()
    allowed[_selection(locked, len(change))] = 0.
    return allowed


def compare(reference, candidate, mask=None):
    """Return peak displacement, its original index and affected sample count.

    The caller verifies topology and pose correspondence. Reuse rest-space masks
    after deformation. The noise floor is for counts, not a design tolerance.
    """
    a, b = (np.asarray(points, dtype=float) for points in (reference, candidate))
    if a.shape != b.shape or a.ndim != 2 or a.shape[1] != 3 or not len(a):
        raise ValueError('Expected two non-empty index-matched N x 3 arrays')
    if not np.isfinite(a).all() or not np.isfinite(b).all():
        raise ValueError('Non-finite mesh coordinates')
    ids = np.arange(len(a)) if mask is None else np.flatnonzero(_selection(mask, len(a)))
    distance = np.linalg.norm(b[ids] - a[ids], axis=1)
    if not np.isfinite(distance).all():
        raise ValueError('Invalid displacement')
    peak = int(distance.argmax())
    return dict(count=len(ids), moved=int(np.count_nonzero(distance > 1e-5)),
                peak_mm=float(distance[peak]), vertex=int(ids[peak]))
