import bpy, os, sys, importlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import generator_core as gc

gc.clean_scene()
human = gc.generate_mpfb_human(0.0, 0.3, 0.5, remove_hair_genitals=False)
def info(label, obj):
    bpy.context.view_layer.update()
    ws = [obj.matrix_world @ v.co for v in obj.data.vertices] if obj.type=='MESH' else []
    if ws:
        xs=[v.x for v in ws]; ys=[v.y for v in ws]; zs=[v.z for v in ws]
        print(f"[DBG] {label}: name={obj.name} verts={len(ws)} loc={tuple(round(x,3) for x in obj.location)} "
              f"scale={tuple(round(x,3) for x in obj.scale)} parent={obj.parent.name if obj.parent else None} "
              f"world bbox x[{min(xs):.3f},{max(xs):.3f}] y[{min(ys):.3f},{max(ys):.3f}] z[{min(zs):.3f},{max(zs):.3f}]")
    else:
        print(f"[DBG] {label}: name={obj.name} type={obj.type} loc={tuple(obj.location)} scale={tuple(obj.scale)}")
info("human", human)
for o in bpy.data.objects: info("scene-obj", o)
mpfb = gc._find_mpfb_module_name(); gc._configure_mpfb_asset_root(mpfb)
AssetService = importlib.import_module(f"{mpfb}.services.assetservice").AssetService
path = AssetService.find_asset_absolute_path("toigo_basic_tucked_t-shirt.mhclo", "clothes")
print("[DBG] asset path", path)
Mhclo = importlib.import_module(f"{mpfb}.entities.clothes.mhclo").Mhclo
ClothesService = importlib.import_module(f"{mpfb}.services.clothesservice").ClothesService
mhclo = Mhclo(); mhclo.load(path)
print("[DBG] mhclo scalings", getattr(mhclo,'scalings',None), "x_scale", getattr(mhclo,'x_scale',None))
asset = mhclo.load_mesh(bpy.context)
info("clothes-loaded", asset)
ClothesService.fit_clothes_to_human(asset, human, mhclo)
info("clothes-fitted", asset)
mhclo.set_scalings(bpy.context, human)
info("clothes-after-set_scalings", asset)
gc._sanity_check_and_correct_scale(asset, human)
info("clothes-after-sanity", asset)
asset.parent = human
info("clothes-parented", asset)
print("[DBG] human modifiers", [(m.name,m.type) for m in human.modifiers])
print("[DBG] clothes modifiers", [(m.name,m.type) for m in asset.modifiers])
print("[DBG] clothes vgroups", [vg.name for vg in asset.vertex_groups][:20])
