#!/usr/bin/env python3
"""Procedural black rectangular glasses GLB, skinned to the Head joint.

Copies nodes/skins from a reference avatar GLB so the glasses merge
cleanly with merge_glbs_python.py (same 31-joint skeleton).
Eye geometry is read from the avatar's Eyeballs mesh bbox.

Usage: python3 make_glasses.py avatar.glb glasses.glb
"""
import json, math, struct, sys

def load_glb(path):
    d = open(path, 'rb').read()
    ln = struct.unpack('<I', d[12:16])[0]
    return json.loads(d[20:20+ln])

def tube(pts, r, sides=6):
    """Tube along polyline pts [(x,y,z)], radius r. Returns verts, indices."""
    verts, idx = [], []
    for i, p in enumerate(pts):
        if i == 0: d = [pts[1][k]-p[k] for k in range(3)]
        elif i == len(pts)-1: d = [p[k]-pts[i-1][k] for k in range(3)]
        else: d = [pts[i+1][k]-pts[i-1][k] for k in range(3)]
        dl = math.sqrt(sum(c*c for c in d)) or 1
        d = [c/dl for c in d]
        up = (0, 1, 0) if abs(d[1]) < 0.9 else (1, 0, 0)
        u = [d[1]*up[2]-d[2]*up[1], d[2]*up[0]-d[0]*up[2], d[0]*up[1]-d[1]*up[0]]
        ul = math.sqrt(sum(c*c for c in u)) or 1
        u = [c/ul for c in u]
        v = [d[1]*u[2]-d[2]*u[1], d[2]*u[0]-d[0]*u[2], d[0]*u[1]-d[1]*u[0]]
        for s in range(sides):
            a = 2*math.pi*s/sides
            verts.append([p[k] + r*(math.cos(a)*u[k] + math.sin(a)*v[k]) for k in range(3)])
    for i in range(len(pts)-1):
        for s in range(sides):
            a, b = i*sides+s, i*sides+(s+1) % sides
            c, e = a+sides, b+sides
            idx += [a, c, b, b, c, e]
    return verts, idx

def rounded_rect(cx, cy, z, w, h, rad, seg=5):
    pts = []
    for (ox, oy, a0) in [(w/2-rad, h/2-rad, 0), (-w/2+rad, h/2-rad, 90),
                         (-w/2+rad, -h/2+rad, 180), (w/2-rad, -h/2+rad, 270)]:
        for i in range(seg+1):
            a = math.radians(a0 + 90*i/seg)
            pts.append((cx+ox+rad*math.cos(a), cy+oy+rad*math.sin(a), z))
    pts.append(pts[0])
    return pts

