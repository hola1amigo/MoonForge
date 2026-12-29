"""Compare registered shapes before rendering. Model-specific sampling stays in the study."""
import argparse
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
from desk import blind


def number(x):
    if type(x) not in (int, float) or not math.isfinite(x):
        raise ValueError('Expected a finite measurement')
    return x


def part(parent, name):
    if not isinstance(name, str) or not name or name in ('.', '..') or Path(name).name != name:
        raise ValueError('Expected a single path component')
    return parent/name


def screen(profile, samples):
    """Pure decision step. Do not use model names, images or votes for evaluation."""
    base = profile['baseline']
    models = samples['models']
    ref = models[base]
    frames = profile['frames']
    regions = profile['regions']
    if (samples['baseline'] != base or ref['sha256'] != profile['sha256']
            or samples['static_pose'] != profile['static_pose'] or not ref['topology']):
        raise ValueError('Wrong reference, mesh or neutral pose')
    if (not regions or not frames or len(frames) != len(set(frames))
            or profile['static_pose'] not in frames or not profile['measures']):
        raise ValueError('Incomplete protection profile')
    report = dict(baseline=base, static_pose=samples['static_pose'], models={})
    if len(models) < 2:
        raise ValueError('Include at least one candidate alongside the reference')
    for key, model in models.items():
        if model['topology'] != ref['topology'] or not re.fullmatch('[0-9a-f]{64}', model['sha256']):
            raise ValueError('Different topology or invalid digest: '+key)
        cases = {r['pose']:r['regions'] for r in model['frames']}
        if len(cases) != len(model['frames']) or set(cases) != set(frames):
            raise ValueError('Missing, repeated or incompatible poses: '+key)
        locks = {}
        for name, rule in regions.items():
            limit = number(rule['limit_mm'])
            if limit < 0 or type(rule['count']) is not int or rule['count'] < 1:
                raise ValueError('Bad guard definition: '+name)
            readings = []
            for pose in frames:
                sample = cases[pose][name]
                peak = number(sample['peak_mm'])
                if (type(sample['count']) is not int or sample['count'] != rule['count']
                        or type(sample['moved']) is not int or not 0 <= sample['moved'] <= sample['count']
                        or type(sample['vertex']) is not int or sample['vertex'] < 0
                        or peak < 0 or (key == base and (peak or sample['moved']))):
                    raise ValueError('Invalid measurement: '+key+'/'+pose+'/'+name)
                readings.append(dict(sample, pose=pose))
            worst = max(readings, key=lambda x:x['peak_mm'])
            locks[name] = dict(worst, failed=sum(x['peak_mm'] > limit for x in readings))
        values, flags = {}, []
        for group in profile['measures']:
            mode, tol = group['mode'], number(group['warning'])
            if mode not in ('fraction', 'mm') or tol <= 0 or not group['keys']:
                raise ValueError('Unknown comparison or tolerance')
            for metric in group['keys']:
                a = number(ref['features'][metric])
                b = number(model['features'][metric])
                if metric in values or (mode == 'fraction' and (a <= 0 or b <= 0)):
                    raise ValueError('Invalid or duplicate feature: '+metric)
                delta = number((b/a-1) if mode == 'fraction' else (b-a))
                if abs(delta) > tol:
                    flags.append(metric)
                values[metric] = dict(value=b, change=delta, warn=abs(delta)>tol)
        failed = [name for name,row in locks.items() if row['failed']]
        state = 'baseline' if key == base else 'blocked' if failed else 'inspect' if flags else 'eligible'
        report['models'][key] = dict(sha256=model['sha256'], state=state, regions=locks,
                                     blocked=failed, warnings=flags, features=values)
    return report


def verified(profile_path, sample_path):
    profile, samples = blind.read(profile_path), blind.read(sample_path)
    root = (profile_path.parent/profile['model_root']).resolve(strict=True)
    for key, model in samples['models'].items():
        folder = part(root, key)
        asset = part(folder, profile['mesh_file'])
        if (asset.resolve(strict=True) != asset or sha256(asset.read_bytes()).hexdigest() != model['sha256']):
            raise ValueError('Re-measure the changed source: '+key)
    report = screen(profile, samples)
    report['profile_sha256'] = sha256(blind.encoded(profile)).hexdigest()
    report['samples_sha256'] = sha256(blind.encoded(samples)).hexdigest()
    return profile, report


