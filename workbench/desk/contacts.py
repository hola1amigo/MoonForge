"""Blender contact checks on repeated poses of the same triangle meshes."""
import numpy as np
from mathutils.bvhtree import BVHTree


def _chunks(points, faces):
    """Split once for locality. Even a poor initial grouping stays conservative."""
    centers = points[faces].mean(axis=1)
    # Keep each pair's box comparison at most 1024 by 1024.
    limit = max(144, (len(faces)+1023)//1024)

    def split(ids):
        if len(ids) <= limit:
            yield ids
            return
        p = centers[ids]
        axis = np.ptp(p, axis=0).argmax()
        mid = len(ids)//2
        ids = ids[p[:,axis].argpartition(mid)]
        yield from split(ids[:mid])
        yield from split(ids[mid:])

    return list(split(np.arange(len(faces))))


def prepare(points, surfaces, pairs):
    """Return check(xyz) -> {(a,b): [(face_in_a,face_in_b), ...]}.

    points and each xyz are Nx3 in a common space. surfaces maps names to
    integer Mx3 triangles indexing that array. Rebuild on any topology or
    indexing change, even when the vertex count happens to stay constant.
    """
    points = np.asarray(points, dtype='f')
    if points.ndim != 2 or points.shape[1] != 3:
        raise ValueError('Expected an Nx3 point array')
    count = len(points)
    pairs = tuple((a,b) for a,b in pairs)
    if not pairs or any(a == b for a,b in pairs):
        raise ValueError('Specify at least one pair of distinct surfaces')
    groups, spans, vertices = {}, {}, []
    for name in dict.fromkeys(n for pair in pairs for n in pair):
        f = np.asarray(surfaces[name])
        if (f.ndim != 2 or f.shape[1] != 3 or not len(f) or f.dtype.kind not in 'iu'
                or f.min() < 0 or f.max() >= count):
            raise ValueError(f'Invalid triangle indices for {name}')
        if not np.isfinite(points[f]).all():
            raise ValueError(f'Non-finite point on {name}')
        f = f.astype(np.intp)
        chunks = _chunks(points, f)
        groups[name] = f, chunks
        start = len(vertices)
        vertices.extend(np.unique(f[ids]) for ids in chunks)
        spans[name] = slice(start, len(vertices))

    cuts = np.cumsum([0]+[len(v) for v in vertices[:-1]])
    gather = np.concatenate(vertices)
    seen = np.zeros(len(cuts), dtype=bool)
    cache = {}

    def check(xyz):
        xyz = np.ascontiguousarray(xyz, dtype='f')
        if xyz.shape != (count,3):
            raise ValueError('Changed vertex count or shape. Prepare the surfaces again.')
        data = xyz.take(gather, axis=0).T.copy()
        if not np.isfinite(data).all():
            raise ValueError('Non-finite vertex on a contact surface')
        # Each box includes all three vertices of every triangle in the chunk.
        lo = np.minimum.reduceat(data, cuts, axis=1)
        hi = np.maximum.reduceat(data, cuts, axis=1)
        keep = np.zeros_like(seen)
        for a,b in pairs:
            i,j = spans[a], spans[b]
            hit = (lo[0,i,None] <= hi[0,None,j]) & (hi[0,i,None] >= lo[0,None,j])
            for k in (1,2):
                hit &= (lo[k,i,None] <= hi[k,None,j]) & (hi[k,i,None] >= lo[k,None,j])
            keep[i] |= hit.any(axis=1)
            keep[j] |= hit.any(axis=0)

        trees, index = {}, {}
        for name,(faces,chunks) in groups.items():
            span = spans[name]
            if not keep[span].any():
                continue
            # Keep a superset of candidate indices. Never cache posed coordinates,
            # tree bounds or an earlier frame's answer.
            if (keep[span] & ~seen[span]).any():
                active = keep[span] | seen[span]
                ids = np.concatenate([chunks[j] for j in np.flatnonzero(active)])
                f = faces[ids]
                mask = np.zeros(count, dtype=bool)
                mask[f] = True
                v = np.flatnonzero(mask)
                lut = np.empty(count, dtype=np.int32)
                lut[v] = np.arange(len(v))
                cache[name] = ids, v, lut[f].tolist()
                seen[span] = active
            ids, v, polys = cache[name]
            trees[name] = BVHTree.FromPolygons(xyz.take(v, axis=0).tolist(), polys, all_triangles=True)
            index[name] = ids

        return {(a,b): [(int(index[a][i]), int(index[b][j])) for i,j in trees[a].overlap(trees[b])]
                if a in trees and b in trees else [] for a,b in pairs}

    return check


class TopologyChanged(ValueError):
    """A fixed-index mesh checker needs to be rebuilt on the current pose."""


def prepare_objects(pairs):
    """Check independently indexed meshes, each supplied as (world_xyz, triangles).

    Keep the mesh names and vertex/face indices fixed for this checker. Recreate
    it after a topology change. Returned face indices are local to each object.
    """
    pairs = tuple((a,b) for a,b in pairs)
    if not pairs or any(a == b for a,b in pairs):
        raise ValueError('Specify at least one pair of distinct objects')
    names = tuple(dict.fromkeys(name for pair in pairs for name in pair))
    layout = {}
    check = None

    def pose(parts):
        nonlocal check
        points, surfaces, offset = [], {}, 0
        for name in names:
            xyz, faces = map(np.asarray, parts[name])
            if xyz.ndim != 2 or xyz.shape[1] != 3 or faces.dtype.kind not in 'iu':
                raise ValueError(f'Invalid vertices or triangle indices for {name}')
            if check is None:
                if (faces.ndim != 2 or faces.shape[1] != 3 or not len(faces) or
                        faces.min() < 0 or faces.max() >= len(xyz)):
                    raise ValueError(f'Invalid local triangle indices for {name}')
                layout[name] = len(xyz), faces.copy()
                surfaces[name] = faces.astype(np.intp) + offset
            else:
                count, original = layout[name]
                if len(xyz) != count or not np.array_equal(faces, original):
                    raise TopologyChanged(f'Topology changed on {name}. Prepare the objects again.')
            points.append(xyz)
            offset += len(xyz)
        posed = np.vstack(points).astype('f', copy=False)
        if check is None:
            check = prepare(posed, surfaces, pairs)
        return check(posed)

    return pose


def nearest_sample(tree, samples, closest=None):
    """Minimum sampled distance to a Blender BVH, capped at an optional earlier minimum."""
    for v in samples:
        hit = tree.find_nearest(v) if closest is None else tree.find_nearest(v, closest)
        if hit[3] is not None:
            closest = hit[3]
            if closest == 0:
                break
    return closest


def sample_gap(points, faces_a, faces_b):
    """Smallest bidirectional vertex/centroid to surface sample, in input units.

    Select disjoint patches without their shared seam. This upper bound on the
    minimum distance is not a collision test. Check intersections separately.
    """
    xyz = np.asarray(points, dtype='f')
    if xyz.ndim != 2 or xyz.shape[1] != 3:
        raise ValueError('Expected an Nx3 point array')
    patches = []
    for faces in (faces_a, faces_b):
        f = np.asarray(faces)
        if (f.ndim != 2 or f.shape[1] != 3 or not len(f) or f.dtype.kind not in 'iu'
                or f.min() < 0 or f.max() >= len(xyz)):
            raise ValueError('Expected indexed triangles for both surfaces')
        ids, ix = np.unique(f.ravel(), return_inverse=True)
        if not np.isfinite(xyz[ids]).all():
            raise ValueError('Non-finite point on selected patch')
        patches.append((xyz[ids], ix.reshape(-1, 3)))
    closest = None
    for (p, f), (q, g) in (patches, patches[::-1]):
        tree = BVHTree.FromPolygons(q.tolist(), g.tolist(), all_triangles=True)
        samples = np.vstack((p, p[f].mean(axis=1)))
        if closest is not None:
            samples = samples[((samples >= q.min(0)-closest) & (samples <= q.max(0)+closest)).all(axis=1)]
        closest = nearest_sample(tree, samples, closest)
        if closest == 0:
            break
    return closest

