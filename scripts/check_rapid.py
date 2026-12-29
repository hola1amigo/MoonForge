"""Repeatable CPU checks for rapid candidate selection, plus optional completed trial audit."""
import json
from pathlib import Path
import sys
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'workbench'))
import rapid,surface_scan,project,control_fit
from desk import lid_curve


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


def synthetic():
    # Hold a smile for two frames and leave a gap in the samples. Only one true spike.
    sequence={1:0.,2:1.3,3:.2,4:1.2,5:1.3,6:.2,8:1.4,9:.1}
    assert control_fit.isolated_peaks(sequence,1.,.75)==[2]
    # The least-squares compromise is x=.9475, outside the legal [.8,.85] interval.
    calls=[]
    def strip(v):
        calls.append(v['x'])
        return dict(arc=v['x'],anchor=v['x'])
    report=control_fit.refine(strip,dict(x=0.),dict(x=1.),dict(arc=(1.,.2)),dict(anchor=.85))
    assert report['status']=='review' and .8<=report['values']['x']<=.85
    assert report['recovery']['forecast']['blocked']==['anchor']
    assert calls==[0.,1.,0.,report['values']['x'],0.]
    def curved(v):
        row=strip(v)
        row['anchor']+=v['x']*(1.-v['x'])
        return row
    report=control_fit.refine(curved,dict(x=0.),dict(x=1.),dict(arc=(1.,.2)),dict(anchor=.85))
    assert report['status']=='stop_measured' and report['check']['blocked']==['anchor']
    assert calls[-1]==0.

    # A uniform reduction cannot keep the already correct height and reach the width.
    # Closing the second control from a non-zero start must offset the first.
    def coupled(v):
        return dict(width=v['x'],height=v['x']+2*v['y'],tip=v['x']-v['y'])
    report=control_fit.refine(coupled,dict(x=0.,y=1.),dict(x=1.,y=0.),
                              dict(width=(1.,.25),height=(2.,.4)),dict(tip=1.2))
    assert report['status']=='review' and abs(report['measured']['height']-2.)<1e-9
    assert report['recovery']['forecast']['worse']==['height']
    assert .75<=report['values']['x']<=.80000001
    print('PASS feasible intervals, nonlinear recheck, coupled controls, preservation of correct goal')

    # Two controls look safe separately. Their interaction moves a protected neighbour.
    state={}
    def pair(values):
        state.update(values)
        x,y=values['x'],values['y']
        return dict(width=x+y,height=x-y,tip=x*y)
    home=dict(x=0.,y=0.)
    report=control_fit.refine(pair,home,dict(x=1.,y=1.),dict(width=(1.,.02),height=(0.,.02)),dict(tip=.1))
    assert report['forecast']['within'] and report['status']=='stop_measured'
    assert report['check']['blocked']==['tip'] and state==home
    report=control_fit.refine(pair,home,dict(x=1.),dict(width=(2.,.1)),{})
    assert report['status']=='stop_prediction' and report['values']==dict(x=1.,y=0.) and state==home
    def fail(values):
        row=pair(values)
        if values['x']:row['width']=float('nan')
        return row
    try:control_fit.refine(fail,home,dict(x=1.),dict(width=(.8,.1)),{})
    except ValueError:assert state==home
    else:raise AssertionError('Accepted invalid probe')
    # Uneven rows, reversed edges, and a kink only on the right.
    points=[[-1,0],[-1,3],[2,0],[3,1],[2,3]]
    edge=[[1,0],[2,3],[4,3]]
    bounds,bend=control_fit.contour(points,edge,[0.,.5,1.,1.75,2.5],1)
    assert np.allclose(bounds[1],[2,2.5,3,2.625,2.25]) and np.allclose(bend[0],0)
    assert bend[1].argmin()==1 and bend[1,1]<-70
    print('PASS bounded response, unmodelled coupling, error recovery, silhouette turn')
    # Tilted sections with uneven spacing must not report a dent on a plane.
    class Empty:
        def ray_cast(self,*_):return (None,)
    mesh=np.array([[0,100,0],[0,101,1],[0,104,4]],float)
    anchors=(np.tile([0,1,2],(3*17*3,1)),np.tile(np.eye(3),(3*17,1)))
    for bend in (0.,.7,-.4):
        mesh[1,1]=101+bend
        result=lid_curve.measure((mesh,None,Empty()),(mesh,None,Empty()),anchors)
        assert all(b['sag']==bend and b['gap'] is None for b in result.values())
    print('PASS lid profile signs, tilted chord, missing rays')

    # A known inward/outward displacement of a flat plate, away from silhouettes.
    y,x=np.mgrid[455:518:1.,-40:41:1.]
    z=np.full_like(x,102.)
    p=np.column_stack((x.ravel(),z.ravel(),y.ravel()))
    a=np.arange(len(p)).reshape(x.shape)[:-1,:-1].ravel()
    w=x.shape[1]
    t=np.vstack((np.stack((a,a+1,a+w),1),np.stack((a+w,a+1,a+w+1),1)))
    before=list(surface_scan.fields(p,t,'mouth'))
    for sign,kind in [(1,'hollow'),(-1,'bulge')]:
        q=p.copy()
        q[:,1]+=sign*1.6*np.exp(-(p[:,0]**2+(p[:,2]-486)**2)/48)
        r=surface_scan.local(surface_scan.fields(q,t,'mouth'),before)
        assert r[kind]['gain']>.4 and r[kind]['nearby']>=12
        assert abs(r[kind]['point'][0])<3 and abs(r[kind]['point'][2]-486)<3
        assert r['turn']['gain']>8
    same=surface_scan.local(before,before)
    assert all(same[k]['gain']==0 for k in ('hollow','bulge','turn'))
    # Better goal values never override a failed guard or consume another preview of the same mesh.
    rows=[dict(id=i,score=s,peak_mm=d,geometry=k,skip=fail) for i,(s,d,k,fail) in enumerate([
        (.01,2,'a',['outside']),(.25,1,'b',[]),(.25,.5,'c',[]),(.25,.5,'c',[])])]
    assert [r['id'] for r in rapid.select(rows,3)]==[2,1] and not rapid.select(rows,0)
    for grid in [{'Head.X':list(range(25))},{'Head.X':[float('nan')]},{'Gaze.Blink':[1]}]:
        try:rapid.plan('sweep',dict(focus='jaw',goal='jaw_arc',grid=grid))
        except ValueError:continue
        raise AssertionError(grid)
    # A single large outlier must not suppress a dense, smaller patch elsewhere.
    scores=np.zeros((24,24))
    scores[2,2]=1
    assert surface_scan.supported_peak(scores,.25) is None
    scores[15:18,15:19]=.31
    where,n=surface_scan.supported_peak(scores,.25)
    assert n==12 and scores[where]==.31
    # A point can be inside the jaw brush but still in the protected mouth box.
    q=np.array([[38,110,480],[60,165,486],[0,110,511],[20,90,454],[40,110,378]],float)
    moved=q.copy()
    moved[0,1]+=.143
    report=surface_scan.screen.motion(moved,q,['jaw'])
    assert report['outside']==0 and report['protected']['mouth']['count']==1
    assert report['protected']['front_cheeks']['count']==1 and report['protected']['chin_core']['count']==0
    assert not surface_scan.screen.motion(moved,q,['jaw'],[])['protected']
    # Three overlapping triangles, including a 0.01 mm change. Nearest depth can swap.
    mesh=np.array([[-5,100,450],[5,100,450],[0,100,460],[-5,101,450],[5,101,450],[0,101,460]],float)
    tri=np.arange(6).reshape(2,3)
    factor=np.array([.0143,.0143,-.0143])
    offset=np.array([0,303.5,394.5])
    data=np.repeat(np.rint((mesh-offset)/factor).astype('<i2')[None],3,axis=0)
    data[1,3:,1]-=100
    data[2,3,1]+=1
    cache=surface_scan.batch_cache(data[0]*factor+offset,tri,data)
    assert len(cache[0])==len(cache[1])==1
    for sample in data:
        p=sample*factor+offset
        sc=surface_scan.screen
        assert np.array_equal(sc.depth(p,tri),sc.project_depth(p,tri,cache,'test'),equal_nan=True)
    assert not rapid.select([dict(reference=True,skip=[])],2)
    try:rapid.plan('preview',dict(focus='jaw',protect=['typo']))
    except ValueError:pass
    else:raise AssertionError('Unknown guard accepted')
    print('PASS signed defects, clusters, protected overlap, depth reuse, rejection, ranking, grid limits')


