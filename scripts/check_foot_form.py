"""Exercise the foot fields on synthetic, uneven rings. Requires only NumPy."""
import sys
from pathlib import Path
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'workbench'))
from desk.foot_form import (forms, nail_width, pair_weight, bend_angles, rotation_correction,
                            protected_controls, lateral_profiles)


def fixture():
    rings = np.array([0.,.08,.19,.23,.43,.52,.67,.85,.93,1.])
    p = [[-20,100,15],[20,100,0],[-12,118,38],[0,0,17],[32,157,20],[-27,37,13]]
    edges = [[i,i+1] for i in range(len(p)-1)]
    toes = []
    for digit in range(5):
        a = np.linspace(0,2*np.pi,16+2*digit,endpoint=False)
        prev = np.array([len(p)-1]*len(a))
        start = len(p)
        for t in rings:
            ii = np.arange(len(a))+len(p)
            r = (10.-digit)*(1-.26*t)
            x = -35+18*digit+r*np.cos(a)
            y = 195-4*digit+38*t+1.1*np.sin(a)*(1-t)
            z = 11+r*np.sin(a)
            p.extend(np.stack([x,y,z],1))
            edges.extend(zip(ii,np.roll(ii,1)))
            edges.extend(zip(ii,prev))
            prev = ii
        toes.append(np.arange(start,len(p)))
    return np.array(p),np.array(edges),toes


def check():
    p,edges,g = fixture()
    raw = forms(p,edges,g)
    base,opening = raw
    assert len(base)==36 and len(opening)==15
    assert base['arch'][0,2]>0 and base['arch'][1,2]==0 and base['instep'][2,2]>0
    assert np.max(abs(base['gap23'][np.concatenate([g[0],g[3],g[4]])]))==0
    assert base['gap23'][g[1],0].min()<0 and base['gap23'][g[2],0].max()>0
    assert pair_weight(-1,-1)>pair_weight(-1,0) and pair_weight(1,-1)==1.
    rng = np.random.default_rng(714)
    order = rng.permutation(len(p))
    inv = np.argsort(order)
    for scale in (.73,1.27):
        alt = forms(p[order]*scale,inv[edges[::-1,::-1]],[inv[a[::-1]] for a in g])
        for old,new in zip(raw,alt):
            for name,vec in old.items():
                np.testing.assert_allclose(new[name][inv],vec*scale,atol=1.e-10)
    for bad in [g[::-1],g[:4],g[:4]+[g[0]]]:
        with np.testing.assert_raises(ValueError):
            forms(p,edges,bad)
    a = .56
    rot = np.array([[1,0,0],[0,np.cos(a),-np.sin(a)],[0,np.sin(a),np.cos(a)]])
    phase = bend_angles(p,edges,p@rot.T+[9.,21.,-7.])
    d = base['length2']
    np.testing.assert_allclose(d+rotation_correction(d,phase),d@rot.T,atol=1.e-10)
    x,y = np.mgrid[-3:4,-4:5].reshape(2,-1)
    nail = np.stack([x,y,12.-.13*x*x+.02*x*y-.04*y*y],1)
    x,y,z = (nail+nail_width(nail)).T
    np.testing.assert_allclose(z,12.-.13*x*x+.02*x*y-.04*y*y)
    # Sparse, positive subdivision with a diagonal seam. Compare batched
    # tracing with the exact nonzero support of the protected rows.
    stencil = np.zeros((5,29))
    for i in range(5):
        stencil[i, [i, i+6, i+13, i+22]] = [.5, .25, .1875, .0625]
    fixed = stencil[[0,3]]
    def probe(groups):
        pulse = np.zeros((stencil.shape[1], len(groups)))
        for axis, group in enumerate(groups):
            pulse[group,axis] = 1.
        return np.any(fixed@pulse > 0., axis=0)
    for ids in [rng.permutation(29), np.arange(2,27,3), [28], [0,0], []]:
        expected = np.intersect1d(ids, np.flatnonzero(fixed.any(0)))
        np.testing.assert_array_equal(protected_controls(ids,probe), expected)
    with np.testing.assert_raises(ValueError):
        protected_controls([1,2],lambda groups: [])
    # Two overlapping tilted sheets, reversed winding, a diagonal, endpoints
    # and one missing ray. The higher sheet must win regardless of face order.
    y = np.array([0.,0.,2.,2.])
    v = np.array([-1.,1.,-1.,1.])
    def sheet(h):
        u = h+.25*y+.5*v
        return np.stack([(u+v)/np.sqrt(2.), y, (u-v)/np.sqrt(2.)], 1)
    points = np.vstack([sheet(10.),sheet(5.)])
    triangles = np.array([[1,3,2],[2,1,0],[4,5,6],[5,6,7]])
    r = lateral_profiles(points,triangles,[0.,.5,1.,2.,3.],[0.,.5,4.])
    np.testing.assert_allclose(r[:4,:2], [[10.,10.25],[10.125,10.375],[10.25,10.5],[10.5,10.75]])
    assert np.isnan(r[4]).all() and np.isnan(r[:,2]).all()
    print('Passed foot fields, reindexing, two sizes, invalid groups, hinge, plate, locked surface and lateral profiles')


def local_checks():
    from desk.trial_screen import screen
    from desk.patch_layer import predict_patch
    from desk.contour_gate import assess
    origin=dict(x=0., y=0., z=0.)
    def coupled(d):
        locked=abs(d['y']+d['z'])
        return dict(rim=locked,peak=max(locked,abs(d['x'])))
    rows=screen(origin,[{'x':1.,'y':.2},{'y':.07,'z':.06},origin],{'rim':.1},coupled)['rows']
    assert rows[0]['preview']=={'x':1.} and rows[1]['preview'] is None
    assert all(p['state']=='inspect' for p in rows[1]['parts'])
    assert rows[2]['combined']['state']=='unchanged'
    with np.testing.assert_raises(ValueError):
        screen(origin,[{'x':1.}],{'rim':.1},lambda d:dict(peak=0.))
    # A rotated patch and an inactive control. Do not swap cage and evaluated rows.
    step=predict_patch([[.75,.25]],[[[0,-1,0],[1,0,0],[0,0,1]]],[[0.,2.,0.],[0.,0.,0.]])
    np.testing.assert_allclose(step,[[-1.5,0.,0.]])
    a=np.array([[0,0],[1,0],[0,1],[1,1]],float)
    line=np.array([[0.,0.],[0.,2.]])
    def identify(target):
        return assess(a,target,line,line+[.2,0.],[0.5,1.,1.5],
                      anchor_error=.01,edge_error=.02,visible=[True,False,True])['ok']
    assert identify(a).tolist()==[True,False,True]
    assert not identify(a[[1,0,2,3]]).any()


if __name__=='__main__':
    check()
    local_checks()
