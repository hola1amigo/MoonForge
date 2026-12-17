"""Blender background checks for the read-only projection and region picker."""
from pathlib import Path
import sys
import bpy
import numpy as np
import time

root = Path(__file__).resolve().parent
sys.path.insert(0,str(root/'desk'))
import inspect_head as desk
out = root/'trials'/('inspect-'+time.strftime('%Y%m%d-%H%M%S'))
out.mkdir()
print(out,flush=True)
from project import resolve
bpy.ops.wm.open_mainfile(filepath=resolve()['source'],load_ui=False,use_scripts=False)
desk.mcp_output_path = lambda p: str(out/Path(p).name)
# A sphere of radius .02 m has directional curvature 1/20 mm in all directions.
n = np.array([[1.,0,0],[0,1,0],[0,0,1],[-1,0,0]])
edges = np.array([[0,1],[1,2],[2,3],[3,0]])
for sign in (-1,1):
    assert np.allclose(desk.curvature(n*.02,sign*n,edges),.05*sign)
dg=bpy.context.evaluated_depsgraph_get()
for name,(x,_) in desk.REGIONS.items():
    for suffix in (('.L','.R') if x else ('',)):
        hit = desk.pick(dg,{'region':name+suffix})
        print(name+suffix,hit)
        assert 'point' in hit and hit['point'][1]<-.08
        if x: assert (hit['point'][0]>0)==(suffix=='.L')
for uv in [['front',.5+51/384,.5],['angle',0,0]]:
    assert 'error' in desk.pick(dg,{'uv':uv})
print(desk.inspect({'prefix':'baseline'}))
