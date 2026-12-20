import bpy
import sys
import os
import importlib
import gzip
import math
from pathlib import Path
from mathutils import Vector


def parse_args():
    if "--" not in sys.argv:
        print("Usage: blender -b -P generator_core.py -- <donor.blend> "
              "<image_path> <output_path> [--object realistic_body_male] "
              "[--landmarks path.json] [--face-bias 0.35] "
              "[--face-scale-margin 0.75] [--debug-mask] [--skip-head-warp] "
              "[--mpfb-live] [--clothing-fit ASSET_NAME] [--hair-fit ASSET_NAME] "
              "[--shoes-fit ASSET_NAME] [--glasses-fit STYLE] "
              "[--skin-fit SKIN_NAME]")
        sys.exit(1)

    idx = sys.argv.index("--")
    argv = sys.argv[idx + 1:]

    args = {
        "donor": argv[0],
        "image": argv[1],
        "output": argv[2],
        "object": "GEO-body_male_realistic",
        "landmarks": None,
        "face_bias": 0.35,
        "face_scale_margin": 0.75,
        "debug_mask": False,
        "skip_head_warp": False,
        "gender": "female",
        "age": 0.3,
        "weight": 0.5,
        "skin_tone_adjust": 0,
        "mpfb_live": False,
        "clothing_fit": None,
        "hair_fit": None,
        "shoes_fit": None,
        "glasses_fit": None,
        "skin_fit": None,
    }

    rest = argv[3:]

    import json as _json
    if rest and rest[0].strip().startswith("{"):
        try:
            config = _json.loads(rest[0])
        except _json.JSONDecodeError as e:
            print(f"[ERROR] Could not parse JSON config argument: {rest[0]!r} ({e})")
            sys.exit(1)
        args["gender"] = config.get("gender", args["gender"])
        args["age"] = float(config.get("age", args["age"]))
        args["weight"] = float(config.get("weight", args["weight"]))
        args["skin_tone_adjust"] = int(config.get("skin_tone_adjust", args["skin_tone_adjust"]))
        rest = rest[1:]

    try:
        args["gender_value"] = max(0.0, min(1.0, float(args["gender"])))
        args["gender"] = "male" if args["gender_value"] >= 0.5 else "female"
    except (TypeError, ValueError):
        args["gender"] = str(args["gender"]).strip().lower()
        if args["gender"] not in ("male", "female"):
            args["gender"] = "female"
        args["gender_value"] = 1.0 if args["gender"] == "male" else 0.0

    args["age"] = max(0.0, min(1.0, args["age"]))
    args["weight"] = max(0.0, min(1.0, args["weight"]))
    args["skin_tone_adjust"] = max(-6, min(6, args["skin_tone_adjust"]))

    object_explicitly_set = False
    i = 0
    while i < len(rest):
        if rest[i] == "--object":
            args["object"] = rest[i + 1]; object_explicitly_set = True; i += 2
        elif rest[i] == "--landmarks":
            args["landmarks"] = rest[i + 1]; i += 2
        elif rest[i] == "--face-bias":
            args["face_bias"] = float(rest[i + 1]); i += 2
        elif rest[i] == "--face-scale-margin":
            args["face_scale_margin"] = float(rest[i + 1]); i += 2
        elif rest[i] == "--debug-mask":
            args["debug_mask"] = True; i += 1
        elif rest[i] == "--skip-head-warp":
            args["skip_head_warp"] = True; i += 1
        elif rest[i] == "--mpfb-live":
            args["mpfb_live"] = True; i += 1
        elif rest[i] == "--clothing-fit":
            args["clothing_fit"] = rest[i + 1]; args["mpfb_live"] = True; i += 2
        elif rest[i] == "--hair-fit":
            args["hair_fit"] = rest[i + 1]; args["mpfb_live"] = True; i += 2
        elif rest[i] == "--shoes-fit":
            args["shoes_fit"] = rest[i + 1]; args["mpfb_live"] = True; i += 2
        elif rest[i] == "--glasses-fit":
            args["glasses_fit"] = rest[i + 1]; args["mpfb_live"] = True; i += 2
        elif rest[i] == "--skin-fit":
            args["skin_fit"] = rest[i + 1]; args["mpfb_live"] = True; i += 2
        else:
            i += 1

    if not args["mpfb_live"] and not object_explicitly_set:
        args["object"] = (
            "GEO-body_female_realistic" if args["gender"] == "female"
            else "GEO-body_male_realistic"
        )

    return args


def clean_scene():
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete()


def _find_mpfb_module_name():
    import addon_utils
    candidates = [
        "mpfb",
        "bl_ext.user_default.mpfb",
        "bl_ext.blender_org.mpfb",
        "bl_ext.system.mpfb",
    ]
    for name in candidates:
        try:
            addon_utils.enable(name, default_set=True, persistent=True)
        except Exception:
            pass
        try:
            importlib.import_module(name)
            importlib.import_module(f"{name}.services.humanservice")
            return name
        except Exception:
            continue
    sys.exit(1)


class _DummyOperator:
    def report(self, type_set, message):
        pass


def _remove_clothes_and_hair(mpfb_module, basemesh):
    SMALL_PART_VERTEX_THRESHOLD = 300

    for obj in list(bpy.data.objects):
        if obj.type == 'MESH' and obj != basemesh and len(obj.data.vertices) == 8 \
                and len(obj.data.polygons) == 6:
            bpy.data.objects.remove(obj, do_unlink=True)

    bpy.context.view_layer.objects.active = basemesh
    bpy.ops.object.select_all(action='DESELECT')
    basemesh.select_set(True)

    before_objs = set(o.name for o in bpy.data.objects)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.mesh.separate(type='LOOSE')
    bpy.ops.object.mode_set(mode='OBJECT')

    new_pieces = [o for o in bpy.data.objects if o.name not in before_objs and o.type == 'MESH']
    all_pieces = [basemesh] + new_pieces
    all_pieces.sort(key=lambda o: len(o.data.vertices), reverse=True)

    body_piece = all_pieces[0]
    to_keep = [body_piece]
    to_delete = []
    
    for p in all_pieces[1:]:
        vcount = len(p.data.vertices)
        is_default_cube = (vcount == 8 and len(p.data.polygons) == 6)
        if is_default_cube or vcount > SMALL_PART_VERTEX_THRESHOLD:
            to_delete.append(p)
        else:
            to_keep.append(p)

    for p in to_delete:
        bpy.data.objects.remove(p, do_unlink=True)

    bpy.ops.object.select_all(action='DESELECT')
    for p in to_keep:
        p.select_set(True)
    bpy.context.view_layer.objects.active = body_piece
    if len(to_keep) > 1:
        bpy.ops.object.join()

    for keyword in ["hair", "genital"]:
        matching_groups = [vg for vg in body_piece.vertex_groups if keyword in vg.name.lower()]
        if matching_groups:
            bpy.context.view_layer.objects.active = body_piece
            bpy.ops.object.mode_set(mode='EDIT')
            bpy.ops.mesh.select_all(action='DESELECT')
            bpy.ops.object.mode_set(mode='OBJECT')
            vert_indices = set()
            for vg in matching_groups:
                for v in body_piece.data.vertices:
                    for g in v.groups:
                        if g.group == vg.index and g.weight > 0.01:
                            vert_indices.add(v.index)
            for vi in vert_indices:
                body_piece.data.vertices[vi].select = True
            bpy.ops.object.mode_set(mode='EDIT')
            bpy.ops.mesh.delete(type='VERT')
            bpy.ops.object.mode_set(mode='OBJECT')

    return body_piece


def _configure_mpfb_asset_root(mpfb_module):
    root = os.environ.get("MPFB_ASSET_ROOT", os.path.join(os.path.dirname(os.path.abspath(__file__)), "mpfb-assets"))
    if not os.path.isdir(root):
        return False
    try:
        addon_prefs = bpy.context.preferences.addons[mpfb_module].preferences
        setattr(addon_prefs, "mh_user_data", root)
        return True
    except Exception:
        return False


def _fit_skin_to_human(mpfb_module, human, skin_rel_path):
    target_path = skin_rel_path
    if not target_path.endswith(".mhmat"):
        target_path += ".mhmat"
        
    possible_paths = [
        os.path.join(os.environ.get("MPFB_ASSET_ROOT", os.path.join(os.path.dirname(os.path.abspath(__file__)), "mpfb-assets")), "skins", os.path.splitext(os.path.basename(target_path))[0], target_path),
        os.path.join(os.environ.get("MPFB_ASSET_ROOT", os.path.join(os.path.dirname(os.path.abspath(__file__)), "mpfb-assets")), "skins", target_path),
        os.path.join(os.environ.get("MPFB_ASSET_ROOT", os.path.join(os.path.dirname(os.path.abspath(__file__)), "mpfb-assets")), target_path),
        target_path if os.path.isabs(target_path) else None
    ]
    
    skin_path = None
    for p in possible_paths:
        if p and os.path.isfile(p):
            skin_path = p
            break
            
    if not skin_path:
        try:
            AssetService = importlib.import_module(f"{mpfb_module}.services.assetservice").AssetService
            skin_path = AssetService.find_asset_absolute_path(target_path, "skins")
            if not skin_path:
                skin_path = AssetService.find_asset_absolute_path(target_path, "")
        except Exception:
            pass

    if not skin_path or not os.path.isfile(skin_path):
        print(f"[WARNING] Skin bestand niet gevonden op schijf: {skin_rel_path}")
        return

    try:
        MaterialService = importlib.import_module(f"{mpfb_module}.services.materialservice").MaterialService
        mat_name = os.path.splitext(os.path.basename(skin_path))[0]
        
        blender_material = MaterialService.create_v2_skin_material(mat_name, human, mhmat_file=skin_path)
        
        if blender_material:
            human.data.materials.clear()
            human.data.materials.append(blender_material)
            for i in range(len(human.material_slots)):
                human.material_slots[i].material = blender_material
                
        bpy.context.view_layer.update()
        print(f"[INFO] MPFB skin materiaal succesvol geforceerd toegewezen aan mesh: {skin_path}")
    except Exception as e:
        print(f"[WARNING] Fout bij toepassen van skin {skin_rel_path}: {e}")


def _bake_macro_shape_keys(basemesh):
    """Bake macro ($md-*) shape keys into the basis mesh and remove them.

    Root cause of the clothing-fit bug: MPFB stores the macro-shaped body
    as shape-key values on top of the neutral basis. The glTF exporter
    writes basis positions + morph weights, clothing fitting uses a
    from-mix shape, and Blender's evaluated mesh applies the keys again --
    three different bodies. Baking makes basis == fitted == exported.
    Viseme keys (value 0, injected later) are preserved.
    """
    if not basemesh.data.shape_keys:
        return
    kb = basemesh.data.shape_keys.key_blocks
    macro = [k for k in kb if k.name.startswith("$md")]
    if not macro:
        return
    tmp = basemesh.shape_key_add(name="__macro_bake__", from_mix=True)
    baked = [p.co.copy() for p in tmp.data]
    for v, co in zip(basemesh.data.vertices, baked):
        v.co = co
    if "Basis" in kb:
        for p, co in zip(kb["Basis"].data, baked):
            p.co = co
    for k in list(basemesh.data.shape_keys.key_blocks):
        if k.name.startswith("$md") or k.name == "__macro_bake__":
            basemesh.shape_key_remove(k)
    basemesh.data.update()
    print(f"[INFO] Baked {len(macro)} macro shape keys into basis; "
          f"height now {max(v.co.z for v in basemesh.data.vertices):.3f} m")


