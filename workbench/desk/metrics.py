"""Read-only mesh checks for Blender tasks operating on the MoonForge control rig."""
import hashlib
import bpy
import numpy as np
from mathutils.bvhtree import BVHTree


def coordinates(vertices):
    co=np.empty((len(vertices),3),'f')
    vertices.foreach_get('co',co.ravel())
    return co


def fingerprint():
    dg=bpy.context.evaluated_depsgraph_get()
    result={}
    for ob in bpy.context.scene.objects:
        if ob.type!='MESH':continue
        current=ob.evaluated_get(dg)
        h=hashlib.sha256(coordinates(current.data.vertices))
        h.update(np.asarray(current.matrix_world).tobytes())
        result[ob.name]=h.hexdigest()
    return result


def geometry(name,region=None):
    dg=bpy.context.evaluated_depsgraph_get()
    ob=bpy.data.objects[name].evaluated_get(dg)
    m=ob.data
    matrix=np.asarray(ob.matrix_world)
    p=coordinates(m.vertices)@matrix[:3,:3].T+matrix[:3,3]
    p=p*[1430,1430,-1430]+[0,303.5,394.5]
    m.calc_loop_triangles()
    t=np.empty((len(m.loop_triangles),3),'i')
    m.loop_triangles.foreach_get('vertices',t.ravel())
    if region is not None:
        t=t[region(p)[t].any(1)]
    return p,t,BVHTree.FromPolygons(p,t,all_triangles=True)


def crossings(faces,tree):
    return sum(1 for i,j in tree.overlap(tree) if i<j and set(faces[i]).isdisjoint(faces[j]))

