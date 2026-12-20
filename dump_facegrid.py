import bpy, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import generator_core as gc
gc.clean_scene()
human = gc.generate_mpfb_human(0.0, 0.5, 0.5, remove_hair_genitals=True)
vs=[v.co for v in human.data.vertices]
# front depth (min y) in grid cells x: -0.075..0.075 step .0075, z 1.56..1.38 step .01
print("[GRID] rows z top->bottom, cols x -0.075..+0.075, value=-y*1000 (frontness)")
for zi in range(19):
    z=1.56-zi*0.01
    row=[]
    for xi in range(21):
        x=-0.075+xi*0.0075
        cell=[v.y for v in vs if abs(v.x-x)<0.004 and abs(v.z-z)<0.005]
        row.append(f"{int(-min(cell)*1000):3d}" if cell else "  .")
    print(f"[GRID] z={z:.2f} "+" ".join(row))
# material slots / face material indices in head region
print("[GRID] materials:", [m.name if m else None for m in human.data.materials])
from collections import Counter
c=Counter()
for p in human.data.polygons:
    if p.center.z>1.38:
        c[p.material_index]+=1
print("[GRID] head poly material counts", c)
# verts near expected eye centers: print local minima y? eye socket = recessed vs brow/cheek
for x0 in (0.032,-0.032):
    print(f"[GRID] column x={x0}")
    for zi in range(15):
        z=1.53-zi*0.01
        cell=[v for v in vs if abs(v.x-x0)<0.005 and abs(v.z-z)<0.005]
        if cell:
            f=min(cell,key=lambda v:v.y)
            print(f"[GRID]  z={z:.2f} front y={f.y:.4f} at x={f.x:.4f} z={f.z:.4f}")
