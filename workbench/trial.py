"""Local MoonForge MCP session on an isolated copy of the current control project."""
import argparse
import re
import project
from regions import BOXES, check_stroke
import asyncio
import base64
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import site
import socket
import subprocess
import sys
import time
from datetime import timedelta

root = Path(__file__).resolve().parent
site.addsitedir(str(root/'packages'))
if sys.argv[1:] == ['--server']:
    from blender_mcp_server.server import main
    main([])
    raise SystemExit

parser=argparse.ArgumentParser()
mode=parser.add_mutually_exclusive_group()
for option in ('desk','live','status','demo','resident','refresh'):
    mode.add_argument('--'+option,action='store_true')
mode.add_argument('--publish',metavar='TAG')
mode.add_argument('--send',metavar='SESSION')
parser.add_argument('--version')
options=parser.parse_args()

def blender_exe():
    local=root/'blender.local'
    path=os.environ.get('MOONFORGE_BLENDER')
    if not path and local.is_file():
        path=local.read_text(encoding='utf-8-sig').strip()
    path=path or shutil.which('blender')
    if not path or not Path(path).is_file():
        raise FileNotFoundError('Set MOONFORGE_BLENDER to the Blender executable.')
    return path

if options.version and (options.resident or options.send or options.refresh):
    parser.error('Resident sessions and refresh always use the latest release')
if options.send:
    import resident
    resident.send(options.send)
    raise SystemExit

example=root.parent/'examples/quickstart.py'
if options.demo and example.is_file():
    if options.version:parser.error('Run the example in a clean checkout without --version')
    subprocess.run([blender_exe(),'-b','--factory-startup','--disable-autoexec','-t','6',
                    '--python-exit-code','1','-P',str(example)],check=True)
    raise SystemExit

def refresh_desk(info,study,orbit=None):
    # Prepare outside the live page, then recheck the release just before replacing it.
    page=project.desk_page(info['version'],study,orbit)
    draft=root/('index-'+secrets.token_hex(8)+'.pending')
    try:
        draft.write_text(page,encoding='utf8')
        if project.resolve()!=info:raise ValueError('Release changed during desk refresh')
        draft.replace(root/'index.html')
    finally:
        draft.unlink(missing_ok=True)


if options.publish:
    if options.version:parser.error('Publish one candidate at a time')
    released=project.publish(options.publish)
    import rapid
    rapid.library(released)
    print(json.dumps(released,ensure_ascii=False,indent=2))
    raise SystemExit