def save(path, contents):
    path.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        draft = Path(stream.name)
        stream.write(contents)
    try:
        draft.replace(path)
    finally:
        draft.unlink(missing_ok=True)


def link(file, dest):
    relative = os.path.relpath(file.resolve(strict=True), dest.parent.resolve())
    return quote(Path(relative).as_posix(), safe='/')


def write_page(profile_path, profile, report, results, dest):
    links = [{'label':title, 'url':link(profile_path.parent/file, dest)}
             for title,file in profile.get('evidence', {}).items()]
    data = dict(profile=profile, report=report, reviews=results, links=links,
                desk=link(HERE, dest)+'/')
    save(dest, blind.page(HERE/'review.html', data).encode())


def dashboard(profile_path, profile, report, casts, rounds, dest):
    results = [blind.reveal(folder, report['models']) for folder in rounds]
    keys = [blind.read(folder/'key.json') for folder in rounds]
    if len({r['ticket'] for r in results}) != len(results):
        raise ValueError('A single ballot cannot count twice')
    for key, model in report['models'].items():
        folder = part(casts, key)
        proof = blind.read(folder/'proof.json')
        if (proof['sha256'] != model['sha256'] or set(proof['files']) != set(profile['views'])
                or not proof['rig']):
            raise ValueError('Wrong preview inputs for '+key)
        model['images'] = {}
        for view in profile['views']:
            path = part(folder, view+'.png')
            raw = path.read_bytes()
            if sha256(raw).hexdigest() != proof['files'][view]:
                raise ValueError('Changed preview: '+view)
            # Check the image itself against every sealed ballot, not just the model id.
            rendered = sha256(blind._plain_png(raw)[0]).hexdigest()
            for k, review in zip(keys, results):
                j = k['views'].index(view)+1
                label = review['results'][key]['label']
                if rendered != k['files'][f'{label}-{j:02}.png']:
                    raise ValueError('Review used a different preview')
            model['images'][view] = link(path, dest)
        # Existing plates may be imported without a renderer timer.
        model['seconds'] = number(proof['seconds']) if 'seconds' in proof else None
    write_page(profile_path, profile, report, results, dest)


def selected(profile_path, models=()):
    """The registered baseline belongs to the supplied study, independent of any head release."""
    profile = blind.read(profile_path)
    root = (profile_path.parent/profile['model_root']).resolve(strict=True)
    names = [profile['baseline'], *models]
    if len(set(names)) != len(names):
        raise ValueError('Provide distinct candidates without the baseline')
    for name in names:
        file = part(part(root, name), profile['mesh_file'])
        if not file.is_file() or file.resolve() != file:
            raise ValueError('Missing source: '+name)
    base = root/profile['baseline']/profile['mesh_file']
    if sha256(base.read_bytes()).hexdigest() != profile['sha256']:
        raise ValueError('The approved baseline has changed')
    return root, names, base, profile


def preflight(opts):
    """Run only explicitly selected local adapters. A failed screen cannot start a cast."""
    from project import blender_exe
    root, names, _, profile = selected(opts.profile, opts.models)
    blender = blender_exe()
    out = opts.directory.resolve()
    location = out.relative_to(root)
    adapters = [opts.sampler] + ([opts.preview] if opts.preview else [])
    for script in adapters:
        if not script.is_file() or script.suffix != '.py':
            raise ValueError('Supply the local Blender script explicitly')
    out.mkdir(parents=True, exist_ok=False)

    def run(script, target, log):
        command = [str(blender), '--background', '--factory-startup', '-t', '6',
                   '--disable-autoexec', '--python-exit-code', '3', '-P', str(script.resolve()),
                   '--', str(location/target), *names]
        with (out/log).open('xb') as f:
            result = subprocess.run(command, cwd=root, stdout=f, stderr=subprocess.STDOUT)
        if result.returncode:
            raise ValueError('Blender failed. Inspect '+str(out/log))

    run(opts.sampler, 'samples.json', 'sample.log')
    measured, result = verified(opts.profile, out/'samples.json')
    if measured != profile:
        raise ValueError('The study profile changed during sampling')
    if set(names) != set(result['models']):
        raise ValueError('Sampler did not return the requested studies')
    stopped = check_result(result, out/'screen.json')
    write_page(opts.profile, profile, result, [], out/'screen.html')
    print('Screen', out/'screen.html')
    if stopped:
        return 2
    if opts.preview:
        run(opts.preview, 'casts', 'preview.log')
        for name, row in result['models'].items():
            if blind.read(out/'casts'/name/'proof.json')['sha256'] != row['sha256']:
                raise ValueError('Preview does not belong to the screened mesh')
        print(blind.pack(out/'casts', out/'round-1', names, guidance=opts.guidance))
    return 0


