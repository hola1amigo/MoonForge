"""Typed session operations on the active working copy. No file loading or arbitrary code."""
import math
import os
import time
import bpy
from mathutils import Vector

def controls():
    found,invalid={},[]
    materials=[m.node_tree for m in bpy.data.materials if m.node_tree and m.node_tree.animation_data]
    for owner in [*bpy.data.objects,*bpy.data.shape_keys,*materials]:
        if not owner.animation_data: continue
        for curve in owner.animation_data.drivers:
            if not curve.is_valid or not curve.driver.is_valid: invalid.append([owner.name,curve.data_path])
            for var in curve.driver.variables:
                for target in var.targets:
                    ob,path=target.id,target.data_path
                    if not isinstance(ob,bpy.types.Object) or not path.startswith('["') or not path.endswith('"]'):
                        continue
                    k=path[2:-2]
                    if not isinstance(ob.get(k),float):
                        invalid.append([ob.name,path])
                        continue
                    ui=ob.id_properties_ui(k).as_dict()
                    found[ob.name+'.'+k]=dict(value=ob[k],min=ui['min'],max=ui['max'])
    return found,invalid

def refresh_drivers():
    # A newly installed variable can leave the FCurve valid but its driver stale.
    # First make new property targets visible to the dependency graph.
    props,_=controls()
    for name in {key.split('.',1)[0] for key in props}:
        bpy.data.objects[name].update_tag()
    active=bpy.context.scene
    active.frame_set(active.frame_current)
    # Ask Blender to recompile only invalid expressions, preserving the source text.
    bpy.context.view_layer.update()
    materials=[m.node_tree for m in bpy.data.materials if m.node_tree and m.node_tree.animation_data]
    for owner in [*bpy.data.objects,*bpy.data.shape_keys,*materials]:
        if not owner.animation_data:continue
        for f in owner.animation_data.drivers:
            d=f.driver
            if d.type=='SCRIPTED' and not d.is_valid:
                expr=d.expression
                d.expression=expr+' '
                d.expression=expr
    bpy.context.view_layer.update()

def state(values=None):
    bpy.context.view_layer.update()
    props,bad=controls()
    if values is not None:
        changes=[]
        for name,n in values.items():
            if name not in props or type(n) not in (int,float) or not props[name]['min']<=n<=props[name]['max']:
                raise ValueError('Unknown control or out of range: '+name)
            owner,k=name.split('.',1)
            changes.append((bpy.data.objects[owner],k,float(n)))
        for ob,k,n in changes:
            ob[k]=n
            ob.update_tag()
        bpy.context.view_layer.update()
        active=bpy.context.scene
        active.frame_set(active.frame_current)
        props,bad=controls()
    return dict(pid=os.getpid(),controls=props,invalid_drivers=bad,
                head_keys={k.name:k.value for k in bpy.data.objects['Head'].data.shape_keys.key_blocks},
                cameras=[o.name for o in bpy.context.scene.objects if o.type=='CAMERA'])

def choose_device(prefs,requested,setprops):
    if requested not in ('CPU','GPU','CUDA','OPTIX'):raise ValueError('Unknown render device')
    if requested=='CPU':return 'CPU',[]
    # Query live hardware for one backend at a time. Stored entries can be stale.
    for kind in (('OPTIX','CUDA') if requested=='GPU' else (requested,)):
        try:
            devices=prefs.get_devices_for_type(kind)
            names=[dev.name for dev in devices if dev.type==kind]
            if not names:continue
            setprops(prefs,compute_device_type=kind)
        except (TypeError,ValueError,RuntimeError):
            if requested!='GPU':raise
            continue
        for dev in devices:setprops(dev,use=dev.type==kind)
        return kind,names
    if requested!='GPU':raise RuntimeError('No Cycles device for '+requested)
    return 'CPU',[]


