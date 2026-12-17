"""Preview and rank temporary head control settings. Never publish or checkpoint."""
from html import escape
import itertools
import json
import math
from pathlib import Path
import subprocess
import sys
import time
import project
from regions import BOXES,PROTECT,PROTECTED_NAMES


def plan(action,request):
    allowed={'focus','device','values'}
    if action=='sweep':allowed={'focus','grid','goal','keep','device'}
    if set(request)-allowed-{'protect'}:raise ValueError('Unexpected field in '+action)
    focus=request.get('focus')
    device=request.get('device','GPU')
    if focus not in BOXES or device not in ('CPU','GPU','CUDA','OPTIX'):raise ValueError('Choose a registered focus and device')
    protect=request.get('protect',list(PROTECT[focus]))
    if not isinstance(protect,list) or any(not isinstance(k,str) or k not in PROTECTED_NAMES for k in protect):
        raise ValueError('Expected a list of protected regions')
    if action=='sweep':
        grid=request.get('grid')
        goal=request.get('goal')
        keep=request.get('keep',1)
        if not isinstance(grid,dict) or not grid or not isinstance(goal,str) or not goal or goal=='inspect':
            raise ValueError('Provide a nonempty grid and an explicit goal')
        if type(keep)!=int or not 0<=keep<=3:raise ValueError('Keep 0 to 3 previews')
    else:
        values=request.get('values',{})
        if not isinstance(values,dict):raise ValueError('Expected a values object')
        grid={k:[v] for k,v in values.items()}
        goal='inspect'
        keep=int(action=='preview')
    grid=grid.copy()
    for k,axis in grid.items():
        if not k.startswith('Head.') or not isinstance(axis,list) or not axis or any(
            type(v) not in (float,int) or not math.isfinite(v) for v in axis):
            raise ValueError('Expected finite numeric Head controls')
        grid[k]=list(dict.fromkeys(axis))
    if math.prod(map(len,grid.values()))>24:raise ValueError('Maximum 24 combinations per batch')
    rows=[dict(zip(grid,r)) for r in itertools.product(*grid.values())]
    return dict(rows=rows,goal=goal,focus=focus,keep=keep,device=device,protect=list(dict.fromkeys(protect)))


def select(rows,keep):
    ranked=sorted((r for r in rows if not r['skip'] and not r.get('reference')),key=lambda r:(r['score'],r['peak_mm'],r['id']))
    unique={}
    for row in ranked:unique.setdefault(row['geometry'],row)
    return list(unique.values())[:keep]


def save(folder,name,data):
    (folder/name).write_text(json.dumps(data,indent=2,ensure_ascii=False,allow_nan=False),encoding='utf8')


