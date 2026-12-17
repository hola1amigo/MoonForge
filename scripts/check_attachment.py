"""Run in a disposable Blender process. No blend file is written."""
from pathlib import Path
import json
import sys
import bpy
import numpy as np

root=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(root/'workbench'),str(root/'workbench/desk')]
import project
import scene
src=project.resolve()
assert src['verified']
bpy.ops.wm.open_mainfile(filepath=src['source'],load_ui=False,use_scripts=False)
import attachment as a
bpy.context.view_layer.update()
h=a.head
key=h.shape_key_add(name='MF probe',from_mix=False)
v=a.read(key.data)
# A known 0.30 mm translation on a plateau encompassing both orbits.
z=v[:,2]
f=np.clip((.085-abs(z-.01))/.02,0,1)*np.clip((-v[:,1]-.025)/.020,0,1)
v[:,1]-=.0003*f
key.data.foreach_set('co',v.ravel())
h['TestFollow']=0.
h.id_properties_ui('TestFollow').update(min=0.,max=1.)
dr=key.driver_add('value').driver
var=dr.variables.new()
var.name='amt'
var.type='SINGLE_PROP'
var.targets[0].id=h
var.targets[0].data_path='["TestFollow"]'
dr.expression='amt'
scene.refresh_drivers()
result=a.run(control='Head.TestFollow')
scene.refresh_drivers()
assert result['keys']==20 and not scene.controls()[1]
rows=[]
for blink in (0.,.25,.5,.75,1.):
    a.pose('TestFollow',0.,blink)
    parts=[(name,bpy.data.objects[ob+'.'+s]) for name,ob in a.PARTS.items() for s in 'LR']
    before=np.vstack([a.roots(ob,part)[0] for part,ob in parts])
    for value in (.5,1.,0.):
        a.pose('TestFollow',value,blink)
        after=np.vstack([a.roots(ob,part)[0] for part,ob in parts])
        error=np.linalg.norm(after-before+[0,.30*value,0],axis=1)
        rows.append(dict(blink=blink,weight=value,max_error_mm=float(error.max())))
        assert max(error)<.0001,rows[-1]
a.pose('TestFollow',1.,0.)
try:a.run(control='Head.TestFollow')
except ValueError as e:refusal=str(e)
else:raise ValueError('Duplicate must fail')
assert h['TestFollow']==1. and a.gaze['Blink']==0.
out=dict(version=src['version'],source=src['sha256'],anchors=len(before),keys=result['keys'],
         duplicate=refusal,rows=rows)
(root/'work'/('follow_'+src['version']+'.json')).write_text(json.dumps(out,indent=2),encoding='utf8')
print(out['anchors'],out['keys'],refusal,max(r['max_error_mm'] for r in rows))
