"""Generate a small, independent sculpting exercise with Blender's built-in modules."""
import base64
import json
import math
from pathlib import Path
import sys

import bpy
from mathutils import Vector

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root/'workbench'), str(root/'workbench/desk')]
import project
import scene
import metrics
import orbit

if not bpy.app.background or bpy.data.filepath or project.ROOT != root:
    raise RuntimeError('Use --demo from a clean checkout in background mode.')
if any((root/folder).exists() for folder in ('versions', 'review')):
    raise FileExistsError('Keep existing work. Use --status or a fresh checkout for --demo.')

bpy.ops.wm.read_factory_settings(use_empty=True)
s = bpy.context.scene
s.render.engine = 'CYCLES'
s.world = bpy.data.worlds.new('Twilight')
s.world.color = (.065, .095, .145)
s.render.film_transparent = False
s.cycles.max_bounces = 3
s.render.image_settings.color_mode = 'RGB'


def sphere(name, center, radii, color):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=128, ring_count=80, radius=1)
    obj = bpy.context.object
    obj.name = name
    for v in obj.data.vertices:
        v.co = Vector(center) + Vector([a*b for a, b in zip(v.co, radii)])
    bpy.ops.object.shade_smooth()
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1)
    if not mat.node_tree:
        mat.use_nodes = True
    bs = mat.node_tree.nodes.get('Principled BSDF')
    bs.inputs['Base Color'].default_value = mat.diffuse_color
    bs.inputs['Roughness'].default_value = .57 if name == 'Head' else .16
    obj.data.materials.append(mat)
    return obj


# A clay toy with a local dent. All positions are in metres.
head = sphere('Head', (0, -.092, -.015), (.081, .065, .078), (.70, .51, .35))
for v in head.data.vertices:
    x, y, z = v.co
    # Round cheeks and two small raised tips on the silhouette.
    v.co.x *= 1 - .08*(z+.015)/.078
    v.co.z += .026*math.exp(-((abs(x)-.045)/.015)**2 - ((z-.050)/.021)**2)
target = [v.co.copy() for v in head.data.vertices]
for v in head.data.vertices:
    x, y, z = v.co
    dent = math.exp(-((abs(x)-.032)/.016)**2 - ((z+.062)/.015)**2 - ((y+.134)/.028)**2)
    v.co.y += .009*dent
    v.co.z += .005*dent
head.shape_key_add(name='Basis')
key = head.shape_key_add(name='Restore arc')
for v, point in zip(key.data, target):
    v.co = point
head['Soften'] = 0.0
head.id_properties_ui('Soften').update(min=0., max=1.)
driver = key.driver_add('value').driver
driver.type = 'AVERAGE'
var = driver.variables.new()
var.type = 'SINGLE_PROP'
var.targets[0].id = head
var.targets[0].data_path = '["Soften"]'
for side, sign in [('L', 1), ('R', -1)]:
    sphere('Eye.'+side, (sign*.032, -.151, .001), (.006, .005, .009), (.013, .018, .028))
for name, yaw in [('front', 0), ('angle', math.pi/8), ('left', math.pi/2)]:
    offset = Vector((math.sin(yaw), -math.cos(yaw), 0))
    bpy.ops.object.camera_add(location=Vector((0, -.096, 0))+offset)
    cam = bpy.context.object
    cam.name = name
    cam.rotation_euler = (-offset).to_track_quat('-Z', 'Y').to_euler()
    cam.data.type = 'ORTHO'
    cam.data.ortho_scale = 384/1430
    if name == 'front':
        s.camera = cam
for pos, power, size in [((-.31,-.44,.34), 9, .32), ((.23,.14,.22), 7, .24)]:
    bpy.ops.object.light_add(type='AREA', location=pos)
    lamp = bpy.context.object
    lamp.data.energy, lamp.data.size = power, size
    lamp.rotation_euler = (Vector((0,-.092,0))-lamp.location).to_track_quat('-Z','Y').to_euler()

model = project.version_path('v01')
model.parent.mkdir(parents=True)
review = root/'review'
review.mkdir()
scene.mcp_output_path = orbit.mcp_output_path = lambda name: review/name
scene.state({'Head.Soften': 0.})
bpy.ops.wm.save_as_mainfile(filepath=str(model), compress=True)
bpy.ops.wm.open_mainfile(filepath=str(model), load_ui=False, use_scripts=False)
baseline = metrics.fingerprint()
panels = []
for strength in (0, 1):
    state = scene.state({'Head.Soften': strength})
    assert not state['invalid_drivers'] and state['head_keys']['Restore arc'] == strength
    assert (metrics.fingerprint()['Head'] == baseline['Head']) == (strength == 0)
    _, faces, tree = metrics.geometry('Head')
    assert metrics.crossings(faces, tree) == 0
    for yaw in (0, 55):
        name = f'arc-{strength}-{yaw}.png'
        scene.render(dict(file=name, frame=(0, 410, 172, 366, .81), yaw=yaw,
                          width=512, samples=8, light='rake'))
        png = base64.b64encode((review/name).read_bytes()).decode('ascii')
        label = ('原始凹痕', '恢复圆弧')[strength]
        panels.append(f'<figure><figcaption>{label} · {yaw}°</figcaption>'
                      f'<img alt="{label} {yaw}°" src="data:image/png;base64,{png}"></figure>')
    orbit.export(f'arc-{strength}.bin', review/'arc-0.bin' if strength else None, basic=True)
scene.state({'Head.Soften': 0.})
assert metrics.fingerprint() == baseline
header = (root/'workbench/viewer.html').read_text(encoding='utf8').split('<!--PROJECT_NAV-->')[0]
header = header.replace('PROJECT_TAG','V01').replace('FRAME_ID','回退已验证')
header = header.replace('细分一级', '示例网格')
intro = """<style>.pair{display:grid;grid-template-columns:1fr 1fr;gap:12px}
.pair figure{margin:0}.pair img{width:100%;border-radius:10px}.pair figcaption{margin:8px 0}
@media(max-width:600px){.pair{grid-template-columns:1fr}}</style>
<p>先看眼睛下方到下缘的过渡。上下两排只改变 Head.Soften，机位和侧光相同。</p>
<section class="pair">"""
page = header+intro+''.join(panels)+'</section><p>下方是修复后的网格。展开后可拖动旋转，切换曲率和位移。</p>'
page += project.orbit_panel(review/'arc-1.bin').replace('PROJECT_TAG','V01')+'</main></html>'
(review/'v01.html').write_text(page, encoding='utf8')
manifest = {model.relative_to(root).as_posix(): project.digest(model)}
(review/'v01_sha256.json').write_text(json.dumps(manifest, indent=2), encoding='utf8')
assert project.resolve()['verified']
print('MOONFORGE DEMO OK | rollback verified |', review/'v01.html')