async def run(action,request,info,out,tag,inspect):
    if not info['verified']:raise ValueError('Use a verified baseline for screening')
    if action=='lid_curve':
        if request:raise ValueError('lid_curve samples both upper eyelids without arguments')
        started=time.monotonic()
        data=await inspect(tag+'_curve','desk/lid_curve.py')
        data.update(base=info['version'],sha256=info['sha256'],seconds=round(time.monotonic()-started,3))
        folder=out/(tag+'_lid_curve')
        folder.mkdir()
        save(folder,'result.json',data)
        (folder/'index.html').write_text(lid_page(data),encoding='utf8')
        library(project.resolve())
        return dict(pid=data['pid'],report=str(folder/'index.html'),seconds=data['seconds'],
                    restored=data['restored'],closed=data['frames'][-1])
    job=plan(action,request)
    folder=out/(tag+'_'+action)
    folder.mkdir()
    started=time.monotonic()
    job.update(action=action,base=info['version'],sha256=info['sha256'])
    points=folder/'points.bin'
    try:
        probe=await inspect(tag+'_probe','desk/probe.py',rows=job['rows'],file=str(points))
        job.update(probe)
        save(folder,'job.json',job)
        command=[sys.executable,'-I','-B',str(Path(__file__).with_name('surface_scan.py')),str(folder)]
        result=subprocess.run(command,capture_output=True,text=True,timeout=170)
        if result.returncode:raise ValueError('Screen failed: '+result.stderr.strip()[-360:])
        report=json.loads(result.stdout)
    finally:
        if points.is_file() and points.resolve()==points:points.unlink()
    report.update(base=job['base'],sha256=job['sha256'],goal=job['goal'],focus=job['focus'],
                  pid=job['pid'],sample_seconds=round(time.monotonic()-started,3),renders=[])
    report['pairs']=paired_changes(report['rows'])
    chosen=select(report['rows'],job['keep'])
    report['selected']=[r['id'] for r in chosen]
    save(folder,'screen.json',report)
    if chosen:
        # Make geometry decisions available even if the GPU is busy or a render fails.
        (folder/'index.html').write_text(summary(report,folder),encoding='utf8')
        library(info)
        print(json.dumps(dict(screen_ready=str(folder/'index.html'),selected=report['selected'],
                              sample_seconds=report['sample_seconds'])),flush=True)
    scene='desk/scene.py'
    for row in chosen:
        label=f"{row['id']:02d}"
        target=folder/label
        if not target.is_dir():raise RuntimeError('Missing geometry report')
        try:
            if row['values']:
                applied=await inspect(tag+'_set'+label,scene,values=row['values'])
                if applied['invalid_drivers']:raise RuntimeError('Invalid preview drivers')
            for name,angle in [('front',0),('oblique',22.5),('side',90)]:
                rendered=await inspect(tag+'_'+label+name,scene,action='render',area='face',yaw=angle,
                    device=job['device'],width=480,samples=3,frame=project.FRAMES['face'],file=str(target/(name+'.png')))
                report['renders'].append(dict(id=row['id'],view=name,device=rendered['device'],
                                              backend=rendered['backend'],seconds=rendered['seconds']))
        finally:
            if row['values']:
                back=await inspect(tag+'_reset'+label,scene,values=probe['restore'])
                if back['invalid_drivers'] or any(back['controls'][k]['value']!=v for k,v in probe['restore'].items()):
                    raise RuntimeError('Preview restore failed')
        page=project.comparison(job['base'],target)
        if page:
            (target/'compare.html').write_text(HEADER+f'<h1>候选 {label} · 快速校形</h1>'+page+'</main>',encoding='utf8')
    report['seconds']=round(time.monotonic()-started,3)
    save(folder,'result.json',report)
    (folder/'index.html').write_text(summary(report,folder),encoding='utf8')
    library(project.resolve())
    return dict(pid=job['pid'],report=str(folder/'index.html'),screen_seconds=report['sample_seconds'],
                seconds=report['seconds'],base=job['base'],goal=job['goal'],baseline=report['baseline'],
                candidates=len(report['rows']),skipped=sum(bool(r['skip']) for r in report['rows']),
                selected=report['selected'],images=len(report['renders']),restored=True)


HEADER="""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>MoonForge · 局部预检</title><link rel="icon" href="data:,"><style>
body{margin:auto;padding:3vw;max-width:1230px;background:#101720;color:#e1ebf5;font:15px/1.6 "Microsoft YaHei",sans-serif}
h1{font-size:24px}h2{font-size:17px}small,a,b{color:#8fdfd1}p{color:#b7c8d9}.strip{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}
.strip img{display:block;width:100%;background:#393b43;border-radius:8px;margin-top:5px}
article{margin:16px 0;padding:16px;background:#182332;border-radius:12px}details{margin:12px 0;border-top:1px solid #344457;padding-top:10px}
summary{cursor:pointer}em{color:#ffbc93;font-style:normal}code{overflow-wrap:anywhere}.stats{display:flex;flex-wrap:wrap;gap:18px}
details,article{overflow-wrap:anywhere}article.warn{border-left:3px solid #ffbc93}article p:last-child{margin-bottom:0}
.maps{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;color:#c2d6e6}.maps img{display:block;width:100%}
@media(max-width:620px){.strip,.maps{grid-template-columns:1fr}h1{font-size:21px}}
</style><main>"""


def label(code):
    tags={'outside':'越过选区','goal':'目标退步','jaw':'下颌','jaw_arc':'下颌中段偏离弦线的最大距离（mm）',
          'jaw_floor':'颏底投影折返','cheeks':'颊部最大内凹（mm）','eyes':'眼区',
          'nose':'鼻部','nose_base':'鼻底','mouth':'口周','cheek':'颊部','jaw_turn':'下颌反向转折',
          'fold':'颏唇沟','tip':'鼻尖','bridge':'鼻背','base':'鼻底','philtrum':'人中','chin':'下巴',
          'upper':'上唇','lower':'下唇','local.hollow':'局部新增内凹','local.bulge':'局部新增外凸','local.turn':'局部转折增大'}
    tags.update(front_cheeks='前颊',chin_core='颏中部',corners='口角外侧',widths='下颌宽度')
    if code.startswith('protect.'):return '带动'+label(code[8:])
    if code.endswith(('.L','.R')):return label(code[:-2])+'（'+code[-1]+'）'
    if code.startswith('profile.'):return label(code[8:])+'侧面平均偏差（px）'
    return tags.get(code,escape(code))


