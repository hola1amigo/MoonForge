"""A disposable relative shape key with a fixed cage mask and per-stroke rollback."""
import numpy as np


def _positions(key):
    out=np.empty((len(key.data),3),'f')
    key.data.foreach_get('co',out.ravel())
    return out


def predict_patch(weights, transforms, offsets):
    """Approximate a local stroke at evaluated vertices for one known pose.

    Rows of weights and transforms must be in the same evaluated order. Columns
    match the cage offsets. Re-probe after any source, pose or topology change.
    """
    w, r, d = (np.asarray(a) for a in (weights, transforms, offsets))
    if (w.ndim!=2 or not w.size or r.shape!=(len(w),3,3) or d.shape!=(w.shape[1],3)
            or any(a.dtype.kind not in 'fiu' or not np.isfinite(a).all() for a in (w,r,d))
            or w.min()<0 or w.sum(axis=1).max()>1.00001):
        raise ValueError('Invalid local support, pose transforms or offsets')
    selected = np.flatnonzero(d.any(axis=1))
    return np.einsum('nij,nj->ni', r, w[:,selected] @ d[selected])


class PatchLayer:
    """Local-space deltas in object units. Caller verifies the subdivided, posed surface."""

    def __init__(self, obj, name, allowed):
        import bpy
        keys=obj.data.shape_keys
        mask=np.asarray(allowed)
        if (keys is None or not keys.use_relative or obj.mode!='OBJECT' or name in keys.key_blocks
                or obj.show_only_shape_key or obj.data.users!=1):
            raise ValueError('Use one unshared keyed mesh in object mode and a fresh name')
        if mask.shape!=(len(obj.data.vertices),) or mask.dtype.kind!='b' or not mask.any():
            raise ValueError('Provide an explicit nonempty Boolean mask on the cage')
        self.obj=obj
        self.allowed=mask.copy()
        self.original_index=obj.active_shape_key_index
        self.history=[]
        self.basis=_positions(keys.reference_key)
        self.key=obj.shape_key_add(name=name,from_mix=False)
        self.key.relative_key=keys.reference_key
        self.key.data.foreach_set('co',self.basis.ravel())
        self.key.value=1.
        bpy.context.view_layer.update()

    def _write(self, coords):
        import bpy
        self.key.data.foreach_set('co',np.ascontiguousarray(coords,'f').ravel())
        self.obj.data.update()
        bpy.context.view_layer.update()

    def stroke(self, offsets):
        if self.key is None:
            raise ValueError('Layer was discarded')
        delta=np.asarray(offsets,dtype=float)
        if delta.shape!=self.basis.shape or not np.isfinite(delta).all():
            raise ValueError('Invalid cage offsets')
        selected=np.any(delta!=0.,axis=1)
        if not selected.any() or np.any(selected & ~self.allowed):
            raise ValueError('Empty stroke or displacement beyond the allowed patch')
        old=_positions(self.key)
        after=old.astype(float)+delta
        if np.max(np.abs(after))>np.finfo('f').max:
            raise ValueError('Offset not representable')
        try:
            self._write(after)
        except Exception:
            self._write(old)
            raise
        self.history.append((selected,old[selected]))

    def undo(self):
        if not self.history:
            raise ValueError('No stroke to undo')
        selected,before=self.history[-1]
        current=_positions(self.key)
        current[selected]=before
        self._write(current)
        self.history.pop()

    def discard(self):
        import bpy
        if self.key is not None:
            self.key.value=0.
            self.obj.shape_key_remove(self.key)
            self.obj.active_shape_key_index=self.original_index
            self.history.clear()
            self.key=None
            bpy.context.view_layer.update()
