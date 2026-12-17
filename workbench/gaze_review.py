"""Package a completed gaze trial in a single offline comparison page."""
import base64,json,sys
from pathlib import Path
import project

home=Path(__file__).resolve().parent
trial=Path(sys.argv[1]).resolve(strict=True)
release=project.resolve()
tag=release['version']
base=Path(release['source']).parent
out=project.ROOT/'review'/(tag+'_eyes')
def read(path):
    return json.loads((trial/path).read_text(encoding='utf8'))
assert read('result.json')['original']==release['sha256']
model=trial/'0003.blend'
if not model.is_file():model=out/f'MoonForge_{tag.upper()}_ABC.blend'
for name in ['checks.json','gaze_checks.json']:
    test=read(name)
    assert test['passed'] and test['sha256']==project.digest(model)
def embed(path):
    return 'data:image/png;base64,'+base64.b64encode(path.read_bytes()).decode('ascii')
def frame(i,area='face',yaw=0):
    meta=read(f'{i:04d}_render.json')['args']['args']
    assert meta['area']==area and meta['yaw']==yaw
    return embed(trial/f'{i:04d}.png')
angles={'front':0,'oblique':22.5,'side':90,'sixty':60}
images={'ref':{},'base':{'eyes':frame(5,'eyes')}}
for key,name in [('front','02_头部正面'),('oblique','05_头部前斜'),('side','03_头部左侧')]:
    images['ref'][key]=embed(project.ROOT/'references'/'02_头部'/(name+'.png'))
for key in angles:images['base'][key]=embed(base/(key+'.png'))
for stage,k in enumerate('ABC'):
    start=7+6*stage
    images[k]={'eyes':frame(start,'eyes')}
    for n,(key,yaw) in enumerate(angles.items(),1):
        images[k][key]=frame(start+n,yaw=yaw)
images['C'].update(half=frame(25,'eyes'),closed=frame(27,'eyes'))
html=(home/'gaze_review.html').read_text(encoding='utf8').replace('PROJECT_TAG',tag.upper())
out.mkdir(exist_ok=True)
with (out/'index.html').open('x',encoding='utf8') as f:
    f.write(html.replace('PACKED_IMAGES',json.dumps(images,separators=(',',':'))))
print(out)

