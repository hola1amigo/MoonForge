"""Reopen a candidate, measure both brows against their own rest gaps."""
import bpy, sys, json
import numpy as np
from pathlib import Path
root=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(root/'workbench'),str(root/'workbench/desk')]
import project, scene, metrics
candidate=Path(sys.argv[-1]).resolve(strict=True)
src=project.resolve()
assert src['verified']
bpy.ops.wm.open_mainfile(filepath=str(candidate),load_ui=False,use_scripts=False)
import attachment as a
rows=[]
for amount in [0.,1.]:
    for blink,left,right in [(w/8,0.,0.) for w in range(9)]+[(0.,1.,0.),(0.,0.,1.)]:
        report=scene.state({'Head.BrowBlinkFit':amount,'Gaze.Blink':blink,'Gaze.Blink.L':left,'Gaze.Blink.R':right})
        assert not report['invalid_drivers']
        result=a.run(parts=['brow'])['samples']['current']
        gaps=np.array([result['Brow.'+s]['profile'] for s in 'LR'])
        if not (blink or left or right):
            if amount==0:rest=gaps
            else:assert np.array_equal(rest,gaps)
        pairs=[]
        for side in 'LR':
            _,t,bvh=metrics.geometry('Brow.'+side)
            pairs.append(metrics.crossings(t,bvh))
        rows.append(dict(fit=amount,blink=blink,left=left,right=right,intersections=pairs,
                         max_drift_mm=round(float(abs(gaps-rest).max()),5),
                         mean_drift_mm=round(float(abs(gaps-rest).mean()),5),
                         min_mm=gaps.min(axis=1).tolist(),max_mm=gaps.max(axis=1).tolist()))
        assert not any(pairs)
worst=[max(row['max_drift_mm'] for row in rows if row['fit']==value) for value in [0.,1.]]
assert worst[1]<worst[0] and all(b['mean_drift_mm']<=a0['mean_drift_mm'] for a0,b in zip(rows[:11],rows[11:]))
print('peak drift before and after (mm)',worst)
with (candidate.parent/'brow_blink.json').open('x',encoding='utf8') as f:
    json.dump(dict(sha256=project.digest(candidate),peak_drift_mm=worst,rows=rows),f,indent=2)
