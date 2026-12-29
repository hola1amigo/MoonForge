"""Orthographic mesh outlines and bounded control fitting with saved-precision readback."""
from math import cos, isclose, isfinite, radians, sin

import numpy as np

from control_fit import assess, contour, refine


def project_arc(xyz, edges, rows, angle=0., span=1):
    """Return actual left/right x and signed turns in degrees around the y axis.

    Coordinates and rows share one unit. The angle is in degrees. The two outputs
    have shapes (2, len(rows)) and (2, len(rows) - 2*span), respectively.
    """
    p = np.asarray(xyz, dtype=float)
    if p.ndim != 2 or p.shape[1] != 3 or not np.isfinite(p).all() or not isfinite(angle):
        raise ValueError('Expected finite 3D coordinates and angle')
    a = radians(angle)
    uv = np.column_stack((p[:, 0]*cos(a) + p[:, 2]*sin(a), p[:, 1]))
    bounds, turns = contour(uv, edges, rows, span)
    # contour() gives outward distances. Here both sides increase to the right.
    bounds[0] *= -1
    turns[0] *= -1
    return bounds, turns


def crop_profile(rows, outward, last_visible, span):
    """Measure the visible crest and the full profile beyond a photographic crop.

    Sample the same rows in every pose. The outward coordinate increases away from
    the body. The returned secant turn is in degrees over two adjacent spans.
    """
    y, x = (np.asarray(v, dtype=float) for v in (rows, outward))
    if (y.ndim != 1 or x.shape != y.shape or not np.isfinite(x).all()
            or not np.isfinite(y).all() or np.any(np.diff(y) <= 0)
            or type(span) is not int or span < 1 or not isfinite(last_visible)):
        raise ValueError('Use matching finite samples at increasing rows')
    cut = int(np.searchsorted(y, last_visible, side='right')) - 1
    if cut < 2*span or cut+span >= len(y):
        raise ValueError('Sample both sides of the crop')
    angles = np.degrees(np.arctan2(x[span:]-x[:-span], y[span:]-y[:-span]))
    turn = np.abs(angles[span:]-angles[:-span])
    peak, full = int(np.argmax(x[:cut+1])), int(np.argmax(x))
    return dict(last=float(y[cut]), visible_peak=float(y[peak]), peak=float(y[full]),
                drop=float(x[peak]-x[cut]), extra=float(x[full]-x[peak]),
                full_turn=float(turn.max()), turn_row=float(y[int(np.argmax(turn))+span]))


def fit_arc(sample, start, trials, goals, protect, *, digits=2):
    """Fit training rows only, then remeasure a single rounded proposal and restore.

    sample(absolute_controls) must refresh the mesh and return scalar measurements
    in fixed units. Extra fields appear in readback but never enter the solver.
    The caller must verify topology and full coordinate restoration in sample.
    Only trial controls are rounded. A review still needs independent views.
    """
    if type(digits) != int or digits < 0:
        raise ValueError('Expected nonnegative decimal precision')
    report = refine(sample, start, trials, goals, protect)
    if report['status'] != 'review':
        return report
    values = dict(start)
    for k, end in trials.items():
        value = round(report['values'][k], digits)
        if not min(start[k], end) <= value <= max(start[k], end):
            report['status'] = 'stop_rounding_range'
            return report
        values[k] = value
    try:
        measured = dict(sample(dict(values)))
        check = assess(report['baseline'], measured, goals, protect)
    finally:
        back = sample(dict(start))
        if any(not isclose(back[k], v, rel_tol=1e-9, abs_tol=1e-9)
               for k, v in report['baseline'].items()):
            raise RuntimeError('Rounded proposal did not restore the baseline')
    report.update(quantized=values, readback=measured, rounded_check=check,
                  status='review' if check['within'] else 'stop_quantized')
    return report