if options.demo and options.version: parser.error('The historical smoke test has a fixed fixture')
info=project.resolve('v08b' if options.demo else options.version)
print(json.dumps(info,ensure_ascii=False),flush=True)
if options.status: raise SystemExit
if options.refresh:
    import rapid
    rapid.library(info)
    refresh_desk(info,Path(info['source']).parent)
    raise SystemExit
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
version = info['version']
source = Path(info['source'])
live = not options.demo
out = root/'trials'/(time.strftime('%Y%m%d-%H%M%S')+'-'+secrets.token_hex(3))
def write(name, obj):
    (out/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf8')

async def trial(env):
    server = StdioServerParameters(command=sys.executable, args=['-B','-S',str(Path(__file__).resolve()),'--server'],env=env)
    with (out/'mcp.log').open('w', encoding='utf8') as log:
        async with stdio_client(server,errlog=log) as pipes, ClientSession(*pipes) as client:
            hello=await client.initialize()
            print('MCP',hello.serverInfo.name,hello.protocolVersion,flush=True)
            async def call(tag, tool, **args):
                response=await client.call_tool(tool, args, read_timeout_seconds=timedelta(seconds=200))
                texts=[c.text for c in response.content if c.type=='text']
                if response.isError:
                    write(tag+'_error.json',dict(tool=tool,args=args,error=texts))
                    raise RuntimeError(' '.join(texts)[:1000])
                data=response.structuredContent
                if data is None:
                    data=json.loads(texts[0])
                write(tag+'.json',dict(tool=tool,args=args,reply=data))
                imgs=[c for c in response.content if c.type=='image']
                for i,c in enumerate(imgs):
                    (out/f'{tag}_{i}.png').write_bytes(base64.b64decode(c.data))
                print(tag, len(imgs), 'images',flush=True)
                return data.get('result',data)
            async def recipe(tag,name,**args):
                return await call(tag,'blender_recipe_run',recipe=name,arguments={**args,'object':'Head'})
            async def inspect(tag,script='desk/inspect_head.py',**args):
                report=await call(tag,'blender_python_exec',script_path=str(root/script),
                                  args=args,timeout_seconds=160 if args.get('action')=='render' else 60)
                if isinstance(report,str):
                    envelope=json.loads(report)
                    if envelope.get('error') or 'Traceback (most recent call last)' in envelope.get('stderr',''):
                        raise ValueError(envelope.get('error') or envelope['stderr'][-480:])
                    report=envelope['result']
                if not isinstance(report,dict) or 'error' in report:
                    raise ValueError(str(report))
                return report
            async def preview(tag):
                prefix=out/(tag+'_views')
                report=await inspect(tag+'_views',prefix=str(prefix))
                page=project.viewer(version,tag,prefix.with_suffix('.bin').read_bytes())
                prefix.with_suffix('.html').write_text(page,encoding='utf8')
                print(prefix.with_suffix('.html'),report['seconds'],'s',flush=True)
            async def capture(tag):
                await call(tag,'blender_view_capture',collection='01   |   MoonForge  /  v08b',
                           views=['front','three_quarter'],resolution=512,mode='solid',
                           focus={'center':[0,-.115,-.024],'radius':.105})
            await call('01_project','blender_project_get_info')
            if live:
                scene='desk/scene.py'
                initial=await inspect('0001_state',scene)
                defaults={k:p['value'] for k,p in initial['controls'].items()}
                print(json.dumps(dict(pid=initial['pid'],controls=defaults,invalid=initial['invalid_drivers'])),flush=True)
                if options.resident:
                    import resident
                    return await resident.serve(out,info,initial,inspect)
                cache={}
                invalid=initial['invalid_drivers']
                modified=False
                edits=set()
                # Commands operate only on the copy. Save edits once at exit or on checkpoint.
                for index in range(2,10000):
                    print('READY',flush=True)
                    line=await asyncio.to_thread(sys.stdin.readline)
                    if not line or line.strip()=='quit':
                        if (modified or edits) and not invalid:
                            await call('exit_save','blender_project_save',filepath=str(out/'working.blend'),overwrite=False)
                        return {'protocol':hello.protocolVersion,'session':'interactive','source':info}
                    tag=f'{index:04d}'
                    try:
                        request=json.loads(line)
                        if not isinstance(request,dict): raise ValueError('Send a JSON object')
                        action=request.pop('action')
                        if action in ('status','pose','reset'):
                            values=None if action=='status' else (defaults if action=='reset' else request['values'])
                            if values is not None and not isinstance(values,dict):raise ValueError('Expected control values')
                            current=await inspect(tag+'_state',scene,values=values,refresh_drivers=bool(invalid))
                            invalid=current['invalid_drivers']
                            print(json.dumps(dict(version=version,latest=project.released()[-1],**current)),flush=True)
                            if values is not None:cache.clear()
                            continue
                        if invalid:raise ValueError('Check drivers with status or reset first: '+str(invalid))
                        if action in ('preview','diagnose','sweep','lid_curve'):
                            import rapid
                            result=await rapid.run(action,request,info,out,tag,inspect)
                            print(json.dumps(result,ensure_ascii=False),flush=True)
                            continue
                        if action=='socket_gap':
                            if request:raise ValueError('socket_gap reads the current pose without arguments')
                            report=await inspect(tag+'_socket','desk/socket_gap.py')
                            print(json.dumps(report),flush=True)
                            continue
                        if action=='screen':
                            focus=request.pop('focus',[])
                            if request or not isinstance(focus,list) or any(k not in BOXES for k in focus):
                                raise ValueError('Use focus as a list of registered regions')
                            orbit=out/(tag+'_snapshot.bin')
                            await inspect(tag+'_snapshot','desk/orbit.py',file=str(orbit),basic=True)
                            report=project.screen(orbit,version,focus)
                            write(tag+'_screen.json',report)
                            print(json.dumps(dict(base=version,seconds=report['seconds'],motion=report['motion'],
                                regressions=report['regressions'],review=report['review'],observations=report['observations'],
                                cheeks=report['cheeks'],jaw_turn=report['jaw_turn'],jaw_floor=report['jaw_floor'])),flush=True)
                            continue
                        if action in ('study','section','orbit'):
                            device=request.pop('device','GPU') if action=='study' else 'CPU'
                            if device not in ('CPU','GPU','CUDA','OPTIX'):raise ValueError('Expected CPU, GPU, CUDA or OPTIX')
                            allowed={'orbit':{'sync','basic'},'study':{'sync'},'section':set()}
                            if set(request)-allowed[action]:raise ValueError('Unexpected study field')
                            sync=request.get('sync',False)
                            basic=request.get('basic',False)
                            if type(basic)!=bool or (basic and sync):
                                raise ValueError('Use basic=true for a standalone orbit only')
                            if sync and (sync is not True or index!=2 or not info['verified'] or version!=info['latest']):
                                raise ValueError('Only sync as first action on a verified current release')
                            folder=out/(tag+('_orbit' if action=='orbit' else '_study'))
                            folder.mkdir()
                            if action in ('orbit','study'):
                                orbit=folder/'orbit.bin'
                                ref=source.parent/'orbit.bin'
                                if sync or not ref.is_file():
                                    ref=project.version_path('v%02d'%max(0,int(version[1:])-1)).parent/'orbit.bin' if version[1:].isdigit() else None
                                base=str(ref) if ref and ref.is_file() else None
                                mesh=await inspect(tag+'_orbit','desk/orbit.py',file=str(orbit),base=base,basic=basic)
                                if mesh['brow_profiles']:
                                    contacts=await inspect(tag+'_brow','desk/attachment.py',parts=['brow'])
                                    (folder/'contacts.json').write_text(json.dumps(contacts),encoding='utf8')
                                print('Orbit',mesh['vertices'],mesh['triangles'],flush=True)
                            if action=='orbit':
                                shell=(root/'viewer.html').read_text(encoding='utf8').split('<!--PROJECT_NAV-->')[0]
                                page=shell+project.orbit_panel(orbit)+'</main></html>'
                                (folder/'index.html').write_text(page.replace('PROJECT_TAG',version.upper()).replace('FRAME_ID',tag),encoding='utf8')
                                if sync:
                                    refresh_desk(info,source.parent,orbit)
                                print(folder/'index.html',flush=True)
                                continue
                            counts=await inspect(tag+'_sections','desk/sections.py',file=str(folder/'sections.json'))
                            print(json.dumps(counts),folder,flush=True)
                            if action=='section':continue
                            for name,settings in project.study_views():
                                await inspect(tag+'_'+name,scene,action='render',file=str(folder/(name+'.png')),
                                              frame=project.FRAMES['face'],width=608,samples=7,device=device,**settings)
                            await inspect(tag+'_surface',prefix=str(folder/'surface'))
                            page=project.viewer(version,tag,(folder/'surface.bin').read_bytes(),study=folder,
                                                refs='../../../../references/02_头部/')
                            (folder/'index.html').write_text(page,encoding='utf8')
                            if sync:
                                refresh_desk(info,folder)
                            print(folder/'index.html',flush=True)
                            continue
                        if action in ('render','quick'):
                            if action=='render':request.setdefault('device','GPU')
                            if request.get('device','CPU') not in ('GPU','CPU','CUDA','OPTIX'):raise ValueError('Expected CPU, GPU, CUDA or OPTIX')
                            if action=='quick' and request.get('device') in ('CUDA','OPTIX'):raise ValueError('Use render to select a Cycles backend')
                            fields={'area','yaw','width','samples','refresh','device','hide'}
                            if action=='render':fields.update(('hide_hair','clay','light','pitch'))
                            if set(request)-fields:raise ValueError('Unknown render field')
                            if 'hide' in request:
                                names=request['hide']
                                if action!='render' or not isinstance(names,list) or not all(isinstance(n,str) and n for n in names):
                                    raise ValueError('Only render accepts hide, a list of mesh names')
                                request['hide']=sorted(set(names))
                            force=request.pop('refresh',False)
                            key=(action,json.dumps(request,sort_keys=True))
                            if not force and key in cache and Path(cache[key]['file']).is_file():
                                print(json.dumps(dict(cache[key],cached=True)),flush=True)
                            else:
                                script=scene if action=='render' else 'desk/inspect_head.py'
                                request['frame']=project.FRAMES[request.get('area','face')]
                                result=await inspect(tag+'_'+action,script,action=action,file=str(out/(tag+'.png')),**request)
                                cache[key]=result
                                print(json.dumps(result),flush=True)
                            continue
                        if action=='checkpoint':
                            await call(tag+'_saved','blender_project_save',filepath=str(out/(tag+'.blend')),overwrite=False)
                            modified=False
                            edits.clear()
                            continue
                        if action in ('anchors','follow','brow_blink'):
                            if action=='follow' and not request.get('control'):raise ValueError('Choose a Head.control')
                            if set(request)-({'parts'} if action=='anchors' else {'parts','control','fit_mm'}):
                                raise ValueError('Unexpected attachment field')
                            if action=='brow_blink':
                                if request:raise ValueError('brow_blink takes no arguments')
                                request={'blink_fit':True}
                            report=await inspect(tag+'_anchors','desk/attachment.py',**request)
                            write(tag+'_binding.json',report)
                            if action!='anchors':
                                modified=True
                                cache.clear()
                                after=await inspect(tag+'_controls',scene,refresh_drivers=True)
                                invalid=after['invalid_drivers']
                                for prop,ui in after['controls'].items():defaults.setdefault(prop,ui['value'])
                                if invalid:raise ValueError('Check attachment drivers: '+str(invalid))
                            print(json.dumps(report),flush=True)
                            continue
                        if action=='edit':
                            name=request.pop('name')
                            if not re.fullmatch('[a-z][a-z0-9_]*',name):raise ValueError('Use a named local edit')
                            cache.clear()
                            result=await inspect(tag+'_edit','edits/'+name+'.py',**request)
                            modified=True
                            after=await inspect(tag+'_controls',scene,refresh_drivers=True)
                            invalid=after['invalid_drivers']
                            if invalid:
                                raise ValueError('Invalid drivers after edit: '+str(after['invalid_drivers']))
                            for key,prop in after['controls'].items():
                                defaults.setdefault(key,prop['value'])
                            print(json.dumps(result),flush=True)
                            continue
                        if action in ('pick','smooth','grab','inflate'):
                            target={k:request.pop(k) for k in ('region','uv') if k in request}
                            if len(target)!=1:
                                raise ValueError('Choose region or uv')
                            hit=await inspect(tag+'_pick',**target)
                            print(json.dumps(hit),flush=True)
                            if action=='pick':
                                continue
                            radius=float(request.pop('radius_mm',10))
                            if not 0<radius<=35:
                                raise ValueError('radius_mm must be in (0,35]')
                            if action=='grab':
                                delta=request.pop('delta_mm')
                                if len(delta)!=3 or not all(-10<=v<=10 for v in delta):raise ValueError('Use an XYZ offset in mm')
                                request['direction']=[v/1000 for v in delta]
                                request['strength']=1.
                            elif action=='inflate':
                                height=float(request.pop('height_mm'))
                                if not -10<=height<=10:raise ValueError('Use a height in mm')
                                request['strength']=height/1000
                            request=dict(layer=request.pop('layer','MF_'+action),brush=action,
                                         path=[hit['point']],radius=radius/1000,**request)
                            action='stroke'
                        if action=='preview':
                            await preview(tag)
                        elif action=='analyze':
                            await recipe(tag+'_analyze','sculpt-analyze',**request)
                        elif action in ('stroke','set','discard'):
                            layer=request.pop('layer')
                            if not isinstance(layer,str) or not re.fullmatch(r'MF_[\w.-]+',layer) or len(layer.encode())>63:
                                raise ValueError('Use an MF_ layer')
                            if action=='stroke':
                                for field in ('object','source','mode','distance'):
                                    request.pop(field,None)
                                dry=request.pop('dry_run',True)
                                if 'focus' in request:
                                    check_stroke(request.pop('focus'),request['path'],request['radius'],
                                                 request.get('symmetry','none'),request.get('curve',False))
                                if not isinstance(dry,bool):
                                    raise ValueError('dry_run must be a boolean')
                                report=await recipe(tag+'_preflight','sculpt-stroke',layer=layer,source='mix',
                                    distance='surface',mode='shape_key',dry_run=True,**request)
                                print(json.dumps(report),flush=True)
                                if dry: continue
                                quality=report['quality']
                                if any(quality[k]!=0 for k in ('flipped_faces','collapsed_faces','self_intersections')):
                                    raise ValueError('Failed or incomplete mesh check. Reduce the stroke.')
                                report=await recipe(tag+'_stroke','sculpt-stroke',layer=layer,source='mix',
                                    distance='surface',mode='shape_key',**request)
                                print(json.dumps(report),flush=True)
                            else:
                                args={'value':request['value']} if action=='set' else {}
                                await recipe(tag+'_'+action,'sculpt-layer',action=action,layers=[layer],**args)
                            cache.clear()
                            if action=='discard' and layer not in initial['head_keys']:
                                edits.discard(layer)
                            else: edits.add(layer)
                        else:
                            raise ValueError('Unknown action, see workbench/README.md')
                    except (TypeError,ValueError,KeyError,AttributeError,RuntimeError) as exc:
                        print('Input error:',exc,flush=True)
                        if not sys.stdin.isatty():raise
                raise RuntimeError('Session command limit reached')
            analysis=await recipe('02_analyze','sculpt-analyze',points=[[.035,-.136,-.032]],samples=120)
            layer='TRIAL_cheek'
            brush=dict(layer=layer,brush='inflate',radius=.018,strength=.0015,
                       path=[analysis['probes'][0]['point']],symmetry='x',distance='surface',source='mix')
            dry=await recipe('03_dry_run','sculpt-stroke',dry_run=True,**brush)
            assert dry['affected']>0 and not dry['quality']['flipped_faces'] and not dry['quality']['self_intersections']
            await capture('04_before')
            stroke=await recipe('05_stroke','sculpt-stroke',**brush)
            assert stroke['layer']==layer and stroke['affected']==dry['affected']
            await capture('06_after')
            await call('07_saved','blender_project_save',filepath=str(out/'cheek_trial.blend'),overwrite=False)
            half=await recipe('08_half','sculpt-layer',action='set',layers=[layer],value=.5)
            assert any(k['name']==layer and k['value']==.5 for k in half['layers'])
            result=await recipe('09_discard','sculpt-layer',action='discard',layers=[layer])
            assert all(k['name']!=layer for k in result['layers'])
            await capture('10_restored')
            return dict(protocol=hello.protocolVersion,affected=stroke['affected'],quality=stroke['quality'],
                        max_displacement=stroke['max_displacement'],warnings=stroke['warnings'])

def main():
    out.mkdir(parents=True)
    print(out,flush=True)
    original=info['sha256']
    write('source.json',info)
    shutil.copyfile(source,out/'input.blend')
    if project.digest(out/'input.blend')!=original:raise ValueError('Source changed during copy')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        port=sock.getsockname()[1]
    write('policy.json',dict(transports=['bridge'], allow_network=False, allow_inline_code=False,
         allow_python=True,allowed_commands=['project.get_info','scene.get_info','python.execute','view.capture','project.save'],
         script_roots=[str(root/'packages/blender_mcp_server/_recipes')]+([str(root/'desk'),str(root/'edits')] if live else []),
         output_roots=[str(out)],command_timeout=180))
    env=dict(BLENDER_MCP_TOKEN=secrets.token_urlsafe(40),BLENDER_MCP_PORT=str(port),
             BLENDER_MCP_POLICY_FILE=str(out/'policy.json'),BLENDER_MCP_JOURNAL='0',PYTHONUTF8='1')
    startup=subprocess.STARTUPINFO()
    startup.dwFlags|=subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow=subprocess.SW_HIDE
    args=[blender_exe(),'--factory-startup','--disable-autoexec','-t','6',str(out/'input.blend'),
          '--python-exit-code','1','-P',str(root/'bridge_trial.py')]
    if live and not options.live:args.insert(1,'-b')
    with (out/'blender.log').open('w') as log:
        process=subprocess.Popen(args,env={**os.environ,**env,'MF_TRIAL':str(out),
            'MF_SESSION_SECONDS':'3700' if live else '200',
            'BLENDER_USER_CONFIG':str(out/'config'),**(dict(TEMP=str(out),TMP=str(out)) if options.live or not live else {})},
            startupinfo=startup,stdout=log,stderr=subprocess.STDOUT)
        try:
            for _ in range(180):
                if (out/'ready.json').exists(): break
                if process.poll() is not None: raise RuntimeError('Check blender.log')
                time.sleep(.2)
            else: raise TimeoutError('Blender did not finish starting')
            result=asyncio.run(trial(env) if live else asyncio.wait_for(trial(env),timeout=145))
        finally:
            (out/'finish').touch()
            process.wait(timeout=25)
    initial=json.loads((out/'ready.json').read_text())
    restored=json.loads((out/'final.json').read_text())
    assert initial['pid']==restored['pid']==process.pid
    assert hashlib.sha256(source.read_bytes()).hexdigest()==original
    if not live:
        assert initial==restored and (out/'cheek_trial.blend').is_file()
    result.update(original=original,final=restored,restored_to_initial=initial==restored)
    write('result.json',result)
    temp=out/'input.blend'
    if temp.resolve()==temp and project.digest(temp)==original:temp.unlink()
    print(result,flush=True)

if __name__=='__main__':
    main()
