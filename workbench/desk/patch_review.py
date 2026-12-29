"""Read-only local comparisons of matched, opaque, 8-bit sRGB images.

Pass anonymous HxWx3 arrays. Coordinates start at the top left of the
calibration frame (width, height). Verify pose, lighting and crop upstream.
These cues describe image contrast and light bands only, never geometry.
"""
import numpy as np


def _scale(images, frame):
    if any(not isinstance(a, np.ndarray) or a.dtype != np.uint8 or
           a.ndim != 3 or a.shape[2] != 3 for a in images):
        raise ValueError('Expected opaque RGB uint8 arrays')
    h, w, _ = images[0].shape
    if any(a.shape != images[0].shape for a in images):
        raise ValueError('Use equal image sizes within a comparison')
    fw, fh = frame
    if min(fw, fh) <= 0 or w < fw or h < fh or abs(h - w * fh / fw) > 1:
        raise ValueError('Use the calibrated frame or a proportional larger image')
    return w / fw


def _pixel(i, scale):
    if not isinstance(i, (int, np.integer)) or i < 0:
        raise ValueError('Use nonnegative integer pixel coordinates')
    return int(round((i + .5) * scale - .5))


def _luma(image, x, top, bottom, half_width):
    h, w, _ = image.shape
    if x < half_width or x + half_width >= w or top < 0 or bottom >= h:
        raise ValueError('A sample window extends outside the image')
    return image[top:bottom+1, x-half_width:x+half_width+1] @ [.2126, .7152, .0722]


def _rms(a):
    return float(np.sqrt(np.mean(a * a)))


def folds(reference, candidate, centers, *, frame):
    """Compare vertical texture over 19x29 patches at the calibrated scale."""
    scale = _scale((reference, candidate), frame)
    rx, ry, gap = (round(v * scale) for v in (9, 14, 5))
    points = [(_pixel(x, scale), _pixel(y, scale)) for x, y in centers]
    if not points or len(points) != len(set(points)):
        raise ValueError('Supply distinct patch centers')

    def residual(image):
        a = _luma(image, x, y-ry-gap, y+ry+gap, rx)
        return a[gap:-gap] - .5 * (a[:-2*gap] + a[2*gap:])

    patches = []
    for x, y in points:
        a, b = residual(reference), residual(candidate)
        ref, new, change = _rms(a), _rms(b), _rms(b-a)
        # Require both an absolute change and a relative change on textured skin.
        limit = max(1., .2 * ref)
        if abs(new - ref) > limit:
            state = 'stronger' if new > ref else 'weaker'
        else:
            state = 'near' if change <= 1 else 'uncertain'
        patches.append(dict(center=[x, y], reference=round(ref, 6), candidate=round(new, 6),
                            delta_rms=round(change, 6), state=state))
    votes = [p['state'] for p in patches]
    if np.array_equal(reference, candidate):
        status = 'tie'
    elif all(v == 'near' for v in votes):
        status = 'near'
    elif votes.count('stronger') > len(votes)/2 and 'weaker' not in votes:
        status = 'stronger'
    elif votes.count('weaker') > len(votes)/2 and 'stronger' not in votes:
        status = 'weaker'
    else:
        status = 'uncertain'
    review = status in ('stronger', 'weaker')
    return dict(status=status, patches=patches,
                action='分开检查凹凸与纹内底色，一次只动一层。' if review else
                       '保留底稿。逐窗查看局部差异，不凭均值选稿。',
                stop='第二姿态或高清原图的方向相反时停用小样筛查。回到参照范围后停止追加强度。')


def bands(reference, baseline, candidate, columns, rows, *, frame):
    """Compare 19x11 moving means over an inclusive row range against a design."""
    scale = _scale((reference, baseline, candidate), frame)
    rx, ry = round(9 * scale), round(5 * scale)
    first, last = (_pixel(y, scale) for y in rows)
    xs = [_pixel(x, scale) for x in columns]
    if first >= last or not xs or len(xs) != len(set(xs)):
        raise ValueError('Supply distinct columns and an increasing row range')

    def profile(image):
        a = _luma(image, x, first-ry, last+ry, rx)
        values = np.convolve(a.mean(axis=1), np.ones(2*ry+1)/(2*ry+1), 'valid')
        peak = int(values.argmax())
        near = np.flatnonzero(values >= values[peak] - 1) + first
        blocks = np.split(near, np.flatnonzero(np.diff(near) > 1) + 1)
        return dict(peak=first+peak, luma=round(float(values[peak]), 3),
                    spans=[[int(b[0]), int(b[-1])] for b in blocks])

    same = np.array_equal(baseline, candidate)
    lines = []
    for x in xs:
        ref, base, new = map(profile, (reference, baseline, candidate))
        before, after = base['peak'] - ref['peak'], new['peak'] - ref['peak']
        lo, hi = ref['spans'][0][0], ref['spans'][-1][1]
        left, right = new['spans'][0][0], new['spans'][-1][1]
        # Multiple close maxima can agree on a direction but disagree on location.
        if same:
            state = 'tie'
        elif any(p['peak'] in (first, last) for p in (ref, base, new)) or (
                left < lo and right > hi) or len(ref['spans']) > 1:
            state = 'uncertain'
        elif (before > ry and right < lo) or (before < -ry and left > hi):
            state = 'overshoot'
        elif abs(after-before) <= ry and ((before > ry and left > hi) or
                                          (before < -ry and right < lo)):
            state = 'stalled'
        else:
            state = 'uncertain'
        lines.append(dict(x=x, reference=ref, baseline=base, candidate=new, state=state))
    states = {line['state'] for line in lines}
    status = 'tie' if same else ('review' if states & {'overshoot', 'stalled'} else 'uncertain')
    return dict(status=status, columns=lines,
                action='暂停同方向加厚。先查反向掠射灰模、截面与遮挡，再拆看反光和凹凸。'
                       if status == 'review' else '保留底稿。多峰或边缘峰需换光复核。',
                stop='多峰跨越目标时不选单峰。两档均过冲或未带动相邻区域时停止加厚。')
