import bpy, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import generator_core as gc
gc.clean_scene()
human = gc.generate_mpfb_human(0.0, 0.3, 0.5, remove_hair_genitals=True)
print("[DBG] verts", len(human.data.vertices), "vgroups", [vg.name for vg in human.vertex_groups][:40])
for mat in human.data.materials:
    if mat and mat.use_nodes:
        for n in mat.node_tree.nodes:
            if n.type=='TEX_IMAGE' and n.image:
                print("[DBG] tex", n.name, n.image.name, n.image.size[:])
uv = human.data.uv_layers.active.data
# head verts by z
head_idx = [v.index for v in human.data.vertices if v.co.z > 1.12]
print("[DBG] head verts z>1.12", len(head_idx),
      "x", min(human.data.vertices[i].co.x for i in head_idx), max(human.data.vertices[i].co.x for i in head_idx),
      "z", min(human.data.vertices[i].co.z for i in head_idx), max(human.data.vertices[i].co.z for i in head_idx),
      "y", min(human.data.vertices[i].co.y for i in head_idx), max(human.data.vertices[i].co.y for i in head_idx))
uvs=[]
for loop in human.data.loops:
    if loop.vertex_index in set(head_idx):
        uvs.append(uv[loop.index].uv)
print("[DBG] head UV u", min(u.x for u in uvs), max(u.x for u in uvs), "v", min(u.y for u in uvs), max(u.y for u in uvs))
