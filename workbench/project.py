"""One release resolver for the desk, command-line tools and new modeling tasks."""
from pathlib import Path
import base64
import hashlib
import json
import math
import re
import zlib

ROOT = Path(__file__).resolve().parents[1]
# Registered front-plate centre x, row, depth, span and height/width for both preview modes.
FRAMES = {'eyes':(0,396,111,207,.37),'mouth':(0,486,103,127,.58),
          'nose':(0,440,90,99,.81),'jaw':(0,490,165,244,.59),'brows':(0,353,108,206,.42),
          'chin':(0,513,120,147,.56),
          'face':(0,425,125,340,.78),'head':(0,340,165,540,1.),
          'eye.L':(51,395,111,81,.68),'eye.R':(-51,395,111,81,.68),
          'lash.L':(55,395,119,87,.60),'lash.R':(-55,395,119,87,.60),
          'socket.L':(58,383,124,114,.72),'socket.R':(-58,383,124,114,.72)}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def version_path(tag):
    if not re.fullmatch(r'v[0-9]{2,}[a-z]?', tag):
        raise ValueError('Use a control version such as v14, not an animation or a path')
    return ROOT/'versions'/tag/f'MoonForge_{tag}.blend'


def released():
    # An unfinished directory or an animation branch never selects the next input.
    tags = [p.stem.split('_')[0] for p in (ROOT/'review').glob('v*_sha256.json')
            if re.fullmatch(r'v[0-9]{2,}_sha256', p.stem)]
    if not tags:
        raise FileNotFoundError('No published control manifest under review/')
    return sorted(tags, key=lambda v: int(v[1:]))


def resolve(tag=None):
    latest = released()[-1]
    tag = tag or latest
    src = version_path(tag)
    if src.resolve() != src or not src.is_file():
        raise FileNotFoundError(src)
    sha = digest(src)
    manifest = ROOT/'review'/f'{tag}_sha256.json'
    if manifest.exists():
        checks = json.loads(manifest.read_text(encoding='utf-8-sig'))
        if checks.get(src.relative_to(ROOT).as_posix()) != sha:
            raise ValueError(f'{tag} does not match {manifest.name}. Check the project before editing.')
    page=ROOT/'review'/f'{tag}.html'
    return dict(version=tag, latest=latest, source=str(src), sha256=sha,
                verified=manifest.exists(), review=str(page) if page.is_file() else None)


def study_views():
    for name,yaw in [('side',90),('front',0),('oblique',22.5)]:
        for bare in (False,True):
            for clay in (False,True):
                for rake in (False,True):
                    stem=name+('_bare' if bare else '')+('_clay' if clay else '')+('_rake' if rake else '')
                    yield stem,dict(yaw=yaw,hide_hair=bare,clay=clay,light='rake' if rake else 'studio')

def orbit_panel(path):
    template=(ROOT/'workbench/orbit.html').read_text(encoding='utf8')
    file=path.with_name('contacts.json')
    profiles=None
    if file.is_file():
        rows=json.loads(file.read_text(encoding='utf8'))['samples']['current']
        profiles=[[float(v) for v in rows['Brow.'+s]['profile']] for s in 'LR']
        if any(len(row)!=100 or not all(map(math.isfinite,row)) for row in profiles):
            raise ValueError('Invalid brow profiles in contacts.json. Re-export orbit or study.')
    return template.replace('BROW_PROFILES',json.dumps(profiles)).replace('ORBIT_DATA',base64.b64encode(path.read_bytes()).decode('ascii'))

def viewer(tag, step, data, nav='', study=None, base='', refs='', orbit=None):
    page = (ROOT/'workbench/viewer.html').read_text(encoding='utf8')
    if study is not None:
        orbit=orbit or study/'orbit.bin'
        nav+=orbit_panel(orbit).replace('PROJECT_TAG',tag.upper())
        for name,_ in study_views():
            if not (study/(name+'.png')).is_file():raise FileNotFoundError(name)
        section=(study/'sections.json').read_text(encoding='utf8')
        panel=(ROOT/'workbench/study.html').read_text(encoding='utf8')
        page=page.replace('<!--STUDY-->',panel.replace('STUDY_BASE',base).replace('REF_BASE',refs)
                          .replace('SECTION_DATA',section))
    return (page.replace('PROJECT_TAG',tag.upper()).replace('FRAME_ID',step)
            .replace('<!--PROJECT_NAV-->',nav).replace('FIELD_DATA',base64.b64encode(data).decode('ascii')))


def desk_page(tag,study,orbit=None):
    # Both publish and sync replace the shared page. Keep legacy trial viewers readable.
    orbit=orbit or study/'orbit.bin'
    raw=zlib.decompress(orbit.read_bytes())
    end=4+int.from_bytes(raw[:4],'little')
    header=json.loads(raw[4:end])
    count=header.get('surface',{}).get('vertices',0)
    indices=sum(size for _,size in header['groups'])
    if not 0<count<=header['count'] or len(raw)!=end+12*header['count']+4*indices+6*count:
        raise ValueError('Missing or incomplete surface diagnostics. Re-export orbit or study.')
    if any(name=='Brow' for name,_ in header['groups']) and not orbit.with_name('contacts.json').is_file():
        raise ValueError('Missing contacts.json for the brow curves. Include it alongside orbit.bin.')
    del raw
    model=version_path(tag)
    nav = (f'<nav><a href="../versions/{tag}/{model.name}">打开 {tag.upper()} 控制工程</a>'
           f'<a href="../review/{tag}.html">本轮对照</a><a href="../review/index.html">项目历程</a>'
           '<a href="README.md">工作台操作</a></nav>')
    gaze=ROOT/'review'/(tag+'_eyes')/'index.html'
    if gaze.is_file():
        nav+=f'<nav><a href="../review/{tag}_eyes/index.html">眼神实验对照</a></nav>'
    prefix='../'+study.relative_to(ROOT).as_posix()+'/'
    return viewer(tag,'已发布',(study/'surface.bin').read_bytes(),nav,study,prefix,'../references/02_头部/',orbit)

def publish(tag):
    """Publish after reopening and checking the candidate. Manifest is the commit point."""
    parent = resolve()
    model = version_path(tag)
    if tag != f"v{int(parent['version'][1:])+1:02d}" or model.resolve()!=model:
        raise ValueError('Expected the next numbered control version')
    report=model.parent/'checks.json'
    evidence = json.loads(report.read_text(encoding='utf8'))
    if (evidence['passed'] is not True or evidence['parent_sha256']!=parent['sha256']
            or evidence['sha256']!=digest(model)):
        raise ValueError('Check failed or different source/candidate')
    plate = model.parent/'surface.bin'
    review = ROOT/'review'/f'{tag}.html'
    files=[f for f in model.parent.rglob('*') if f.is_file()]
    if any(f.resolve()!=f for f in files):raise ValueError('Unexpected link in release folder')
    items = [model,report,plate,review,*files]
    hashes = {p.relative_to(ROOT).as_posix():digest(p) for p in sorted(set(items))}
    page = desk_page(tag,model.parent)
    path = ROOT/'review'/f'{tag}_sha256.json'
    tmp = path.with_suffix('.pending')
    with tmp.open('x',encoding='utf8') as f:
        json.dump(hashes,f,indent=2)
    index = ROOT/'workbench/index.html'
    draft = index.with_suffix('.pending')
    draft.write_text(page,encoding='utf8')
    tmp.rename(path)
    try:
        draft.replace(index)
    except OSError:
        path.rename(tmp)
        raise
    return resolve()


if __name__ == '__main__':
    print(json.dumps(resolve(),ensure_ascii=False,indent=2))

