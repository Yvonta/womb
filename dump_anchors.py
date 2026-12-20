import bpy, os, sys, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import generator_core as gc
gc.clean_scene()
human = gc.generate_mpfb_human(0.0, 0.5, 0.5, remove_hair_genitals=True)
print("[ANCH] objects:", [(o.name, o.type, len(o.data.vertices) if o.type=='MESH' else 0) for o in bpy.context.scene.objects])
vs = [v.co.copy() for v in human.data.vertices]
zmax = max(v.z for v in vs)
print(f"[ANCH] verts={len(vs)} zmax={zmax:.4f}")
print("[ANCH] vertex groups:", [g.name for g in human.vertex_groups])
# group centroids for interesting groups
for g in human.vertex_groups:
    if any(k in g.name.lower() for k in ("eye","ear","mouth","lip","nose","head","jaw","chin","brow","tongue","teeth")):
        pts=[]
        for v in human.data.vertices:
            for ge in v.groups:
                if ge.group==g.index and ge.weight>0.5:
                    pts.append(v.co)
        if pts:
            c=[sum(p[i] for p in pts)/len(pts) for i in range(3)]
            print(f"[ANCH] group {g.name} n={len(pts)} centroid={[round(x,4) for x in c]} "
                  f"x[{min(p.x for p in pts):.3f},{max(p.x for p in pts):.3f}] y[{min(p.y for p in pts):.3f},{max(p.y for p in pts):.3f}] z[{min(p.z for p in pts):.3f},{max(p.z for p in pts):.3f}]")
# head bands: frontmost center, widest
for z0 in [zmax-0.30+i*0.02 for i in range(16)]:
    band=[v for v in vs if z0<=v.z<z0+0.02 and abs(v.x)<0.13]
    if not band: continue
    center=[v for v in band if abs(v.x)<0.008]
    front=min(center, key=lambda v:v.y) if center else None
    wide=max(band, key=lambda v:abs(v.x))
    print(f"[ANCH] z {z0:.3f}-{z0+0.02:.3f} n={len(band)} xmax={abs(wide.x):.4f} (y={wide.y:.3f}) "
          f"front_center_y={front.y:.4f} front_x={front.x:.4f}" if front else f"[ANCH] z {z0:.3f} n={len(band)}")
# separate eye objects centroids
for o in bpy.context.scene.objects:
    if o.type=='MESH' and o is not human:
        pts=[o.matrix_world @ v.co for v in o.data.vertices]
        c=[sum(p[i] for p in pts)/len(pts) for i in range(3)]
        print(f"[ANCH] meshobj {o.name} n={len(pts)} centroid={[round(x,4) for x in c]} "
              f"x[{min(p.x for p in pts):.3f},{max(p.x for p in pts):.3f}] y[{min(p.y for p in pts):.3f},{max(p.y for p in pts):.3f}] z[{min(p.z for p in pts):.3f},{max(p.z for p in pts):.3f}]")