def paired_changes(rows):
    # Only match actual pairs where exactly one setting differs.
    pairs={}
    for a in sorted(rows,key=lambda r:(bool(r['skip']),r['score'],r['peak_mm'])):
        for b in rows:
            keys=[k for k,v in a['values'].items() if b['values'][k]!=v]
            if len(keys)!=1:continue
            k=keys[0]
            for name,g in b['protected'].items():
                if not g['count'] or a['protected'][name]['count']:continue
                pair=pairs.setdefault((k,name),dict(control=k,region=name,clear=a['id'],hit=b['id'],pairs=0))
                pair['pairs']+=1
    return list(pairs.values())


def describe(notes):
    parts=[]
    for key,row in notes.items():
        if 'signed_px' in row:detail=f"第 {row['row']} 行 {row['signed_px']:+} px"
        elif key=='corners':detail=f"{row['side']} 侧第 {row['row']} 行反向落差 {row['peak']} mm，{row['count']} 条超限"
        elif key=='widths':detail=f"正面六层偏差 {row['diff']} px"
        elif 'returns' in row:detail=f"仰视折返 {row['returns']} 条"
        elif 'peak_deg' in row:detail=f"转折 {row['peak_deg']}°，深度 {row['depth']}"
        else:detail=f"{row['span']} mm 截面内凹 {row['peak']} mm，点位 {row['point']}"
        parts.append(label(key)+' '+detail)
    return '　·　'.join(parts) or '未触发几何提醒'


