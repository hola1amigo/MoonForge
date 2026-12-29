"""Offline, identity-free inspection packets. Keep the assignment outside the packet."""
from hashlib import sha256
import json
from pathlib import Path
import re
import secrets
import struct
import zlib


def read(path):
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError('Duplicate key in '+str(path))
        return obj
    return json.loads(Path(path).read_text(encoding='utf-8-sig'), object_pairs_hook=unique)


def encoded(data):
    return json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False).encode()


def page(template, data):
    # Treat votes, profile text and file names as data even in local documents.
    content = encoded(data).decode().replace('<', r'\u003c')
    return template.read_text(encoding='utf-8').replace('/*DATA*/null', content)


def _id(name):
    if not isinstance(name, str) or not re.fullmatch(r'[\w-]{1,80}', name):
        raise ValueError('Use a directory or view identifier without path components')
    return name


def _plain_png(raw):
    """Copy compressed RGB scanlines verbatim. Do not expose renderer text/EXIF."""
    if raw[:8] != b'\x89PNG\r\n\x1a\n':
        raise ValueError('Expected PNG')
    data, size, pos, pixels = bytearray(raw[:8]), None, 8, False
    while pos+12 <= len(raw):
        n, kind = struct.unpack_from('>I4s', raw, pos)
        end = pos+12+n
        if end > len(raw) or zlib.crc32(raw[pos+4:end-4]) != int.from_bytes(raw[end-4:end], 'big'):
            raise ValueError('Invalid PNG chunk')
        if kind == b'IHDR' and pos == 8 and n == 13:
            size = struct.unpack_from('>II', raw, pos+8)
            if not all(size) or raw[pos+17] not in (2, 6):
                raise ValueError('Use RGB or RGBA images')
        if kind == b'IDAT':
            pixels = True
        if kind in (b'IHDR', b'IDAT', b'IEND', b'sRGB', b'gAMA', b'cHRM'):
            data.extend(raw[pos:end])
        if kind == b'IEND' and size and pixels and n == 0 and end == len(raw):
            return bytes(data), size
        pos = end
    raise ValueError('Incomplete PNG')


def pack(casts, folder, models, after=None, *, guidance=False):
    if not 2 <= len(models) <= 26 or len(set(models)) != len(models):
        raise ValueError('Provide 2 to 26 distinct models')
    order = list(models)
    if after is None:
        secrets.SystemRandom().shuffle(order)
    else:
        previous = read(after/'key.json')
        assigned = previous['assignment']
        order = [assigned[chr(65+i)] for i in range(len(models))]
        if set(order) != set(models):
            raise ValueError('The preceding packet must use the same set of models')
        # Sattolo shuffle. Every label must present a different design.
        for i in range(len(order)-1, 0, -1):
            j = secrets.randbelow(i)
            order[i], order[j] = order[j], order[i]
    assignments, checks, copies, sizes = {}, {}, {}, {}
    setup = None
    for i, name in enumerate(order):
        label = chr(65+i)
        sub = casts/_id(name)
        proof = read(sub/'proof.json')
        source = proof['sha256']
        if not re.fullmatch('[0-9a-f]{64}', source) or source in checks.values():
            raise ValueError('Need distinct, identified mesh snapshots')
        checks[name] = source
        assignments[label] = name
        if not proof['views'] or set(proof['views']) != set(proof['files']):
            raise ValueError('Missing proof views')
        rig = (proof['rig'], proof['views'], proof['samples'])
        if not setup:
            setup = rig
            views = list(proof['views'])
        if not rig[0] or setup != rig:
            raise ValueError('Camera, lighting rig or samples differ')
        for j, key in enumerate(views):
            raw = (sub/(_id(key)+'.png')).read_bytes()
            if sha256(raw).hexdigest() != proof['files'][key]:
                raise ValueError('Plate changed since rendering')
            png, size = _plain_png(raw)
            if sizes.setdefault(key, size) != size:
                raise ValueError('Mismatched view sizes')
            copies[f'{label}-{j+1:02}.png'] = png
    if after is not None:
        if previous['sources'] != checks or previous['views'] != views:
            raise ValueError('The preceding packet used different meshes or views')
        for old_label, name in assigned.items():
            label = next(k for k, v in assignments.items() if v == name)
            for j in range(1, len(views)+1):
                if sha256(copies[f'{label}-{j:02}.png']).hexdigest() != previous['files'][f'{old_label}-{j:02}.png']:
                    raise ValueError('Use identical images in a counterbalanced review')
    ticket = secrets.token_hex(12)
    manifest = dict(ticket=ticket, labels=list(assignments), views=len(views))
    if guidance:
        manifest['guidance'] = True
    if after is not None and bool(read(after/'packet'/'packet.json').get('guidance')) != guidance:
        raise ValueError('Use the same review method in both packets')
    copies['index.html'] = page(Path(__file__).resolve().parents[1]/'blind.html', manifest).encode()
    copies['packet.json'] = encoded(manifest)
    # Random labels are the only identifiers and file order in the hand-off.
    folder.mkdir(parents=True, exist_ok=False)
    box = folder/'packet'
    box.mkdir()
    for file, data in copies.items():
        (box/file).write_bytes(data)
    receipt = dict(ticket=ticket, sources=checks, assignment=assignments, views=views,
                   files={k:sha256(v).hexdigest() for k, v in copies.items()})
    (folder/'key.json').write_bytes(encoded(receipt))
    return box


