"""Freeze evaluated facial meshes for the local orthographic orbit inspector."""
import json
import struct
from pathlib import Path
import zlib

import bpy
import numpy as np


def read(items, attr, width, dtype='f'):
    data=np.empty((len(items),width),dtype)
    items.foreach_get(attr,data.ravel())
    return data


def diagnostics(p,n,m,t,base):
    # Directional normal variation along actual edges in millimetres. A sphere of
    # radius R produces +1/R. The second channel is the maximum adjacent angle.
    a,b=read(m.edges,'vertices',2,'i').T
    dp=(p[a]-p[b])*1000.
    dn=n[a]-n[b]
    def totals(x):
        return np.bincount(a,x,len(p))+np.bincount(b,x,len(p))
    num=totals(np.einsum('ij,ij->i',dn,dp))
    den=totals(np.einsum('ij,ij->i',dp,dp))
    bend=num/np.maximum(den,1.e-10)
    angle=np.degrees(2*np.arcsin(np.clip(np.linalg.norm(dn,axis=1)/2,0,1)))
    jump=np.zeros(len(p))
    np.maximum.at(jump,a,angle)
    np.maximum.at(jump,b,angle)
    delta=np.zeros(len(p))
    source=None
    if base:
        with open(base,'rb') as f:raw=zlib.decompress(f.read())
        end=4+struct.unpack_from('<I',raw)[0]
        hdr=json.loads(raw[4:end])
        start=end+12*hdr['count']
        if (hdr['groups'][0]==['Head',t.size] and hdr['count']>=len(p)
                and raw[start:start+t.nbytes]==t.tobytes()):
            prev=np.ndarray((len(p),3),'<i2',raw,end,(12,2))
            delta=np.einsum('ij,ij->i',(np.rint(p*100000)-prev)*.01,n)
            source=Path(base).parent.name.upper() if Path(base).name=='orbit.bin' else Path(base).stem
    fields=np.column_stack((bend*10000,jump*100,delta*1000))
    if not np.isfinite(fields).all():raise ValueError('Invalid surface samples')
    return (np.rint(fields).clip(-32767,32767).astype('<i2').tobytes(),
            dict(vertices=len(p),base=source,max_mm=round(float(abs(delta).max()),3)))


def export(path,base=None,basic=False):
    bpy.context.view_layer.update()
    dg=bpy.context.evaluated_depsgraph_get()
    vertices,indices,groups=[],[],[]
    offset=0
    names=['Head','Upper incisors','Oral lining  /  resting pose']
    names.extend(part+'.'+s for s in 'LR' for part in
                 ('Eye','Iris','Brow','Upper rim','Lashes upper','Lashes lower'))
    if basic:
        names=['Head','Eye.L','Eye.R']
    for name in names:
        ob=bpy.data.objects[name].evaluated_get(dg)
        m=ob.data
        mat=np.asarray(ob.matrix_world)
        p=read(m.vertices,'co',3)@mat[:3,:3].T+mat[:3,3]
        n=read(m.vertices,'normal',3)@np.linalg.inv(mat[:3,:3])
        n/=np.maximum(np.linalg.norm(n,axis=1,keepdims=True),1e-9)
        # Keep Blender's axis directions. 0.01 mm resolution, relative to the origin.
        xyz=np.rint(p*100000)
        if not np.isfinite(xyz).all() or abs(xyz).max()>32767:raise ValueError('Outside orbit volume')
        data=np.empty((len(p),12),'u1')
        data[:,:6]=xyz.astype('<i2').view('u1')
        data[:,6:9]=np.rint(n*127).astype('i1').view('u1')
        if name.startswith('Brow'):
            color=[.094,.048,.039]
        elif not basic and m.color_attributes:
            attr=m.color_attributes['Rose wash'] if name=='Head' else m.color_attributes[0]
            color=read(attr.data,'color',4)[:,:3]
            if name=='Head' and 'Eye makeup' in m.color_attributes:
                tint=read(m.color_attributes['Eye makeup'].data,'color',4)[:,:3]
                color=color+ob.get('EyeMakeup',0.)*(tint-color)
            if name=='Head' and 'Lid margin' in m.color_attributes:
                margin=read(m.color_attributes['Lid margin'].data,'color',4)
                color=color+ob.get('RimTint',0.)*margin[:,3:]*(margin[:,:3]-color)
        else:
            if basic:
                color=list(m.materials[0].diffuse_color[:3]) if m.materials and m.materials[0] else [.5]*3
            else:
                bs=m.materials[0].node_tree.nodes['Principled BSDF']
                color=list(bs.inputs['Base Color'].default_value[:3])
        data[:,9:]=np.rint(255*np.clip(color,0,1)**(1/2.2))
        vertices.append(data.tobytes())
        m.calc_loop_triangles()
        t=read(m.loop_triangles,'vertices',3,'<u4')
        if name=='Head':field,info=diagnostics(p,n,m,t,base)
        part=name.split('.')[0]
        batches=[(part,t)]
        if part=='Lashes lower':
            # The first 20 disconnected tubes are lashes, followed by the fine liner.
            # Base cage vertices come first after subdivision. Map every new vertex
            # to its connected component rather than assuming a triangle order.
            src=bpy.data.objects[name].data
            if len(src.vertices)!=62*42:raise ValueError('Review the lower liner topology')
            edges=read(m.edges,'vertices',2,'i')
            label=np.arange(len(p))
            for _ in range(64):
                a=label.copy()
                np.minimum.at(label,edges[:,0],a[edges[:,1]])
                np.minimum.at(label,edges[:,1],a[edges[:,0]])
                if np.array_equal(a,label):break
            if not np.array_equal(np.unique(label),np.arange(0,62*42,42)):
                raise ValueError('Unexpected lash islands')
            keep=label[t[:,0]]<20*42
            batches=[(part,t[keep]),('Lower rim',t[~keep])]
        for part,tri in batches:
            groups.append([part,int(tri.size)])
            indices.append((tri+offset).astype('<u4').tobytes())
        offset+=len(p)
    if basic:info['basic']=True
    header=json.dumps(dict(count=offset,groups=groups,surface=info),separators=(',',':')).encode()
    header+=b' '*(-len(header)%4)
    raw=struct.pack('<I',len(header))+header+b''.join(vertices+indices)+field
    with open(mcp_output_path(path),'xb') as f:
        f.write(zlib.compress(raw,5))
    brows=[] if basic else [bpy.data.objects['Brow.'+side].data for side in 'LR']
    brow_profiles=not basic and all(len(m.vertices)==100*12 and m.shape_keys and m.shape_keys.use_relative for m in brows)
    return dict(vertices=offset,surface=info,triangles=sum(count for _,count in groups)//3,groups=groups,
                brow_profiles=brow_profiles)


if 'args' in globals():
    __result__=export(args['file'],args.get('base'),args.get('basic',False))
