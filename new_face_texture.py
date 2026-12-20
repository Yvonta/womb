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


def project_face_texture(human, input_image_path, landmarks_path=None, output_path=None):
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
                         & (verts[:, 2] > z_top - 0.35)]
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
    head_verts = verts[verts[:, 2] > chin_z - 0.02]
    head_half = float(np.abs(head_verts[:, 0]).max()) if len(head_verts) else 0.082
    eye_z = nose_z + 0.14 * head_h
    brow_z = eye_z + 0.10 * head_h
    ear_z = float(ears[:, 2].mean()) if len(ears) else chin_z + 0.39 * head_h
    ear_x = float(np.abs(ears[:, 0]).mean()) if len(ears) else 0.87 * head_half
    print(f"[INFO] Mesh anchors: chin_z={chin_z:.3f} mouth_z={mouth_z:.3f} "
          f"nose_z={nose_z:.3f} eye_z={eye_z:.3f} ear=({ear_x:.3f},{ear_z:.3f}) "
          f"head_h={head_h:.3f} head_half={head_half:.3f}")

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
                105:(-.62,.18),334:(.62,.18),70:(-.92,.24),300:(.92,.24),
                61:(-.42,.77),291:(.42,.77),93:(-1.0,.52),323:(1.0,.52),
                172:(-.85,.80),397:(.85,.80),98:(-.30,.63),327:(.30,.63),
                127:(-1.05,.35),356:(1.05,.35),50:(-.78,.55),280:(.78,.55)}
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
    pairs = [
        ((0, chin_z), P(152)),
        ((0, lip_bot_z), P(17)),
        ((0, lip_top_z), P(0)),
        ((0, nose_z), P(1)),
        ((0, nose_z - 0.07 * head_h), P(2)),
        ((0, eye_z + 0.07 * head_h), P(168)),
        ((0, chin_z + 0.68 * head_h), P(151)),
        ((0, chin_z + 0.80 * head_h), P(10)),
    ]
    # (mesh |x|, mesh z, photo-right landmark, photo-left landmark)
    side = [
        (0.39 * hw, eye_z, 473, 468),          # iris centres
        (0.16 * hw, eye_z, 362, 133),          # inner eye corners
        (0.58 * hw, eye_z + 0.01 * head_h, 263, 33),   # outer eye corners
        (0.40 * hw, brow_z, 334, 105),         # brow mid
        (0.62 * hw, brow_z - 0.02 * head_h, 300, 70),  # brow outer
        (mouth_half, mouth_z, 291, 61),        # mouth corners
        (0.20 * hw, nose_z - 0.05 * head_h, 327, 98),  # nose wings
        (0.68 * hw, chin_z + 0.36 * head_h, 280, 50),  # cheekbones
        (0.82 * hw, ear_z, 323, 93),           # cheek silhouette
        (0.71 * hw, chin_z + 0.17 * head_h, 397, 172), # jaw silhouette
    ]
    for mx, mz, idx_r, idx_l in side:
        pairs.append(((mx, mz), P(idx_r)))
        pairs.append(((-mx, mz), P(idx_l)))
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
    photo = bpy.data.images.load(input_image_path)
    pw, ph = photo.size
    photo_px = np.array(photo.pixels[:], dtype=np.float32).reshape(ph, pw, 4)
    skin_img = tex_node.image.copy()
    skin_img.name = "skin_with_photo_face"
    sw, sh = skin_img.size
    print(f"[INFO] Skin texture {sw}x{sh}, photo {pw}x{ph}")
    skin_px = np.array(skin_img.pixels[:], dtype=np.float32).reshape(sh, sw, 4)
    out_px = skin_px.copy()
    alpha_buf = np.zeros((sh, sw), np.float32)

    mesh.calc_loop_triangles()
    uv_data = mesh.uv_layers.active.data
    ear_idx = set()
    g = human.vertex_groups.get("ears")
    if g is not None:
        ear_idx = {v.index for v in mesh.vertices
                   for ge in v.groups if ge.group == g.index and ge.weight > 0.5}
    painted_tris = 0
    for tri in mesh.loop_triangles:
        idx = list(tri.vertices)
        pos = verts[idx]
        if pos[:, 2].min() < chin_z - 0.03 or np.abs(pos[:, 0]).max() > hw + 0.01:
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
            # feather: facing ratio + silhouette + chin/forehead edges
            a_face = np.clip((facing - 0.05) / 0.45, 0, 1)
            a_side = np.clip((hw + 0.005 - np.abs(mpos[:, 0])) / 0.025, 0, 1)
            nz = (mpos[:, 2] - chin_z) / head_h
            a_vert = np.clip(nz / 0.06, 0, 1) * np.clip((0.92 - nz) / 0.10, 0, 1)
            alpha = a_face * a_side * a_vert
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
        ys, xs = np.nonzero(inside)
        ys = ys + y0; xs = xs + x0
        a = np.clip(alpha, 0, 1) * 0.97
        keep = a > alpha_buf[ys, xs]
        if keep.any():
            ys, xs, a, colour = ys[keep], xs[keep], a[keep], colour[keep]
            out_px[ys, xs, :3] = (skin_px[ys, xs, :3] * (1 - a[:, None])
                                  + colour * a[:, None])
            alpha_buf[ys, xs] = a
            painted_tris += 1
    skin_img.pixels = out_px.flatten().tolist()
    skin_img.update()
    tex_node.image = skin_img
    print(f"[INFO] Face texture projected (landmark TPS): {painted_tris} "
          f"head triangles painted from {input_image_path}")
    return mat, (0.76, 0.57, 0.47, 1.0)
