"""Locate a scaled crop in a short local constant-frame-rate preview, read-only."""
import argparse
import heapq
import json
import math
from pathlib import Path
import cv2
import numpy as np


def templates(crop, widths):
    for w in sorted(set(map(round, widths))):
        h = round(w * crop.shape[0] / crop.shape[1])
        if min(w, h) < 8:
            continue
        t = cv2.resize(crop, (w, h), interpolation=cv2.INTER_AREA)
        if t.std() > 2:
            yield t


def score(image, bank):
    best = (-2., 0)
    for t in bank:
        h, w = t.shape
        if h <= image.shape[0] and w <= image.shape[1]:
            peak = cv2.minMaxLoc(cv2.matchTemplate(image, t, cv2.TM_CCOEFF_NORMED))[1]
            if math.isfinite(peak):
                best = max(best, (peak, w))
    if not best[1]:
        raise ValueError('No textured crop fits the frame. Include more of the subject.')
    return best


def locate(still, video, first=1):
    """Return the top three candidates. Scores measure visual agreement, not identity."""
    ref = cv2.imdecode(np.fromfile(Path(still), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
    if ref is None or min(ref.shape) < 32:
        raise ValueError('Unreadable or tiny screenshot')
    h, w = ref.shape
    # Discard the outer margins where video player controls commonly appear.
    crop = ref[h//8:h-h//8, w//8:w-w//8]
    if crop.std() <= 2:
        raise ValueError('The middle of this screenshot has too little contrast')
    path = Path(video)
    if not path.is_file():
        raise FileNotFoundError(path)
    cap = cv2.VideoCapture(str(path.resolve()))
    pool = []
    n = 0
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        if not cap.isOpened() or not math.isfinite(fps) or fps <= 0:
            raise ValueError('Cannot decode preview or read its frame rate')
        bank = list(templates(crop, np.arange(18, 115, 4)))
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            height, width = frame.shape[:2]
            small = cv2.resize(frame, (128, round(128*height/width)), interpolation=cv2.INTER_AREA)
            value, size = score(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), bank)
            if len(pool) < 9 or value > pool[0][0]:
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                if width > 576:
                    gray = cv2.resize(gray, (576,round(576*height/width)), interpolation=cv2.INTER_AREA)
                heapq.heappush(pool, (value, n, size, gray))
                if len(pool) > 9:
                    heapq.heappop(pool)
            n += 1
    finally:
        cap.release()
    if not n:
        raise ValueError('The preview has no readable frames')
    ranks = []
    for _, index, size, image in pool:
        scale = image.shape[1]/128
        value, _ = score(image, templates(crop, np.arange((size-3)*scale,(size+3)*scale+1)))
        ranks.append(dict(frame=first+index, seconds=round(index/fps,4), score=round(value,5)))
    ranks.sort(key=lambda r: (-r['score'], r['frame']))
    return dict(frames_read=n, fps=round(fps,5), candidates=ranks[:3])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('screenshot', type=Path)
    parser.add_argument('video', type=Path)
    parser.add_argument('--first', type=int, default=1, help='Scene frame at the start of the preview')
    args = parser.parse_args()
    print(json.dumps(locate(args.screenshot, args.video, args.first), indent=2))