def summary(r,folder):
    n=len(r['rows'])
    skipped=sum(bool(row['skip']) for row in r['rows'])
    ready='seconds' in r
    timing=f"合计 {r['seconds']} 秒" if ready else '筛查完成 · 预览未完成'
    goal=escape(r['goal'])
    title='只检查变化' if goal=='inspect' else f'{label(goal)}　基准 {r["baseline"]}　数值越小越靠前'
    doc=HEADER+f"""<small>MOONFORGE　/　{r['base'].upper()}　·　{label(r['focus'])}</small>
<h1>局部预检与三视图</h1><div class="stats"><b>{n} 组参数</b><b>{skipped} 组提前停止</b>
<b>{len(r['renders'])} 张预览</b><b>筛查 {r['sample_seconds']} 秒</b><b>{timing}</b></div>
<p>{title}。本次只对头部网格筛查。红色标识的候选不渲染，所有候选都保留读数。数值仅供排查，最终造型以多角度观察为准。</p>"""
    if isinstance(r.get('existing'),dict):
        locked='、'.join(map(label,r['rows'][0]['protected'])) or '本次未设保护区'
        doc+=f"<article><b>基准复查</b><p>{describe(r['existing'])}</p><p>保护部位　{locked}　·　位移超过 0.05 mm 时停止该候选的预览。</p></article>"
        if r.get('shared_faces'):
            doc+=f"<p>复用 {r['shared_faces']:,} / {r['total_faces']:,} 个未变三角面的投影。基准本身不占用筛选名额。</p>"
        if r.get('pairs'):
            doc+='<article class="warn"><b>单项对照 · 哪个控制带动了保护区</b>'
            for pair in r['pairs']:
                a,b=(r['rows'][pair[k]] for k in ('clear','hit'))
                k=pair['control']
                name=pair['region']
                g=b['protected'][name]
                doc+=f"""<p><a href="#row{a['id']}">{a['id']:02d}</a> → <a href="#row{b['id']}">{b['id']:02d}</a>　<code>{escape(k)}</code>　{a['values'][k]} → {b['values'][k]}　{label(name)}超限点由 0 增至 {g['count']:,}，最大 {g['peak']} mm。共 {pair['pairs']} 对出现该区域从未超限到超限的变化。</p>"""
            doc+='</article>'
    if not ready:doc+='<p>下方读数已可查看。三视图全部完成后刷新本页。若渲染中断，保留本次几何筛查。</p>'
    for i in r['selected'] if ready else []:
        key=f'{i:02d}'
        row=r['rows'][i]
        metric='' if goal=='inspect' else f"　目标值 {row['score']}"
        doc+=f'<article><b>候选 {key}{metric}</b>　最大位移 {row["peak_mm"]} mm　'
        if (folder/key/'compare.html').is_file():doc+=f'<a href="{key}/compare.html">动态叠图与差异热力图 ↗</a>'
        doc+='<div class="strip">'+''.join(f'<div>{label}<img src="{key}/{name}.png" alt="{label}"></div>'
            for name,label in [('front','正面'),('oblique','前斜 22.5°'),('side','正侧 90°')])+'</div></article>'
    doc+='<h2>逐组检查</h2><p>局部读数采用约 10 mm 跨度，显示相对基准增加最多的位置。点位采用工作台标定坐标，依次为横向、深度和行号。转折单位为度。提醒包含原版已有问题。</p>'
    for row in sorted(r['rows'],key=lambda x:(bool(x['skip']),x['score'],x['peak_mm'],x['id'])):
        reason=' · '.join(map(label,row['skip']))
        state=f'<em>停止　{reason}</em>' if reason else '<b>通过筛查</b>'
        if row.get('reference'):state='<b>与基准相同 · 不重复出图</b>'
        params=escape('　'.join(f'{k}={v}' for k,v in row['values'].items()) or '当前状态')
        score='' if goal=='inspect' else f"　目标值 {row['score']}"
        doc+=f"""<details id="row{row['id']}" {'open' if row['id'] in r['selected'] or n==1 else ''}><summary>{row['id']:02d}　{state}{score}　最大位移 {row['peak_mm']} mm　<code>{params}</code></summary>"""
        for name,g in row.get('protected',{}).items():
            if g['count']:doc+=f"<div><em>{label(name)}　{g['count']:,} 个点超过 0.05 mm，最大 {g['peak']} mm　原点位 {g['point']}　位移分量 {g['delta_mm']} mm</em></div>"
        for name,kind in [('hollow','内凹'),('bulge','外凸'),('turn','转折')]:
            a=row['local'][name]
            unit='°' if name=='turn' else ' mm'
            loc=f"　{a['yaw']}°　点位 {a['point']}" if a['gain'] else ''
            peakloc=f"　峰值点 {a['peak_point']}" if a.get('peak_point') else ''
            doc+=f"<div>{kind}　增量 {a['gain']}{unit}{loc}　区域峰值 {a['peak']}{unit}{peakloc}</div>"
            if 'cluster' in a:
                c=a['cluster']
                doc+=f"<em>成片变化　{c['yaw']}°　{c['point']}　{c['nearby']} 个邻域采样超限，增量 {c['gain']}{unit}</em>"
        key=f"{row['id']:02d}"
        if (folder/key/'delta.png').is_file():
            doc+=f"""<p>左至右依次为 −45°、正面、45°。青色偏凹，橙色偏凸，灰色接近零。深色区域不计入。两张图的量程不同。</p>
<div class="maps"><div>当前曲面　±1.2 mm<img src="{key}/shape.png" alt="绝对弦高"></div>
<div>较基准的变化　±0.35 mm<img src="{key}/delta.png" alt="弦高变化"></div></div>"""
        if 'observations' in row:
            for old,text in [(False,'新增提醒'),(True,'基准已有')]:
                notes={k:v for k,v in row['observations'].items() if (k in r['existing'])==old}
                if notes:doc+=f'<div>{text}　{describe(notes)}</div>'
        else:doc+=f"""<div>另查　{' · '.join(map(label,row['review'])) or '无'}</div>"""
        doc+='</details>'
    source='result.json' if ready else 'screen.json'
    return doc+f'<p><a href="{source}">本次数据</a>　·　未写入角色工程。正式检查仍需重开候选并执行完整验证。</p></main></html>'


def lid_page(data):
    doc=HEADER+f"""<small>MOONFORGE　/　{escape(data['base'])}　·　{data['sha256'][:12]}</small>"""
    doc+="""<h1>上眼睑 · 九档闭合</h1>
<p>闭眼时每区取 17 条纵截面，回看同一块表面。弦高为正表示向内凹，负值表示向外鼓。色块越深，绝对值越大。单位为正面标定坐标，不能当毫米读。</p>
<p>间距从眼球中心深度向前取样，负值提示可能穿入。这里只测眼球和睑内面，未计算虹膜。缺样显示为 —，颜色和最大变化只用于定位。</p>
<style>table{width:100%;border-spacing:3px;text-align:center;font-variant-numeric:tabular-nums}td,th{padding:5px;border-radius:4px}
.scroll{overflow-x:auto}td small{display:block;color:#bdd0e1}th{font-weight:500;min-width:54px}</style>"""
    for side in data['frames'][0]:
        doc+=f'<article><h2>角色{"左" if side=="L" else "右"}眼　·　上行弦高，下行间距</h2>'
        doc+='<div class="scroll"><table><tr><th>闭合</th>'+''.join(f'<th>{i*12.5:g}%</th>' for i in range(9))+'</tr>'
        changes=[]
        for name,title in [('inner','内侧'),('middle','中部'),('outer','外侧')]:
            doc+=f'<tr><th>{title}</th>'
            prev=None
            for i,frame in enumerate(data['frames']):
                row=frame[side][name]
                sag,gap=row['sag'],row['gap']
                if prev is not None and sag is not None:
                    changes.append((abs(sag-prev),title,i,sag-prev))
                prev=sag
                rgb='240,139,76' if (sag or 0)>0 else '69,170,219'
                val='—' if sag is None else f'{sag:+.2f}'
                below='—' if gap is None else f'{gap:.2f}'
                doc+=f"""<td title="弦高 {row['valid']}/17 · 间距 {row['gap_hits']}/17" style="background:rgba({rgb},{min(.52,abs(sag or 0)*.18)})">{val}<small>{below}</small></td>"""
            doc+='</tr>'
        doc+='</table></div>'
        if changes:
            _,area,i,delta=max(changes)
            doc+=f'<p>相邻档弦高变化最大处在{area}，闭合 {(i-1)*12.5:g}% → {i*12.5:g}%　{delta:+.3f}</p>'
        if any(min(b['valid'],b['gap_hits'])<17 for f in data['frames'] for b in f[side].values()):
            doc+='<em>部分截面无效，请查看采样数并复核标定。</em>'
        doc+='</article>'
    return doc+'<p><a href="result.json">逐档数据</a>　·　对照同一部位和姿态，结合灰模判断褶皱是否自然。</p></main></html>'