def audit(folder):
    session=read(folder/'result.json')
    assert session['restored_to_initial'] and not (folder/'resident.json').exists()
    assert project.resolve(session['source']['version'])['sha256']==session['original']
    reports=list(folder.glob('*/result.json'))
    assert reports
    for path in reports:
        run=read(path)
        assert run['pid']==session['final']['pid'] and run['sha256']==session['original']
        assert not (path.parent/'points.bin').exists()
        if path.parent.name.endswith('_lid_curve'):
            assert run['restored'] and len(run['frames'])==9 and (path.parent/'index.html').is_file()
            for frame in run['frames']:
                for side in 'LR':
                    for name in ('inner','middle','outer'):
                        band=frame[side][name]
                        assert 0<=band['gap_hits']<=band['valid']<=17
                        for key,count in [('sag','valid'),('gap','gap_hits')]:
                            assert np.isfinite(band[key]) if band[count] else band[key] is None
            print('PASS',path.parent.name,len(run['frames']),run['seconds'])
            continue
        job=read(path.parent/'job.json')
        assert job['restored'] and len(job['rows'])==len(run['rows'])
        assert run['selected']==[r['id'] for r in rapid.select(run['rows'],job['keep'])]
        if 'pairs' in run:
            assert run['pairs']==rapid.paired_changes(run['rows'])
        for row in run['rows']:
            if 'protected' in row:
                for name,guard in row['protected'].items():
                    assert bool(guard['count'])==('protect.'+name in row['skip'])
                if row['reference']:assert row['id'] not in run['selected']
            out=path.parent/f"{row['id']:02d}"
            frames=[name for name in ['front','oblique','side'] if (out/(name+'.png')).exists()]
            assert len(frames)==(3 if row['id'] in run['selected'] else 0)
            if frames:assert not row['skip'] and (out/'compare.html').is_file()
            assert all((out/(name+'.png')).is_file() for name in ['shape','delta'])
        print('PASS',path.parent.name,len(run['rows']),len(run['renders']),run['seconds'])


if __name__=='__main__':
    synthetic()
    for value in sys.argv[1:]:audit(Path(value))
