"""Verify the local shape and blind-review workflow using synthetic geometry only."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import struct
import sys
import secrets
import shutil
import zlib
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'workbench'))
import review
from desk import blind
from desk.shape_guard import compare, expand, protect_delta


def rejects(call, errors=(ValueError, KeyError)):
    try:
        call()
    except errors:
        return
    raise AssertionError('Invalid input accepted')


def guards():
    a = np.zeros((6, 3))
    mask = np.arange(6) == 0
    support = expand(mask, [(0, 1, 2), (2, 3, 4)])
    delta = a.copy()
    delta[[1, 4], 2] = [.6, .4]
    assert compare(a, a+delta, mask)['peak_mm'] == 0
    # Vertex 0 on the smoothed surface also sees its neighbour.
    def surface(points):
        q = points.copy()
        q[0] = .75*points[0] + .25*points[1]
        return q
    assert compare(surface(a), surface(a+delta), mask)['peak_mm'] == .15
    clean = protect_delta(delta, support)
    assert compare(surface(a), surface(a+clean), mask)['peak_mm'] == 0
    assert clean[4, 2] == .4 and delta[1, 2] == .6 and mask.sum() == 1
    rejects(lambda: compare(a, a[:-1], mask))
    rejects(lambda: compare(a, a, np.zeros(6, bool)))
    rejects(lambda: compare(a, np.full_like(a, np.nan)))
    rejects(lambda: expand(mask, [(0, 2, 6)]))


def png(color):
    def chunk(tag, data):
        return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag+data))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 1, 1, 8, 2, 0, 0, 0))
            + chunk(b'tEXt', b'Creator\x00private-preview-identity')
            + chunk(b'IDAT', zlib.compress(bytes((0, color, 100, 158)))) + chunk(b'IEND', b''))


def run(root):
    names = ['mesh-one', 'mesh-two']
    models = {}
    for i, name in enumerate(names):
        folder = root/name
        folder.mkdir()
        mesh = folder/'mesh.dat'
        mesh.write_bytes(bytes([i]))
        digest = sha256(mesh.read_bytes()).hexdigest()
        models[name] = dict(sha256=digest, topology='fixed',
                            frames=[dict(pose='still', regions=dict(rim=compare([[0,0,0]], [[0,0,0]])))],
                            features={'ratio':1.})
        file = folder/'a.png'
        file.write_bytes(png(14+i))
        proof = dict(sha256=digest, rig='camera', views={'a':[0, 1]}, seconds=1,
                     samples=3, files={'a':sha256(file.read_bytes()).hexdigest()})
        (folder/'proof.json').write_bytes(blind.encoded(proof))
    profile = dict(title='Study', subtitle='Fixture', guidance='Keep the rim',
                   baseline=names[0], sha256=models[names[0]]['sha256'],
                   model_root='.', mesh_file='mesh.dat', static_pose='still',
                   frames=['still'], regions={'rim':dict(count=1, limit_mm=.01, label='Rim')},
                   measures=[dict(keys=['ratio'], warning=.1, mode='fraction', label='Ratio',note='')],
                   views={'a':'front'}, parts=['I'], traits=[], guardNote='Fixture')
    samples = dict(baseline=names[0], models=models, static_pose='still')
    prof, raw = root/'profile.json', root/'samples.json'
    prof.write_bytes(blind.encoded(profile))
    raw.write_bytes(blind.encoded(samples))
    _, chosen, source, _ = review.selected(prof, names[1:])
    assert chosen == list(names) and source == root/names[0]/'mesh.dat'
    rejects(lambda: review.selected(prof, [names[0]]))
    prof.write_bytes(blind.encoded(dict(profile, sha256='0'*64)))
    rejects(lambda: review.selected(prof))
    prof.write_bytes(blind.encoded(profile))
    before = review.verified(prof, raw)[1]
    assert before['models'][names[1]]['state'] == 'eligible'
    other = deepcopy(samples)
    row = other['models'][names[1]]
    row['features']['ratio'] = .72
    assert review.screen(profile, other)['models'][names[1]]['state'] == 'inspect'
    row['frames'][0]['regions']['rim'].update(peak_mm=.25, moved=1)
    assert review.screen(profile, other)['models'][names[1]]['state'] == 'blocked'
    row['topology'] = 'changed'
    rejects(lambda: review.screen(profile, other))
    row['topology'] = 'fixed'
    row['frames'].append(row['frames'][0])
    rejects(lambda: review.screen(profile, other))
    row['frames'].clear()
    rejects(lambda: review.screen(profile, other))

    folder = root/'round'
    box = blind.pack(root, folder, names)
    for file in box.iterdir():
        content = file.read_bytes()
        assert b'private-preview-identity' not in content
        assert all(k.encode() not in content for k in names)
    alternate = blind.pack(root, root/'alternate', names, after=folder)
    for old, new in [('A','B'), ('B','A')]:
        assert (box/(old+'-01.png')).read_bytes() == (alternate/(new+'-01.png')).read_bytes()
    manifest = blind.read(box/'packet.json')
    vote = dict(ticket=manifest['ticket'], scores={k:dict(score=3,note='tie') for k in manifest['labels']},
                summary='</script><p>untrusted input</p>')
    rejects(lambda: blind.reveal(folder, models), (FileNotFoundError,))
    rejects(lambda: blind.seal(folder, dict(vote, ticket='other')))
    rejects(lambda: blind.seal(folder, dict(vote, scores={})))
    bad = deepcopy(vote)
    bad['scores']['A']['score'] = True
    rejects(lambda: blind.seal(folder, bad))
    blind.seal(folder, vote)
    rejects(lambda: blind.seal(folder, vote), (FileExistsError,))
    html = root/'report.html'
    rejects(lambda: review.dashboard(prof, profile, before, root, [folder,folder], html))
    review.dashboard(prof, profile, before, root, [folder], html)
    assert vote['summary'] not in html.read_text(encoding='utf8')
    guidance=root/'guidance'
    packet=blind.pack(root,guidance,names,guidance=True)
    ticket=blind.read(packet/'packet.json')['ticket']
    advice=dict(ticket=ticket,summary='tie',keep='rim',next='one trial',stop='no change',
                observations={'1':dict(seen='tie',note='matched outlines')})
    rejects(lambda: blind.seal(guidance,dict(vote,ticket=ticket)))
    rejects(lambda: blind.seal(guidance,dict(advice,observations={})))
    rejects(lambda: blind.seal(guidance,dict(advice,keep=' ')))
    rejects(lambda: blind.pack(root,root/'wrong-mode',names,after=guidance))
    blind.seal(guidance,advice)
    notes=blind.reveal(guidance,models)
    assert notes['observations']==advice['observations'] and 'score' not in notes['results'][names[0]]
    review.dashboard(prof,profile,before,root,[guidance],html)
    assert 'matched outlines' in html.read_text(encoding='utf8')
    untimed = root/names[1]/'proof.json'
    imported = blind.read(untimed)
    del imported['seconds']
    untimed.write_bytes(blind.encoded(imported))
    review.dashboard(prof, profile, before, root, [folder], html)
    assert before['models'][names[1]]['seconds'] is None
    assert before['models'][names[0]]['seconds'] == 1
    untimed.write_bytes(blind.encoded(dict(imported, seconds='unverified')))
    rejects(lambda: review.dashboard(prof, profile, before, root, [folder], html))
    untimed.write_bytes(blind.encoded(imported))
    (box/'A-01.png').write_bytes(png(88))
    rejects(lambda: blind.reveal(folder, models))
    (root/names[1]/'mesh.dat').write_bytes(b'changed')
    rejects(lambda: review.verified(prof, raw))
    proof = root/names[0]/'proof.json'
    proof.write_bytes(blind.encoded(dict(blind.read(proof), samples=4)))
    rejects(lambda: blind.pack(root, root/'second', names))


if __name__ == '__main__':
    guards()
    # Inherit the workspace ACL on Windows. The test opens no user files.
    parent = Path(__file__).resolve().parents[1]
    tmp = parent/('review-fixture-'+secrets.token_hex(8))
    tmp.mkdir()
    try:
        run(tmp)
    finally:
        if tmp.resolve(strict=True) == tmp and tmp.parent == parent:
            shutil.rmtree(tmp)
    print('OK: support ring, posed surface, profile, guards, anonymous packet and vote integrity')