def library(info):
    """Keep the desk index independent of the lifetime of any one trial."""
    root=Path(__file__).resolve().parent
    labels={'diagnose':'局部诊断','preview':'快速预览','sweep':'参数筛选','lid_curve':'上眼睑连续性'}
    doc=HEADER+f"""<small>MOONFORGE　/　{info['version'].upper()}　·　{info['sha256'][:12]}</small>
<h1>快速预检与候选排行</h1>
<p><a href="index.html">回到工作台</a>　·　<a href="diagnosis.md">按症状诊断</a>　·　<a href="knowledge.md">部位知识库</a>　·　<a href="quick.md">筛查命令</a></p>
<p>每批都在隔离副本里试验。先看几何退步和越界，再为入选项渲染正面、前斜和正侧。排名只用于选图，原控制工程不变。</p>
<h2>本版最近记录</h2>"""
    records=[]
    for action,title in labels.items():
        for folder in (root/'trials').glob('*/????_'+action):
            path=folder/'result.json'
            if not path.is_file():path=folder/'screen.json'
            if path.resolve()!=path or not (path.parent/'index.html').is_file():continue
            try:item=json.loads(path.read_text(encoding='utf8'))
            except (OSError,ValueError):continue
            if item.get('sha256')!=info['sha256'] or item.get('base')!=info['version']:continue
            url=escape(path.parent.relative_to(root).as_posix()+'/index.html')
            when=time.strftime('%m-%d　%H:%M:%S',time.localtime(path.stat().st_mtime))
            if action=='lid_curve':
                records.append((path.stat().st_mtime,f'<article><small>{when}</small><h2><a href="{url}">{title} ↗</a></h2>双眼九档 · {item["seconds"]} 秒 · 无渲染</article>'))
                continue
            stop=sum(bool(row['skip']) for row in item['rows'])
            status=f"{item['seconds']} 秒" if 'seconds' in item else '几何已就绪 · 预览未完成'
            records.append((path.stat().st_mtime,f"""<article><small>{when}</small><h2><a href="{url}">{title}　·　{label(item['focus'])} ↗</a></h2>
<div class="stats"><span>{len(item['rows'])} 组参数</span><span>提前停止 {stop} 组</span><span>预览 {len(item['renders'])} 张</span><span>{status}</span></div></article>"""))
    doc+=''.join(row for _,row in sorted(records,reverse=True)[:10]) or '<p>暂无与本版摘要相同的记录。</p>'
    doc+="""<h2>开始新批次</h2><p>在项目根目录的 PowerShell 里启动常驻副本，复制 READY 后面的会话编号。在另一个终端提交命令。</p>
<code>&amp; ./workbench/start.ps1 --resident</code>
<p>只读诊断示例</p><code>'{"action":"diagnose","focus":"jaw"}' | &amp; ./workbench/start.ps1 --send 会话编号</code>
<p>需要三视图时把 diagnose 换成 preview。批量选参使用 sweep，先从 status 核实控制名和范围。结束后发送 quit。网页只查看记录，不会启动 Blender。</p></main></html>"""
    draft=root/('runs-'+str(time.time_ns())+'.pending')
    draft.write_text(doc,encoding='utf8')
    draft.replace(root/'runs.html')