def render(request):
    # Use a temporary camera and restore original render settings even on failure.
    t=time.monotonic()
    s=bpy.context.scene
    r=s.render
    yaw=float(request.get('yaw',0))
    pitch=float(request.get('pitch',0))
    area=request.get('area','face')
    x,h,depth,span,ratio=request['frame']
    width=int(request.get('width',512))
    samples=int(request.get('samples',4))
    if not (192<=width<=1400 and 1<=samples<=48 and -180<=yaw<=180 and -80<=pitch<=80):
        raise ValueError('width 192..1400, samples 1..48, yaw -180..180, pitch -80..80')
    hidden=request.get('hide',[])
    for name in hidden:
        ob=s.objects.get(name)
        if ob is None or ob.type!='MESH':raise ValueError('Unknown mesh: '+name)
    bare=request.get('hide_hair',False)
    clay=request.get('clay',False)
    light=request.get('light','studio')
    if not (type(bare)==type(clay)==bool and light in ('studio','rake','rake_left')):
        raise ValueError('Use booleans for hide_hair and clay, light studio, rake or rake_left')
    hair={'05','06','07','08','09','10','12'}
    locks={ob.name for c in bpy.data.collections if c.name.split(' ',1)[0] in hair
           for ob in c.all_objects if ob.type in ('MESH','CURVE')} if bare else set()
    if bare and (not locks or 'Head' in locks):raise ValueError('Check hair collections')
    path=str(mcp_output_path(request['file']))
    az,el=math.radians(yaw),math.radians(pitch)
    view=Vector((math.sin(az)*math.cos(el),-math.cos(az)*math.cos(el),math.sin(el)))
    cam=bpy.data.objects['front'].copy()
    cam.data=cam.data.copy()
    s.collection.objects.link(cam)
    saved=[]
    matte=None
    lamp=None
    def setprops(obj,**values):
        for key,value in values.items():
            saved.append((obj,key,getattr(obj,key)))
            setattr(obj,key,value)
    try:
        cam.location=Vector((x,depth-303.5,394.5-h))/1430+view
        cam.rotation_euler=(-view).to_track_quat('-Z','Y').to_euler()
        cam.data.ortho_scale=span/1430
        requested=request.get('device','GPU')
        prefs=bpy.context.preferences.addons['cycles'].preferences
        backend,names=choose_device(prefs,requested,setprops)
        device='CPU' if backend=='CPU' else 'GPU'
        for name in locks.union(hidden):setprops(s.objects[name],hide_render=True)
        if clay:
            matte=bpy.data.materials.new('MF temporary clay')
            matte.use_nodes=True
            shader=matte.node_tree.nodes.get('Principled BSDF')
            shader.inputs['Base Color'].default_value=(.44,.43,.42,1.)
            shader.inputs['Roughness'].default_value=.84
            setprops(bpy.context.view_layer,material_override=matte)
        if light in ('rake','rake_left'):
            for ob in s.objects:
                if ob.type=='LIGHT':setprops(ob.data,energy=ob.data.energy*.22)
            lamp=bpy.data.objects.new('MF temporary rake',bpy.data.lights.new('MF rake','AREA'))
            s.collection.objects.link(lamp)
            lamp.data.energy=12.
            lamp.data.shape='DISK'
            lamp.data.size=.29
            lateral=.48 if light=='rake' else -.48
            direction=.39*view+lateral*Vector((-view.y,view.x,0)) + Vector((0,0,.30))
            lamp.location=cam.location-view+direction
            lamp.rotation_euler=(-direction).to_track_quat('-Z','Y').to_euler()
        setprops(s,camera=cam)
        setprops(r,resolution_x=width,resolution_y=round(width*ratio),resolution_percentage=100,
                 filepath=path,use_border=False,use_persistent_data=False)
        setprops(r.image_settings,file_format='PNG')
        setprops(s.cycles,device=device,samples=samples,seed=7,use_animated_seed=False)
        bpy.ops.render.render(write_still=True)
        return dict(pid=os.getpid(),file=path,area=area,yaw=yaw,pitch=pitch,device=device,hidden=hidden,hair_hidden=len(locks),clay=clay,light=light,
                    requested=requested,backend=backend,gpu_names=names,seconds=round(time.monotonic()-t,3))
    finally:
        for ob,k,value in reversed(saved): setattr(ob,k,value)
        if matte:bpy.data.materials.remove(matte)
        if lamp:
            bulb=lamp.data
            bpy.data.objects.remove(lamp,do_unlink=True)
            bpy.data.lights.remove(bulb)
        data=cam.data
        bpy.data.objects.remove(cam,do_unlink=True)
        bpy.data.cameras.remove(data)
        bpy.context.view_layer.update()

if 'args' in globals():
    if args.get('refresh_drivers'): refresh_drivers()
    __result__ = render(args) if args.get('action')=='render' else state(args.get('values'))
