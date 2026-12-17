"""Read-only Blender 5.2 diagnostic for MoonForge. Launched via the local MCP bridge."""
import math
import os
import struct
import time
import zlib

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

SIZE = 512
VIEWS = ('front', 'angle', 'left')
# Signed horizontal offset and vertical row on the registered front plate.
REGIONS = {'cheek': (51, 450), 'under_eye': (49, 421), 'temple': (85, 370),
           'ala': (14, 445), 'corner': (24, 484), 'jaw': (48, 488),
           'chin': (0, 519), 'lower_lip': (0, 492), 'tip': (0, 443)}


def coords(entries, field, n=3, dtype=np.float32):
    data = np.empty((len(entries), n), dtype)
    entries.foreach_get(field, data.ravel())
    return data


def curvature(p, normal, edges):
    # Signed change in normal along each edge (1/mm), averaged over one-rings.
    i, j = edges.T
    edge = p[j] - p[i]
    dot = lambda a, b: np.einsum('ij,ij->i', a, b)
    k = dot(normal[j]-normal[i], edge) / np.maximum(dot(edge,edge), 1e-14) / 1000
    deg = np.maximum(np.bincount(edges.ravel(), minlength=len(p)), 1)
    def avg(a,b):
        return (np.bincount(i,a,len(p)) + np.bincount(j,b,len(p))) / deg
    k = avg(k,k)
    for _ in range(5):
        k = .5*(k + avg(k[j],k[i]))
    return k


def surface(dg,heat=True):
    points, fields, faces = [], [], []
    offset = 0
    for name in ('Head','Eye.L','Eye.R'):
        obj = bpy.data.objects[name].evaluated_get(dg)
        m = obj.data
        mat = np.asarray(obj.matrix_world, dtype=float)
        p = coords(m.vertices,'co') @ mat[:3,:3].T + mat[:3,3]
        n = coords(m.vertices,'normal') @ np.linalg.inv(mat[:3,:3])
        n /= np.maximum(np.linalg.norm(n,axis=1,keepdims=True), 1e-9)
        k = curvature(p,n,coords(m.edges,'vertices',2,np.int32)) if heat and name=='Head' else np.zeros(len(p))
        points.append(p)
        fields.append(np.column_stack((n,k)))
        m.calc_loop_triangles()
        faces.append(coords(m.loop_triangles,'vertices',3,np.int32) + offset)
        offset += len(p)
    p, tri = np.vstack(points), np.vstack(faces)
    tree = BVHTree.FromPolygons(p,tri,all_triangles=True)
    return tree, p, tri, np.vstack(fields), len(points[0]), len(faces[0])


def camera(view):
    cam = bpy.data.objects[view]
    if cam.data.type!='ORTHO' or cam.data.shift_x or cam.data.shift_y:
        raise ValueError('Expected locked unshifted orthographic view')
    x,y,z = cam.matrix_world.to_3x3().transposed()
    scale = cam.data.ortho_scale
    return cam.location.copy(), x*scale, -y*scale, -z


def pick(dg, request):
    region = request.get('region')
    if region:
        name, _, side = region.partition('.')
        x, row = REGIONS[name]
        if (x and side not in ('L','R')) or (not x and side):
            raise ValueError('Use cheek.L / cheek.R, or a centre such as chin')
        u,v = .5 + (x if side=='L' else -x)/384, .5 + (row-394.5)/384
        view = 'front'
    else:
        view, u, v = request['uv']
        if view not in VIEWS or not (0 <= u <= 1 and 0 <= v <= 1):
            raise ValueError('Use [front|angle|left, u, v] in 0..1')
    origin, dx, dy, direction = camera(view)
    point = origin + (u-.5)*dx + (v-.5)*dy
    best = math.inf
    hit = None
    for name in ('Head','Eye.L','Eye.R'):
        obj = bpy.data.objects[name].evaluated_get(dg)
        inv = obj.matrix_world.inverted()
        ok, co, _, _ = obj.ray_cast(inv@point, inv.to_3x3()@direction)
        distance = ((obj.matrix_world@co)-point).length
        if ok and distance < best:
            best = distance
            hit = list(co) if name=='Head' else None
    if hit is None:
        return {'error':'The ray missed Head or hit the eyeball first.'}
    return {'point':hit, 'uv':[view,u,v], 'region':region}