def _adjust_face_geometry(basemesh, gender_value):
    """Modest basis-geometry corrections before morph injection, so the
    viseme/blink shape keys (copied from the basis) stay consistent.

    Female nose (Dirk: Puja's nose looked like a pig's nose): the MPFB
    female basemesh tip is narrow, pointed and upturned with flared
    nostril rims, while Puja's real nose is broader, rounder and
    flatter, nostrils small shadows under the tip. Lower the tip a
    few mm, push it back slightly, widen the lobule and pull the
    nostril rims in/down.
    Male lower lid (Dirk heavy-lidded): lower the lower-lid margin a
    few mm under the iris so more eyeball shows, without moving the
    eyeball itself (shifting it forward bulged).
    Env: MPFB_NOSE_WARP=0/1, MPFB_LID_OPEN=0/1 override the
    gender-based defaults. Helper verts (index >= 14000) untouched.

    Likeness warp (ninth pass, MPFB_LIKENESS_WARP=0 disables): driven
    by MediaPipe landmarks on the frontal renders vs the photos
    (IOD=1). Female: silhouette/jaw/ears 10-20% too wide relative to
    eye spacing, cheeks hollow, chin long/pointed, mouth wide, eyes
    staring. Male: jaw/chin/beard too small and short, nose long and
    narrow, mouth narrow/thin-lipped, eye opening 47% too tall.
    Gaussian falloffs only, a few mm each; see CHANGELOG ninth pass.
    """
    import numpy as np
    nose_warp = os.environ.get("MPFB_NOSE_WARP",
                               "1" if gender_value < 0.5 else "0") == "1"
    lid_open = os.environ.get("MPFB_LID_OPEN",
                              "1" if gender_value >= 0.5 else "0") == "1"
    likeness = os.environ.get("MPFB_LIKENESS_WARP", "1") == "1"
    if not (nose_warp or lid_open or likeness):
        return
    mesh = basemesh.data
    n = len(mesh.vertices)
    co = np.empty((n, 3), np.float64)
    mesh.vertices.foreach_get("co", co.ravel())
    z_top = co[:, 2].max()
    cand = np.where((np.abs(co[:, 0]) < 0.01)
                    & (co[:, 2] > z_top - 0.20) & (co[:, 2] < z_top - 0.08)
                    & (np.arange(n) < 14000))[0]
    if not len(cand):
        return
    tip = cand[np.argmin(co[cand, 1])]
    tip_y, tip_z = co[tip, 1], co[tip, 2]
    skin = np.arange(n) < 14000
    moved = np.zeros(n, bool)
    if nose_warp:
        # gaussian falloff around the tip/alar region, front verts only
        w = (np.exp(-(co[:, 0] / 0.032) ** 2)
             * np.exp(-((co[:, 2] - (tip_z - 0.012)) / 0.034) ** 2)
             * np.clip((tip_y + 0.045 - co[:, 1]) / 0.03, 0, 1))
        w = np.where(skin, w, 0.0)
        co[:, 2] -= 0.0080 * w                    # tip down (less upturned)
        co[:, 1] += 0.0070 * w                    # tip back (flatter)
        lobule = w * np.clip((np.abs(co[:, 0]) - 0.006) / 0.012, 0, 1)
        co[:, 0] += np.sign(co[:, 0]) * 0.0055 * lobule   # broader lobule
        # Tenth pass (Dirk: nose, especially under it, still wrong):
        # zoom comparison showed nostril openings facing the camera as
        # tall dark holes, a narrow pointed columella hanging below a
        # pinched alar base; the photo base is flat and wide with the
        # nostrils as horizontal slit shadows. The old "rims in" move
        # made the base narrower (nose width measured -10%). Now:
        # alar wings OUT, underside tucked back so the openings
        # foreshorten, columella back+up level with the alar base.
        rim = w * np.clip((tip_z - 0.004 - co[:, 2]) / 0.012, 0, 1) \
            * np.clip((np.abs(co[:, 0]) - 0.008) / 0.010, 0, 1)
        co[:, 0] += np.sign(co[:, 0]) * 0.0042 * rim      # alar base wider (11th pass: still -4%)
        co[:, 2] -= 0.0025 * rim                          # ... and down
        co[:, 1] += 0.0020 * rim                          # underside back (11th: 6mm made a shelf step)
        col = w * np.exp(-(co[:, 0] / 0.008) ** 2) \
            * np.clip((tip_z - 0.006 - co[:, 2]) / 0.010, 0, 1)
        co[:, 1] += 0.0060 * col                  # columella tucked back (11th: 15mm made notch/shelf)
        co[:, 2] += 0.0045 * col                  # ... up, level with base
        # widen the columella itself (photo: short and wide, not a
        # narrow central spike)
        colw = w * np.clip((np.abs(co[:, 0]) - 0.002) / 0.006, 0, 1) \
            * np.exp(-(co[:, 0] / 0.011) ** 2) \
            * np.clip((tip_z - 0.004 - co[:, 2]) / 0.010, 0, 1)
        co[:, 0] += np.sign(co[:, 0]) * 0.0028 * colw

        # Eleventh pass (Dirk: better, not good enough): surgical
        # sculpt of the underside beyond gaussian warps. Zoom showed
        # a central columella notch, philtrum crease shading, deep
        # alar grooves and a non-flat base. (a) Laplacian smoothing
        # of underside+philtrum verts removes notch/crease topology
        # shading; (b) underside verts pulled toward a flat base
        # plane so nostril openings foreshorten to slits; (c) alar
        # groove verts pushed forward to fill the groove depth.
        if os.environ.get("MPFB_NOSE_SCULPT", "1") == "1":
            ax = np.abs(co[:, 0])
            front_w = np.clip((tip_y + 0.055 - co[:, 1]) / 0.03, 0, 1)
            # (c) fill alar grooves
            gw = (np.exp(-((ax - 0.030) / 0.010) ** 2)
                  * np.exp(-((co[:, 2] - (tip_z - 0.022)) / 0.030) ** 2)
                  * front_w)
            gw = np.where(skin, gw, 0.0)
            co[:, 1] -= 0.0060 * gw          # groove floor forward
            co[:, 0] += np.sign(co[:, 0]) * 0.0012 * gw
            # philtrum band forward so base->lip transition has no step
            pw_ = (np.exp(-(ax / 0.020) ** 2)
                   * np.exp(-((co[:, 2] - (tip_z - 0.026)) / 0.010) ** 2)
                   * front_w)
            pw_ = np.where(skin, pw_, 0.0)
            co[:, 1] -= 0.0045 * pw_
            # (b) flatten underside to base plane, columella included
            base_z = tip_z - 0.019
            uw = (np.exp(-(ax / 0.024) ** 2)
                  * np.exp(-((co[:, 2] - base_z) / 0.009) ** 2)
                  * front_w)
            uw = np.where(skin, uw, 0.0)
            co[:, 2] += (base_z - co[:, 2]) * 0.32 * uw
            co[:, 1] += 0.0010 * uw          # openings back/foreshorten
            # (a) Laplacian smoothing, underside + philtrum band
            sw_ = (np.exp(-(ax / 0.036) ** 2)
                   * np.exp(-((co[:, 2] - (tip_z - 0.016)) / 0.016) ** 2)
                   * front_w)
            sw_ = np.where(skin, sw_, 0.0)
            nbrs = {}
            for e in mesh.edges:
                a_, b_ = e.vertices
                if a_ < 14000 and b_ < 14000:
                    nbrs.setdefault(a_, []).append(b_)
                    nbrs.setdefault(b_, []).append(a_)
            sel = np.where(sw_ > 0.03)[0]
            for _ in range(14):
                delta = np.zeros_like(co)
                for i in sel:
                    nb = nbrs.get(int(i))
                    if nb:
                        delta[i] = co[nb].mean(axis=0) - co[i]
                co[sel] += delta[sel] * (0.45 * sw_[sel])[:, None]
            moved |= sw_ > 0.03
            print(f"[INFO] Nose underside sculpt: {len(sel)} verts smoothed, "
                  f"base plane z={base_z:.3f}")
        # Fifteenth pass (Dirk: nose still ~2x too wide visually,
        # despite alar landmark width measuring ~0% vs photo): the
        # widened lobule/alar base + groove-fill + cheek-forward
        # warps built a broad raised plateau (verts within 15 mm of
        # tip depth span ~79 mm; photo alar width is ~41 mm), so the
        # nose's visual mass/shadow band reads twice as wide.
        # Compress the nose band horizontally toward the centreline
        # and push its outer flanks back, restoring a compact nose
        # prominence with the groove shadow close in. NOSE_NARROW
        # is the peak x-compression fraction (0 disables).
        # Sixteenth pass: diagnostic clay/texture sheets separated
        # model from texture; Dirk confirmed the texture is good
        # (NOSE_TEXTURE_WIDEN=1.2 unchanged) but the MODEL nose is
        # too narrow. Tested NOSE_NARROW 0.15/0.10/0 in clay +
        # combined zooms: 0 (compression removed, alar/lobule width
        # restored) reads closest to the photo, so it is the new
        # default. Painted-nostril registration is measured from the
        # geometry at projection time, so it follows the widened
        # openings automatically; texture settings untouched.
        _nn = float(os.environ.get("NOSE_NARROW", "0"))
        if _nn > 0:
            axn = np.abs(co[:, 0])
            nw_ = (np.exp(-((co[:, 2] - (tip_z - 0.004)) / 0.034) ** 2)
                   * np.clip((tip_y + 0.052 - co[:, 1]) / 0.030, 0, 1)
                   * np.exp(-(axn / 0.052) ** 2))
            nw_ = np.where(skin, nw_, 0.0)
            co[:, 0] *= (1.0 - _nn * nw_)
            # outer flanks back so prominence narrows, groove forms
            flank = (np.exp(-((axn - 0.034) / 0.015) ** 2)
                     * np.exp(-((co[:, 2] - (tip_z - 0.010)) / 0.032) ** 2)
                     * np.clip((tip_y + 0.052 - co[:, 1]) / 0.030, 0, 1))
            flank = np.where(skin, flank, 0.0)
            co[:, 1] += 0.010 * (_nn / 0.40) * flank
            moved |= nw_ > 0.02
            print(f"[INFO] Nose narrow pass: NOSE_NARROW={_nn}, "
                  f"{int((nw_ > 0.02).sum())} verts compressed")
        moved |= w > 0.02
        print(f"[INFO] Nose geometry warp: tip z={tip_z:.3f} y={tip_y:.3f}, "
              f"{int(moved.sum())} verts adjusted")
    if lid_open:
        eye_z = tip_z + 0.041   # eyeball centre ~41 mm above tip (measured)
        w = (np.exp(-((np.abs(co[:, 0]) - 0.032) / 0.015) ** 2)
             * np.exp(-((co[:, 2] - (eye_z - 0.009)) / 0.0075) ** 2)
             * np.clip((-0.095 - co[:, 1]) / 0.02, 0, 1))
        w = np.where(skin, w, 0.0)
        # 2.0 mm (eighth pass) overshot: render eye height measured
        # +47% vs photo, with a big inpainted under-eye patch.
        co[:, 2] -= 0.0000 * w                    # lower lid margin down
        co[:, 1] += 0.0012 * w                    # tuck slightly back
        moved |= w > 0.02
        print(f"[INFO] Lower-lid opening: eye_z~{eye_z:.3f}, "
              f"{int((w > 0.02).sum())} verts adjusted")
    if likeness:
        female = gender_value < 0.5
        front_c = co[(np.abs(co[:, 0]) < 0.02) & (co[:, 1] < -0.10)
                     & (co[:, 2] > z_top - 0.30) & skin[:len(co)]]
        chin_z = float(front_c[:, 2].min()) if len(front_c) else z_top - 0.21
        head_h = max(z_top - chin_z, 0.15)
        nz = (co[:, 2] - chin_z) / head_h
        ax = np.abs(co[:, 0]); sgn = np.sign(co[:, 0])
        eye_z = tip_z + 0.041
        mouth_z = chin_z + 0.20 * head_h
        def G(c, s):
            return np.exp(-((nz - c) / s) ** 2)
        def GX(c, s):
            return np.exp(-((ax - c) / s) ** 2)
        front = np.clip((-0.055 - co[:, 1]) / 0.05, 0, 1)
        head = np.where(skin & (nz > -0.15) & (nz < 1.05), 1.0, 0.0)
        # fuller cheeks forward (both faces read hollow/flat; the
        # silhouette itself is already wide enough for the female)
        w = head * front * G(0.36, 0.15) * GX(0.045, 0.030)
        co[:, 1] -= (0.0070 if female else 0.0060) * w
        # jaw silhouette: female in (jaw width +20% vs photo), male
        # out (jaw width -7%, beard covers a broader jaw in photo)
        w = head * G(0.16, 0.15) * np.clip((ax - 0.035) / 0.030, 0, 1)
        co[:, 0] += sgn * (-0.0065 if female else 0.0040) * w
        # temples/forehead sides: female in a little (+10% wide)
        w = head * G(0.72, 0.16) * np.clip((ax - 0.045) / 0.025, 0, 1)
        co[:, 0] += sgn * (-0.0025 if female else 0.0010) * w
        # ears tucked in (photo ears sit close / are hair-covered;
        # render ears stick out and widen the silhouette)
        w = head * G(0.47, 0.13) * np.clip((ax - 0.062) / 0.015, 0, 1)
        co[:, 0] -= sgn * (0.0060 if female else 0.0040) * w
        # chin: female shorter/rounder (iris-chin +5%, pointed),
        # male longer/broader (iris-chin -6% under the beard)
        w = head * front * G(0.02, 0.09) * np.exp(-(ax / 0.038) ** 2)
        co[:, 2] += (0.0020 if female else -0.0050) * w
        co[:, 1] -= (0.0020 if female else 0.0010) * w
        w = head * G(0.05, 0.10) * np.clip((ax - 0.020) / 0.025, 0, 1)
        co[:, 0] += sgn * (0.0010 if female else 0.0035) * w
        # eye sockets: female slightly outward (eye spacing narrow
        # relative to face width; eyeballs shift to match in
        # add_eyeballs), outer corners in, upper lid down a touch
        # so the iris is covered at the top like the photos
        w = head * front * np.exp(-((co[:, 2] - eye_z) / 0.028) ** 2) \
            * GX(0.034, 0.022)
        co[:, 0] += sgn * (0.0020 if female else 0.0005) * w
        w = head * front * np.exp(-((co[:, 2] - eye_z) / 0.012) ** 2) \
            * GX(0.050, 0.010)
        co[:, 0] -= sgn * 0.0025 * w              # outer canthus in
        w = head * front * np.exp(-((co[:, 2] - (eye_z + 0.009)) / 0.007) ** 2) \
            * GX(0.032, 0.017)
        co[:, 2] -= (0.0018 if female else 0.0022) * w   # upper lid down
        # lower-lid crescent (Dirk: Puja appears to have 4 eyes --
        # a vague painted/geometry eye under each eyeball): fill
        # the under-eye fold forward and/or raise the lower-lid
        # margin so no second eye-shaped crescent reads below the
        # eyeball. Env-tuned, default off.
        _uef = float(os.environ.get(
            "MPFB_FEMALE_UNDER_EYE_FORWARD_MM", "0")) / 1000.0
        _ueu = float(os.environ.get(
            "MPFB_FEMALE_LOWER_LID_UP_MM", "0")) / 1000.0
        if female and (_uef or _ueu):
            w = head * front * np.exp(
                -((co[:, 2] - (eye_z - 0.012)) / 0.008) ** 2) \
                * GX(0.032, 0.017)
            co[:, 1] -= _uef * w
            co[:, 2] += _ueu * w
        # mouth: female corners in + lips flatter (width +12%,
        # lip height +23%). Male corners-out + fuller-lips-forward
        # was tuned on Dirk alone (width -7%, lip height -24% under
        # a full beard) and badly overshot on the friend test photo
        # (thin lips, light moustache: rendered lip height +109%,
        # width +20%, upper lip a dark dome pulled up in the
        # centre, moustache merged into it). Mouth exaggeration is
        # pipeline-wide, so both genders now get corners-in,
        # lips-back and the upper-lip flattening below; the male
        # amounts are stronger. MPFB_MOUTH_FLATTEN scales it.
        _mf_flat = float(os.environ.get("MPFB_MOUTH_FLATTEN", "1"))
        w = head * front * np.exp(-((co[:, 2] - mouth_z) / 0.014) ** 2) \
            * GX(0.026, 0.011)
        co[:, 0] += sgn * (-0.0020 if female else -0.0015) * w
        w = head * front * np.exp(-((co[:, 2] - mouth_z) / 0.020) ** 2) \
            * np.exp(-(ax / 0.024) ** 2)
        co[:, 1] += (0.0015 if female else 0.0010) * _mf_flat * w
        # upper lip less extreme: push the upper-lip band back so
        # it protrudes less than the lower lip, and lower/flatten
        # the centre peak (Cupid's bow) -- Dirk on Puja: centre
        # pulled up too high, colour fine; same dome on both men.
        # Twenty-fifth pass (Dirk, GLB viewer profile screenshots):
        # that backward push (plus the generic mouth band above)
        # recessed the upper lip 6+ mm behind the lower lip in
        # profile on both men, flattening the philtrum. The frontal
        # dome is now controlled by the lipring anchors, so the
        # geometry push is mostly removed and the upper-lip band
        # is brought forward to a natural projection (upper lip
        # slightly ahead of lower). Env: MPFB_UPPER_LIP_BACK_MM /
        # MPFB_UPPER_LIP_FORWARD_MM override the gender defaults.
        _ul_back = float(os.environ.get(
            "MPFB_UPPER_LIP_BACK_MM",
            "0" if female else "0.5")) / 1000.0
        # Twenty-seventh pass (Dirk): upper lip still slightly
        # too far back and the philtrum-to-lip profile reads
        # straight/flat; it may run a little rounded instead.
        # A touch more forward, with a wider vertical falloff
        # centred a little higher so the forward displacement
        # curves gently from philtrum into the lip instead of
        # forming a straight shelf. Frontal mouth unchanged
        # (lipring anchors control the frontal shape).
        _ul_fwd = float(os.environ.get(
            "MPFB_UPPER_LIP_FORWARD_MM",
            "2.5" if female else "4.5")) / 1000.0
        w = head * front \
            * np.exp(-((co[:, 2] - (mouth_z + 0.010)) / 0.012) ** 2) \
            * np.exp(-(ax / 0.022) ** 2)
        co[:, 1] += (_ul_back - _ul_fwd) * _mf_flat * w
        print(f"[INFO] Upper lip profile: back={_ul_back*1000:.1f}mm "
              f"forward={_ul_fwd*1000:.1f}mm female={female}")
        w = head * front \
            * np.exp(-((co[:, 2] - (mouth_z + 0.010)) / 0.007) ** 2) \
            * np.exp(-(ax / 0.012 if female else ax / 0.014) ** 2)
        co[:, 2] -= (0.0022 if female else 0.0030) * _mf_flat * w
        # mouth-line centre peak: the basemesh mouth crease rises
        # to a ^ peak in the centre while all three photos have a
        # near-flat mouth line; lower the crease centre a little.
        w = head * front \
            * np.exp(-((co[:, 2] - mouth_z) / 0.005) ** 2) \
            * np.exp(-(ax / 0.015) ** 2)
        co[:, 2] -= (0.0010 if female else 0.0018) * _mf_flat * w
        # lower-lip volume: rendered lower lip bulges taller than
        # the photos (friend lower-lip height +85% after the anchor
        # fix); push the lower-lip band back.
        w = head * front \
            * np.exp(-((co[:, 2] - (mouth_z - 0.010)) / 0.008) ** 2) \
            * np.exp(-(ax / 0.020) ** 2)
        co[:, 1] += (0.0010 if female else 0.0020) * _mf_flat * w
        if not female:
            # male nose: shorter (iris-subnasale +14%), wings wider
            # (nose width -5%)
            w = head * front * np.exp(-((co[:, 2] - (tip_z - 0.010)) / 0.030) ** 2) \
                * np.exp(-(ax / 0.030) ** 2)
            co[:, 2] += 0.0050 * w
            co[:, 1] += 0.0020 * w
            w = w * np.clip((ax - 0.010) / 0.012, 0, 1)
            co[:, 0] += sgn * 0.0038 * w
            # tenth pass: Dirk zoom showed the same class of problem
            # -- nostril openings exposed above the moustache with a
            # smeared skin gap. Tuck the underside/columella back so
            # the openings foreshorten and the moustache meets the
            # nose base.
            under = head * front * np.exp(
                -((co[:, 2] - (tip_z - 0.016)) / 0.016) ** 2) \
                * np.exp(-(ax / 0.026) ** 2)
            co[:, 1] += 0.0040 * under
            col = head * front * np.exp(-(ax / 0.009) ** 2) \
                * np.clip((tip_z - 0.008 - co[:, 2]) / 0.012, 0, 1) \
                * np.clip((co[:, 2] - (tip_z - 0.045)) / 0.015, 0, 1)
            co[:, 1] += 0.0090 * col
            co[:, 2] += 0.0030 * col
            rim_m = head * front * np.exp(
                -((ax - 0.016) / 0.009) ** 2) * np.exp(
                -((co[:, 2] - (tip_z - 0.018)) / 0.011) ** 2)
            co[:, 1] += 0.0080 * rim_m     # nostril rims back
            co[:, 2] -= 0.0015 * rim_m
            # Nineteenth pass (Dirk on friend: mouth good, nose a
            # bit too small in the model, texture good). Diagnosis:
            # rendered nose WIDTH already measures +2% (wings) /
            # +4% (alar) vs the friend photo, so the texture span
            # is not too small; the geometry reads small because
            # the male warp above pushes tip/underside/columella/
            # rims 2-8 mm back, flattening the prominence, and the
            # lobule is narrow. Dirk's own nose width measures
            # -6/-7%, so a modest male-only geometry enlargement
            # is a correct general default, not friend-specific:
            # lobule/alar a little wider and the tip/lobule a
            # little forward. Texture settings untouched; painted
            # nostril registration is measured from the geometry
            # at projection time, so it follows. Mouth untouched
            # (falloff ends well above the lip band).
            _mnw = float(os.environ.get("MPFB_MALE_NOSE_WIDEN_MM", "2.0"))
            _mnf = float(os.environ.get("MPFB_MALE_NOSE_FORWARD_MM", "3.0"))
            if _mnw or _mnf:
                nwgt = head * front * np.exp(
                    -((co[:, 2] - (tip_z - 0.008)) / 0.026) ** 2) \
                    * np.exp(-(ax / 0.034) ** 2)
                lob = nwgt * np.clip((ax - 0.005) / 0.010, 0, 1)
                co[:, 0] += sgn * (_mnw / 1000.0) * lob
                co[:, 1] -= (_mnf / 1000.0) * nwgt
                print(f"[INFO] Male nose enlarge: widen={_mnw}mm "
                      f"forward={_mnf}mm")
            # Twenty-first pass (Dirk annotated friend nose zoom
            # with 4 red lines): the inner pair follows the
            # texture philtrum/alar-groove edge at |x|~10 mm
            # (matching the photo groove), while the outer pair
            # follows the MODEL groove/shadow edge at |x|~18.5 mm
            # descending from the wing. The model groove stays
            # far too lateral below the nostril instead of
            # curving in like the photo, giving a double contour.
            # Fill the male alar-groove floor forward in the band
            # below the nostrils (mouth untouched: falloff ends
            # above the lip band) so the outer model shadow edge
            # disappears onto the texture edge. Texture settings
            # unchanged.
            _agf = float(os.environ.get(
                "MPFB_MALE_ALAR_GROOVE_FILL_MM", "0"))
            if _agf:
                gw = head * front * np.exp(
                    -((ax - 0.020) / 0.008) ** 2) * np.exp(
                    -((co[:, 2] - (tip_z - 0.030)) / 0.018) ** 2)
                co[:, 1] -= (_agf / 1000.0) * gw
                print(f"[INFO] Male alar groove fill: {_agf}mm")
        moved |= head > 0
        print(f"[INFO] Likeness geometry warp: chin_z={chin_z:.3f} "
              f"head_h={head_h:.3f} female={female}")
    mesh.vertices.foreach_set("co", co.ravel())
    if mesh.shape_keys and "Basis" in mesh.shape_keys.key_blocks:
        mesh.shape_keys.key_blocks["Basis"].data.foreach_set("co", co.ravel())
    mesh.update()


