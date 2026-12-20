import bpy, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import generator_core as gc
gc.clean_scene()
for remove in (False, True):
    human = gc.generate_mpfb_human(0.0, 0.3, 0.5, remove_hair_genitals=remove)
    vs = [v.co for v in human.data.vertices]
    print(f"[DBG] remove={remove} verts={len(vs)} zmax={max(v.z for v in vs):.3f}")
    if human.data.shape_keys:
        print("[DBG] shapekeys", [(kb.name, round(kb.value,3)) for kb in human.data.shape_keys.key_blocks][:30])
    # torso width per height band (verts near center plane in y)
    for zlo,zhi in [(0.8,0.9),(0.95,1.05),(1.1,1.2),(1.25,1.35),(1.4,1.5)]:
        band=[v for v in vs if zlo<=v.z<zhi]
        if band:
            print(f"[DBG] z {zlo}-{zhi}: n={len(band)} x[{min(v.x for v in band):.3f},{max(v.x for v in band):.3f}] y[{min(v.y for v in band):.3f},{max(v.y for v in band):.3f}]")
    for idx in (5399,11998,962,5320,791,881,1451):
        if idx < len(vs): print(f"[DBG] vert {idx} {tuple(round(c,3) for c in vs[idx])}")
    gc.clean_scene()