def _verify(folder, vote):
    key = read(folder/'key.json')
    box = folder/'packet'
    if set(f.name for f in box.iterdir()) != set(key['files']):
        raise ValueError('Do not put votes or other files inside the packet')
    for name, h in key['files'].items():
        if Path(name).name != name or sha256((box/name).read_bytes()).hexdigest() != h:
            raise ValueError('Packet has changed')
    manifest = read(box/'packet.json')
    if (manifest['ticket'] != key['ticket'] or vote['ticket'] != key['ticket']
            or set(manifest['labels']) != set(key['assignment'])
            or set(key['sources']) != set(key['assignment'].values())
            or len(key['assignment']) != len(key['sources'])):
        raise ValueError('Vote or labels do not match this packet')
    if manifest.get('guidance'):
        fields = {'summary', 'keep', 'next', 'stop'}
        if (set(vote) != fields | {'ticket', 'observations'}
                or not isinstance(vote['observations'], dict)
                or set(vote['observations']) != {str(i+1) for i in range(len(key['views']))}
                or any(not isinstance(vote[k], str) or not vote[k].strip() for k in fields)):
            raise ValueError('Record every view, what to preserve, a single trial and a stopping condition')
        for row in vote['observations'].values():
            if (not isinstance(row, dict) or set(row) != {'seen', 'note'}
                    or row['seen'] not in ('difference', 'tie', 'unclear')
                    or not isinstance(row['note'], str) or not row['note'].strip()):
                raise ValueError('Each view needs a finding and a localized note')
        return key
    if set(vote['scores']) != set(key['assignment']):
        raise ValueError('Missing label')
    for row in vote['scores'].values():
        if type(row['score']) is not int or not 1 <= row['score'] <= 5:
            raise ValueError('All items require a score from 1 to 5')
        if not isinstance(row['note'], str) or not row['note'].strip():
            raise ValueError('Every score needs an observation')
    if not isinstance(vote['summary'], str) or not vote['summary'].strip():
        raise ValueError('Missing independent conclusion')
    return key


def seal(folder, vote):
    key = _verify(folder, vote)
    record = dict(vote=vote, assignment_sha=sha256(encoded(key)).hexdigest())
    with (folder/'sealed.json').open('xb') as out:
        out.write(encoded(record))


def reveal(folder, models):
    record = read(folder/'sealed.json')
    vote = record['vote']
    key = _verify(folder, vote)
    if (sha256(encoded(key)).hexdigest() != record['assignment_sha']
            or key['sources'] != {name:r['sha256'] for name,r in models.items()}):
        raise ValueError('Sealed review does not match the current meshes or key')
    if read(folder/'packet'/'packet.json').get('guidance'):
        return dict(vote, assignment=key['assignment'], views=key['views'],
                    results={name:dict(label=k) for k,name in key['assignment'].items()})
    return dict(ticket=key['ticket'], summary=vote['summary'],
                results={name:dict(label=k, score=vote['scores'][k]['score'],
                                   note=vote['scores'][k]['note'])
                         for k,name in key['assignment'].items()})
