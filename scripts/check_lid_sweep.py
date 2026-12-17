"""Check the two lid margins through a uniform blink, including short liner overlaps."""
from pathlib import Path
import sys,json,bpy,numpy as np
root=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(root/'workbench'),str(root/'workbench/desk')]
import project
from scene import state
from metrics import geometry
src=project.resolve()
file=Path(sys.argv[-1]).resolve(strict=True)
bpy.ops.wm.open_mainfile(filepath=str(file),load_ui=False,use_scripts=False)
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
def region(p):
    x,d,h=p.T
    return (abs(x)<95)&(d<165)&(h>365)&(h<425)
columns=[34,40,52,62,70,75]
def widths(side,head):
    iris,eye,rim=[geometry(k+'.'+side)[2] for k in ('Iris','Eye','Upper rim')]
    depths=[]
    for x in columns:
        def seen(y):
            p=(x if side=='L' else -x,0,y)
            u=(0,1,0)
            d=min(eye.ray_cast(p,u)[3] or 1e4,iris.ray_cast(p,u)[3] or 1e4)
            return d<1e4 and not head.ray_cast(p,u,d)[0] and not rim.ray_cast(p,u,d)[0]
        def edge(y,target):
            for _ in range(14):
                v=(y+target)*.5
                if seen(v):y=v
                else:target=v
            return y
        m=next((v for v in np.arange(384,408,.2) if seen(v)),None)
        depths.append(0 if m is None else round(edge(m,410)-edge(m,380),3))
    return depths
props=state()['controls']
keys=['Head.UpperRoll','Head.LowerRoll','Head.TearPad'] if 'Head.UpperRoll' in props else ['Head.Canthi']
if 'Head.LidLining' in props:
    keys=['Head.LidLining']
elif 'Head.SocketRoom' in props:
    keys=['Head.SocketRoom']
elif 'Head.MarginRound' in props:
    keys=[k for k in ('Head.OrbitalWall','Head.OrbitalTurn','Head.MarginRound','Head.LashRhythm') if k in props]
elif 'Head.LidSweep' in props:
    keys=[k for k in ('Head.LidSweep','Head.CanthusEase','Head.FringeFlow','Head.SocketBlend','Head.EyeSeat') if k in props]
settings={k:props[k]['value'] for k in keys}
log=[]
for i in range(41):
    phase=i/40
    state({**dict.fromkeys(keys,0.),'Gaze.Blink':phase})
    base=[pairs('Lashes lower.'+s)[0] for s in 'LR']
    state(settings)
    head=geometry('Head',region)[2]
    new={}
    for n,s in enumerate('LR'):
        delta=pairs('Lashes lower.'+s)[0]-base[n]
        if delta:new[s]=sorted(delta)
    row=dict(blink=phase,added=new,L=widths('L',head),R=widths('R',head))
    log.append(row)
    print(row,flush=True)
changes=np.diff(np.array([[r['L'],r['R']] for r in log]),axis=0)
report=dict(sha256=project.digest(file),controls=settings,columns=columns,max_reopen_px=max(0.,float(changes.max())),new_contacts=sum(bool(r['added']) for r in log),frames=log)
(file.parent/'lid_motion.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print('result',report['max_reopen_px'],report['new_contacts'])

