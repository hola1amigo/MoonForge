"""Serve requests on the main thread of an isolated Blender process."""
import hashlib
import json
import os
from pathlib import Path
import sys
import time

import bpy
import numpy as np

root = Path(__file__).resolve().parent
session = Path(os.environ['MF_TRIAL'])
assert Path(bpy.data.filepath).resolve() == session / 'input.blend'
sys.path.insert(0, str(root / 'packages' / 'blender_mcp_server'))
sys.path.insert(0, str(root / 'desk'))
from _addon.runtime import runtime

def fingerprint():
    obj = bpy.data.objects['Head']
    keys = obj.data.shape_keys.key_blocks
    digest = hashlib.sha256()
    def add_coords(verts):
        values = np.empty(len(verts)*3, dtype=np.float32)
        verts.foreach_get('co', values)
        digest.update(values.tobytes())
    for key in keys:
        digest.update(repr((key.name,key.value,key.mute,key.relative_key.name)).encode())
        add_coords(key.data)
    deps = bpy.context.evaluated_depsgraph_get()
    add_coords(obj.evaluated_get(deps).data.vertices)
    return dict(digest=digest.hexdigest(), keys=len(keys), pid=os.getpid(), blender=bpy.app.version_string)

initial = fingerprint()
runtime.ensure_server_running()
if not runtime.healthy():
    raise RuntimeError('Bridge did not start')
(session / 'ready.json').write_text(json.dumps(initial))
deadline = time.monotonic()+int(os.environ.get('MF_SESSION_SECONDS','200'))

def finish():
    if not (session/'finish').exists() and time.monotonic()<deadline:
        return .2
    runtime.stop()
    final = fingerprint()
    (session/'final.json').write_text(json.dumps(final))
    if not bpy.app.background: bpy.ops.wm.quit_blender()
    return None

if bpy.app.background:
    # In -b mode the GUI event loop does not tick Blender timers. Pump the same
    # pinned 0.4.1 bridge callback here, never from the listening thread.
    while finish() is not None:
        time.sleep(runtime.server._drain_request_queue() or .01)
else:
    bpy.app.timers.register(finish, first_interval=.2)
