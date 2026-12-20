#!/usr/bin/env python3
"""Render one or more GLBs overlaid, front view, smooth shading with
per-pixel (barycentric UV) texture sampling. Usage:
render_glb_overlay.py out.png a.glb [b.glb] [--head] [--size WxH]"""
import io, json, struct, sys
import numpy as np
from PIL import Image

def load(p):
    d = open(p, 'rb').read(); jl = struct.unpack('<I', d[12:16])[0]
    g = json.loads(d[20:20+jl]); return g, d, 20+jl+8

def acc(g, d, off, i):
    a = g['accessors'][i]
    if 'bufferView' not in a:
        k = {'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4}[a['type']]
        return np.zeros((a['count'], k), np.float32)
    v = g['bufferViews'][a['bufferView']]
    dt = {5126:'<f4',5125:'<u4',5123:'<u2',5121:np.uint8}[a['componentType']]
    k = {'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4,'MAT4':16}[a['type']]
    return np.frombuffer(d, dtype=dt, count=a['count']*k,
                         offset=off+v.get('byteOffset',0)).reshape(a['count'], k).copy()

def node_world(g):
    # world matrix per node (translation/rotation/scale), column-major compose
    parent = {}
    for i, n in enumerate(g['nodes']):
        for c in n.get('children', []):
            parent[c] = i
    def local(n):
        M = np.eye(4)
        if 'matrix' in n:
            return np.array(n['matrix'], float).reshape(4,4).T
        t = n.get('translation', [0,0,0]); q = n.get('rotation', [0,0,0,1]); s = n.get('scale', [1,1,1])
        x,y,z,w = q
        R = np.array([
            [1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
            [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
            [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]])
        M[:3,:3] = R @ np.diag(s); M[:3,3] = t
        return M
    world = {}
    def compute(i):
        if i in world: return world[i]
        M = local(g['nodes'][i])
        if i in parent: M = compute(parent[i]) @ M
        world[i] = M; return M
    for i in range(len(g['nodes'])): compute(i)
    return world

def acc_sparse(g, d, off, i):
    # morph target accessor: dense base (usually absent) + sparse deltas
    a = g['accessors'][i]
    k = {'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4}[a['type']]
    out = acc(g, d, off, i).astype(float) if 'bufferView' in a else np.zeros((a['count'], k))
    if 'sparse' in a:
        sp = a['sparse']
        iv = g['bufferViews'][sp['indices']['bufferView']]
        dt = {5125:'<u4',5123:'<u2',5121:np.uint8}[sp['indices']['componentType']]
        idx = np.frombuffer(d, dtype=dt, count=sp['count'],
                            offset=off+iv.get('byteOffset',0))
        vv = g['bufferViews'][sp['values']['bufferView']]
        vals = np.frombuffer(d, dtype='<f4', count=sp['count']*k,
                             offset=off+vv.get('byteOffset',0)).reshape(sp['count'], k)
        out[idx] += vals
    return out

MORPHS = {}
SIDE = False
YAW = 0.0    # degrees around Y (90 = profile)
PITCH = 0.0  # degrees around X (positive = view from below)

def meshes(p):
    g, d, off = load(p); world = node_world(g); out = []
    # textures
    tex_imgs = []
    for im in g.get('images', []):
        v = g['bufferViews'][im['bufferView']]
        try:
            tex_imgs.append(np.asarray(Image.open(io.BytesIO(
                d[off+v.get('byteOffset',0):off+v.get('byteOffset',0)+v['byteLength']])).convert('RGBA')).astype(float)/255)
        except Exception:
            tex_imgs.append(None)
    for ni, n in enumerate(g['nodes']):
        if 'mesh' not in n: continue
        # skinned meshes: positions are already in bind-pose world space in glTF
        M = np.eye(4) if 'skin' in n else world[ni]
        for prim in g['meshes'][n['mesh']]['primitives']:
            pos = acc(g,d,off,prim['attributes']['POSITION']).astype(float)
            names = g['meshes'][n['mesh']].get('extras',{}).get('targetNames',[])
            for tname, target in zip(names, prim.get('targets',[])):
                if tname in MORPHS and 'POSITION' in target:
                    pos = pos + acc_sparse(g,d,off,target['POSITION']) * MORPHS[tname]
            pos = (M[:3,:3] @ pos.T).T + M[:3,3]
            nrm = acc(g,d,off,prim['attributes']['NORMAL']).astype(float) if 'NORMAL' in prim['attributes'] else np.tile([0,0,1.],(len(pos),1))
            nrm = (M[:3,:3] @ nrm.T).T
            if SIDE:
                pos = pos[:, [2,1,0]] * np.array([1.,1.,-1.])
                nrm = nrm[:, [2,1,0]] * np.array([1.,1.,-1.])
            if YAW or PITCH:
                # rotate around head centre (y ~1.55) for profile/3-4 views
                c = np.array([0.0, 1.55, 0.0])
                ay, ap = np.radians(YAW), np.radians(PITCH)
                Ry = np.array([[np.cos(ay),0,np.sin(ay)],[0,1,0],
                               [-np.sin(ay),0,np.cos(ay)]])
                Rx = np.array([[1,0,0],[0,np.cos(ap),-np.sin(ap)],
                               [0,np.sin(ap),np.cos(ap)]])
                R = Rx @ Ry
                pos = (R @ (pos - c).T).T + c
                nrm = (R @ nrm.T).T
            idx = acc(g,d,off,prim['indices']).flatten().reshape(-1,3) if 'indices' in prim else np.arange(len(pos)).reshape(-1,3)
            col = np.tile([0.75,0.6,0.5], (len(pos),1))
            mat = g.get('materials',[])[prim['material']] if 'material' in prim and g.get('materials') else {}
            pbr = mat.get('pbrMetallicRoughness', {})
            factor = np.array(pbr['baseColorFactor'][:3]) if 'baseColorFactor' in pbr else None
            if factor is not None: col = np.tile(factor, (len(pos),1))
            uv = tex = None
            if 'baseColorTexture' in pbr and 'TEXCOORD_0' in prim['attributes']:
                ti = g['textures'][pbr['baseColorTexture']['index']]['source']
                tex = tex_imgs[ti] if ti < len(tex_imgs) else None
                if tex is not None:
                    uv = acc(g,d,off,prim['attributes']['TEXCOORD_0']).astype(float)
            if 'COLOR_0' in prim['attributes']:
                col = acc(g,d,off,prim['attributes']['COLOR_0']).astype(float)[:,:3]
                uv = tex = None
            out.append((pos, nrm, idx, col, uv, tex, factor))
    return out


def sample_tex(tex, u, v):
    """Bilinear sample, u/v arrays in [0,1] (glTF v origin top)."""
    th, tw = tex.shape[:2]
    fx = np.clip(u % 1.0, 0, 1) * (tw - 1); fy = np.clip(v % 1.0, 0, 1) * (th - 1)
    ix = np.floor(fx).astype(int); iy = np.floor(fy).astype(int)
    ix1 = np.minimum(ix + 1, tw - 1); iy1 = np.minimum(iy + 1, th - 1)
    tx = (fx - ix)[..., None]; ty = (fy - iy)[..., None]
    return (tex[iy, ix] * (1 - tx) * (1 - ty) + tex[iy, ix1] * tx * (1 - ty)
            + tex[iy1, ix] * (1 - tx) * ty + tex[iy1, ix1] * tx * ty)

def render(paths, out_path, head=False, W=640, H=960):
    allm = []
    for p in paths: allm += meshes(p)
    if head:
        top = max(p[0][:,1].max() for p in allm)
        ylim = (top-0.40, top+0.02)
        half = (ylim[1]-ylim[0]) * W / H / 2
        xlim = (-half, half)
    else: xlim, ylim = (-0.85,0.85),(0,1.78)
    canvas = np.ones((H,W,3)); zbuf = np.full((H,W),-1e9)
    light = np.array([-0.3,0.4,0.86]); light/=np.linalg.norm(light)
    for pos,nrm,idx,col,uv,tex,factor in allm:
        sx = (pos[:,0]-xlim[0])/(xlim[1]-xlim[0])*W
        sy = (ylim[1]-pos[:,1])/(ylim[1]-ylim[0])*H
        tx,ty,tz = sx[idx],sy[idx],pos[idx,2]
        keep = (tx.max(1)>=0)&(tx.min(1)<W)&(ty.max(1)>=0)&(ty.min(1)<H)
        for fi in np.where(keep)[0]:
            xs,ys,zs = tx[fi],ty[fi],tz[fi]
            x0,x1 = max(int(xs.min()),0),min(int(np.ceil(xs.max())),W-1)
            y0,y1 = max(int(ys.min()),0),min(int(np.ceil(ys.max())),H-1)
            if x1<x0 or y1<y0: continue
            den = (ys[1]-ys[2])*(xs[0]-xs[2])+(xs[2]-xs[1])*(ys[0]-ys[2])
            if abs(den)<1e-9: continue
            gx,gy = np.meshgrid(np.arange(x0,x1+1),np.arange(y0,y1+1))
            w0 = ((ys[1]-ys[2])*(gx-xs[2])+(xs[2]-xs[1])*(gy-ys[2]))/den
            w1 = ((ys[2]-ys[0])*(gx-xs[2])+(xs[0]-xs[2])*(gy-ys[2]))/den
            w2 = 1-w0-w1
            inside = (w0>=-0.01)&(w1>=-0.01)&(w2>=-0.01)
            if not inside.any(): continue
            z = w0*zs[0]+w1*zs[1]+w2*zs[2]
            sub = zbuf[y0:y1+1,x0:x1+1]; upd = inside&(z>sub)
            if not upd.any(): continue
            if uv is not None and tex is not None:
                tuv = uv[idx[fi]]
                pu = w0*tuv[0,0]+w1*tuv[1,0]+w2*tuv[2,0]
                pv = w0*tuv[0,1]+w1*tuv[1,1]+w2*tuv[2,1]
                rgba = sample_tex(tex, pu, pv)
                # alpha-test (hair cards): discard transparent texels
                upd = upd & (rgba[..., 3] > 0.45)
                if not upd.any(): continue
                colpix = rgba[..., :3]
                if factor is not None: colpix = colpix * factor
            else:
                c = col[idx[fi]]
                colpix = w0[...,None]*c[0]+w1[...,None]*c[1]+w2[...,None]*c[2]
            tn = nrm[idx[fi]]
            nn = w0[...,None]*tn[0]+w1[...,None]*tn[1]+w2[...,None]*tn[2]
            shade = 0.55+0.45*np.clip(nn@light,0,1)
            colpix = np.clip(colpix*shade[...,None],0,1)
            canvas[y0:y1+1,x0:x1+1][upd] = colpix[upd]
            sub[upd] = z[upd]
    Image.fromarray((np.clip(canvas,0,1)*255).astype(np.uint8)).save(out_path)
    print(out_path)

if __name__ == '__main__':
    head = '--head' in sys.argv
    SIDE = '--side' in sys.argv
    size = None; args = []
    for a in sys.argv[1:]:
        if a in ('--head','--side'): continue
        if a.startswith('--yaw='):
            YAW = float(a[6:]); continue
        if a.startswith('--pitch='):
            PITCH = float(a[8:]); continue
        if a.startswith('--morph='):
            for pair in a[8:].split(','):
                k,v = pair.split('='); MORPHS[k] = float(v)
            continue
        if a.startswith('--size='):
            size = tuple(int(x) for x in a[7:].split('x')); continue
        args.append(a)
    W, H = size if size else ((800, 850) if head else (640, 960))
    render(args[1:], args[0], head=head, W=W, H=H)