def project(mesh, view, frame=None, width=SIZE, height=SIZE):
    tree, p, tri, field, _, head_faces = mesh
    origin, dx, dy, direction = frame or camera(view)
    offsets = (np.arange(height)+.5-height/2)/width
    columns = [dx*float(u) for u in (np.arange(width)+.5)/width-.5]
    ids, hits, pixels = [], [], []
    ray = tree.ray_cast
    for y,v in enumerate(offsets):
        row = origin + float(v)*dy
        for x,col in enumerate(columns):
            pos, _, idx, _ = ray(row+col,direction)
            if idx is not None:
                ids.append(idx)
                hits.append(pos[:])
                pixels.append(y*width+x)
    # Interpolate the true evaluated vertex normals and the scalar field at the first hit.
    a,b,c = p[tri[ids]].transpose(1,0,2)
    ab, ac, ah = b-a, c-a, np.asarray(hits)-a
    dot = lambda a, b: np.einsum('ij,ij->i',a,b)
    face = np.cross(ab,ac)
    norm = np.maximum(dot(face,face),1e-30)
    s = dot(np.cross(ah,ac),face)/norm
    t = dot(np.cross(ab,ah),face)/norm
    weights = np.column_stack((1-s-t,s,t))
    value = np.einsum('ij,ijk->ik',weights,field[tri[ids]])
    value[:,:3] /= np.maximum(np.linalg.norm(value[:,:3],axis=1,keepdims=True),1e-9)
    value[:,3] /= .095
    result = np.zeros((width*height,4),dtype=np.uint8)
    result[pixels] = np.rint(128+127*np.clip(value,-1,1)).astype(np.uint8)
    result[np.array(pixels)[np.array(ids)>=head_faces],3] = 0  # eyes excluded from curvature
    return result.reshape(height,width,4)


def png(path, rgb):
    def chunk(code,data):
        return struct.pack('>I',len(data))+code+data+struct.pack('>I',zlib.crc32(code+data))
    h,w = rgb.shape[:2]
    scan = b''.join(b'\0'+row.tobytes() for row in rgb)
    with open(path,'xb') as f:
        f.write(b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',w,h,8,2,0,0,0))+
                chunk(b'IDAT',zlib.compress(scan,3))+chunk(b'IEND',b''))


def inspect(request):
    start = time.monotonic()
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    if 'region' in request or 'uv' in request:
        return pick(dg,request)
    if request.get('action')=='quick':
        width=int(request.get('width',448))
        yaw=float(request.get('yaw',0))
        if not (192<=width<=1024 and -180<=yaw<=180):raise ValueError('Invalid width or angle')
        x,h,d,span,ratio=request['frame']
        height=round(width*ratio)
        a=math.radians(yaw)
        ray=Vector((-math.sin(a),math.cos(a),0))
        origin=Vector((x,d-303.5,394.5-h))/1430-ray
        dx=Vector((math.cos(a),math.sin(a),0))*(span/1430)
        frame=(origin,dx,Vector((0,0,-span/1430)),ray)
        data=project(surface(dg,False),None,frame,width,height)
        n=(data[:,:,:3].astype(float)-128)/127
        gray=np.clip(125+108*(n@np.array([-.45,-.7,.53])),42,238)
        img=np.repeat(gray[:,:,None],3,axis=2)
        img[data[:,:,0]==0]=[23,33,45]
        path=str(mcp_output_path(request['file']))
        png(path,img.astype(np.uint8))
        return dict(file=path,area=request.get('area','face'),yaw=yaw,pid=os.getpid(),
                    seconds=round(time.monotonic()-start,3))
    mesh = surface(dg)
    maps = np.hstack([project(mesh,view) for view in VIEWS])
    prefix = request['prefix']
    with open(mcp_output_path(prefix+'.bin'), 'xb') as f:
        f.write(zlib.compress(maps.tobytes(),3))
    n = (maps[:,:,:3].astype(float)-128)/127
    shade = np.clip(118+112*(n@np.array([-.53,-.68,.5])),52,231)
    gray = np.repeat(shade[:,:,None],3,axis=2)
    k = (maps[:,:,3:4].astype(float)-128)/127
    neutral = np.array([198,208,206])
    color = neutral+np.abs(k)*(np.where(k>0,[243,102,46],[35,104,192])-neutral)
    color[maps[:,:,3]==0]=[105,113,122]
    for img in (gray,color):
        img[maps[:,:,0]==0]=[29,35,43]
    png(mcp_output_path(prefix+'.png'),np.vstack((gray,color)).astype(np.uint8))
    return dict(head_vertices=mesh[4], views=list(VIEWS), size=SIZE, seconds=round(time.monotonic()-start,3))


if 'args' in globals():
    __result__ = inspect(args)