def _add_nostril_cavities(basemesh, gender_value):
    """Twenty-fifth pass: real nostril pit geometry.

    Dirk: the persistent nose problem remains ("Wat nu? Het lukt
    niet?"). Every previous pass painted nostril slits onto the
    MPFB nose underside, which is a shallow folded surface with
    no real nostril cavity, so frontal shading there never reads
    as an opening and each paint/shading hack created a new
    double contour. This pass sculpts actual pits into the
    underside: verts inside a horizontal ellipse at each measured
    nostril opening are displaced inward (up + back, the cavity
    axis) with a smooth cosine falloff, plus a slight rim raise
    around the ellipse so the opening has a lip. Frontal shading
    then comes from geometry (interior normals tilt away from
    the light) instead of paint alone; the existing painted slit
    darkens the pit interior.

    Topology is unchanged (displacement only), so vertex indices,
    UVs, skin weights and the index-based viseme/blink targets
    injected afterwards stay valid; morphs are copied from the
    displaced basis. Underside vertex spacing measures ~1.8 mm,
    so a ~13x8 mm pit has ~7x4 verts -- enough for a smooth scoop
    with smooth normals, no local subdivision needed (which would
    risk morph-target indices and vertex-group interpolation).

    Env: MPFB_NOSTRIL_CAVITY_MM (depth, 0 disables),
    MPFB_NOSTRIL_CAVITY_RX_MM / _RZ_MM (ellipse radii),
    MPFB_NOSTRIL_RIM_MM (rim raise). Helper verts untouched.
    """
    import numpy as np
    depth = float(os.environ.get("MPFB_NOSTRIL_CAVITY_MM", "5.0")) / 1000.0
    if depth <= 0:
        return
    rx = float(os.environ.get("MPFB_NOSTRIL_CAVITY_RX_MM", "6.5")) / 1000.0
    rz = float(os.environ.get("MPFB_NOSTRIL_CAVITY_RZ_MM", "4.0")) / 1000.0
    rim_h = float(os.environ.get("MPFB_NOSTRIL_RIM_MM", "0.7")) / 1000.0
    mesh = basemesh.data
    mesh.calc_loop_triangles()
    n = len(mesh.vertices)
    co = np.empty((n, 3), np.float64)
    mesh.vertices.foreach_get("co", co.ravel())
    normals = np.array([tuple(v.normal) for v in mesh.vertices], float)
    skin = np.arange(n) < 14000
    z_top = co[:, 2].max()
    cand = np.where((np.abs(co[:, 0]) < 0.01)
                    & (co[:, 2] > z_top - 0.20) & (co[:, 2] < z_top - 0.08)
                    & skin)[0]
    if not len(cand):
        return
    tip = cand[np.argmin(co[cand, 1])]
    tip_y, tip_z = co[tip, 1], co[tip, 2]
    # measured nostril opening centre, same rim definition the
    # texture registration uses (down-facing front underside band)
    rim = (normals[:, 2] < -0.35) & (np.abs(co[:, 0]) > 0.004) \
        & (np.abs(co[:, 0]) < 0.026) \
        & (co[:, 2] < tip_z - 0.003) & (co[:, 2] > tip_z - 0.016) \
        & (co[:, 1] < tip_y + 0.012) & skin
    if rim.sum() < 20:
        print("[WARNING] Nostril cavity: rim not found, skipped")
        return
    cx = float(np.mean(np.abs(co[rim, 0])))
    cz = float(np.mean(co[rim, 2]))
    # candidate verts: front underside only (not the inner fold
    # back wall, not the philtrum/lip below, not the lobule front
    # above the opening)
    cand_mask = skin & (np.abs(co[:, 0]) > 0.002) \
        & (np.abs(co[:, 0]) < cx + rx + 0.006) \
        & (co[:, 2] > cz - rz - 0.006) & (co[:, 2] < cz + rz + 0.006) \
        & (co[:, 1] < tip_y + 0.020) & (normals[:, 2] < 0.25)
    r2 = ((np.abs(co[:, 0]) - cx) / rx) ** 2 + ((co[:, 2] - cz) / rz) ** 2
    r = np.sqrt(r2)
    # smooth pit profile: 1 at centre -> 0 at ellipse edge
    w = np.where(r < 1.0, 0.5 * (1.0 + np.cos(np.pi * r)), 0.0) ** 1.3
    w = np.where(cand_mask, w, 0.0)
    # rim lip: slight raise (down + forward) in a ring just
    # outside the ellipse, so the opening reads as an opening
    wr = np.exp(-((r - 1.18) / 0.28) ** 2)
    wr = np.where(cand_mask, wr, 0.0)
    # cavity axis: up and back into the nose
    axis = np.array([0.0, 0.55, 0.835])
    co += (depth * w)[:, None] * axis[None, :]
    co -= (rim_h * wr)[:, None] * axis[None, :]
    mesh.vertices.foreach_set("co", co.ravel())
    if mesh.shape_keys and "Basis" in mesh.shape_keys.key_blocks:
        mesh.shape_keys.key_blocks["Basis"].data.foreach_set(
            "co", co.ravel())
    mesh.update()
    print(f"[INFO] Nostril cavities: centre x=+/-{cx*1000:.1f}mm "
          f"z={cz:.4f} ({(cz-tip_z)*1000:.1f}mm vs tip), "
          f"depth={depth*1000:.1f}mm rx={rx*1000:.1f} rz={rz*1000:.1f} "
          f"rim={rim_h*1000:.1f}mm, {int((w > 0.02).sum())} pit verts, "
          f"max disp {depth*1000:.1f}mm")


def _remove_helpers_keep_eyes(mpfb_module, basemesh):
    """Remove MPFB helper geometry via MPFB's own export bake (mask
    modifier), preserving shape keys. Replaces the old loose-parts
    deletion, which deleted eyeballs/teeth (>300 verts) and renumbered
    vertices before viseme injection."""
    try:
        ExportService = importlib.import_module(
            f"{mpfb_module}.services.exportservice").ExportService
        ExportService.bake_modifiers_remove_helpers(
            basemesh, bake_masks=True, bake_subdiv=False, remove_helpers=True)
        print(f"[INFO] Helpers removed via ExportService; verts={len(basemesh.data.vertices)}")
        return basemesh
    except Exception as e:
        print(f"[WARNING] ExportService helper bake failed ({e}); keeping full basemesh")
        return basemesh


def _transfer_skin_weights(source, target):
    """Copy vertex groups/weights from body to clothing by nearest vertex,
    and bind target to the same armature. Without this the exported
    clothing GLB has no skeleton and cannot follow the avatar."""
    from mathutils import kdtree
    kd = kdtree.KDTree(len(source.data.vertices))
    for i, v in enumerate(source.data.vertices):
        kd.insert(source.matrix_world @ v.co, i)
    kd.balance()
    for vg in source.vertex_groups:
        if vg.name not in target.vertex_groups:
            target.vertex_groups.new(name=vg.name)
    # clear existing assignments
    for vg in target.vertex_groups:
        vg.remove(range(len(target.data.vertices)))
    for v in target.data.vertices:
        _, idx, _ = kd.find(target.matrix_world @ v.co)
        for g in source.data.vertices[idx].groups:
            name = source.vertex_groups[g.group].name
            target.vertex_groups[name].add([v.index], g.weight, 'REPLACE')
    armature = None
    for mod in source.modifiers:
        if mod.type == 'ARMATURE' and mod.object:
            armature = mod.object
    if armature is not None:
        for mod in list(target.modifiers):
            if mod.type == 'ARMATURE':
                target.modifiers.remove(mod)
        mod = target.modifiers.new(name="Armature", type='ARMATURE')
        mod.object = armature
        target.parent = armature
    print(f"[INFO] Transferred skin weights to {target.name} "
          f"({len(target.vertex_groups)} groups, armature={armature.name if armature else None})")
    return armature


def generate_mpfb_human(gender_value, age, weight, standard_rig="cmu_mb", remove_hair_genitals=True, custom_skin=None, eye_material=None):
    mpfb_module = _find_mpfb_module_name()
    _configure_mpfb_asset_root(mpfb_module)
    
    try:
        addon_prefs = bpy.context.preferences.addons[mpfb_module].preferences
        import glob
        matches = glob.glob("/root/.config/blender/*/extensions/user_default/mpfb")
        if not matches:
            matches = glob.glob("/root/.config/blender/*/scripts/addons/mpfb")
        if matches:
            setattr(addon_prefs, "mh_user_data", matches[0])
    except Exception as pref_err:
        print(f"[WARNING] Could not set mh_user_data programmatically: {pref_err}")

    HumanService = importlib.import_module(f"{mpfb_module}.services.humanservice").HumanService

    basemesh = HumanService.create_human()
    try:
        HumanObjectProperties = importlib.import_module(
            f"{mpfb_module}.entities.objectproperties").HumanObjectProperties
    except ModuleNotFoundError:
        HumanObjectProperties = importlib.import_module(
            f"{mpfb_module}.services.humanobjectproperties").HumanObjectProperties

    for key, value in {"gender": gender_value, "age": age, "weight": weight}.items():
        try:
            HumanObjectProperties.set_value(key, value, entity_reference=basemesh)
        except Exception:
            pass

    TargetService = importlib.import_module(f"{mpfb_module}.services.targetservice").TargetService
    TargetService.reapply_macro_details(basemesh)
    _bake_macro_shape_keys(basemesh)
    _adjust_face_geometry(basemesh, gender_value)
    _add_nostril_cavities(basemesh, gender_value)

    dummy_op = _DummyOperator()
    for rig_option in [standard_rig, "default", "default_no_toes", "game_engine"]:
        try:
            HumanService.add_builtin_rig(basemesh, rig_option, import_weights=True, operator=dummy_op)
            break
        except Exception:
            continue

    if not basemesh.data.shape_keys:
        basemesh.shape_key_add(name="Basis", from_mix=False)

    # --- Direct Path Viseme + Blink Shape Key Injection ---
    # MakeHuman .target deltas are in decimetres, MH axes (x, y-up,
    # z-front). MPFB's TargetService converts to Blender metres as
    # (dx, -dz, dy) * scale_factor (0.1 here). The old injection added
    # the raw MH values to Blender axes, so every morph delta was 10x
    # too large and axis-swapped (viseme_aa moved the jaw 0.17 m);
    # morphs were present in the GLB but unusable when applied.
    VISEME_NAMES = [
        'viseme_sil', 'viseme_PP', 'viseme_FF', 'viseme_TH', 'viseme_DD',
        'viseme_kk', 'viseme_CH', 'viseme_SS', 'viseme_nn', 'viseme_RR',
        'viseme_aa', 'viseme_E', 'viseme_I', 'viseme_O', 'viseme_U'
    ]
    BLINK_NAMES = ['eyeBlinkLeft', 'eyeBlinkRight']
    TARGET_SCALE = 0.1  # MH decimetres -> Blender metres

    asset_root = Path(os.environ.get("MPFB_ASSET_ROOT", os.path.join(os.path.dirname(os.path.abspath(__file__)), "mpfb-assets")))
    target_dirs = [asset_root / "targets" / "visemes",
                   asset_root / "targets" / "targets" / "faceunits",
                   asset_root / "targets"]

    loaded = {}
    for v_name in VISEME_NAMES + BLINK_NAMES:
        target_path = None
        for target_dir in target_dirs:
            for target_filename in [f"{v_name}.target", f"{v_name.lower()}.target",
                                    f"{v_name}.target.gz", f"{v_name.lower()}.target.gz"]:
                cand = target_dir / target_filename
                if cand.is_file():
                    target_path = cand
                    break
                found_files = list(target_dir.rglob(target_filename)) \
                    if target_dir.is_dir() else []
                if found_files:
                    target_path = found_files[0]
                    break
            if target_path:
                break
        if target_path is None or v_name in basemesh.data.shape_keys.key_blocks:
            continue
        sk = basemesh.shape_key_add(name=v_name, from_mix=False)
        sk.value = 0.0
        try:
            open_func = gzip.open if str(target_path).endswith(".gz") else open
            with open_func(target_path, "rt", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    parts = line.split()
                    if len(parts) < 4 or line.lstrip().startswith("#"):
                        continue
                    try:
                        v_idx = int(parts[0])
                        dx, dy, dz = (float(parts[1]), float(parts[2]),
                                      float(parts[3]))
                    except ValueError:
                        continue
                    if v_idx < len(basemesh.data.vertices):
                        co = sk.data[v_idx].co
                        co.x += dx * TARGET_SCALE
                        co.y += -dz * TARGET_SCALE
                        co.z += dy * TARGET_SCALE
            loaded[v_name] = target_path.name
        except Exception as ex:
            print(f"[DEBUG] Error loading target {v_name}: {ex}")

    bpy.context.view_layer.update()
    print(f"[INFO] Successfully injected "
          f"{sum(1 for n in VISEME_NAMES if n in loaded)}/15 Oculus visemes, "
          f"{sum(1 for n in BLINK_NAMES if n in loaded)}/2 blink morphs.")

    # Separate eyeball geometry (MPFB high-poly eyes asset). Must be
    # fitted BEFORE helper removal: the .mhclo references the helper
    # eye vertices (14598+) of the full basemesh. Helper removal
    # deletes those helper eyeballs from the body mesh, which is why
    # eyes used to be photo texture painted on eyelid skin.
    if eye_material:
        add_eyeballs(mpfb_module, basemesh, eye_material, gender_value)

    if remove_hair_genitals:
        basemesh = _remove_helpers_keep_eyes(mpfb_module, basemesh)

    skin_target = custom_skin if custom_skin else os.environ.get("MPFB_DEFAULT_SKIN", "middleage_african_female")
    _fit_skin_to_human(mpfb_module, basemesh, skin_target)

    basemesh.name = "Human"
    basemesh.data.name = "Human"
    return basemesh


def _bbox_max_dimension(obj):
    bpy.context.view_layer.update()
    corners = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    xs = [c.x for c in corners]
    ys = [c.y for c in corners]
    zs = [c.z for c in corners]
    return max(max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs))


def _sanity_check_and_correct_scale(clothes, human):
    try:
        human_h = _bbox_max_dimension(human)
        clothes_h = _bbox_max_dimension(clothes)
    except Exception:
        return

    if human_h <= 0 or clothes_h <= 0:
        return

    ratio = clothes_h / human_h
    if ratio > 1.5 or ratio < 0.15:
        correction = (1.0 / ratio) * 0.9
        local_corners = [Vector(c) for c in clothes.bound_box]
        center = sum(local_corners, Vector((0.0, 0.0, 0.0))) / len(local_corners)
        mesh_data = clothes.data
        for v in mesh_data.vertices:
            v.co = center + (v.co - center) * correction
        mesh_data.update()
        bpy.context.view_layer.update()


def _fit_mhclo_asset_to_human(mpfb_module, human, asset_name, asset_subdir="clothes", asset_label="clothes"):
    AssetService = importlib.import_module(f"{mpfb_module}.services.assetservice").AssetService
    mhclo_filename = f"{asset_name}.mhclo"
    asset_path = AssetService.find_asset_absolute_path(mhclo_filename, asset_subdir)
    if not asset_path:
        return None

    Mhclo = importlib.import_module(f"{mpfb_module}.entities.clothes.mhclo").Mhclo
    ClothesService = importlib.import_module(f"{mpfb_module}.services.clothesservice").ClothesService

    try:
        mhclo = Mhclo()
        mhclo.load(asset_path)
        asset_obj = mhclo.load_mesh(bpy.context)
    except Exception:
        return None

    if not asset_obj:
        return None

    if mhclo.material:
        try:
            MaterialService = importlib.import_module(f"{mpfb_module}.services.materialservice").MaterialService
            MakeSkinMaterial = importlib.import_module(f"{mpfb_module}.entities.material.makeskinmaterial").MakeSkinMaterial
            makeskin_material = MakeSkinMaterial()
            makeskin_material.populate_from_mhmat(mhclo.material)
            mat_name = os.path.basename(mhclo.material)
            blender_material = MaterialService.create_empty_material(mat_name, asset_obj)
            makeskin_material.apply_node_tree(blender_material)
        except Exception:
            pass

    if asset_label == "hair":
        # Hair cards need alpha-test export (diffuse alpha -> Principled
        # Alpha) or they render as opaque slabs; MPFB's node tree does
        # not always connect it. MPFB_HAIR_TINT="r,g,b" multiplies the
        # diffuse (ponytail01 is mid-brown, Puja's hair is near-black;
        # short04 lightened reads as Dirk's salt-and-pepper).
        tint = [float(c) for c in
                os.environ.get("MPFB_HAIR_TINT", "1,1,1").split(",")]
        for mat in asset_obj.data.materials:
            if not mat or not mat.use_nodes:
                continue
            principled = next((nd for nd in mat.node_tree.nodes
                               if nd.type == 'BSDF_PRINCIPLED'), None)
            for nd in mat.node_tree.nodes:
                if nd.type == 'TEX_IMAGE' and nd.image and \
                        'diffuse' in nd.image.name.lower():
                    if tint != [1.0, 1.0, 1.0]:
                        img = nd.image.copy()
                        import numpy as np
                        px = np.empty((img.size[1], img.size[0], 4), np.float32)
                        img.pixels.foreach_get(px.ravel())
                        px[:, :, :3] = np.clip(
                            px[:, :, :3] * np.array(tint, np.float32), 0, 1)
                        img.pixels.foreach_set(px.ravel())
                        img.pack()
                        nd.image = img
                    if principled is not None and \
                            not principled.inputs['Alpha'].links:
                        mat.node_tree.links.new(
                            nd.outputs['Alpha'],
                            principled.inputs['Alpha'])
            try:
                mat.surface_render_method = 'DITHERED'
            except Exception:
                pass
            print(f"[INFO] Hair material {mat.name}: alpha-test wired, "
                  f"tint={tint}")

    try:
        ClothesService.fit_clothes_to_human(asset_obj, human, mhclo)
        mhclo.set_scalings(bpy.context, human)
    except Exception as e:
        raise e

    if asset_label == "hair":
        # Optional hairline/volume adjustment (likeness pass): the
        # stock cards sit high with bare temples vs both photos.
        # MPFB_HAIR_SHIFT_Z_MM lowers the whole hair; MPFB_HAIR_SCALE
        # scales x/y about the head axis (x=0, y=-0.02) for volume.
        shift_z = float(os.environ.get("MPFB_HAIR_SHIFT_Z_MM", "0")) / 1000
        hscale = float(os.environ.get("MPFB_HAIR_SCALE", "1"))
        if shift_z or hscale != 1:
            for v in asset_obj.data.vertices:
                v.co.x *= hscale
                v.co.y = -0.02 + (v.co.y + 0.02) * hscale
                v.co.z += shift_z
            asset_obj.data.update()
            print(f"[INFO] Hair transform: shift_z={shift_z * 1000:.1f}mm "
                  f"scale_xy={hscale}")

    if asset_label == "clothes":
        # Optional garment inflation along vertex normals
        # (MPFB_CLOTHING_INFLATE_MM): tight female suits fitted to the
        # helper body let the exported avatar body poke through at
        # bust/torso/thighs; a few mm of offset fixes the read
        # without changing the silhouette much.
        inflate = float(os.environ.get("MPFB_CLOTHING_INFLATE_MM", "0")) / 1000
        if inflate:
            asset_obj.data.calc_loop_triangles()
            for v in asset_obj.data.vertices:
                v.co += v.normal * inflate
            asset_obj.data.update()
            print(f"[INFO] Clothing inflated {inflate * 1000:.1f}mm along normals")

    # NOTE: _sanity_check_and_correct_scale removed -- it rescaled the
    # garment around its bbox centre based on a height-ratio heuristic,
    # moving correctly fitted clothes out of place. Parenting to the
    # human *mesh* also removed: fit_clothes_to_human already parents
    # to the armature, and _transfer_skin_weights binds it properly.
    _transfer_skin_weights(human, asset_obj)
    return asset_obj