def main():
    ref, out = sys.argv[1], sys.argv[2]
    g = load_glb(ref)
    eye = next(m for m in g['meshes'] if m['name'] == 'Eyeballs')
    acc = g['accessors'][eye['primitives'][0]['attributes']['POSITION']]
    (xmin, ymin, zmin), (xmax, ymax, zmax) = acc['min'], acc['max']
    cy, zfront = (ymin+ymax)/2, zmax
    cx = xmax * 0.72          # lens centre offset
    z = zfront + 0.012        # frame plane just in front of eyeballs
    print(f"eyes cy={cy:.3f} zfront={zfront:.3f} lens cx=+-{cx:.3f} z={z:.3f}")

    frame_v, frame_i, lens_v, lens_i = [], [], [], []
    def add(verts, idx, tv, ti):
        off = len(verts); verts += tv; idx += [i+off for i in ti]
    for sgn in (1, -1):
        rim = rounded_rect(sgn*cx, cy, z, 0.056, 0.046, 0.010)
        add(frame_v, frame_i, *tube(rim, 0.0028))
        # lens: flat fan inside rim
        c = len(lens_v); lens_v.append([sgn*cx, cy, z])
        ring = rounded_rect(sgn*cx, cy, z, 0.052, 0.042, 0.009)
        for p in ring[:-1]: lens_v.append(list(p))
        n = len(ring)-1
        for i in range(n):
            lens_i += [c, c+1+(i+1) % n, c+1+i]
        # temple arm: hinge at rim outer edge back to ear
        hx = sgn*(cx+0.028)
        arm = [(hx, cy+0.014, z), (sgn*0.074, cy+0.016, z-0.045),
               (sgn*0.076, cy+0.014, z-0.095), (sgn*0.074, cy+0.002, z-0.125)]
        add(frame_v, frame_i, *tube(arm, 0.0024))
        # nose pad stem
        pad = [(sgn*(cx-0.026), cy-0.004, z), (sgn*0.010, cy-0.008, z-0.012)]
        add(frame_v, frame_i, *tube(pad, 0.0016))
    bridge = [(-(cx-0.028), cy+0.010, z), (0, cy+0.014, z+0.002), (cx-0.028, cy+0.010, z)]
    add(frame_v, frame_i, *tube(bridge, 0.0026))

    head_joint = g['skins'][0]['joints'].index(
        next(i for i, n in enumerate(g['nodes']) if n.get('name') == 'Head'))

    blob = bytearray(); views, accessors = [], []
    def add_accessor(data, comp, typ, count, mn=None, mx=None):
        off = len(blob); blob.extend(data)
        while len(blob) % 4: blob.append(0)
        views.append({"buffer": 0, "byteOffset": off, "byteLength": len(data)})
        a = {"bufferView": len(views)-1, "componentType": comp, "count": count, "type": typ}
        if mn is not None: a["min"], a["max"] = mn, mx
        accessors.append(a); return len(accessors)-1
    def prim(verts, idx, mat):
        flat = [c for v in verts for c in v]
        pos = add_accessor(struct.pack('<%df' % len(flat), *flat), 5126, 'VEC3', len(verts),
                           [min(v[k] for v in verts) for k in range(3)],
                           [max(v[k] for v in verts) for k in range(3)])
        nrm = add_accessor(struct.pack('<%df' % len(flat), *([0, 0, 1]*len(verts))), 5126, 'VEC3', len(verts))
        jnt = add_accessor(struct.pack('<%dH' % (4*len(verts)), *([head_joint, 0, 0, 0]*len(verts))), 5123, 'VEC4', len(verts))
        wgt = add_accessor(struct.pack('<%df' % (4*len(verts)), *([1, 0, 0, 0]*len(verts))), 5126, 'VEC4', len(verts))
        ind = add_accessor(struct.pack('<%dI' % len(idx), *idx), 5125, 'SCALAR', len(idx))
        return {"attributes": {"POSITION": pos, "NORMAL": nrm, "JOINTS_0": jnt, "WEIGHTS_0": wgt},
                "indices": ind, "material": mat}

    prims = [prim(frame_v, frame_i, 0)]  # frame only; lens plane renders opaque in some viewers
    # inverse bind matrices: copy from reference skin (same skeleton)
    ref_blob_off = 20 + struct.unpack('<I', open(ref,'rb').read()[12:16])[0] + 8
    ref_data = open(ref, 'rb').read()
    ibm_acc = g['accessors'][g['skins'][0]['inverseBindMatrices']]
    ibm_view = g['bufferViews'][ibm_acc['bufferView']]
    ibm = ref_data[ref_blob_off+ibm_view.get('byteOffset', 0):
                   ref_blob_off+ibm_view.get('byteOffset', 0)+ibm_view['byteLength']]
    ibm_idx = add_accessor(ibm, 5126, 'MAT4', ibm_acc['count'])

    nodes = [dict(n) for n in g['nodes'] if 'mesh' not in n]
    # node indices shift if mesh nodes removed before joints; rebuild map
    old2new = {}
    for i, n in enumerate(g['nodes']):
        if 'mesh' not in n: old2new[i] = len(old2new)
    for n in nodes:
        if 'children' in n:
            n['children'] = [old2new[c] for c in n['children'] if c in old2new]
    joints = [old2new[j] for j in g['skins'][0]['joints']]
    nodes.append({"name": "Glasses", "mesh": 0, "skin": 0})
    roots = [old2new[i] for i in g['scenes'][g.get('scene', 0)]['nodes'] if i in old2new]
    gltf = {"asset": {"version": "2.0", "generator": "make_glasses.py"},
            "scene": 0, "scenes": [{"nodes": roots + [len(nodes)-1]}],
            "nodes": nodes,
            "meshes": [{"name": "Glasses", "primitives": prims}],
            "materials": [
                {"name": "GlassesFrame", "pbrMetallicRoughness":
                 {"baseColorFactor": [0.02, 0.02, 0.02, 1], "metallicFactor": 0.1, "roughnessFactor": 0.35}},
                {"name": "GlassesLens", "alphaMode": "BLEND", "doubleSided": True,
                 "pbrMetallicRoughness":
                 {"baseColorFactor": [0.85, 0.9, 0.95, 0.18], "metallicFactor": 0, "roughnessFactor": 0.05}}],
            "skins": [{"name": "Human.rig", "joints": joints, "inverseBindMatrices": ibm_idx}],
            "accessors": accessors, "bufferViews": views,
            "buffers": [{"byteLength": len(blob)}]}
    js = json.dumps(gltf).encode()
    js += b' ' * (-len(js) % 4)
    total = 12 + 8 + len(js) + 8 + len(blob)
    with open(out, 'wb') as f:
        f.write(struct.pack('<III', 0x46546C67, 2, total))
        f.write(struct.pack('<II', len(js), 0x4E4F534A)); f.write(js)
        f.write(struct.pack('<II', len(blob), 0x004E4942)); f.write(blob)
    print(f"wrote {out}: frame {len(frame_v)} verts, lens {len(lens_v)} verts, head joint slot {head_joint}")

if __name__ == '__main__':
    main()
