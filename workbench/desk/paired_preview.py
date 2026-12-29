"""Strict local study inputs and deterministic paired previews. No user input is executed."""
from pathlib import Path
from contextlib import contextmanager
import hashlib
import json
import math
import time


def unique(items):
    result = {}
    for name, value in items:
        if name in result:
            raise ValueError(f'Duplicate key: {name}')
        result[name] = value
    return result


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'), object_pairs_hook=unique)


def number(v, lo, hi):
    if type(v) not in (float, int) or not lo <= v <= hi or not math.isfinite(v):
        raise ValueError(f'Expected a finite number in [{lo}, {hi}]')
    return float(v)


def recipe(data, schema, digest, controls, limits):
    """Validate a complete saved pose. Caller merges local edits before this boundary."""
    if not isinstance(data, dict) or set(data) != {'schema','source','controls','pose','pressure'}:
        raise ValueError('Incomplete or unknown study fields')
    if data['schema'] != schema or data['source'] != digest:
        raise ValueError('Study schema or source mismatch')
    form, pose = data['controls'], data['pose']
    if not isinstance(form, dict) or set(form) != set(controls):
        raise ValueError('Expected exactly the source form controls')
    if not isinstance(pose, list) or len(pose) != len(limits):
        raise ValueError('Missing or extra motion values')
    return dict(schema=schema, source=digest, controls={k:number(form[k], -1, 1) for k in controls},
                pose=[number(v, *bounds) for v, bounds in zip(pose, limits)],
                pressure=number(data['pressure'], 0, 1))


def merge_controls(original, updates):
    """Return a full form. Leave unmentioned controls untouched, and fail on unknown names."""
    if (not isinstance(updates, dict) or not updates or not isinstance(original, dict)
            or not set(updates) <= set(original)):
        raise ValueError('Provide one or more known form controls')
    merged = original.copy()
    merged.update({key: number(v, -1, 1) for key, v in updates.items()})
    return merged


def configure(scene, backend, width, height, samples, seed, persistent=True):
    """Configure a background copy. Require the selected device instead of hiding fallback."""
    import bpy
    if backend not in ('CPU','OPTIX','CUDA'):
        raise ValueError('Expected CPU, OPTIX or CUDA')
    if not all(type(v) is int and v > 0 for v in (width,height,samples)):
        raise ValueError('Invalid render dimensions or samples')
    scene.render.engine = 'CYCLES'
    prefs = bpy.context.preferences.addons['cycles'].preferences
    if backend == 'CPU':
        scene.cycles.device = 'CPU'
        names = ['CPU']
    else:
        prefs.compute_device_type = backend
        prefs.get_devices_for_type(backend)
        names = []
        for dev in prefs.devices:
            dev.use = dev.type == backend
            if dev.use:
                names.append(dev.name)
        if not names:
            raise RuntimeError(f'{backend} unavailable')
        scene.cycles.device = 'GPU'
    render = scene.render
    render.threads_mode = 'FIXED'
    render.threads = 3
    render.use_persistent_data = persistent
    render.resolution_x, render.resolution_y = width, height
    render.resolution_percentage = 100
    render.use_border = render.use_crop_to_border = False
    render.image_settings.file_format = 'PNG'
    render.image_settings.color_mode = 'RGB'
    render.image_settings.color_depth = '8'
    scene.cycles.samples = samples
    scene.cycles.seed = seed
    scene.cycles.use_animated_seed = False
    scene.cycles.use_adaptive_sampling = False
    return dict(backend=backend, devices=names, width=width, height=height, samples=samples,
                seed=seed, threads=render.threads, persistent=bool(persistent),
                denoiser=scene.cycles.denoiser if scene.cycles.use_denoising else None)


@contextmanager
def region(scene, rect=None):
    """Optional top-left pixel crop, expressed in the unchanged full camera frame."""
    r = scene.render
    if rect is None:
        yield
        return
    x0,y0,x1,y1 = rect
    w,h = r.resolution_x, r.resolution_y
    if (not all(type(v) is int for v in rect) or not 0 <= x0 < x1 <= w or
            not 0 <= y0 < y1 <= h or r.resolution_percentage != 100):
        raise ValueError('Crop is outside a full-size camera frame')
    names = ['use_border','use_crop_to_border','border_min_x','border_max_x','border_min_y','border_max_y']
    old = [getattr(r, k) for k in names]
    try:
        r.use_border = r.use_crop_to_border = True
        r.border_min_x, r.border_max_x = x0/w, x1/w
        r.border_min_y, r.border_max_y = (h-y1)/h, (h-y0)/h
        yield
    finally:
        for name, value in zip(names,old):
            setattr(r, name, value)


def still(scene, dest, rect=None):
    import bpy
    dest = Path(dest)
    if dest.suffix != '.png' or dest.exists():
        raise ValueError('Use a fresh PNG destination')
    previous = scene.render.filepath
    start = time.perf_counter()
    try:
        with region(scene, rect):
            scene.render.filepath = str(dest.resolve())
            if bpy.ops.render.render(write_still=True) != {'FINISHED'}:
                raise RuntimeError('Render did not finish')
        data = dest.read_bytes()
        if not data.startswith(b'\x89PNG\r\n\x1a\n'):
            raise RuntimeError('Missing PNG output')
        size = [int.from_bytes(data[n:n+4],'big') for n in (16,20)]
        expected = [scene.render.resolution_x,scene.render.resolution_y]
        if rect:
            expected = [rect[2]-rect[0],rect[3]-rect[1]]
        if size != expected:
            raise RuntimeError(f'Unexpected image size {size}, expected {expected}')
        return dict(file=dest.name, seconds=round(time.perf_counter()-start,4), size=size,
                    sha256=hashlib.sha256(data).hexdigest())
    finally:
        scene.render.filepath = previous
