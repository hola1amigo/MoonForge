"""Compare individual lash islands with the unmodified rig along the blink arc."""
from pathlib import Path
import bpy,sys,json
import numpy as np
root=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(root/'workbench'),str(root/'workbench/desk')]
import project
from scene import state
from metrics import geometry,crossings

src=project.resolve()
candidate=Path(sys.argv[-1]).resolve(strict=True)
bpy.ops.wm.open_mainfile(filepath=str(candidate),load_ui=False,use_scripts=False)
initial=state()
if 'Head.LidLining' in initial['controls']:
    fields=('LidLining',)
elif 'Head.SocketRoom' in initial['controls']:
    fields=('SocketRoom',)
elif 'Head.MarginRound' in initial['controls']:
    fields=tuple(k for k in ('OrbitalWall','OrbitalTurn','MarginRound','LashRhythm') if 'Head.'+k in initial['controls'])
elif 'Head.LidSweep' in initial['controls']:
    fields=tuple(k for k in ('LidSweep','CanthusEase','FringeFlow','SocketBlend') if 'Head.'+k in initial['controls'])
elif 'Head.UpperRoll' in initial['controls']:
    fields=('UpperRoll','LowerRoll','TearPad')
elif 'Head.LashDetail' in initial['controls']:
    fields=tuple(k for k in ('LashDetail','LidEase','Canthi','LashWing') if 'Head.'+k in initial['controls'])
else:
    fields=('LashFan','LowerFan','LidLine')
controls={k:initial['controls']['Head.'+k]['value'] for k in fields}
islands={}
def pairs(name):
    p,t,tree=geometry(name)
    if name not in islands:
        label=np.arange(len(p))
        a,b=t.ravel(),np.roll(t,-1,axis=1).ravel()
        for _ in range(64):
            old=label.copy()
            np.minimum.at(label,a,old[b])
            np.minimum.at(label,b,old[a])
            if np.array_equal(label,old):break
        assert np.array_equal(np.unique(label),np.arange(0,len(bpy.data.objects[name].data.vertices),42))
        islands[name]=label[t[:,0]]//42
    group=islands[name]
    result=set()
    self_hits=0
    for i,j in tree.overlap(tree):
        if i>=j or not set(t[i]).isdisjoint(t[j]):continue
        a,b=sorted([int(group[i]),int(group[j])])
        if a==b:self_hits+=1
        else:result.add((a,b))
    return result,self_hits

report=dict(source=src['sha256'],sha256=project.digest(candidate),controls=controls,poses=[],passed=True)
for blink,pitch,smile in [(0,0,0),(.25,0,0),(.5,0,0),(.75,0,0),(.90,0,0),(.95,0,0),(.975,0,0),(.99,0,0),(1,0,0),(1,-8,1),(1,8,1),(0,-8,0),(0,8,0),(.5,8,1),(.5,-8,1)]:
    row=dict(blink=blink,pitch=pitch,smile=smile,added={},removed={},self_hits={},between={})
    for enabled in (False,True):
        values={'Head.'+k:v if enabled else 0. for k,v in controls.items()}
        values.update({'Gaze.Blink':blink,'Gaze.Pitch':pitch,'Mouth.Smile':smile})
        assert not state(values)['invalid_drivers']
        now={part+'.'+side:pairs('Lashes '+part+'.'+side) for side in 'LR' for part in ('upper','lower')}
        for side in 'LR':
            _,tri,tree=geometry('Upper rim.'+side)
            now['rim.'+side]=(set(),crossings(tri,tree))
            upper,lower=['Lashes '+part+'.'+side for part in ('upper','lower')]
            intersections=geometry(upper)[2].overlap(geometry(lower)[2])
            now['between.'+side]=({(int(islands[upper][i]),int(islands[lower][j])) for i,j in intersections},0)
        if not enabled:prior=now
    for name,(current,self_hits) in now.items():
        before,old_hits=prior[name]
        if name.startswith('between.'):
            row['between'][name]=dict(before=len(before),after=len(current))
        if current-before:row['added'][name]=sorted(current-before)
        if before-current:row['removed'][name]=sorted(before-current)
        if self_hits>old_hits:row['self_hits'][name]=[old_hits,self_hits]
    report['poses'].append(row)
    if row['added'] or row['self_hits']:report['passed']=False
    print(blink,pitch,smile,row['added'],row['self_hits'],flush=True)
with (candidate.parent/'lash_motion.json').open('x',encoding='utf8') as f:
    json.dump(report,f,indent=2)
assert report['passed']
