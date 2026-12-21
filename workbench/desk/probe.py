"""Sample evaluated head coordinates in one Blender call. Always restore the controls."""
import hashlib
import os
import bpy
import numpy as np
from scene import state


def head():
    ob=bpy.data.objects['Head'].evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh=ob.data
    mat=np.asarray(ob.matrix_world)
    p=np.empty((len(mesh.vertices),3),'f')
    mesh.vertices.foreach_get('co',p.ravel())
    xyz=np.rint((p@mat[:3,:3].T+mat[:3,3])*100000)
    if not np.isfinite(xyz).all() or abs(xyz).max()>32767:
        raise ValueError('Invalid head coordinates')
    mesh.calc_loop_triangles()
    t=np.empty((len(mesh.loop_triangles),3),'<u4')
    mesh.loop_triangles.foreach_get('vertices',t.ravel())
    return xyz.astype('<i2'),hashlib.sha256(t).hexdigest()


def sample(rows,path):
    start=state()
    if start['invalid_drivers']:raise ValueError('Invalid drivers')
    before=start['controls']
    pose=('Gaze.Blink','Gaze.Blink.L','Gaze.Blink.R','Gaze.Yaw','Gaze.Pitch','Mouth.Seal','Mouth.Open','Mouth.Smile')
    if any(before[k]['value'] for k in pose if k in before):
        raise ValueError('Use a neutral pose before screening')
    keys=set(rows[0])
    if len(rows)>24 or any(set(r)!=keys for r in rows):
        raise ValueError('Expected one consistent grid, up to 24 candidates')
    for row in rows:
        for k,v in row.items():
            if not k.startswith('Head.') or k not in before or type(v) not in (int,float) or not before[k]['min']<=v<=before[k]['max']:
                raise ValueError('Invalid head control or value: '+k)
    restore={k:before[k]['value'] for k in keys}
    original,signature=head()
    try:
        with open(mcp_output_path(path),'xb') as f:
            for row in rows:
                if row and state(row)['invalid_drivers']:raise ValueError('Invalid candidate driver')
                points,topology=head() if row else (original,signature)
                if topology!=signature or points.shape!=original.shape:raise ValueError('Changed topology')
                f.write(points.tobytes())
    finally:
        end=state(restore or None)
        final,topology=head()
        if end['invalid_drivers'] or before!=end['controls'] or topology!=signature or not np.array_equal(original,final):
            raise RuntimeError('Candidate state did not restore')
    return dict(pid=os.getpid(),vertices=len(original),topology=signature,restore=restore,
                initial=hashlib.sha256(original).hexdigest(),restored=True)


def fit_head(measure,trials,goals,protect):
    """Probe registered Head controls in a Blender copy. measure() reads the evaluated mesh."""
    from control_fit import refine
    initial=state()
    controls=initial['controls']
    if initial['invalid_drivers'] or bpy.context.scene.frame_subframe:
        raise ValueError('Check drivers and use an integer frame')
    for k,v in trials.items():
        if (not k.startswith('Head.') or k not in controls or type(v) not in (int,float)
                or not controls[k]['min']<=v<=controls[k]['max']):
            raise ValueError('Invalid head control or value: '+k)
    start={k:controls[k]['value'] for k in trials}
    original,signature=head()
    def read(values):
        if state(values)['invalid_drivers']:raise ValueError('Invalid candidate driver')
        return measure()
    try:
        report=refine(read,start,trials,goals,protect)
    finally:
        end=state(start)
        final,topology=head()
        if end['invalid_drivers'] or controls!=end['controls'] or topology!=signature or not np.array_equal(original,final):
            raise RuntimeError('Fit did not restore the source')
    report.update(restored=True,topology=signature)
    return report


if 'args' in globals():
    __result__=sample(args['rows'],args['file'])
