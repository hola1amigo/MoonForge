"""One local, serial mailbox per isolated Blender copy. Only typed read/preview jobs."""
import asyncio
import json
from pathlib import Path
import re
import secrets
import sys
import time
import project

ROOT=Path(__file__).resolve().parent/'trials'
# Requests cannot choose paths, run scripts, publish releases or change the stored pose.
ACTIONS=('diagnose','preview','sweep','lid_curve','status','quit')


def put(path,data):
    tmp=path.with_suffix('.pending')
    with tmp.open('x',encoding='utf8') as f:json.dump(data,f,allow_nan=False)
    tmp.replace(path)


def send(name):
    if not re.fullmatch(r'\d{8}-\d{6}-[a-f0-9]{6}',name):raise ValueError('Invalid session ID')
    folder=ROOT/name
    live=folder/'resident.json'
    if folder.resolve()!=folder or not live.is_file():raise ValueError('No active session')
    for line in sys.stdin:
        job=json.loads(line)
        if not isinstance(job,dict) or job.get('action') not in ACTIONS:raise ValueError('Unsupported resident action')
        if not live.is_file():raise ValueError('Session closed')
        key=secrets.token_hex(10)
        reply=folder/(key+'.reply')
        put(folder/(key+'.request'),job)
        end=time.monotonic()+400
        while not reply.exists():
            if time.monotonic()>end or not live.exists():
                if reply.exists():break
                raise TimeoutError('Session unavailable. Inspect its trial directory before retrying.')
            time.sleep(.09)
        result=json.loads(reply.read_text(encoding='utf8'))
        print(json.dumps(result,ensure_ascii=False),flush=True)
        if 'error' in result:raise ValueError(result['error'])


async def serve(out,info,initial,inspect):
    import rapid
    live=out/'resident.json'
    stamp=dict(session=out.name,pid=initial['pid'],version=info['version'],sha256=info['sha256'])
    put(live,stamp)
    print('READY',json.dumps(stamp),flush=True)
    deadline=time.monotonic()+3200
    idle=time.monotonic()+900
    count=0
    try:
        while time.monotonic()<min(deadline,idle):
            queue=sorted(out.glob('*.request'),key=lambda f:f.stat().st_mtime_ns)
            if not queue:
                await asyncio.sleep(.12)
                continue
            file=queue[0]
            if file.resolve()!=file or not re.fullmatch('[a-f0-9]{20}',file.stem):
                raise ValueError('Unexpected mailbox path')
            path=file.with_suffix('.job')
            file.rename(path)
            count+=1
            tag=f'{count+1:04d}'
            try:
                if path.stat().st_size>16384:raise ValueError('Request too large')
                request=json.loads(path.read_text(encoding='utf8'))
                action=request.pop('action')
                if action=='quit':
                    put(file.with_suffix('.reply'),dict(**stamp,closing=True))
                    break
                if project.resolve()!=info:raise RuntimeError('Published source changed. Restart the session.')
                if action=='status':
                    current=await inspect(tag+'_state','desk/scene.py')
                    result=dict(**stamp,controls=current['controls'],invalid=current['invalid_drivers'])
                elif action in ACTIONS:
                    result=await rapid.run(action,request,info,out,tag,inspect)
                else:raise ValueError('Unsupported resident action')
            except (KeyError,ValueError,TypeError,AttributeError) as exc:
                result=dict(error=str(exc)[:450])
            except Exception as exc:
                put(file.with_suffix('.reply'),dict(error=str(exc)[:450]))
                raise
            put(file.with_suffix('.reply'),result)
            idle=time.monotonic()+900
    finally:
        live.unlink(missing_ok=True)
    return dict(session='resident',jobs=count,source=info)