def choose_eye_material(image_path=None, landmarks_path=None):
    """Pick an MPFB eye material (brown/grey/green/...) for the photo.

    MPFB_EYE_MATERIAL env overrides. Otherwise, when landmarks with
    iris centres (468/473) are available, sample the iris ring colour
    from the photo and classify it; default brown. Returns
    (material_name, iris_rgb_0_255_or_None), or None when
    MPFB_NO_EYES is set.
    """
    if os.environ.get("MPFB_NO_EYES"):
        return None
    override = os.environ.get("MPFB_EYE_MATERIAL")
    if override:
        print(f"[INFO] Eye material from env: {override}")
        return (override, None)
    try:
        import json as _json
        import numpy as np
        if not (image_path and os.path.isfile(image_path)
                and landmarks_path and os.path.isfile(landmarks_path)):
            return ("brown", None)
        lm = _json.load(open(landmarks_path))["landmarks"]
        if len(lm) < 478:
            return ("brown", None)
        photo = bpy.data.images.load(image_path)
        pw, ph = photo.size
        px = np.empty((ph, pw, 4), np.float32)
        photo.pixels.foreach_get(px.ravel())  # bottom-up rows
        samples = []
        for idx in (468, 473):
            cx, cy = lm[idx]["x"] * pw, lm[idx]["y"] * ph  # cy from top
            edge = [lm[idx + k] for k in range(1, 5)]
            r = float(np.mean([np.hypot(e["x"] * pw - cx,
                                        e["y"] * ph - cy) for e in edge]))
            for a in np.linspace(0, 2 * np.pi, 36, endpoint=False):
                for rr in (0.5 * r, 0.7 * r, 0.85 * r):
                    x = int(np.clip(cx + rr * np.cos(a), 0, pw - 1))
                    y_top = int(np.clip(cy + rr * np.sin(a), 0, ph - 1))
                    samples.append(px[ph - 1 - y_top, x, :3] * 255)
        r_, g_, b_ = np.median(np.array(samples), axis=0)
        print(f"[INFO] Photo iris colour median RGB "
              f"({r_:.0f},{g_:.0f},{b_:.0f})")
        if max(r_, g_, b_) - min(r_, g_, b_) < 18 and (r_ + g_ + b_) / 3 > 55:
            choice = "grey"
        elif g_ > r_ + 8 and g_ >= b_:
            choice = "green"
        elif b_ > r_ + 10 and b_ >= g_:
            choice = "blue"
        elif r_ > 95 and r_ > g_ > b_:
            choice = "brownlight"
        else:
            choice = "brown"
        print(f"[INFO] Eye material chosen from photo: {choice}")
        return (choice, (float(r_), float(g_), float(b_)))
    except Exception as e:
        print(f"[WARNING] Eye material selection failed ({e}); using brown")
        return ("brown", None)


def _make_eye_texture(eye_name, iris_rgb, size=512):
    """Procedural eyeball texture: warm sclera with faint veins,
    striated iris in the given colour, dark limbal ring, pupil and a
    small baked highlight. Disc radius = eyeball radius in UV space
    (see _assign_eyeball_uvs); iris radius 0.44 of that (~13 mm iris
    on the ~30 mm mesh eyeball), pupil 0.17."""
    import numpy as np
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float64)
    # Blender image pixels are bottom-up; v up = +z on the eyeball
    u = (xx + 0.5) / size * 2 - 1
    v = (yy + 0.5) / size * 2 - 1
    r = np.sqrt(u * u + v * v)
    ang = np.arctan2(v, u)
    img = np.ones((size, size, 4), np.float64)
    # sclera: warm off-white, darker toward the rim (socket shadow)
    sclera = np.array([0.855, 0.815, 0.775])
    shade = 1 - 0.28 * np.clip((r - 0.55) / 0.45, 0, 1) ** 2
    img[:, :, :3] = sclera * shade[:, :, None]
    # faint veins: thin angular streaks outside the iris
    vein = np.clip(np.sin(ang * 23 + 6 * np.sin(r * 9)) - 0.965, 0, 1) * 28
    vein *= np.clip((r - 0.44) / 0.2, 0, 1) * np.clip((1.0 - r) / 0.15, 0, 1)
    img[:, :, 0] -= vein * 0.10
    img[:, :, 1] -= vein * 0.16
    img[:, :, 2] -= vein * 0.16
    # iris with radial striations and a lighter inner ring
    iris = np.array(iris_rgb, float) / 255.0
    if eye_name == "grey":  # sampled grey reads green-hazel in photo
        iris = iris * np.array([0.97, 1.04, 0.96])
    stri = 0.82 + 0.18 * np.sin(ang * 90 + 14 * np.sin(ang * 7) + r * 26)
    stri *= 0.9 + 0.1 * np.sin(ang * 31 - r * 40)
    radial = 0.72 + 0.5 * np.clip((0.44 - r) / 0.25, 0, 1)
    iris_col = np.clip(iris[None, None, :] * (stri * radial)[:, :, None], 0, 1)
    # limbal ring
    limbal = np.clip((r - 0.39) / 0.04, 0, 1)
    iris_col *= (1 - 0.55 * limbal)[:, :, None]
    iris_mask = np.clip((0.445 - r) / 0.012, 0, 1)
    img[:, :, :3] = (img[:, :, :3] * (1 - iris_mask[:, :, None])
                     + iris_col * iris_mask[:, :, None])
    # pupil
    pupil_mask = np.clip((0.185 - r) / 0.015, 0, 1)
    img[:, :, :3] *= (1 - pupil_mask[:, :, None] * 0.97)
    # baked highlight, upper-left of the pupil
    hd = np.sqrt((u + 0.11) ** 2 + (v - 0.13) ** 2)
    hl = np.clip((0.075 - hd) / 0.05, 0, 1) ** 1.5 * 0.85
    img[:, :, :3] = img[:, :, :3] * (1 - hl[:, :, None]) + hl[:, :, None]
    image = bpy.data.images.new(f"eye_texture_{eye_name}",
                                width=size, height=size, alpha=True)
    image.pixels.foreach_set(np.clip(img, 0, 1).astype(np.float32).ravel())
    image.update()
    # Pack it: an unpacked GENERATED image is reset to black by later
    # pipeline steps (helper bake / skin material creation) before
    # export -- verified: pixels mean 0.69 at creation, 0.0 after
    # generate_mpfb_human. Packed pixels survive.
    image.pack()
    print(f"[INFO] Eye texture generated: {eye_name}, "
          f"iris RGB {tuple(round(c) for c in iris_rgb)}")
    return image


def _assign_eyeball_uvs(eyes, gender_value=0.0):
    """Planar UV per eyeball: texture disc = eyeball front projection,
    centre at the eyeball bbox centre, so the iris lands centred in
    the socket opening. (Asset UVs sample the wrong texture area.)"""
    mesh = eyes.data
    if not mesh.uv_layers.active:
        mesh.uv_layers.new(name="UVMap")
    uv_data = mesh.uv_layers.active.data
    sides = {}
    for v in mesh.vertices:
        sides.setdefault(1 if v.co.x >= 0 else -1, []).append(v.co)
    centres = {}
    for sign, pts in sides.items():
        cx = (min(p.x for p in pts) + max(p.x for p in pts)) / 2
        cz = (min(p.z for p in pts) + max(p.z for p in pts)) / 2
        rx = max((max(p.x for p in pts) - min(p.x for p in pts)) / 2, 1e-6)
        rz = max((max(p.z for p in pts) - min(p.z for p in pts)) / 2, 1e-6)
        centres[sign] = (cx, cz, rx, rz)
    for poly in mesh.polygons:
        for li in poly.loop_indices:
            co = mesh.vertices[mesh.loops[li].vertex_index].co
            cx, cz, rx, rz = centres[1 if co.x >= 0 else -1]
            # +v offset puts the iris lower in the opening (photo
            # irises touch the lower lid; centred irises showed a
            # band of white sclera below = staring look)
            _voff = 0.035 if gender_value < 0.5 else 0.025
            uv_data[li].uv = (0.5 + (co.x - cx) / (2 * rx) * 0.98,
                              0.5 + _voff + (co.z - cz) / (2 * rz) * 0.98)
    print(f"[INFO] Eyeball UVs reassigned planar per eye: "
          + ", ".join(f"{'L' if s > 0 else 'R'} centre "
                      f"({c[0]:.3f},{c[1]:.3f}) r=({c[2]:.3f},{c[3]:.3f})"
                      for s, c in sorted(centres.items())))


def add_eyeballs(mpfb_module, human, eye_material="brown", gender_value=0.0):
    """Fit MPFB's high-poly eyeballs to the (pre-helper-removal) human.

    Separate mesh object "Eyeballs" with its own opaque Principled
    material using the MPFB eye texture (sclera + iris + pupil), so it
    exports as its own glTF primitive/material. Skin weights are
    forced to the Head joint (the cmu_mb rig has no eye bones), bound
    to the same armature, so the eyeballs follow the head and the
    31-joint skin is unchanged. Returns the object or None.
    """
    try:
        eyes = _fit_mhclo_asset_to_human(
            mpfb_module, human, "high-poly",
            asset_subdir="eyes", asset_label="eyes")
    except Exception as e:
        print(f"[WARNING] Eyeball fit failed ({e}); continuing without eyes")
        return None
    if eyes is None:
        print("[WARNING] Eyeball asset not found; continuing without eyes")
        return None
    eyes.name = "Eyeballs"
    eyes.data.name = "Eyeballs"

    # Log eyeball centre vs the nose-derived opening level
    # (project_face_texture's eye_z): they can differ by ~9 mm
    # (Dirk), which the eye mask there accounts for.
    try:
        import numpy as np
        verts = np.array([tuple(v.co) for v in human.data.vertices], float)
        z_top = verts[:, 2].max()
        front_center = verts[(np.abs(verts[:, 0]) < 0.02)
                             & (verts[:, 1] < -0.10)
                             & (verts[:, 2] > z_top - 0.30)]
        chin_z = front_center[:, 2].min()
        head_h = z_top - chin_z
        g = human.vertex_groups.get("lips")
        lip_idx = [v.index for v in human.data.vertices
                   for ge in v.groups
                   if ge.group == g.index and ge.weight > 0.5]
        lip_top_z = verts[lip_idx, 2].max()
        nose_cand = verts[(np.abs(verts[:, 0]) < 0.01)
                          & (verts[:, 2] > lip_top_z + 0.02)
                          & (verts[:, 2] < chin_z + 0.55 * head_h)]
        nose_z = float(nose_cand[np.argmin(nose_cand[:, 1]), 2])
        opening_z = nose_z + 0.14 * head_h
        epts = [v.co for v in eyes.data.vertices]
        eyeball_cz = (min(p.z for p in epts) + max(p.z for p in epts)) / 2
        shift = opening_z - eyeball_cz
        print(f"[INFO] Eyeball centre z={eyeball_cz:.3f}, eyelid opening "
              f"level z={opening_z:.3f}, offset {shift * 1000:.1f} mm")
        # NOTE: shifting the eyeballs down to opening_z was tried and
        # rejected -- they bulge through the lower lid (googly eyes).
        # The mhclo socket position is correct; the male basemesh
        # eyelid opening is simply narrower, which the smaller iris
        # in _make_eye_texture accommodates.
        # Optional manual tuning (mm / factor), defaults = as fitted:
        shift_y = float(os.environ.get("MPFB_EYE_SHIFT_Y_MM", "0")) / 1000
        shift_z = float(os.environ.get("MPFB_EYE_SHIFT_Z_MM", "0")) / 1000
        eye_scale = float(os.environ.get("MPFB_EYE_SCALE", "0.92"))
        # likeness: female eye spacing is narrow vs face width in
        # the render; sockets were warped out 2 mm in
        # _adjust_face_geometry, eyeballs follow (env override mm)
        shift_x = float(os.environ.get(
            "MPFB_EYE_SHIFT_X_MM",
            "2.0" if gender_value < 0.5 else "0.5")) / 1000
        if shift_y or shift_z or shift_x or eye_scale != 1:
            side_cx = {}
            for sign in (-1, 1):
                xs = [p.x for p in epts if (p.x >= 0) == (sign > 0)]
                side_cx[sign] = (min(xs) + max(xs)) / 2
            for v in eyes.data.vertices:
                if eye_scale != 1:
                    cx = side_cx[1 if v.co.x >= 0 else -1]
                    v.co.x = cx + (v.co.x - cx) * eye_scale
                    v.co.z = eyeball_cz + (v.co.z - eyeball_cz) * eye_scale
                v.co.x += shift_x if v.co.x >= 0 else -shift_x
                v.co.y += shift_y
                v.co.z += shift_z
            eyes.data.update()
            print(f"[INFO] Eyeball tuning: shift_x=+/-{shift_x * 1000:.1f}mm "
                  f"shift_y={shift_y * 1000:.1f}mm "
                  f"shift_z={shift_z * 1000:.1f}mm scale={eye_scale}")
    except Exception as e:
        print(f"[WARNING] Eyeball vertical registration skipped ({e})")

    # Own clean material + procedural eye texture. The MPFB .mhmat
    # material is transparent-flagged (can export as alphaMode BLEND;
    # eyeballs must be opaque), and the high-poly asset's UVs do not
    # map onto its own eye texture (both eyeball fronts sample the
    # pale-blue dot in the corner of brown_eye.png -- verified in the
    # exported GLB), so UVs are reassigned planar per eyeball below
    # and the texture is generated: sclera, iris tinted from the
    # photo, pupil, limbal ring, subtle highlight.
    if isinstance(eye_material, (tuple, list)):
        eye_name, iris_rgb = eye_material
    else:
        eye_name, iris_rgb = eye_material, None
    palette = {
        "brown": (86, 45, 22), "brownlight": (130, 82, 42),
        "grey": (105, 110, 108), "green": (62, 105, 66),
        "blue": (70, 102, 140), "bluegreen": (62, 112, 104),
        "deepblue": (42, 66, 118), "ice": (140, 168, 188),
        "lightblue": (108, 148, 182),
    }
    if iris_rgb is None:
        iris_rgb = palette.get(eye_name, palette["brown"])
    else:
        # sampled ring median is darkened by pupil/shadow; lift it
        iris_rgb = tuple(min(255.0, c * 1.2 + 2) for c in iris_rgb)
    mat = bpy.data.materials.new(name=f"Eyeballs_{eye_name}")
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    bsdf = nodes.get("Principled BSDF")
    tex_node = nodes.new(type='ShaderNodeTexImage')
    tex_node.image = _make_eye_texture(eye_name, iris_rgb)
    try:
        tex_node.image.colorspace_settings.name = 'sRGB'
    except Exception:
        pass
    _assign_eyeball_uvs(eyes, gender_value)
    mat.node_tree.links.new(tex_node.outputs["Color"],
                            bsdf.inputs["Base Color"])
    if "Roughness" in bsdf.inputs:
        bsdf.inputs["Roughness"].default_value = 0.15
    eyes.data.materials.clear()
    eyes.data.materials.append(mat)
    for poly in eyes.data.polygons:
        poly.material_index = 0
        poly.use_smooth = True

    # force Head-only skin weights (nearest-vertex transfer from the
    # helper geometry can pick up stray groups)
    if "Head" not in eyes.vertex_groups:
        eyes.vertex_groups.new(name="Head")
    n = len(eyes.data.vertices)
    for vg in eyes.vertex_groups:
        vg.remove(range(n))
    eyes.vertex_groups["Head"].add(range(n), 1.0, 'REPLACE')

    pts = [eyes.matrix_world @ v.co for v in eyes.data.vertices]
    print(f"[INFO] Eyeballs fitted: {n} verts, material {mat.name}, "
          f"x {min(p.x for p in pts):.3f}..{max(p.x for p in pts):.3f} "
          f"y {min(p.y for p in pts):.3f}..{max(p.y for p in pts):.3f} "
          f"z {min(p.z for p in pts):.3f}..{max(p.z for p in pts):.3f}")
    return eyes


def run_asset_fit(args, asset_name, asset_subdir, asset_label):
    human = generate_mpfb_human(args["gender_value"], args["age"], args["weight"], remove_hair_genitals=False, custom_skin=args["skin_fit"])
    mpfb_module = _find_mpfb_module_name()
    _configure_mpfb_asset_root(mpfb_module)
    asset_obj = _fit_mhclo_asset_to_human(mpfb_module, human, asset_name, asset_subdir=asset_subdir, asset_label=asset_label)

    if asset_obj is None:
        sys.exit(1)

    bpy.ops.object.select_all(action='DESELECT')
    asset_obj.select_set(True)
    for mod in asset_obj.modifiers:
        if mod.type == 'ARMATURE' and mod.object:
            mod.object.select_set(True)
    bpy.context.view_layer.objects.active = asset_obj

    bpy.ops.export_scene.gltf(
        filepath=args["output"],
        export_format='GLB',
        export_materials='EXPORT',
        export_yup=True,
        export_apply=False,
        export_skins=True,
        export_morph=True,
        use_selection=True,
    )



# --- Procedural glasses wearable -------------------------------------------
# Styles selectable via --glasses-fit STYLE / API glasses_name.
# name: (lens_w, lens_h, corner_radius, frame_rgb, tube_radius)
GLASSES_STYLES = {
    "rectangular_black":    (0.056, 0.046, 0.010, (0.02, 0.02, 0.02), 0.0028),
    "rectangular_brown":    (0.056, 0.046, 0.010, (0.23, 0.12, 0.06), 0.0028),
    "rectangular_red":      (0.056, 0.046, 0.010, (0.55, 0.05, 0.08), 0.0028),
    "round_black":          (0.050, 0.050, 0.024, (0.02, 0.02, 0.02), 0.0022),
    "round_tortoise":       (0.050, 0.050, 0.024, (0.35, 0.18, 0.07), 0.0022),
    "sunglasses_black":     (0.058, 0.048, 0.012, (0.01, 0.01, 0.01), 0.0032),
}

def _tube_verts_faces(pts, r, sides=6):
    """Tube along a 3D polyline (Blender coords). Same construction as
    make_glasses.py, which built the friend's glasses in glTF space."""
    verts, faces = [], []
    for i, p in enumerate(pts):
        if i == 0:
            d = Vector(pts[1]) - Vector(p)
        elif i == len(pts) - 1:
            d = Vector(p) - Vector(pts[i - 1])
        else:
            d = Vector(pts[i + 1]) - Vector(pts[i - 1])
        d.normalize()
        up = Vector((0, 0, 1)) if abs(d.z) < 0.9 else Vector((1, 0, 0))
        u = d.cross(up); u.normalize()
        v = d.cross(u); v.normalize()
        for s_ in range(sides):
            a = 2 * math.pi * s_ / sides
            q = Vector(p) + r * (math.cos(a) * u + math.sin(a) * v)
            verts.append(tuple(q))
    for i in range(len(pts) - 1):
        for s_ in range(sides):
            a, b = i * sides + s_, i * sides + (s_ + 1) % sides
            c, e = a + sides, b + sides
            faces.append((a, b, e, c))
    return verts, faces

def _rounded_rect_pts(cx, cz, y, w, h, rad, seg=5):
    pts = []
    for (ox, oz, a0) in [(w/2-rad, h/2-rad, 0), (-w/2+rad, h/2-rad, 90),
                         (-w/2+rad, -h/2+rad, 180), (w/2-rad, -h/2+rad, 270)]:
        for i in range(seg + 1):
            a = math.radians(a0 + 90 * i / seg)
            pts.append((cx + ox + rad * math.cos(a), y,
                        cz + oz + rad * math.sin(a)))
    pts.append(pts[0])
    return pts

