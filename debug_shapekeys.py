import bpy, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import generator_core as gc
gc.clean_scene()
human = gc.generate_mpfb_human(0.0, 0.3, 0.5, remove_hair_genitals=False)
def stats(label, coords):
    zs=[c.z for c in coords]; xs=[c.x for c in coords]
    print(f"[DBG] {label}: zmax={max(zs):.3f} xmax={max(xs):.3f} v1451={tuple(round(c,3) for c in coords[1451])} v791={tuple(round(c,3) for c in coords[791])}")
stats("basis-verts", [v.co for v in human.data.vertices])
kb = human.data.shape_keys.key_blocks
stats("Basis key", [p.co for p in kb['Basis'].data])
for name in kb.keys():
    if name.startswith('$md'):
        stats(name, [p.co for p in kb[name].data])
human.shape_key_add(name="tmp_from_mix", from_mix=True)
stats("from_mix", [p.co for p in human.data.shape_keys.key_blocks['tmp_from_mix'].data])
dg = bpy.context.evaluated_depsgraph_get()
ev = human.evaluated_get(dg)
stats("evaluated", [v.co for v in ev.data.vertices])