def check_result(result, dest):
    save(dest, blind.encoded(result))
    for name, row in result['models'].items():
        print(name, row['state'], 'locks', ','.join(row['blocked']) or '-',
              'review', ','.join(row['warnings']) or '-')
    return any(m['state'] in ('blocked', 'inspect') for m in result['models'].values())


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    ops = cli.add_subparsers(dest='mode', required=True)
    status = ops.add_parser('status', help='Verify the registered source without opening Blender.')
    status.add_argument('profile', type=Path)
    run = ops.add_parser('preflight', help='Sample registered .blend files. Only eligible batches reach previews.')
    run.add_argument('profile', type=Path)
    run.add_argument('sampler', type=Path)
    run.add_argument('directory', type=Path)
    run.add_argument('models', nargs='+')
    run.add_argument('--preview', type=Path, help='Optional matched preview adapter for an anonymous packet')
    run.add_argument('--guidance', action='store_true', help='Use score-free guidance if a preview packet is produced')
    check = ops.add_parser('screen', help='Geometry only. Exit 2 to stop before expensive renders.')
    report = ops.add_parser('report', help='Build a local review page after sealing the votes.')
    for op in [check, report]:
        op.add_argument('profile', type=Path)
        op.add_argument('samples', type=Path)
        op.add_argument('output', type=Path)
    check.add_argument('--audit', action='store_true', help='Historical replay. Keep the same flags without stopping.')
    report.add_argument('casts', type=Path)
    report.add_argument('rounds', nargs='+', type=Path)
    make = ops.add_parser('pack', help='Hand off only the packet folder.')
    make.add_argument('casts', type=Path)
    make.add_argument('directory', type=Path)
    make.add_argument('models', nargs='+')
    make.add_argument('--after', type=Path, help='Use identical images but change every label from this round')
    make.add_argument('--guidance', action='store_true', help='Per-view observations, preservation and retest advice without scores')
    seal = ops.add_parser('seal', help='Check and store a completed independent ballot once.')
    seal.add_argument('directory', type=Path)
    seal.add_argument('opinion', type=Path)
    opts = cli.parse_args(argv)
    if opts.mode == 'status':
        _, names, base, profile = selected(opts.profile)
        print(json.dumps(dict(project='profile', version=names[0], source=str(base), model=str(base), sha256=profile['sha256'],
                              verified=True, profile=str(opts.profile.resolve())), ensure_ascii=False))
        return 0
    if opts.mode == 'preflight':
        return preflight(opts)
    if opts.mode == 'pack':
        print(blind.pack(opts.casts, opts.directory, opts.models, after=opts.after, guidance=opts.guidance))
    elif opts.mode == 'seal':
        blind.seal(opts.directory, blind.read(opts.opinion))
        print('Sealed', opts.directory)
    else:
        suffix = '.json' if opts.mode == 'screen' else '.html'
        if (opts.output.suffix.lower() != suffix
                or opts.output.resolve() in (opts.profile.resolve(), opts.samples.resolve())):
            raise ValueError('Use a separate '+suffix+' output')
        profile, result = verified(opts.profile, opts.samples)
        if opts.mode == 'report':
            dashboard(opts.profile, profile, result, opts.casts, opts.rounds, opts.output)
            print('Report', opts.output)
        else:
            if check_result(result, opts.output) and not opts.audit:
                return 2
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (OSError, KeyError, TypeError, ValueError, IndexError) as exc:
        raise SystemExit('Review stopped: '+str(exc)) from exc