def run_glasses_fit(args):
    """Export procedural glasses as a separate wearable GLB.

    The body is rebuilt from the avatar macros (same as clothing/hair
    fit) only to locate the eyeballs and reuse the exact 31-joint
    armature; the exported GLB contains just the Glasses mesh skinned
    100% to the Head joint plus that armature, so the app can swap
    glasses independently of avatar/hair/clothing/shoes.
    """
    style_name = (args["glasses_fit"] or "rectangular_black").strip().lower()
    if style_name not in GLASSES_STYLES:
        print(f"[ERROR] Unknown glasses style '{style_name}'. "
              f"Available: {', '.join(sorted(GLASSES_STYLES))}")
        sys.exit(1)
    lens_w, lens_h, corner, rgb, tube_r = GLASSES_STYLES[style_name]

    human = generate_mpfb_human(args["gender_value"], args["age"],
                                args["weight"], remove_hair_genitals=False,
                                custom_skin=args["skin_fit"],
                                eye_material="brown")
    eyes = bpy.data.objects.get("Eyeballs")
    if eyes is None:
        print("[ERROR] No Eyeballs object; cannot place glasses")
        sys.exit(1)
    pts = [eyes.matrix_world @ v.co for v in eyes.data.vertices]
    xmax = max(p.x for p in pts)
    cz = (min(p.z for p in pts) + max(p.z for p in pts)) / 2
    y_front = min(p.y for p in pts)          # front of face is -Y
    cx = xmax * 0.72                          # lens centre offset
    y = y_front - 0.012                       # frame just in front of eyes
    print(f"[INFO] Glasses '{style_name}': eye cz={cz:.3f} "
          f"y_front={y_front:.3f} lens cx=+/-{cx:.3f} frame y={y:.3f}")

    verts, faces = [], []
    def add(polyline, r):
        tv, tf = _tube_verts_faces(polyline, r)
        off = len(verts)
        verts.extend(tv)
        faces.extend(tuple(i + off for i in f) for f in tf)
    for sgn in (1, -1):
        add(_rounded_rect_pts(sgn * cx, cz, y, lens_w, lens_h, corner), tube_r)
        hx = sgn * (cx + lens_w / 2)
        add([(hx, y, cz + 0.014),
             (sgn * 0.074, y + 0.045, cz + 0.016),
             (sgn * 0.076, y + 0.095, cz + 0.014),
             (sgn * 0.074, y + 0.125, cz + 0.002)], tube_r * 0.85)
        add([(sgn * (cx - lens_w / 2 + 0.002), y, cz - 0.004),
             (sgn * 0.010, y + 0.012, cz - 0.008)], tube_r * 0.6)
    add([(-(cx - lens_w / 2), y, cz + 0.010),
         (0, y - 0.002, cz + 0.014),
         (cx - lens_w / 2, y, cz + 0.010)], tube_r * 0.95)

    mesh = bpy.data.meshes.new("Glasses")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    glasses = bpy.data.objects.new("Glasses", mesh)
    bpy.context.collection.objects.link(glasses)
    mat = bpy.data.materials.new(name="GlassesFrame")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (*rgb, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.35
        bsdf.inputs["Metallic"].default_value = 0.1
    mesh.materials.append(mat)
    for poly in mesh.polygons:
        poly.use_smooth = True

    # Skin 100% to Head on the same armature as the body (31 joints).
    armature = None
    for mod in human.modifiers:
        if mod.type == 'ARMATURE' and mod.object:
            armature = mod.object
    vg = glasses.vertex_groups.new(name="Head")
    vg.add(range(len(verts)), 1.0, 'REPLACE')
    if armature is not None:
        mod = glasses.modifiers.new(name="Armature", type='ARMATURE')
        mod.object = armature
        glasses.parent = armature

    bpy.ops.object.select_all(action='DESELECT')
    glasses.select_set(True)
    if armature is not None:
        armature.select_set(True)
    bpy.context.view_layer.objects.active = glasses
    bpy.ops.export_scene.gltf(
        filepath=args["output"], export_format='GLB',
        export_materials='EXPORT', export_yup=True,
        export_apply=False, export_skins=True,
        export_morph=True, use_selection=True,
    )
    print(f"[INFO] Glasses wearable exported: {args['output']} "
          f"({len(verts)} verts, style={style_name})")


def run_skin_fit(args):
    human = generate_mpfb_human(args["gender_value"], args["age"], args["weight"], remove_hair_genitals=True, custom_skin=args["skin_fit"])

    bpy.ops.object.select_all(action='DESELECT')
    human.select_set(True)
    bpy.context.view_layer.objects.active = human

    bpy.ops.export_scene.gltf(
        filepath=args["output"],
        export_format='GLB',
        export_materials='EXPORT',
        export_yup=True,
        export_apply=False,
        export_skins=True,
        export_morph=True,
        use_selection=True,
    )


def run_clothing_fit(args):
    run_asset_fit(args, args["clothing_fit"], asset_subdir="clothes", asset_label="clothes")


def run_hair_fit(args):
    run_asset_fit(args, args["hair_fit"], asset_subdir="hair", asset_label="hair")


def run_shoes_fit(args):
    # Shoes ship inside the "clothes" asset subdir in the MakeHuman
    # packs (shoes01..06, boots, ...), so the fit is identical to
    # clothing -- only the API route / cache folder differ, which is
    # what lets the app swap shoes independently of the outfit.
    run_asset_fit(args, args["shoes_fit"], asset_subdir="clothes", asset_label="shoes")


def append_donor_body(donor_path, object_name):
    directory = os.path.join(donor_path, "Object")
    filepath = os.path.join(directory, object_name)
    bpy.ops.wm.append(filepath=filepath, directory=directory, filename=object_name)
    meshes = [o for o in bpy.context.selected_objects if o.type == 'MESH']
    human = max(meshes, key=lambda o: len(o.data.vertices))
    human.name = "Human"
    human.data.name = "Human"
    return human


def recenter_mesh_x(human):
    xs = [v.co.x for v in human.data.vertices]
    x_center = (min(xs) + max(xs)) / 2.0
    if abs(x_center) > 0.001:
        # shift every mesh (body + eyeballs) by the same amount so
        # fitted assets stay registered with the body
        for obj in bpy.data.objects:
            if obj.type == 'MESH':
                for v in obj.data.vertices:
                    v.co.x -= x_center


def _tps_fit(src, dst, lam=1e-6):
    """Thin-plate spline mapping src (N,2) -> dst (N,2). Returns callable
    evaluating the warp for an (M,2) array. Pure numpy."""
    import numpy as np
    src = np.asarray(src, float); dst = np.asarray(dst, float)
    n = len(src)
    d2 = ((src[:, None, :] - src[None, :, :]) ** 2).sum(-1)
    K = d2 * np.log(d2 + 1e-12)
    P = np.hstack([np.ones((n, 1)), src])
    A = np.zeros((n + 3, n + 3))
    A[:n, :n] = K + lam * np.eye(n)
    A[:n, n:] = P; A[n:, :n] = P.T
    Y = np.vstack([dst, np.zeros((3, 2))])
    W = np.linalg.solve(A, Y)
    def warp(pts):
        pts = np.asarray(pts, float)
        d2 = ((pts[:, None, :] - src[None, :, :]) ** 2).sum(-1)
        K = d2 * np.log(d2 + 1e-12)
        P = np.hstack([np.ones((len(pts), 1)), pts])
        return K @ W[:n] + P @ W[n:]
    return warp


def _resize_cubic(img, new_h, new_w):
    """Resize an (h, w, c) float array with separable Catmull-Rom cubic
    interpolation (high-quality upscale of the base skin texture; the
    photo face itself is rasterized afterwards at native resolution)."""
    import numpy as np
    def axis_resize(a, new_len, axis):
        old_len = a.shape[axis]
        if old_len == new_len:
            return a
        scale = old_len / new_len
        centres = (np.arange(new_len) + 0.5) * scale - 0.5
        a = np.moveaxis(a, axis, 0)
        out = np.zeros((new_len,) + a.shape[1:], np.float32)
        if scale <= 1.0:
            base = np.floor(centres).astype(int)
            frac = centres - base
            # Catmull-Rom weights for taps at -1, 0, +1, +2
            w = np.stack([
                -0.5 * frac + frac ** 2 - 0.5 * frac ** 3,
                1.0 - 2.5 * frac ** 2 + 1.5 * frac ** 3,
                0.5 * frac + 2.0 * frac ** 2 - 1.5 * frac ** 3,
                -0.5 * frac ** 2 + 0.5 * frac ** 3,
            ], axis=1).astype(np.float32)          # (new_len, 4)
            for tap in range(4):
                idx = np.clip(base + tap - 1, 0, old_len - 1)
                out += a[idx] * w[:, tap].reshape((-1,) + (1,) * (a.ndim - 1))
        else:
            # downscale: triangle (area) kernel, radius = scale, so
            # compressed regions anti-alias instead of point-sampling
            radius = int(np.ceil(scale))
            for tap in range(-radius, radius + 1):
                idx = np.clip(np.round(centres).astype(int) + tap, 0, old_len - 1)
                w = np.clip(1.0 - np.abs(idx - centres) / scale, 0, None)
                out += a[idx] * w.astype(np.float32).reshape(
                    (-1,) + (1,) * (a.ndim - 1))
            out /= np.clip(
                sum(np.clip(1.0 - np.abs(
                    np.clip(np.round(centres).astype(int) + tap, 0, old_len - 1)
                    - centres) / scale, 0, None)
                    for tap in range(-radius, radius + 1)),
                1e-6, None).astype(np.float32).reshape(
                    (-1,) + (1,) * (a.ndim - 1))
        return np.moveaxis(out, 0, axis)
    return axis_resize(axis_resize(img, new_h, 0), new_w, 1)


def _make_uv_warp(knots_x, knots_y, smooth=0.03):
    """Monotone 1D UV warp through (knots_x -> knots_y).

    Built by smoothing the piecewise-constant derivative profile and
    integrating it, so texel density changes gradually instead of
    kinking at the knots. Derivative stays > 0 everywhere (no
    foldovers), endpoints are exact. Returns (forward, inverse),
    both vectorized callables.
    """
    import numpy as np
    kx = np.asarray(knots_x, float); ky = np.asarray(knots_y, float)
    lo, hi = kx[0], kx[-1]
    grid = np.linspace(lo, hi, 4001)
    slopes = np.diff(ky) / np.diff(kx)
    seg = np.clip(np.searchsorted(kx, grid) - 1, 0, len(slopes) - 1)
    deriv = slopes[seg].astype(float)
    w = max(int(round(smooth / (grid[1] - grid[0]))), 1)
    if w > 1:
        ker = np.ones(w) / w
        deriv = np.convolve(np.pad(deriv, w // 2, mode='edge'), ker,
                            mode='valid')[:len(grid)]
    y = np.concatenate([[0.0],
                        np.cumsum((deriv[1:] + deriv[:-1]) / 2 * np.diff(grid))])
    y = ky[0] + (y - y[0]) / (y[-1] - y[0]) * (ky[-1] - ky[0])
    return (lambda x: np.interp(x, grid, y),
            lambda yy: np.interp(yy, y, grid))


def _sample_cubic(img, xs, ys):
    """Catmull-Rom cubic sample of img (h, w, c) at float pixel coords
    xs, ys (same-shaped arrays). Chunked to bound memory."""
    import numpy as np
    h, w = img.shape[:2]
    out = np.empty(xs.shape + (img.shape[2],), np.float32)
    flat_x = np.clip(xs.ravel(), 0, w - 1); flat_y = np.clip(ys.ravel(), 0, h - 1)
    flat_out = out.reshape(-1, img.shape[2])
    chunk = 262144
    for s in range(0, len(flat_x), chunk):
        cx = flat_x[s:s + chunk]; cy = flat_y[s:s + chunk]
        bx = np.floor(cx).astype(int); by = np.floor(cy).astype(int)
        fx = cx - bx; fy = cy - by
        def weights(f):
            return np.stack([
                -0.5 * f + f ** 2 - 0.5 * f ** 3,
                1.0 - 2.5 * f ** 2 + 1.5 * f ** 3,
                0.5 * f + 2.0 * f ** 2 - 1.5 * f ** 3,
                -0.5 * f ** 2 + 0.5 * f ** 3], axis=1).astype(np.float32)
        wx = weights(fx); wy = weights(fy)
        acc = np.zeros((len(cx), img.shape[2]), np.float32)
        for ty in range(4):
            iy = np.clip(by + ty - 1, 0, h - 1)
            row = np.zeros((len(cx), img.shape[2]), np.float32)
            for tx in range(4):
                ix = np.clip(bx + tx - 1, 0, w - 1)
                row += img[iy, ix] * wx[:, tx:tx + 1]
            acc += row * wy[:, ty:ty + 1]
        flat_out[s:s + chunk] = acc
    return out


def remap_uv_head_priority(human):
    """Remap UVs so the face gets most of the texture atlas.

    In the stock MPFB atlas the head island is only ~0.35 x ~0.67 of
    the texture, so the painted face gets ~500 texels across at
    2048x2048. Two stages here:
    1. Head island affine-mapped into the left ~80% of the atlas
       (full height, ~79% of the area); every other island (body,
       hands, feet, eyeballs, mouth interior) compressed into the
       remaining right strip.
    2. Non-uniform warp inside the head island (Dirk: even more
       space for the face, less for the rest of the head, except
       ears). In island UV space u runs top-of-head -> chin and v
       runs back-of-head -> face centre -> back-of-head, so a
       separable monotone warp Fu(u) x Fv(v) expands the face band
       (~1.28x vertically, ~1.48x horizontally), keeps the ear band
       at slope 1.0 (ears themselves sit at the face-band edge and
       ride the expansion, gaining density), and compresses scalp
       top, neck and back-of-head. Separable + monotone means no
       foldovers, no overlaps, no torn seams: every head triangle
       uses the same two 1D functions. Bands are derived at runtime
       from classified face/ear triangles, clamped to the known
       MPFB island layout. FACE_UV_SCALE_U / FACE_UV_SCALE_V env
       vars override the expansion factors.
    The base skin texture is resampled through the same transforms
    (inverse warp + cubic sampling for the head, area-filtered
    downscale for the body), with edge-extended gutters between
    regions to limit mip bleed. UVs only: geometry, skin weights,
    morphs/visemes and clothing fit are untouched. The neck seam
    already existed between the head and body islands; both sides
    still sample the same original seam colours, so it does not
    worsen.
    """
    import numpy as np
    mesh = human.data
    if not mesh.materials or not mesh.materials[0] or not mesh.materials[0].use_nodes:
        print("[WARNING] UV remap skipped: no skin material")
        return
    mat = mesh.materials[0]
    tex_node = None
    for n in mat.node_tree.nodes:
        if n.type == 'TEX_IMAGE' and n.image and 'diffuse' in n.image.name.lower():
            tex_node = n; break
    if tex_node is None or not mesh.uv_layers.active:
        print("[WARNING] UV remap skipped: no diffuse texture / UV layer")
        return
    base_img = tex_node.image
    bw, bh = base_img.size
    base_px = np.empty((bh, bw, 4), np.float32)
    base_img.pixels.foreach_get(base_px.ravel())

    verts = np.array([tuple(v.co) for v in mesh.vertices], float)
    normals = np.array([tuple(v.normal) for v in mesh.vertices], float)
    z_top = verts[:, 2].max()
    ear_idx = set()
    g = human.vertex_groups.get("ears")
    if g is not None:
        ear_idx = {v.index for v in mesh.vertices
                   for ge in v.groups if ge.group == g.index and ge.weight > 0.5}
    mesh.calc_loop_triangles()
    uv_data = mesh.uv_layers.active.data
    # classify triangles: head island = near top of body, narrow |x|,
    # and in the head UV island (u > 0.6, Blender v > 0.14; the mouth
    # interior island sits at u > 0.75 but v < 0.14, eyeballs at u < 0.16)
    tri_info = []
    head_uvs = []
    for tri in mesh.loop_triangles:
        idx = list(tri.vertices)
        pos = verts[idx]
        uvs = np.array([tuple(uv_data[li].uv) for li in tri.loops], float)
        cen, cuv = pos.mean(0), uvs.mean(0)
        is_head = (cen[2] > z_top - 0.27 and abs(cen[0]) < 0.10
                   and cuv[0] > 0.60 and cuv[1] > 0.14)
        # face = front-ish (Blender front is -Y), within the head oval;
        # ears = all vertices in the ears vertex group; rest = scalp,
        # back of head, sides, neck
        cls = None
        if is_head:
            if idx and all(i in ear_idx for i in idx):
                cls = "ears"
            elif normals[idx, 1].mean() < 0.15 and abs(cen[0]) < 0.09 \
                    and cen[2] > z_top - 0.26:
                cls = "face"
            else:
                cls = "rest"
        tri_info.append((tri.loops, uvs, is_head, cls, pos))
        if is_head:
            head_uvs.append(uvs)
    if not head_uvs:
        print("[WARNING] UV remap skipped: no head-island triangles found")
        return
    head_uvs = np.vstack(head_uvs)
    h_min, h_max = head_uvs.min(0), head_uvs.max(0)
    # new regions (u0, v0, u1, v1); gutter between them edge-extended
    head_rect = np.array([0.005, 0.005, 0.805, 0.995])
    body_rect = np.array([0.825, 0.005, 0.995, 0.995])
    print(f"[INFO] UV remap: head island old u {h_min[0]:.3f}-{h_max[0]:.3f} "
          f"v {h_min[1]:.3f}-{h_max[1]:.3f} -> u {head_rect[0]}-{head_rect[2]} "
          f"v {head_rect[1]}-{head_rect[3]} "
          f"({(head_rect[2]-head_rect[0])*(head_rect[3]-head_rect[1])*100:.0f}% of atlas); "
          f"body -> u {body_rect[0]}-{body_rect[2]}")

    def affine_head(uvs):
        return head_rect[:2] + (uvs - h_min) / (h_max - h_min) \
            * (head_rect[2:] - head_rect[:2])

    # --- stage 2 bands, from classified triangles in affine UV space ---
    cls_cuv = {"face": [], "ears": [], "rest": []}
    for loops, uvs, is_head, cls, pos in tri_info:
        if cls:
            cls_cuv[cls].append(affine_head(uvs).mean(0))
    for k in cls_cuv:
        cls_cuv[k] = np.array(cls_cuv[k]) if cls_cuv[k] else np.zeros((0, 2))
    face_cuv, ear_cuv = cls_cuv["face"], cls_cuv["ears"]
    # face band: percentiles of face-triangle centroids, clamped to the
    # known island layout (forehead u~0.14-0.27, chin u~0.72, cheek
    # silhouette v~0.25/0.75); ears sit at v~0.25-0.31 / 0.69-0.75
    fu0 = float(np.clip(np.percentile(face_cuv[:, 0], 0.5), 0.12, 0.17)) \
        if len(face_cuv) else 0.14
    fu1 = float(np.clip(np.percentile(face_cuv[:, 0], 99), 0.70, 0.74)) \
        if len(face_cuv) else 0.72
    fv0 = float(np.clip(np.percentile(face_cuv[:, 1], 0.5), 0.23, 0.28)) \
        if len(face_cuv) else 0.26
    fv1 = float(np.clip(np.percentile(face_cuv[:, 1], 99.5), 0.72, 0.77)) \
        if len(face_cuv) else 0.74
    scale_u = float(os.environ.get("FACE_UV_SCALE_U", "1.28"))
    scale_v = float(os.environ.get("FACE_UV_SCALE_V", "1.48"))
    U0, V0, U1, V1 = head_rect
    # u warp: face band scaled, scalp/neck share the remainder in
    # proportion to their old widths
    face_wu = (fu1 - fu0) * scale_u
    rem_u = max((U1 - U0) - face_wu, 0.02)
    scalp_new = rem_u * (fu0 - U0) / max((fu0 - U0) + (U1 - fu1), 1e-6)
    ku = [U0, fu0, fu1, U1]
    ku_y = [U0, U0 + scalp_new, U1 - (rem_u - scalp_new), U1]
    # v warp: face band scaled about centre, ear band (0.06 wide just
    # outside the face band) kept at slope 1.0, back-of-head takes
    # whatever is left
    ear_w = 0.06
    face_wv = (fv1 - fv0) * scale_v
    fv0n, fv1n = 0.5 - face_wv / 2, 0.5 + face_wv / 2
    kv = [V0, fv0 - ear_w, fv0, fv1, fv1 + ear_w, V1]
    kv_y = [V0, fv0n - ear_w, fv0n, fv1n, fv1n + ear_w, V1]
    Fu, Fu_inv = _make_uv_warp(ku, ku_y)
    Fv, Fv_inv = _make_uv_warp(kv, kv_y)
    print(f"[INFO] UV face warp: face band u {fu0:.3f}-{fu1:.3f} -> "
          f"{ku_y[1]:.3f}-{ku_y[2]:.3f} (x{scale_u}), "
          f"v {fv0:.3f}-{fv1:.3f} -> {fv0n:.3f}-{fv1n:.3f} (x{scale_v}); "
          f"u slopes {np.round(np.diff(ku_y) / np.diff(ku), 2)}, "
          f"v slopes {np.round(np.diff(kv_y) / np.diff(kv), 2)} "
          f"(ear band slope 1.0, scalp/back compressed)")

    def warp_head(uvs_affine):
        out = np.empty_like(uvs_affine)
        out[:, 0] = Fu(uvs_affine[:, 0])
        out[:, 1] = Fv(uvs_affine[:, 1])
        return out

    # texel-density report per class (sqrt of UV area / 3D area)
    def tri_uv_area(u):
        return abs(0.5 * ((u[1, 0] - u[0, 0]) * (u[2, 1] - u[0, 1])
                          - (u[2, 0] - u[0, 0]) * (u[1, 1] - u[0, 1])))
    dens = {k: [0.0, 0.0, 0.0] for k in cls_cuv}  # uv area pre, post, 3d area
    n_head = 0
    for loops, uvs, is_head, cls, pos in tri_info:
        if is_head:
            n_head += 1
            aff = affine_head(uvs)
            new = warp_head(aff)
            if cls:
                dens[cls][0] += tri_uv_area(aff)
                dens[cls][1] += tri_uv_area(new)
                dens[cls][2] += 0.5 * np.linalg.norm(
                    np.cross(pos[1] - pos[0], pos[2] - pos[0]))
        else:
            new = body_rect[:2] + np.clip(uvs, 0, 1) * (body_rect[2:] - body_rect[:2])
        for li, (u, v) in zip(loops, new):
            uv_data[li].uv = (float(u), float(v))
    print(f"[INFO] UV remap: {n_head} head triangles, "
          f"{len(tri_info) - n_head} body/other triangles")
    for k in ("face", "ears", "rest"):
        a_pre, a_post, a_3d = dens[k]
        if a_3d > 0:
            print(f"[INFO] UV density {k}: {len(cls_cuv[k])} tris, "
                  f"uv area {a_pre:.4f} -> {a_post:.4f}, "
                  f"texels/m {np.sqrt(a_pre / a_3d) * bw:.0f} -> "
                  f"{np.sqrt(a_post / a_3d) * bw:.0f}")

    # resample base skin through the same transforms
    def rect_px(rect):
        return (int(round(rect[0] * bw)), int(round(rect[1] * bh)),
                int(round(rect[2] * bw)), int(round(rect[3] * bh)))
    hx0, hy0, hx1, hy1 = rect_px(head_rect)
    bx0, by0, bx1, by1 = rect_px(body_rect)
    # head: inverse-warp each output texel back to the original island
    # UV and cubic-sample the base skin there
    out_u = (np.arange(hx0, hx1) + 0.5) / bw
    out_v = (np.arange(hy0, hy1) + 0.5) / bh
    aff_u = Fu_inv(out_u); aff_v = Fv_inv(out_v)
    orig_u = h_min[0] + (aff_u - head_rect[0]) / (head_rect[2] - head_rect[0]) \
        * (h_max[0] - h_min[0])
    orig_v = h_min[1] + (aff_v - head_rect[1]) / (head_rect[3] - head_rect[1]) \
        * (h_max[1] - h_min[1])
    gx, gy = np.meshgrid(orig_u * (bw - 1), orig_v * (bh - 1))
    head_px = _sample_cubic(base_px, gx, gy)
    # body: whole old atlas, area-downscale into body strip
    body_px = _resize_cubic(base_px, by1 - by0, bx1 - bx0)
    out_px = np.zeros((bh, bw, 4), np.float32)
    out_px[hy0:hy1, hx0:hx1] = head_px
    out_px[by0:by1, bx0:bx1] = body_px
    # edge-extend margins/gutter (mip-bleed guard): replicate nearest
    # region edge column/row into unfilled texels
    out_px[:, :hx0] = out_px[:, hx0:hx0 + 1]
    gap_mid = (hx1 + bx0) // 2
    out_px[:, hx1:gap_mid] = out_px[:, hx1 - 1:hx1]
    out_px[:, gap_mid:bx0] = out_px[:, bx0:bx0 + 1]
    out_px[:, bx1:] = out_px[:, bx1 - 1:bx1]
    out_px[:hy0, :] = out_px[hy0:hy0 + 1, :]
    out_px[hy1:, :] = out_px[hy1 - 1:hy1, :]
    new_img = bpy.data.images.new("skin_diffuse_head_priority", width=bw, height=bh,
                                  alpha=True)
    try:
        new_img.colorspace_settings.name = base_img.colorspace_settings.name
    except Exception:
        pass
    new_img.pixels.foreach_set(np.clip(out_px, 0, 1).ravel())
    new_img.update()
    tex_node.image = new_img
    print(f"[INFO] UV remap: base skin resampled into {bw}x{bh} head-priority atlas")


def project_face_texture(human, input_image_path, landmarks_path=None, output_path=None, mask_eyes=False, gender_value=0.0):
    """Project the frontal photo onto the head, aligned by facial landmarks.

    A thin-plate spline warps mesh face coordinates (x, z) to photo
    coordinates (u, v) through matched anatomical anchors: irises, eye
    corners, brows, nose tip/wings, mouth corners, lips, chin, forehead,
    cheeks, jaw and ears. Photo colours are then rasterized into a copy
    of the skin diffuse texture over the head triangles' UVs (barycentric
    interpolation of mesh position per texel), feathered toward the
    silhouette so hair/background never paint onto skin. Ears are painted
    separately from a skin sample next to the photo ear, avoiding
    earrings/hair. Without a landmarks JSON, approximate landmark
    positions are synthesized from a calibrated face box.
    """
    import numpy as np
    # 30th pass (Dirk): an early Puja version (pig-nose era) had
    # better DETAIL than the current one. True: shape fixes were
    # bought with detail removal -- nostril/groove/philtrum inpaint
    # at 0.88-0.92, under-eye blend 0.70, fill-lighten 1.30
    # flattening luminance, lip muting, JPEG q92. MPFB_DETAIL
    # (0..1, default 0.85) restores detail IN THE CODE while
    # keeping current geometry/anchors/registration: it scales
    # down only the detail-killing softening/inpaint blends
    # (correctness masks -- eye mask vs double eyes, turtleneck
    # neck stripe, old misregistered slit erase -- stay full),
    # pulls fill-lighten back toward 1.0, and reinjects the
    # photo's high frequencies (unsharp) into the painted region.
    # MPFB_DETAIL=0 reproduces the pre-30th-pass behaviour exactly.
    detail = float(np.clip(float(os.environ.get("MPFB_DETAIL", "0.85")), 0.0, 1.0))
    soften_keep = 1.0 - 0.90 * detail
    print(f"[INFO] MPFB_DETAIL={detail:.2f} (softening scale {soften_keep:.2f})")
    mesh = human.data
    if not mesh.materials or not mesh.materials[0] or not mesh.materials[0].use_nodes:
        mat = bpy.data.materials.new(name="SkinMaterial"); mat.use_nodes = True
        if mesh.materials: mesh.materials[0] = mat
        else: mesh.materials.append(mat)
        return mat, (0.76, 0.57, 0.47, 1.0)
    mat = mesh.materials[0]
    tex_node = None
    for n in mat.node_tree.nodes:
        if n.type == 'TEX_IMAGE' and n.image and 'diffuse' in n.image.name.lower():
            tex_node = n; break
    if tex_node is None or not input_image_path or not os.path.isfile(input_image_path):
        print("[WARNING] Face projection skipped: no diffuse texture or photo")
        return mat, (0.76, 0.57, 0.47, 1.0)

    verts = np.array([tuple(v.co) for v in mesh.vertices], float)
    normals = np.array([tuple(v.normal) for v in mesh.vertices], float)
    z_top = verts[:, 2].max()
    # --- anatomical anchors on the mesh (geometry / vertex groups) ---
    front_center = verts[(np.abs(verts[:, 0]) < 0.02) & (verts[:, 1] < -0.10)
                         & (verts[:, 2] > z_top - 0.30)]
    chin_z = front_center[:, 2].min() if len(front_center) else z_top * 0.87
    head_h = max(z_top - chin_z, 1e-6)
    def group_pts(name):
        g = human.vertex_groups.get(name)
        if g is None:
            return np.zeros((0, 3))
        idx = [v.index for v in mesh.vertices
               for ge in v.groups if ge.group == g.index and ge.weight > 0.5]
        return verts[idx] if idx else np.zeros((0, 3))
    lips = group_pts("lips"); ears = group_pts("ears")
    if len(lips):
        lip_top_z, lip_bot_z = lips[:, 2].max(), lips[:, 2].min()
        mouth_z = float(lips[:, 2].mean()); mouth_half = float(np.abs(lips[:, 0]).max())
    else:
        mouth_z = chin_z + 0.20 * head_h; lip_top_z = mouth_z + 0.05 * head_h
        lip_bot_z = mouth_z - 0.07 * head_h; mouth_half = 0.026
    nose_cand = verts[(np.abs(verts[:, 0]) < 0.01)
                      & (verts[:, 2] > lip_top_z + 0.02)
                      & (verts[:, 2] < chin_z + 0.55 * head_h)]
    nose_z = float(nose_cand[np.argmin(nose_cand[:, 1]), 2]) if len(nose_cand) \
        else chin_z + 0.33 * head_h
    # Mesh nostril opening centre, measured from the geometry itself
    # (Dirk: "de neusgaten van het texture komen niet met het model
    # overeen"). The painted nostril slit was centred at nz=0.303,
    # only ~2 mm below the tip height, while the actual underside
    # rim/fold cluster sits ~8-9 mm below the tip -- a ~6.5 mm
    # vertical misregistration, with the TPS nostril anchor at yet
    # another height (nose_z-0.062*head_h). Register everything
    # (TPS anchor, painted slit, softening) to the measured rim:
    # down-facing verts in the front underside band, per side.
    _tip_y = float(nose_cand[:, 1].min()) if len(nose_cand) else -0.14
    _rim = (normals[:, 2] < -0.35) & (np.abs(verts[:, 0]) > 0.004) \
        & (np.abs(verts[:, 0]) < 0.026) \
        & (verts[:, 2] < nose_z - 0.003) & (verts[:, 2] > nose_z - 0.016) \
        & (verts[:, 1] < _tip_y + 0.012)
    nostril_x, nostril_z = 0.0135, nose_z - 0.009
    if _rim.sum() >= 20:
        nostril_x = float(np.mean(np.abs(verts[_rim, 0])))
        nostril_z = float(np.mean(verts[_rim, 2]))
    print(f"[INFO] Mesh nostril opening: x=+/-{nostril_x*1000:.1f}mm "
          f"z={nostril_z:.4f} ({(nostril_z-nose_z)*1000:.1f}mm vs tip, "
          f"{int(_rim.sum())} rim verts)")
    head_verts = verts[verts[:, 2] > chin_z + 0.03]  # above shoulders/jaw
    head_half = float(np.abs(head_verts[:, 0]).max()) if len(head_verts) else 0.082
    eye_z = nose_z + 0.14 * head_h
    female = gender_value < 0.5
    # brow height above iris measured on renders vs photos (IOD=1):
    # female 0.277 vs 0.390, male 0.286 vs 0.342 -- brows painted
    # too low/close to the eyes. Raise the brow anchor band.
    brow_z = eye_z + (0.142 if female else 0.098) * head_h
    ear_z = float(ears[:, 2].mean()) if len(ears) else chin_z + 0.39 * head_h
    ear_x = float(np.abs(ears[:, 0]).mean()) if len(ears) else 0.87 * head_half
    print(f"[INFO] Mesh anchors: chin_z={chin_z:.3f} mouth_z={mouth_z:.3f} "
          f"nose_z={nose_z:.3f} eye_z={eye_z:.3f} ear=({ear_x:.3f},{ear_z:.3f}) "
          f"head_h={head_h:.3f} head_half={head_half:.3f}")
    # Iris anchor: when separate eyeballs are fitted, anchor the photo
    # eye (and the eye-opening mask) on the actual eyeball centre.
    # The nose-derived eye_z can sit ~9 mm below the socket (Dirk:
    # eye_z 1.607 vs eyeball centre 1.616), which painted a second
    # photo iris on the lower lid under the real eyeball. Brow height
    # keeps using eye_z -- brows were already correct.
    iris_cx, iris_cz = 0.39 * head_half, eye_z
    if mask_eyes:
        eye_obj = bpy.data.objects.get("Eyeballs")
        if eye_obj is not None:
            epts = [v.co for v in eye_obj.data.vertices]
            iris_cx = (max(abs(p.x) for p in epts)
                       + min(abs(p.x) for p in epts)) / 2
            iris_cz = (min(p.z for p in epts)
                       + max(p.z for p in epts)) / 2
            print(f"[INFO] Iris anchor from eyeballs: x=+/-{iris_cx:.3f} "
                  f"z={iris_cz:.3f} (nose-derived eye_z={eye_z:.3f})")

    # --- photo landmarks (real, or synthesized from calibrated box) ---
    lm = None
    if landmarks_path and os.path.isfile(landmarks_path):
        try:
            import json as _json
            lm = _json.load(open(landmarks_path))["landmarks"]
            print(f"[INFO] Using {len(lm)} facial landmarks from {landmarks_path}")
        except Exception as e:
            print(f"[WARNING] Landmarks unusable ({e}); synthesizing from face box")
    if lm is None:
        # fractions of a calibrated box: cx .50, chin_v .586, fore_v .256
        box = {"cx": 0.50, "chin": 0.586, "fore": 0.256, "half": 0.175}
        def synth(fx, fy):
            return {"x": box["cx"] + fx * box["half"],
                    "y": box["fore"] + fy * (box["chin"] - box["fore"])}
        lm = [synth(0, 0)] * 478
        frac = {152:(0,1),17:(0,.83),0:(0,.74),13:(0,.77),1:(0,.60),2:(0,.64),
                168:(0,.32),151:(0,.10),10:(0,0),468:(-.55,.34),473:(.55,.34),
                133:(-.27,.35),362:(.27,.35),33:(-.80,.34),263:(.80,.34),
                105:(-.75,.18),334:(.75,.18),70:(-.95,.24),300:(.95,.24),
                107:(-.28,.19),336:(.28,.19),55:(-.28,.23),285:(.28,.23),
                52:(-.75,.22),282:(.75,.22),46:(-.93,.27),276:(.93,.27),
                61:(-.42,.77),291:(.42,.77),93:(-1.0,.52),323:(1.0,.52),
                37:(-.13,.73),267:(.13,.73),39:(-.24,.75),269:(.24,.75),
                40:(-.32,.76),270:(.32,.76),84:(-.13,.82),314:(.13,.82),
                181:(-.23,.81),405:(.23,.81),91:(-.32,.79),321:(.32,.79),
                164:(0,.68),
                172:(-.85,.80),397:(.85,.80),98:(-.30,.63),327:(.30,.63),
                129:(-.36,.60),358:(.36,.60),64:(-.22,.62),294:(.22,.62),
                127:(-1.05,.35),356:(1.05,.35),50:(-.78,.55),280:(.78,.55),
                159:(-.55,.30),386:(.55,.30),145:(-.55,.39),374:(.55,.39)}
        for i, (fx, fy) in frac.items():
            lm[i] = synth(fx, fy)
    def P(i):
        return (lm[i]["x"], lm[i]["y"])  # photo u, v-from-top
    # photo ear centres: oval-side landmarks sit at eye level; ears sit
    # lower, between eye and mouth level, slightly outside the oval.
    ear_v = (P(468)[1] + P(61)[1]) / 2
    ear_photo_r = (P(127)[0] - 0.01, ear_v)   # photo-left  = mesh -x
    ear_photo_l = (P(356)[0] + 0.01, ear_v)   # photo-right = mesh +x

    # --- anchor pairs: mesh (x, z) -> photo (u, v). Mesh +x is the
    # subject's left, which is photo-right in a frontal photo. ---
    hw = head_half
    # lip height measured: female render +23% vs photo, Dirk -24%
    # (full beard hides the lower lip from the detector, so that
    # number was never a clean lip-height reading). The male 1.35
    # lip scale painted the friend's thin lips at +109% height /
    # +20% width with the centre pulled up into a dome. Both
    # genders now compress the upper-lip band (Dirk on Puja: "de
    # bovenlip minder extreem", centre too high, colour fine) and
    # the male lower-lip scale drops to ~neutral. Env overrides
    # for A/B tests: MPFB_LIP_SCALE / MPFB_LIP_TOP_SCALE /
    # MPFB_MOUTH_WIDTH_SCALE.
    lip_scale = float(os.environ.get(
        "MPFB_LIP_SCALE", "0.80" if female else "0.60"))
    mouth_raise = 0.010 * head_h if female else 0.0
    lip_top_scale = float(os.environ.get(
        "MPFB_LIP_TOP_SCALE", "0.45" if female else "0.70"))
    mouth_width_scale = float(os.environ.get(
        "MPFB_MOUTH_WIDTH_SCALE", "0.85" if female else "0.88"))
    lip_top_a = mouth_z + (lip_top_z - mouth_z) * lip_top_scale + mouth_raise
    lip_bot_a = mouth_z + (lip_bot_z - mouth_z) * lip_scale + mouth_raise
    pairs = [
        ((0, chin_z), P(152)),
        ((0, lip_bot_a), P(17)),
        ((0, lip_top_a), P(0)),
        # Nose anchors: the mesh tip (front-most vertex) sits ~0.05
        # head heights above where the photo tip reads frontally, so
        # anchoring tip->photo-tip stretched the nostril band ~3x
        # vertically (huge dark nostril ovals = "pig's nose"). Anchor
        # the frontal tip bottom (nose_z-0.025) to the photo tip and
        # pin alar/nostril landmarks at their mesh positions.
        ((0, nose_z + (-0.013 if female else 0.002) * head_h), P(1)),
        ((0, nose_z + (-0.063 if female else -0.048) * head_h), P(2)),
        # philtrum centre (164): pins the under-nose -> upper-lip
        # transition; without it the TPS stretched that band (Puja:
        # dark shadow shelf under the nose; Dirk: skin gap between
        # nostrils and moustache, moustache painted thin/wavy).
        # (female: this anchor regressed mouth width -2% -> +9%, so
        # it is only added for the male below via pairs.append)
        # glabella sits just above eye level in the photo (~0.01-0.02
        # head heights above the iris), NOT just below the brows.
        # Anchoring it at eye+0.07 forced the TPS to stretch the band
        # between glabella and brow ~3x near the centre, peaking the
        # inner brows up into an amazed/sad expression.
        ((0, eye_z + 0.035 * head_h), P(168)),
        # forehead landmark is ~0.06 head heights above the brow top;
        # the old chin+0.68 anchor sat ~0.09 above it and stretched
        # the skin/brow hairs above the brow line.
        ((0, brow_z + 0.055 * head_h), P(151)),
        ((0, chin_z + (0.79 if female else 0.76) * head_h), P(10)),
    ]
    # (mesh |x|, mesh z, photo-right landmark, photo-left landmark)
    side = [
        # eye width measured +10% both, male eye height +47%:
        # corners pulled in, male lid anchors closer to eye line.
        # Iris x follows the (possibly shifted) eyeball centre.
        (iris_cx, eye_z, 473, 468),            # iris centres
        (iris_cx, eye_z + (0.035 if female else 0.022) * head_h, 386, 159),
        (iris_cx, eye_z - (0.035 if female else 0.022) * head_h, 374, 145),
        (0.175 * hw, eye_z, 362, 133),         # inner eye corners
        (0.535 * hw, eye_z + 0.01 * head_h, 263, 33),  # outer corners
        # Brow band, top AND bottom edges anchored separately.
        # Previously only brow-mid (x=0.40*hw, almost above the iris
        # anchor at 0.39*hw) and brow-outer were anchored, with no
        # inner-brow anchor at all: the TPS extrapolated the inner
        # brow to x~0.13*hw and ~0.03 head heights ABOVE the brow
        # line (peaked inner ends, strong downward slope, mid-brow
        # thickness compressed to ~0.015 head heights = thin brows).
        # Photo geometry: brow mid is well lateral to the iris
        # (~1.3x the iris offset), inner brow top sits slightly
        # below brow mid, tail drops ~0.04-0.05 below mid.
        (0.20 * hw, brow_z - (0.025 if female else 0.010) * head_h, 336, 107),
        (0.50 * hw, brow_z, 334, 105),                  # brow mid top
        (0.68 * hw, brow_z - (0.038 if female else 0.075) * head_h, 300, 70),
        (0.20 * hw, brow_z - (0.055 if female else 0.032) * head_h, 285, 55),
        (0.50 * hw, brow_z - (0.028 if female else 0.020) * head_h, 282, 52),
        (0.66 * hw, brow_z - (0.050 if female else 0.075) * head_h, 276, 46),
        # mouth width measured: female +12%, Dirk -3%, friend +20%
        (mouth_half * mouth_width_scale, mouth_z + mouth_raise,
         291, 61),                             # mouth corners
        # female wing/alar anchors: widened in 11th pass when nose
        # width measured -10%, but Dirk (15th pass) reads the nose
        # ~2x too wide visually -- the anchors spread the photo's
        # dark nostril/groove texture over a far wider mesh span
        # than the photo nose. Pulled back in.
        ((0.27 if female else 0.24) * hw, nose_z + (-0.055 if female else -0.040) * head_h, 327, 98),
        ((0.31 if female else 0.28) * hw, nose_z + (-0.045 if female else -0.032) * head_h, 358, 129),
        (nostril_x, nostril_z, 294, 64),  # measured mesh opening
        # NOTE: philtrum side anchors (37/267 at 0.13*hw) were tried
        # in tenth pass iteration 1 and wrecked both mouths (lip
        # height +39% F, moustache/lips smeared M) -- do not re-add.
        (0.68 * hw, chin_z + 0.36 * head_h, 280, 50),  # cheekbones
        ((0.78 if female else 0.82) * hw, ear_z, 323, 93),  # cheek silh.
        ((0.65 if female else 0.75) * hw, chin_z + 0.17 * head_h,
         397, 172),                            # jaw silhouette
    ]
    if not female:
        pairs.append(((0, (nose_z - 0.048 * head_h + lip_top_a) / 2),
                      P(164)))
    for mx, mz, idx_r, idx_l in side:
        pairs.append(((mx, mz), P(idx_r)))
        pairs.append(((-mx, mz), P(idx_l)))
    # Lip ring side anchors. With only centre (0/17) + corners
    # anchored, the TPS interpolated the upper-lip boundary as a
    # smooth dome: centre pulled up, and on the men the moustache
    # band above it warped down into the lip and merged with it
    # (friend: detector read the moustache arch as the lip top).
    # Pin the outer lip ring at anatomically placed mesh positions
    # (x = fraction of the corner anchor, z = fraction of the
    # centre lip band) so the painted lip boundary follows the
    # photo ring and facial hair stays above it. This is NOT the
    # tenth-pass philtrum-side-anchor mistake (37/267 pinned at
    # philtrum height 0.13*hw, wrecking both mouths); here 37/267
    # sit at lip-top height, just above centre (Cupid peaks).
    # MPFB_LIP_RING_ANCHORS=0 disables for A/B tests.
    if os.environ.get("MPFB_LIP_RING_ANCHORS", "1") == "1":
        _cx = mouth_half * mouth_width_scale
        _up = lip_top_a - (mouth_z + mouth_raise)
        _dn = (mouth_z + mouth_raise) - lip_bot_a
        _mz = mouth_z + mouth_raise
        # (x frac, z offset from mouth centre, mesh+x lm, mesh-x lm)
        _ring = [
            (0.30, 1.12 * _up, 267, 37),    # Cupid peaks
            (0.58, 0.82 * _up, 269, 39),    # upper lip sides
            (0.76, 0.52 * _up, 270, 40),
            (0.30, -0.92 * _dn, 314, 84),   # lower lip sides
            (0.55, -0.78 * _dn, 405, 181),
            (0.75, -0.50 * _dn, 321, 91),
        ]
        for _fx, _dz, _ir, _il in _ring:
            pairs.append(((_fx * _cx, _mz + _dz), P(_ir)))
            pairs.append(((-_fx * _cx, _mz + _dz), P(_il)))
    pairs.append(((ear_x, ear_z), ear_photo_l))
    pairs.append(((-ear_x, ear_z), ear_photo_r))

    src = np.array([p[0] for p in pairs], float)
    dst = np.array([p[1] for p in pairs], float)
    # condition TPS: mesh coords in head-height units, origin at chin
    src_n = np.column_stack([src[:, 0] / head_h, (src[:, 1] - chin_z) / head_h])
    warp = _tps_fit(src_n, dst, lam=1e-7)
    resid = np.linalg.norm(warp(src_n) - dst, axis=1)
    print(f"[INFO] TPS anchors={len(pairs)} max residual={resid.max():.5f} "
          f"(photo-normalized units)")

    # --- rasterize photo into skin texture over head-triangle UVs ---
    # remap_uv_head_priority() has already given the head island ~79%
    # of the 2048x2048 atlas and warped it so the face band expands
    # further (~1400x1350 painted texels). Canvas stays
    # 2048 by default; FACE_TEXTURE_SIZE can still upscale it (cubic
    # resampling of the base skin, photo rasterized at native res).
    photo = bpy.data.images.load(input_image_path)
    pw, ph = photo.size
    photo_px = np.empty((ph, pw, 4), np.float32)
    photo.pixels.foreach_get(photo_px.ravel())
    # skin tone for inpainting the masked eye opening (cheek samples):
    # revealing the base skin texture there instead showed as an
    # orange/dark patch on the lids around the eyeball.
    skin_fill = np.mean([
        photo_px[int(np.clip((1 - P(i)[1]) * (ph - 1), 0, ph - 1)),
                 int(np.clip(P(i)[0] * (pw - 1), 0, pw - 1)), :3]
        for i in (50, 280)], axis=0)
    print(f"[INFO] Eye-mask skin fill RGB "
          f"{tuple(round(float(c) * 255) for c in skin_fill)}")
    # Moustache darkness in the photo philtrum band, relative to
    # cheek skin. The fixed-strength moustache fill (0.62) was
    # tuned on Dirk's full dark moustache (philtrum/cheek luminance
    # ~0.45); on the friend's light moustache (~0.78) it painted a
    # dark arch that merged nose, moustache and upper lip into one
    # dome. Scale the fill by how dark the photo band actually is.
    # MPFB_MOUSTACHE_FILL multiplies the result (0 disables).
    moustache_fill = 0.0
    moustache_ratio = 0.79
    if not female:
        _mcx = (P(61)[0] + P(291)[0]) / 2
        _mhw = abs(P(291)[0] - P(61)[0]) / 2
        _samples = []
        for _frac in (0.30, 0.55):
            _v = P(164)[1] + _frac * (P(0)[1] - P(164)[1])
            for _dx in (-0.35, 0.0, 0.35):
                _u = _mcx + _dx * _mhw
                _px = int(np.clip(_u * (pw - 1), 0, pw - 1))
                _py = int(np.clip((1 - _v) * (ph - 1), 0, ph - 1))
                _r = max(2, int(0.006 * pw))
                _samples.append(photo_px[max(_py - _r, 0):_py + _r + 1,
                                         max(_px - _r, 0):_px + _r + 1,
                                         :3].reshape(-1, 3).mean(axis=0))
        _ratio = float(np.mean(_samples) / max(float(skin_fill.mean()), 1e-6))
        moustache_ratio = _ratio
        moustache_fill = 0.62 * float(np.clip((0.82 - _ratio) / 0.35, 0, 1))
        moustache_fill *= float(os.environ.get("MPFB_MOUSTACHE_FILL", "1"))
        print(f"[INFO] Photo moustache band luminance/cheek={_ratio:.2f} "
              f"-> moustache fill strength {moustache_fill:.2f}")
    base_img = tex_node.image
    bw, bh = base_img.size
    target = int(os.environ.get("FACE_TEXTURE_SIZE", "2048"))
    sw = max(bw, target); sh = max(bh, target * bh // bw) if bw else target
    base_px = np.empty((bh, bw, 4), np.float32)
    base_img.pixels.foreach_get(base_px.ravel())
    print(f"[INFO] Skin texture {bw}x{bh} -> canvas {sw}x{sh}, photo {pw}x{ph}")
    skin_px = _resize_cubic(base_px, sh, sw) if (sw, sh) != (bw, bh) else base_px
    del base_px
    # Tone-match the base skin to the photo cheek tone: the stock
    # skin (e.g. middleage_african_female for Puja) is far darker
    # than her photo face, so neck/body read as a different person
    # under the painted face. Per-channel gain toward skin_fill,
    # damped (exponent 0.8) and clipped; face paint covers the rest.
    _lum = skin_px[:, :, :3].mean(axis=2)
    _sel = (_lum > 0.03) & (_lum < 0.85)
    if _sel.sum() > 1000:
        _med = np.median(skin_px[:, :, :3][_sel], axis=0)
        _gain = np.clip(skin_fill / np.maximum(_med, 1e-4), 0.65, 1.7) ** 0.8
        skin_px[:, :, :3] = np.clip(skin_px[:, :, :3] * _gain, 0, 1)
        print(f"[INFO] Base skin tone match: median "
              f"{tuple(round(float(c) * 255) for c in _med)} -> gain "
              f"{tuple(round(float(c), 2) for c in _gain)}")
    skin_img = bpy.data.images.new("skin_with_photo_face", width=sw, height=sh,
                                   alpha=True)
    try:
        skin_img.colorspace_settings.name = base_img.colorspace_settings.name
    except Exception:
        pass
    out_px = skin_px.copy()
    alpha_buf = np.zeros((sh, sw), np.float32)

    mesh.calc_loop_triangles()
    uv_data = mesh.uv_layers.active.data
    ear_idx = set()
    g = human.vertex_groups.get("ears")
    if g is not None:
        ear_idx = {v.index for v in mesh.vertices
                   for ge in v.groups if ge.group == g.index and ge.weight > 0.5}
    # Mask must cover both the photo iris (painted at eye_z) and the
    # eyeball opening (iris_cz); they can be ~9 mm apart (Dirk).
    # Moving the TPS eye anchors up to the eyeball instead compressed
    # the eye-to-brow band and made the brows wavy, so anchors stay.
    mask_cx = iris_cx
    mask_cz = (eye_z + iris_cz) / 2
    mask_rz = (0.036 * head_h + abs(iris_cz - eye_z) / 2) * float(os.environ.get('MPFB_EYE_MASK_RZ_SCALE', '2.0'))
    painted_tris = 0
    for tri in mesh.loop_triangles:
        idx = list(tri.vertices)
        pos = verts[idx]
        if pos[:, 2].min() < chin_z - (0.03 if female else 0.060) \
                or np.abs(pos[:, 0]).max() > hw + 0.01:
            continue
        if normals[idx, 1].mean() > 0.35:  # back of head
            continue
        is_ear = all(i in ear_idx for i in idx)
        uvs = np.array([tuple(uv_data[li].uv) for li in tri.loops], float)
        if np.ptp(uvs[:, 0]) > 0.5 or np.ptp(uvs[:, 1]) > 0.5:
            continue  # UV seam triangle
        px = uvs[:, 0] * (sw - 1); py = uvs[:, 1] * (sh - 1)
        x0, x1 = max(int(np.floor(px.min())), 0), min(int(np.ceil(px.max())), sw - 1)
        y0, y1 = max(int(np.floor(py.min())), 0), min(int(np.ceil(py.max())), sh - 1)
        if x1 < x0 or y1 < y0:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1 + 1), np.arange(y0, y1 + 1))
        den = (py[1] - py[2]) * (px[0] - px[2]) + (px[2] - px[1]) * (py[0] - py[2])
        if abs(den) < 1e-9:
            continue
        w0 = ((py[1] - py[2]) * (gx - px[2]) + (px[2] - px[1]) * (gy - py[2])) / den
        w1 = ((py[2] - py[0]) * (gx - px[2]) + (px[0] - px[2]) * (gy - py[2])) / den
        w2 = 1 - w0 - w1
        inside = (w0 >= -0.02) & (w1 >= -0.02) & (w2 >= -0.02)
        if not inside.any():
            continue
        W = np.stack([w0, w1, w2], -1)[inside]              # (M,3)
        mpos = W @ pos                                      # mesh xyz
        mnrm = W @ normals[idx]
        facing = -mnrm[:, 1]                                # front = -Y
        eye_photo_factor = None
        blend_fill = None
        if is_ear:
            # paint ear skin from just inside the photo ear (avoids
            # earring/hair): sample toward face centre from ear anchor
            side_sign = np.sign(mpos[:, 0])
            eu = np.where(side_sign > 0, ear_photo_l[0] - 0.035,
                          ear_photo_r[0] + 0.035)
            ev = np.full(len(mpos), ear_v)
            alpha = np.full(len(mpos), 0.85)
            # feather ear top/bottom edges
            ez = (mpos[:, 2] - (ear_z - 0.13 * head_h)) / (0.26 * head_h)
            alpha *= np.clip(np.sin(np.clip(ez, 0, 1) * np.pi), 0, 1) ** 0.5
            pu, pv = eu, ev
        else:
            pts_n = np.column_stack([mpos[:, 0] / head_h,
                                     (mpos[:, 2] - chin_z) / head_h])
            uv_photo = warp(pts_n)
            pu, pv = uv_photo[:, 0], uv_photo[:, 1]
            # Dirk: "texture bij de neus 3 of 4 keer zo breed; nu
            # 4 neusgaten in plaats van 2" -- painted nostril slits
            # at the mesh rim plus geometry fold shading near the
            # columella read as two separate dark pairs. Stretch the
            # photo texture horizontally in a localized nose band
            # (compress sample u toward the photo nose centre) so
            # the photo nostril spans the full mesh nose width and
            # merges with the geometry opening as one nostril/side.
            _nw = float(os.environ.get("NOSE_TEXTURE_WIDEN",
                                       "1.0" if female else "1.05"))
            if _nw > 1.0:
                _nzn = (mpos[:, 2] - chin_z) / head_h
                _noz2 = (nostril_z - chin_z) / head_h
                _w = np.exp(-((_nzn - (_noz2 + 0.012)) / 0.034) ** 2) \
                    * np.exp(-(mpos[:, 0] / 0.027) ** 2)
                _cu = P(1)[0]
                pu = _cu + (pu - _cu) / (1.0 + (_nw - 1.0) * _w)
            if True:
                # 22nd pass: Dirk annotated green (inner, texture
                # groove edge |x|~11mm) vs red (outer contour
                # |x|~19mm) and clarified red is the correct size,
                # green/texture is too narrow. Widen the texture
                # mapping in the groove band BELOW the nostril row
                # (philtrum/nasolabial, ending above the lip) so the
                # texture groove edge lands on the red/model
                # contour. Model geometry untouched.
                # 23rd pass: same control for the female path
                # (Puja), separate env/default.
                _gw_def = "1.0" if female else str(round(float(
                    np.clip(1.4 + (moustache_ratio - 0.45) / 0.34 * 0.3,
                            1.4, 1.7)), 3))
                _gw2 = float(os.environ.get(
                    "MPFB_FEMALE_GROOVE_TEXTURE_WIDEN", _gw_def)
                    if female else os.environ.get(
                    "MPFB_MALE_GROOVE_TEXTURE_WIDEN", _gw_def))
                if _gw2 > 1.0:
                    _nzn = (mpos[:, 2] - chin_z) / head_h
                    _noz2 = (nostril_z - chin_z) / head_h
                    _w = np.exp(-((_nzn - (_noz2 - 0.085)) / 0.075) ** 2) \
                        * np.exp(-(mpos[:, 0] / 0.030) ** 2) \
                        * np.clip((_nzn - (_noz2 - 0.120)) / 0.035, 0, 1)
                    _cu = P(1)[0]
                    pu = _cu + (pu - _cu) / (1.0 + (_gw2 - 1.0) * _w)
            # feather: facing ratio + silhouette + chin/forehead edges
            nz = (mpos[:, 2] - chin_z) / head_h
            a_face = np.clip((facing - 0.05) / 0.45, 0, 1)
            # beard region (below the mouth): relax the facing feather
            # so a beard wraps the jaw sides instead of fading into a
            # goatee; harmless for clean-shaven faces (skin on skin)
            beard_zone = np.clip((0.30 - nz) / 0.15, 0, 1)
            a_face = np.maximum(a_face, beard_zone *
                                np.clip((facing + 0.25) / 0.45, 0, 1))
            # taper painted width above the brows so photo hair at the
            # temples does not paint onto the scalp sides
            side_limit = hw * (1 - 0.45 * np.clip((nz - 0.55) / 0.25, 0, 1))
            # below the jawline the head narrows into the neck: taper
            # the painted width so beard colour cannot spill onto the
            # neck sides (jaw anchor sits at nz=0.17, 0.71*hw)
            # male beard is broad and long in the photo (jaw width
            # -7%, iris-chin -6% in render): keep more width low
            # down and let it paint below the geometry chin onto
            # the front neck, where the photo beard actually hangs
            _low = (0.42, 0.38) if female else (0.46, 0.36)
            side_limit = np.minimum(
                side_limit, hw * (_low[0] + _low[1] * np.clip(nz / 0.17, 0, 1)))
            a_side = np.clip((side_limit + 0.005 - np.abs(mpos[:, 0])) / 0.022, 0, 1)
            # keep full alpha down to the chin (beard bottom), but cut
            # off sharply below it so TPS extrapolation cannot smear
            # beard/hair colour onto the neck
            _cut = 0.005 if female else 0.008
            a_vert = (np.clip((nz + _cut) / 0.02, 0, 1)
                      * np.clip((0.94 - nz) / 0.10, 0, 1))
            alpha = a_face * a_side * a_vert
            eye_photo_factor = None
            if mask_eyes:
                # Separate eyeball geometry sits in the socket; do not
                # paint the photo eye (dark iris/lashes) onto the
                # eyelid skin inside the opening, or it shows as a
                # dark half-closed band around/over the eyeball.
                # Ellipse over the eye opening (inner corner 0.16*hw,
                # outer 0.58*hw, lids eye_z +/- 0.035*head_h in the
                # anchor set), feathered so the lash line / socket
                # shadow at the rim still paints.
                # mask_cx/mask_cz are the actual eyeball centre, not
                # the TPS eye anchor: they can differ by ~9 mm (Dirk),
                # and a mask centred on the anchor left base skin
                # showing on the lower lid below the eyeball.
                ex = (np.abs(mpos[:, 0]) - mask_cx) / (0.21 * hw)
                ez = (mpos[:, 2] - mask_cz) / mask_rz
                ed = np.sqrt(ex * ex + ez * ez)
                t = np.clip((ed - float(os.environ.get('MPFB_EYE_MASK_INNER', '0.55'))) / float(os.environ.get('MPFB_EYE_MASK_FEATHER', '0.30')), 0, 1)
                # 1 = paint photo, 0 = inpaint with photo skin tone.
                # Alpha itself is NOT reduced: reducing it revealed
                # the base skin texture (orange/dark) on the lids.
                eye_photo_factor = t * t * (3 - 2 * t)
            # Under-eye: photo bags/wrinkles stretch vertically on
            # the mesh and read far stronger than in the photo;
            # soften toward skin tone (both avatars).
            _ue = (1.0 - 0.35 * detail) * float(os.environ.get('MPFB_UNDER_EYE_BLEND', '0.70')) * np.exp(-((np.abs(mpos[:, 0]) - iris_cx) / 0.020) ** 2) \
                * np.exp(-((mpos[:, 2] - (eye_z - 0.060 * head_h))
                            / (0.035 * head_h)) ** 2)
            # eye corners: dark lash texture at the canthi makes
            # the opening read wider/taller than the photo almond
            _ec = (1.0 - 0.35 * detail) * (0.45 if female else 0.55) * np.maximum(
                np.exp(-((np.abs(mpos[:, 0]) - 0.048) / 0.009) ** 2),
                np.exp(-((np.abs(mpos[:, 0]) - 0.017) / 0.007) ** 2)) \
                * np.exp(-((mpos[:, 2] - eye_z) / (0.030 * head_h)) ** 2)
            blend_fill = np.maximum(_ue, _ec)
            if not female:
                # pale vertical highlight streak on the lower lip
                _ll = soften_keep * 0.30 * np.exp(-(mpos[:, 0] / 0.012) ** 2) \
                    * np.exp(-((mpos[:, 2] - (mouth_z - 0.018))
                                / 0.012) ** 2)
                blend_fill = np.maximum(blend_fill, _ll)
            if female:
                # (a) brown philtrum smudge right of the nose: a
                # photo mole/shadow stretched by TPS asymmetry.
                # (b) red turtleneck/coat sampled below the chin
                # onto the jaw/neck (stripe along the jaw edge).
                _ph = soften_keep * 0.75 * np.exp(-((mpos[:, 0] - 0.016) / 0.010) ** 2) \
                    * np.exp(-((nz - 0.255) / 0.045) ** 2)
                _nk = np.maximum(
                    0.85 * np.clip((0.07 - nz) / 0.07, 0, 1),
                    0.85 * np.clip((0.18 - nz) / 0.12, 0, 1)
                    * np.clip((np.abs(mpos[:, 0]) - 0.020) / 0.018, 0, 1))
                # nostril darkness softened strongly (tenth pass:
                # photo nostrils are horizontal slit shadows under a
                # flat base, render showed tall black ovals) plus the
                # dark shadow shelf across the philtrum under the
                # nose, which the photo does not have.
                _noz = (nostril_z - chin_z) / head_h
                _no = soften_keep * 0.35 * np.exp(-((np.abs(mpos[:, 0]) - nostril_x) / 0.009) ** 2) \
                    * np.exp(-((nz - _noz) / 0.030) ** 2)
                # erase the old misregistered slit band above the
                # opening (nz~0.303, on the front of the lobule) so
                # no second dark nostril remains there
                _old = 0.92 * np.exp(-((np.abs(mpos[:, 0]) - 0.0135) / 0.010) ** 2) \
                    * np.exp(-((nz - 0.303) / 0.014) ** 2) \
                    * np.clip(((nz - _noz) - 0.012) / 0.012, 0, 1)
                _no = np.maximum(_no, _old)
                _un = (1.0 - 0.50 * detail) * 0.88 * np.exp(-(mpos[:, 0] / 0.020) ** 2) \
                    * np.exp(-((nz - 0.268) / 0.024) ** 2)
                _ag = soften_keep * 0.90 * np.exp(-((np.abs(mpos[:, 0]) - 0.030) / 0.014) ** 2) \
                    * np.exp(-((nz - 0.285) / 0.060) ** 2)
                _ps = (1.0 - 0.50 * detail) * 0.88 * np.exp(-(mpos[:, 0] / 0.019) ** 2) \
                    * np.exp(-((nz - 0.262) / 0.022) ** 2)
                # 15th pass: lateral shadow band at nostril/philtrum
                # height extending to the cheeks is what makes the
                # nose read ~2x too wide; inpaint it to skin outside
                # the compact nose span.
                _lat = soften_keep * 0.92 * np.clip((np.abs(mpos[:, 0]) - float(os.environ.get('MPFB_FEMALE_LATERAL_X_MM', '10.0')) / 1000.0) / 0.012, 0, 1) \
                    * np.exp(-((nz - 0.285) / 0.045) ** 2)
                blend_fill = np.maximum(np.maximum(_ph, _nk),
                                        np.maximum(blend_fill,
                                                   np.maximum(_no,
                                                              np.maximum(_un, np.maximum(_ag, np.maximum(_ps, _lat))))))
            if not female:
                # soften exposed nostril darkness above the moustache
                _noz = (nostril_z - chin_z) / head_h
                _no = soften_keep * 0.55 * np.exp(-((np.abs(mpos[:, 0]) - nostril_x) / 0.011) ** 2) \
                    * np.exp(-((nz - _noz) / 0.028) ** 2)
                blend_fill = np.maximum(blend_fill, _no)
                # Twenty-first pass: Dirk's 4 red lines on the
                # friend zoom mark two contours per side below
                # the nostril -- inner texture philtrum/groove
                # edge at |x|~10 mm (photo position) and an outer
                # dark groove/shadow contour at |x|~18.5 mm.
                # Filling the model groove forward (3/6/9 mm
                # tested) barely changed the render. 22nd pass:
                # Dirk clarified the RED outer contour is the
                # correct size and the green/texture groove is
                # too narrow -- so this inpaint (which erased
                # the outer contour) is now OFF by default and
                # the texture groove is widened outward to the
                # red/model contour instead (see
                # MPFB_MALE_GROOVE_TEXTURE_WIDEN above).
                _gi = float(os.environ.get(
                    "MPFB_MALE_GROOVE_INPAINT", "0"))
                _gx = float(os.environ.get(
                    "MPFB_MALE_GROOVE_INPAINT_X_MM", "13.0"))
                if _gi > 0:
                    _lat_m = _gi * np.clip(
                        (np.abs(mpos[:, 0]) - _gx / 1000.0) / 0.008,
                        0, 1) * np.exp(
                        -((nz - (_noz - 0.055)) / 0.045) ** 2)
                    blend_fill = np.maximum(blend_fill, _lat_m)
        # bilinear photo sample (photo pixels are bottom-up in bpy)
        fx = np.clip(pu, 0, 1) * (pw - 1)
        fy = np.clip(1 - pv, 0, 1) * (ph - 1)
        ix = np.floor(fx).astype(int); iy = np.floor(fy).astype(int)
        ix1 = np.minimum(ix + 1, pw - 1); iy1 = np.minimum(iy + 1, ph - 1)
        tx = (fx - ix)[:, None]; ty = (fy - iy)[:, None]
        colour = (photo_px[iy, ix, :3] * (1 - tx) * (1 - ty)
                  + photo_px[iy, ix1, :3] * tx * (1 - ty)
                  + photo_px[iy1, ix, :3] * (1 - tx) * ty
                  + photo_px[iy1, ix1, :3] * tx * ty)
        if eye_photo_factor is not None:
            f = eye_photo_factor[:, None]
            # inpaint with skin tone, shaded by the photo's local
            # luminance so lid wrinkles/shadow still show instead of
            # a flat patch
            lum = colour.mean(axis=1, keepdims=True)
            fill = skin_fill[None, :] * np.clip(
                lum / max(float(skin_fill.mean()), 1e-6), float(os.environ.get('MPFB_EYE_FILL_LUM_LO','0.97')), 1.08)
            colour = colour * f + fill * (1 - f)
        if blend_fill is not None:
            lum = colour.mean(axis=1, keepdims=True)
            _lo, _hi = (0.94, float(os.environ.get(
                "MPFB_FEMALE_FILL_LIGHTEN", "1.30"))) if female else \
                (0.82, float(os.environ.get(
                    "MPFB_MALE_FILL_LIGHTEN", "1.20")))
            # detail: stop flattening luminance in the fill
            _lo = 1.0 + (_lo - 1.0) * soften_keep
            _hi = 1.0 + (_hi - 1.0) * soften_keep
            fill = skin_fill[None, :] * np.clip(
                lum / max(float(skin_fill.mean()), 1e-6), _lo, _hi)
            f = blend_fill[:, None]
            colour = colour * (1 - f) + fill * f
        if not is_ear and not female and moustache_fill > 0.01:
            # moustache fill: photo moustache reaches the nose base;
            # render left a pale skin gap under the nostrils. Darken
            # + desaturate the philtrum band toward moustache tone.
            # Strength is adaptive (see moustache_fill above): a
            # light moustache gets almost no fill, so no dark arch
            # is painted over the upper lip. Centred on the
            # philtrum anchor height, narrower than before.
            _nz2 = (mpos[:, 2] - chin_z) / head_h
            _phil_nz = ((nose_z - 0.048 * head_h + lip_top_a) / 2
                        - chin_z) / head_h
            _mf = moustache_fill * np.exp(-(mpos[:, 0] / 0.020) ** 2) \
                * np.exp(-((_nz2 - _phil_nz) / 0.020) ** 2)
            _grey = colour.mean(axis=1, keepdims=True) * 0.45
            colour = colour * (1 - _mf[:, None]) + _grey * _mf[:, None]

        if not is_ear:
            # Paint nostril slit shadows centred exactly on the
            # measured mesh opening (nostril_x, nostril_z), so the
            # dark texture nostril coincides with the geometry fold
            # instead of sitting ~6.5 mm above it on the lobule.
            _nz2 = (mpos[:, 2] - chin_z) / head_h
            _noz = (nostril_z - chin_z) / head_h
            _nw2 = float(os.environ.get("NOSE_TEXTURE_WIDEN",
                                        "1.0" if female else "1.05"))
            _ns = (0.85 if female else float(os.environ.get(
                "MPFB_MALE_NOSTRIL_STRENGTH", "0.75"))) \
                * np.exp(-((np.abs(mpos[:, 0]) - nostril_x)
                            / ((float(os.environ.get(
                                "MPFB_FEMALE_NOSTRIL_SIGMA_MM", "4.0"))
                                / 1000.0 if female else
                               float(os.environ.get(
                                   "MPFB_MALE_NOSTRIL_SIGMA_MM", "8.5"))
                               / 1000.0)
                               * (1.0 + 0.30 * max(_nw2 - 1.0, 0.0)))) ** 2) \
                * np.exp(-((_nz2 - _noz) / 0.0095) ** 2)
            _dark = np.array([0.14, 0.08, 0.06]) if female \
                else np.array([0.10, 0.07, 0.06])
            colour = colour * (1 - _ns[:, None]) + _dark * _ns[:, None]
            if female:
                # keep a lit columella between the widened nostrils
                # so they read as two, not one shadow band
                _col = 0.55 * np.exp(-(mpos[:, 0] / 0.0035) ** 2) \
                    * np.exp(-((_nz2 - _noz) / 0.012) ** 2)
                colour = colour * (1 - _col[:, None]) \
                    + skin_fill[None, :] * _col[:, None]
        if not is_ear and female:
            _nz2 = (mpos[:, 2] - chin_z) / head_h
            # NOTE: Dirk confirmed upper-lip colour is fine; only
            # the centre peak height was wrong (fixed in geometry/
            # anchors). Keep this red-muting exactly as before.
            _lip = (1.0 - 0.5 * detail) * 0.85 * np.exp(-(mpos[:, 0] / 0.026) ** 2) \
                * np.exp(-((_nz2 - 0.242) / 0.013) ** 2)
            _muted = colour.copy()
            _muted[:, 0] = colour[:, 0] * 0.68 + colour[:, 1] * 0.32
            colour = colour * (1 - _lip[:, None]) + _muted * _lip[:, None]
        ys, xs = np.nonzero(inside)
        ys = ys + y0; xs = xs + x0
        a = np.clip(alpha, 0, 1) * (0.97 + 0.03 * detail)
        keep = a > alpha_buf[ys, xs]
        if keep.any():
            ys, xs, a, colour = ys[keep], xs[keep], a[keep], colour[keep]
            out_px[ys, xs, :3] = (skin_px[ys, xs, :3] * (1 - a[:, None])
                                  + colour * a[:, None])
            alpha_buf[ys, xs] = a
            painted_tris += 1
    if detail > 0:
        # Reinject photo high frequencies: unsharp mask over the
        # painted head region only (alpha>0.5), amount scales with
        # detail. Separable box blur, radius 2 texels.
        _amt = 0.40 * detail
        _src = out_px[:, :, :3].copy()
        _blur = _src.copy()
        for _ax in (0, 1):
            _acc = np.zeros_like(_blur)
            for _k in range(-2, 3):
                _acc += np.roll(_blur, _k, axis=_ax)
            _blur = _acc / 5.0
        _mask = (alpha_buf > 0.5)[:, :, None]
        out_px[:, :, :3] = np.where(
            _mask, np.clip(_src + _amt * (_src - _blur), 0, 1), _src)
        print(f"[INFO] Detail unsharp reinjection amount {_amt:.2f}")
    skin_img.pixels.foreach_set(out_px.ravel())
    skin_img.update()
    tex_node.image = skin_img
    # bbox within the head-priority region only (u < 0.805 after the UV
    # remap); interior mouth/teeth triangles live in the body strip
    ys, xs = np.nonzero(alpha_buf[:, :int(0.805 * sw)] > 0.5)
    if len(xs):
        print(f"[INFO] Painted face region (head island): "
              f"{xs.max() - xs.min() + 1}x{ys.max() - ys.min() + 1} texels "
              f"of {sw}x{sh} canvas (alpha>0.5 bbox)")
    print(f"[INFO] Face texture projected (landmark TPS): {painted_tris} "
          f"head triangles painted from {input_image_path}")
    return mat, (0.76, 0.57, 0.47, 1.0)

def main():
    args = parse_args()
    clean_scene()

    if args["clothing_fit"]:
        run_clothing_fit(args)
        return

    if args["hair_fit"]:
        run_hair_fit(args)
        return

    if args["shoes_fit"]:
        run_shoes_fit(args)
        return

    if args["glasses_fit"]:
        run_glasses_fit(args)
        return

    if args["skin_fit"]:
        run_skin_fit(args)
        return

    if args["mpfb_live"]:
        eye_material = choose_eye_material(args["image"], args["landmarks"])
        human = generate_mpfb_human(args["gender_value"], args["age"], args["weight"], custom_skin=args["skin_fit"], eye_material=eye_material)
    else:
        human = append_donor_body(args["donor"], args["object"])
        mpfb_module = _find_mpfb_module_name()
        _configure_mpfb_asset_root(mpfb_module)
        _fit_skin_to_human(mpfb_module, human, args["skin_fit"] if args["skin_fit"] else os.environ.get("MPFB_DEFAULT_SKIN", "middleage_african_female"))

    recenter_mesh_x(human)
    remap_uv_head_priority(human)
    project_face_texture(human, args["image"], landmarks_path=args["landmarks"], output_path=args["output"],
                         mask_eyes=bpy.data.objects.get("Eyeballs") is not None,
                         gender_value=args["gender_value"])

    # JPEG for the skin texture: PNG embedding was 4.3-5.0 MB of the
    # GLB; JPEG q92 keeps face detail at a fraction of the size.
    # Skin alpha is unused, so losing the alpha channel is harmless.
    bpy.ops.export_scene.gltf(
        filepath=args["output"],
        export_format='GLB',
        export_materials='EXPORT',
        export_yup=True,
        export_apply=False,
        export_skins=True,
        export_morph=True,
        export_image_format='JPEG',
        export_jpeg_quality=92 + int(round(5 * float(min(max(float(os.environ.get('MPFB_DETAIL', '0.85')), 0.0), 1.0)))),
    )


if __name__ == "__main__":
    main()
