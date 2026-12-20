# Womb / Body Factory — fix notes (2026-12-10)

## Dockerfile clean-build fix (2026-12-10, avond)

De Dockerfile deed `COPY mpfb-assets/clothes|hair|skins/`, maar die map
zit niet in de repo/zip -> een schone `docker build` faalde. Nu
downloadt de build de asset-packs zelf naar `/opt/mpfb-assets`
(boven de CACHEBUST-regel, dus gecachet):

- `asset_packs/makehuman_system_assets/makehuman_system_assets_cc0.zip`
- `asset_packs/shirts01/shirts01_cc0.zip`, `dress01/dress01_cc0.zip`
  (o.a. `toigo_halter_dress_with_fluted_skirt`), `pants01/pants01_cc0.zip`,
  `shoes01/shoes01_cc0.zip` -> uitgepakt in `/opt/mpfb-assets/`
  (elke zip heeft de categorie-map als top-level: clothes/, hair/, ...)
- `functional/visemes02.zip` -> `/opt/mpfb-assets/targets/visemes/`
- `functional/faceunits01.zip` -> `/opt/mpfb-assets/targets/`
  (blink-morphs `eyeBlinkLeft/Right`)

Verder gefixt: het dubbele "# double in diffrent dir"-blok weg (dat
gebruikte `$MPFB_DATA_DIR` buiten de RUN-laag waarin die gezet was,
dus leeg), `ENV MPFB_ASSET_ROOT=/opt/mpfb-assets` toegevoegd zodat
server en generator hetzelfde pad gebruiken, `libgles2` toegevoegd
naast `libegl1` voor MediaPipe (beide geldige Ubuntu 22.04-pakketten),
en build-time `test`-checks dat jurk/haar/skin/viseme/blink echt
aanwezig zijn. Runtime-bestanden compleet: `extract_face_landmarks.py`
en `remove_background.py` worden gekopieerd, `selfie_segmenter.tflite`
wordt in de build gedownload, `face_landmarker.task` downloadt het
extract-script zelf bij eerste gebruik.

Verificatie (geen echte docker build gedraaid): alle 7 pack-URL's
HEAD-gecheckt op 2026-12-10, allemaal HTTP 200 met exact dezelfde
groottes als de lokaal gebruikte kopieen in `downloads/`; de
extractie-layout gesimuleerd uit de lokale zips geeft exact dezelfde
779 bestanden als de werkende lokale `mpfb-assets/` (70 clothes,
10 hair, 15 visemes); alle COPY-bronnen bestaan in de build-context;
alle RUN-blokken shell-syntax-gecheckt. Niet geverifieerd: een echte
`docker build` + container-start (Blender-download, MPFB-installatie
en pip-stappen zijn ongewijzigd overgenomen).


Work done in `~/workspace/womb-work` (copy of the repo's .py files; the
original clone at `~/workspace/womb-review` was not modified, nothing was
pushed to GitHub).

## Environment (no Docker)

- Blender 5.1.2 linux-x64 tarball. download.blender.org returned 403
  (Cloudflare) from this machine; the OCF Berkeley mirror worked:
  `https://mirrors.ocf.berkeley.edu/blender/release/Blender5.1/blender-5.1.2-linux-x64.tar.xz`
- MPFB2: `https://files.makehumancommunity.org/plugins/mpfb2-latest.zip`,
  installed with the repo's `install_mpfb.py` (second candidate operator,
  `package_install_files` with `repo="user_default"`, succeeded).
- Asset packs into `mpfb-assets/` (repo has no `mpfb-assets` dir, Dockerfile
  COPY would fail):
  - `asset_packs/makehuman_system_assets/makehuman_system_assets_cc0.zip`
    (clothes/hair/skins/eyes/teeth, 268 MB)
  - `asset_packs/shirts01/shirts01_cc0.zip` (extra t-shirts)
  - `functional/visemes02.zip` -> `mpfb-assets/targets/visemes/`
  - `functional/faceunits01.zip` -> `mpfb-assets/targets/`
- Code paths adapted: `/opt/mpfb-assets` replaced by env `MPFB_ASSET_ROOT`
  (default `<script dir>/mpfb-assets`); default skin `skin_texture`
  (does not exist in the packs) replaced by env `MPFB_DEFAULT_SKIN`,
  default `middleage_african_female`.

## Reproduction (before fixes)

Avatar (female, age 0.3, weight 0.5, Puja headshot) and
`toigo_basic_tucked_t-shirt` clothing fit, original code:

- Avatar GLB: basis height 1.667 m, 31 joints, 23 morphs
  (8 macro `$md-*` keys with non-zero default weights + 15 visemes).
- Clothing GLB: **no skin, no joints, no JOINTS_0/WEIGHTS_0**, 1 node,
  bbox y 0.79–1.17 m. Rendered over the avatar it sits inside/behind the
  torso, too small and too low (see `preview-BEFORE-broken.png`).

## Root cause (confirmed in Blender)

MPFB stores the macro-shaped body as shape-key *values* on the neutral
basis. Three different bodies resulted:

| representation | height |
|---|---|
| basis mesh (what glTF POSITION contains) | 1.667 m |
| from-mix shape (what `fit_clothes_to_human` fits to) | 1.387 m |
| evaluated mesh (basis + keys applied again) | 1.102 m |

So clothing was fitted to a 1.387 m body, exported alone without a
skeleton, and merged against a 1.667 m basis avatar (or a 1.387 m body
only in viewers that honour morph weights). Secondary causes confirmed:
clothing exported with `use_selection=True` (armature missing), garment
parented to the human mesh, `_sanity_check_and_correct_scale` heuristic
rescaling, helper removal deleting eyeballs/teeth (>300-vert loose
parts) and renumbering vertices *before* viseme injection (viseme target
indices then hit wrong vertices).

Note on age: MakeHuman age 0.3 is teen proportions (1.387 m). Age 0.5
gives a 1.596 m adult. Both variants are delivered.

## Fixes in `generator_core.py`

1. `_bake_macro_shape_keys()`: after `reapply_macro_details`, bake the
   from-mix shape into the basis and delete `$md-*` keys. Basis ==
   fit target == exported mesh. Visemes injected afterwards are kept.
2. Helper removal moved to *after* viseme injection and replaced with
   MPFB `ExportService.bake_modifiers_remove_helpers(bake_masks=True)`
   (preserves shape keys, keeps eyes/teeth). Old loose-parts deletion
   no longer used in the live path.
3. Clothing/hair fit: removed `_sanity_check_and_correct_scale` call and
   parenting to the human mesh. Added `_transfer_skin_weights()`:
   nearest-vertex copy of all vertex groups/weights from body to
   garment + Armature modifier bound to the same `Human.rig`.
4. Clothing export now selects garment **and** armature, so the GLB
   contains the same 31-joint skin as the avatar.
5. `project_face_texture()` implemented (was a stub): modest cheek/jaw
   width warp, then splats photo colours into a copy of the skin diffuse
   texture at each front-facing head vertex's UV, feathered by facing
   ratio and edge distance; hair excluded by region/facing tests.
   Calibrated face box (centre 0.50, chin v 0.55, forehead v 0.19,
   half-width 0.20); a landmarks JSON from `extract_face_landmarks.py`
   recalibrates the box when supplied. MediaPipe itself could not run
   here (`libEGL.so.1` missing in this VM), so the calibrated box was
   used; alignment is approximate, mouth/eye areas still imperfect.

## Verification (after fixes)

- Avatar age 0.3: height 1.381 m, 31 joints, 15 viseme morphs only,
  morph weights all 0. Clothing: same 31 joint names, JOINTS_0/WEIGHTS_0
  present, bbox y 0.79–1.17 m overlapping the torso; rendered preview
  shows the t-shirt worn correctly (shoulders, sleeves, waist).
- Adult age 0.5 variant: height 1.596 m, clothing fits likewise.
- Face texture: 2,415 head vertices painted from the photo; preview
  shows Puja's face colours/features on the head (approximate alignment).

## Reproduce

```bash
cd ~/workspace/womb-work
export MPFB_ASSET_ROOT=$PWD/mpfb-assets
./blender/blender -b -P generator_core.py -- placeholder.blend \
  ~/workspace/your_files/puja-headshot-smooth-skin-balanced.png \
  $PWD/out/avatar.glb '{"gender":"0.0","age":0.3,"weight":0.5}' --mpfb-live
./blender/blender -b -P generator_core.py -- placeholder.blend /dev/null \
  $PWD/out/clothing.glb '{"gender":"0.0","age":0.3,"weight":0.5}' \
  --clothing-fit toigo_basic_tucked_t-shirt
python3 render_glb_overlay.py out/preview.png out/avatar.glb out/clothing.glb
```

## Remaining / next steps

- Face warp from real landmarks (needs libEGL or Docker image where
  MediaPipe runs); then per-landmark TPS warp of head vertices.
- Hair asset fit + eyes/teeth materials; skin tone selection from photo.
- Server: pass `--landmarks` through (already wired), remove
  `--skip-head-warp`/`--debug-mask` leftovers, add `mpfb-assets`
  download step to Dockerfile instead of COPY of a missing dir.
- Clothing weights via nearest vertex are serviceable; MPFB's own
  weight transfer (or mhclo vertex mapping) would deform better at
  elbows/shoulders during animation.

## Face alignment fix (2026-12-10, second pass)

Dirk reported eyes/mouth/ears were not at the right place on the face
texture. Root cause: the calibrated face box. Fixed with real landmarks.

### MediaPipe without libEGL

`libEGL.so.1`/`libGLESv2.so.2` are missing in this VM and apt mirrors
hang. Workaround used here: compile stub `libEGL.so.1`/`libGLESv2.so.2`/
`libGL.so.1` exporting every undefined `egl*`/`gl*` symbol of
`libmediapipe.so` (plus OpenCV-Qt's GL symbols) as no-ops returning 0
(`eglGetError` returns 0x3000). MediaPipe then registers only the CPU
(XNNPACK) accelerator and FaceLandmarker runs fine:

```bash
cd ~/workspace/womb-work
# stubs in egl-libs/ (stubs.c generated from nm symbol lists)
gcc -shared -fPIC -o egl-libs/libEGL.so.1 egl-libs/stubs.c
cp egl-libs/libEGL.so.1 egl-libs/libGLESv2.so.2
cp egl-libs/libEGL.so.1 egl-libs/libGL.so.1
LD_LIBRARY_PATH=$PWD/egl-libs venv/bin/python extract_face_landmarks.py \
  ~/workspace/your_files/puja-headshot-smooth-skin-balanced.png \
  out/landmarks.json   # 478 landmarks, verified on overlay image
```

(In the Docker image, install `libegl1 libgles2` instead; no stubs needed.)

### Landmark TPS projection (replaces face box)

`project_face_texture()` rewritten:

- Mesh anchors derived from geometry/vertex groups at runtime:
  chin (lowest front-centre vertex, z=1.386 adult), lips group
  (mouth z=1.426, corners ±0.026), nose tip (front-most centre vertex,
  z=1.458), eye/brow heights from nose + head-height fractions,
  ears group centroid (±0.071, z=1.466), head height 0.205 m,
  head half-width 0.081 m.
- 34 anchor pairs mesh (x,z) -> photo (u,v): chin 152, lips 17/0,
  nose 1/2, glabella 168, forehead 151, hairline 10, irises 473/468,
  eye corners 362/133 + 263/33, eyelids 386/159 + 374/145 (compresses
  photo eye into the mesh eye opening), brows 334/105 + 300/70,
  mouth corners 291/61, nose wings 327/98, cheekbones 280/50,
  cheek silhouette 323/93, jaw 397/172, ears (synthetic points just
  outside oval landmarks 356/127 at eye-mouth mid-height; photo ears
  are partly covered by hair/hoop earrings).
- Thin-plate spline warp (pure numpy, `_tps_fit`), max anchor residual
  < 0.0001 photo-normalized units.
- Photo rasterized per-texel into the 2048x2048 skin diffuse over head
  triangle UVs (barycentric mesh position), replacing per-vertex splats;
  feathered by facing ratio, silhouette distance (tapered above the
  brows so temple hair does not paint onto scalp), and chin/forehead
  edges. Ears painted separately from a skin sample just inside the
  photo ear, so earrings/hair are not painted onto cheeks/ears.
- Removed the old cheek/jaw geometry warp (it distorted the basis).
- No landmarks JSON: approximate landmarks synthesized from the old
  calibrated box, same TPS path.

### Verification

Adult age 0.5 regenerated with `--landmarks out/landmarks.json`, t-shirt
refitted. Head close-up (`preview-head-adult-age05.png`, 800x850) shows
photo irises inside the mesh eye sockets, nostrils on the mesh nose,
lips on the mesh mouth, ears skin-coloured at the mesh ears, no
earrings on cheeks. GLB check: avatar 31 joints + 15 viseme morphs,
clothing 31 joints. Remaining imperfections: no separate eyeball
geometry (helper removal deletes eyeballs; eyes are texture on eyelid
skin, looks half-closed/dark), base skin texture's painted scalp hair
shows at temples, slight photo asymmetry (head not perfectly frontal)
carries into the texture.

```bash
cd ~/workspace/womb-work
export MPFB_ASSET_ROOT=$PWD/mpfb-assets
./blender/blender -b -P generator_core.py -- placeholder.blend \
  ~/workspace/your_files/puja-headshot-smooth-skin-balanced.png \
  $PWD/out/avatar-adult-lm.glb '{"gender":"0.0","age":0.5,"weight":0.5}' \
  --mpfb-live --landmarks $PWD/out/landmarks.json
./blender/blender -b -P generator_core.py -- placeholder.blend /dev/null \
  $PWD/out/clothing-adult-lm.glb '{"gender":"0.0","age":0.5,"weight":0.5}' \
  --clothing-fit toigo_basic_tucked_t-shirt
venv/bin/python render_glb_overlay.py out/preview-adult-lm-head.png \
  out/avatar-adult-lm.glb --head
venv/bin/python render_glb_overlay.py out/preview-adult-lm-full.png \
  out/avatar-adult-lm.glb out/clothing-adult-lm.glb
```

## Dirk selfie run (2026-12-10, third pass)

Ran the fixed creator on Dirk's own selfie
(`~/workspace/user/files/4171b944-d9aa-4bfd-b709-4b0f3b10567f_0_61q4.jpg`):
male gender 1.0, age 0.55, weight 0.6, base skin overridden via
`MPFB_DEFAULT_SKIN=middleage_caucasian_male` (default is
`middleage_african_female`). 478 landmarks extracted with the stub-EGL
MediaPipe setup; avatar height 1.725 m, 31 joints, 15 visemes; t-shirt
fitted with the same macros, 31 joints.

Beard-specific feathering fix in `project_face_texture()`: the facing
feather faded the beard at the jaw sides (goatee look) and TPS
extrapolation smeared beard colour onto the neck. Now, below the mouth
(nz < 0.30) the facing feather is relaxed so the beard wraps the jaw,
the painted width tapers below the jawline (nz < 0.17) so it cannot
spill onto the neck sides, and alpha cuts off sharply below the chin.
Harmless for clean-shaven faces. Result: beard covers jaw/chin and ends
at the chin, moustache above the lips, mouth/eyes/nose aligned. The
beard is still texture-only (no beard geometry), so it reads shorter
and flatter than the real full beard; no hair asset fitted yet (bald),
eyes remain texture on eyelid skin.

```bash
cd ~/workspace/womb-work
export MPFB_ASSET_ROOT=$PWD/mpfb-assets MPFB_DEFAULT_SKIN=middleage_caucasian_male
LD_LIBRARY_PATH=$PWD/egl-libs venv/bin/python extract_face_landmarks.py \
  ~/workspace/user/files/4171b944-d9aa-4bfd-b709-4b0f3b10567f_0_61q4.jpg \
  out/landmarks-dirk.json
./blender/blender -b -P generator_core.py -- placeholder.blend \
  ~/workspace/user/files/4171b944-d9aa-4bfd-b709-4b0f3b10567f_0_61q4.jpg \
  $PWD/out/avatar-dirk.glb '{"gender":"1.0","age":0.55,"weight":0.6}' \
  --mpfb-live --landmarks $PWD/out/landmarks-dirk.json
./blender/blender -b -P generator_core.py -- placeholder.blend /dev/null \
  $PWD/out/clothing-dirk.glb '{"gender":"1.0","age":0.55,"weight":0.6}' \
  --clothing-fit toigo_basic_tucked_t-shirt
venv/bin/python render_glb_overlay.py out/preview-head-dirk.png out/avatar-dirk.glb --head
venv/bin/python render_glb_overlay.py out/preview-dirk.png out/avatar-dirk.glb out/clothing-dirk.glb
```

## Head-priority UV remap (2026-12-10, fourth pass)

Dirk: face texture too pixely; don't just upscale the canvas — change
the UV mapping so most of the texture is allocated to the face/head
(example sent: whole texture is the head unwrap, face large in the
centre, ears at the sides, hair/scalp top and sides, neck bottom;
body only a small remaining strip).

Diagnosis: texture was 2048x2048, but the MPFB head island is only
u 0.641-0.994 x v 0.149-0.818 of the atlas, so the painted face got
only ~500 texels across (photo face itself is ~790x930 px for Dirk).
Part of the perceived pixeliness was also the preview renderer, which
sampled texture per-vertex; it now samples per-pixel (barycentric UV,
bilinear) and head previews render at 1400x1488 with auto framing.

Fix — `remap_uv_head_priority()` in `generator_core.py`, called before
`project_face_texture()`:
- Head-island triangles (6232; classified by position + original UV
  island, excluding mouth interior and eyeballs) affine-mapped into
  u 0.005-0.805, v 0.005-0.995 = ~79% of the atlas area.
- All other triangles (20524: body, hands, feet, eyeballs, mouth
  interior) compressed into the right strip u 0.825-0.995 (~17%),
  with an edge-extended gutter between regions (mip-bleed guard).
  Regions are disjoint (verified in GLB: head uv u max 0.805, other
  uv u min 0.827); no island overlaps.
- Base skin resampled through the same transforms: cubic upscale of
  the head island crop, area-filtered (triangle kernel) downscale of
  the full atlas into the body strip, so body skin stays correct at
  lower resolution. `_resize_cubic` now area-filters when downscaling.
- UVs only: geometry, skin weights, 15 visemes, clothing fit
  untouched. Neck seam already existed between head/body islands;
  both sides still sample the original seam colours — previews show
  no new seam. Note the MPFB head island is rotated sideways in the
  atlas; kept that orientation because it gives more balanced texel
  density than rotating it upright like the example.
- Canvas stays 2048x2048 (`FACE_TEXTURE_SIZE` env can still upscale).
  Avatar export texture switched PNG -> JPEG q92 (skin alpha unused).

Results (painted face region, alpha>0.5 bbox in head region):
- Dirk: ~500 texels across before -> 1121x930 texels after.
  GLB 6.56 MB -> 2.58 MB (texture 2048 JPEG 0.37 MB vs PNG 4.35 MB),
  31 joints, 15 visemes. Beard strands/skin detail visibly crisp in
  1400px head close-up; full-body + t-shirt overlay still correct.
- Puja adult: 1094x924 texels after. GLB 7.24 MB -> 2.44 MB,
  31 joints, 15 visemes.
- A 4096-canvas variant was also tested (face ~987 texels, GLB
  17.6 MB as PNG / 3.08 MB as JPEG) but the UV remap at 2048 gives a
  sharper face at smaller size, so the remap is the shipped route.

```bash
cd ~/workspace/womb-work
export MPFB_ASSET_ROOT=$PWD/mpfb-assets MPFB_DEFAULT_SKIN=middleage_caucasian_male
./blender/blender -b -P generator_core.py -- placeholder.blend \
  ~/workspace/user/files/4171b944-d9aa-4bfd-b709-4b0f3b10567f_0_61q4.jpg \
  $PWD/out/avatar-dirk-remap.glb '{"gender":"1.0","age":0.55,"weight":0.6}' \
  --mpfb-live --landmarks $PWD/out/landmarks-dirk.json
unset MPFB_DEFAULT_SKIN
./blender/blender -b -P generator_core.py -- placeholder.blend \
  ~/workspace/your_files/puja-headshot-smooth-skin-balanced.png \
  $PWD/out/avatar-adult-remap.glb '{"gender":"0.0","age":0.5,"weight":0.5}' \
  --mpfb-live --landmarks $PWD/out/landmarks.json
venv/bin/python render_glb_overlay.py out/preview-head-dirk-remap.png \
  out/avatar-dirk-remap.glb --head --size=1400x1488
venv/bin/python render_glb_overlay.py out/preview-head-adult-remap.png \
  out/avatar-adult-remap.glb --head --size=1400x1488
```

## Eyebrow shape fix (2026-12-10, fifth pass)

Dirk: "look at the eyebrows. They are not naturally shaped, the avatar
looks amazed or weird." Confirmed on both Dirk and Puja renders: inner
brow ends peaked up, brows sloping down outward, thin mid-brow —
sad/amazed expression instead of the photo's level, thick brows.

Diagnosis (offline TPS simulation, inverting the warp at the photo brow
landmarks; nz = height in head-height units above chin, eye nz=0.49,
brow line nz=0.59):
- Only brow-mid (334/105) and brow-outer (300/70) were anchored, with
  brow-mid at x=0.40*hw — almost directly above the iris anchor
  (0.39*hw), while in the photo brow-mid is ~1.3x as far from centre
  as the iris. No inner-brow anchor existed at all.
- The glabella anchor sat at eye+0.07 head heights, only 0.03 below
  the brow line, but photo glabella (168) is just above eye level,
  ~0.08 below the inner brow. The TPS stretched that band ~3x near
  the centre.
- Result: inner brow top painted at x~0.13*hw, nz=0.618 — the highest
  point of the brow, above the brow line — sloping to nz=0.570 at the
  tail; mid-brow thickness compressed to ~0.015 head heights.
- The forehead anchor (chin+0.68, ~0.09 above brow top vs ~0.06 in
  the photo) additionally stretched skin/brow hairs above the brow.

Fix in `project_face_texture()` anchor set (34 -> 42 anchors):
- Brow band anchored top AND bottom at inner/mid/outer:
  top 336/107 at (0.20*hw, brow-0.01), 334/105 at (0.50*hw, brow),
  300/70 at (0.68*hw, brow-0.045); bottom 285/55 at (0.20*hw,
  brow-0.04), 282/52 at (0.50*hw, brow-0.028), 276/46 at (0.66*hw,
  brow-0.065). Heights in head-height units.
- Glabella anchor moved eye+0.07 -> eye+0.02; forehead anchor
  chin+0.68 -> brow+0.07; hairline chin+0.80 -> chin+0.76.
- Synthesized (no-landmarks) brow fractions updated to match,
  including the new inner/bottom brow landmarks.

Simulated result: inner brow top nz=0.580 at x=0.20*hw (below brow
mid 0.590, gentle arch peaking ~0.596 between inner and mid), tail
nz=0.545, mid-brow thickness ~0.032 head heights. Regenerated Dirk
and Puja adult avatars; head close-ups show thick, level brows with a
natural arch and neutral expression on both. GLBs: 31 joints, 15
viseme morphs, sizes unchanged (~2.58 MB Dirk, ~2.44 MB Puja).
Remaining known imperfections unchanged: eyes are texture on eyelid
skin (half-closed look, no eyeball geometry), bald/no hair asset,
beard texture-only.

```bash
cd ~/workspace/womb-work
export MPFB_ASSET_ROOT=$PWD/mpfb-assets MPFB_DEFAULT_SKIN=middleage_caucasian_male
./blender/blender -b -P generator_core.py -- placeholder.blend \
  ~/workspace/user/files/4171b944-d9aa-4bfd-b709-4b0f3b10567f_0_61q4.jpg \
  $PWD/out/avatar-dirk-brows.glb '{"gender":"1.0","age":0.55,"weight":0.6}' \
  --mpfb-live --landmarks $PWD/out/landmarks-dirk.json
unset MPFB_DEFAULT_SKIN
./blender/blender -b -P generator_core.py -- placeholder.blend \
  ~/workspace/your_files/puja-headshot-smooth-skin-balanced.png \
  $PWD/out/avatar-adult-brows.glb '{"gender":"0.0","age":0.5,"weight":0.5}' \
  --mpfb-live --landmarks $PWD/out/landmarks.json
venv/bin/python render_glb_overlay.py out/preview-head-dirk-brows.png \
  out/avatar-dirk-brows.glb --head --size=1400x1488
venv/bin/python render_glb_overlay.py out/preview-head-adult-brows.png \
  out/avatar-adult-brows.glb --head --size=1400x1488
```

## Face-priority UV warp inside head island (2026-12-10, sixth pass)

Dirk: "use even more space for the face and less for the rest of the
head. Except ears." The fourth-pass remap gave the whole head island
79% of the atlas, but inside the island scalp/back-of-head still took
~0.41 of the atlas area vs ~0.11 for the front-facing face.

Layout insight: in island UV space u runs top-of-head -> chin and v
runs back-of-head -> face centre (v=0.5) -> back-of-head; the face
band is u~0.15-0.74, v~0.27-0.73, ears sit at v~0.25-0.31/0.69-0.75
(just at the face-band edge). So a separable monotone warp
Fu(u) x Fv(v) inside the head rect does exactly what was asked, with
no foldovers/overlaps/torn seams possible (same two 1D functions for
every head triangle; derivative smoothed over ~0.03 UV so density
changes gradually):

- `remap_uv_head_priority()` now classifies head triangles at runtime
  (face = front-ish normal, within head oval, 4196 tris Dirk; ears =
  ears vertex group, 1200 tris; rest = scalp/back/sides/neck) and
  derives the face band from face-centroid UV percentiles, clamped to
  the known island layout.
- Face band expanded x1.28 in u (Dirk u 0.154-0.738 -> 0.041-0.789)
  and x1.48 in v (v 0.271-0.729 -> 0.161-0.839). Ear band (0.06 wide
  just outside the face band) kept at slope 1.0; ears themselves ride
  the expansion. Scalp-top/neck u slopes ~0.24-0.28, back-of-head v
  slopes ~0.47-0.51. `FACE_UV_SCALE_U`/`FACE_UV_SCALE_V` env override.
- Base skin resampled through inverse warp + Catmull-Rom cubic
  sampling (`_sample_cubic`); photo painting rasterizes over the
  final UVs unchanged, so features stay in place, just sharper.

Results (texel density = sqrt(UV area / 3D area) x 2048):
- Dirk: painted face 1121x930 -> 1309x1370 texels; face density
  4135 -> 5291 texels/m (+28%), ears 2699 -> 3632 (+35%, preserved
  and then some), rest-of-head 5204 -> 4300 (-17%). GLB 2.58 -> 2.59 MB.
- Puja adult: painted face 1094x924 -> 1292x1354 texels; face
  4405 -> 5701 texels/m (+29%), ears 2869 -> 3759 (+31%),
  rest 5717 -> 4833 (-15%). GLB 2.44 -> 2.44 MB.
- Verified in exported GLBs: head uv u max 0.805 vs body strip u min
  0.827 (disjoint, gutter intact), zero UV sign flips vs previous
  version (no foldovers), geometry bit-identical, 31 joints +
  15 viseme morphs each. Head close-ups show features undistorted;
  extracted texture map shows the face dominating the atlas with
  scalp/back compressed to the edges, ears still detailed.
- Note: painted face texels now exceed the photos' native face
  resolution (~790x930 px for Dirk's selfie), so further expansion
  would mostly interpolate; the gain now is cleaner filtering/mips.

```bash
cd ~/workspace/womb-work
export MPFB_ASSET_ROOT=$PWD/mpfb-assets MPFB_DEFAULT_SKIN=middleage_caucasian_male
./blender/blender -b -P generator_core.py -- placeholder.blend \
  ~/workspace/user/files/4171b944-d9aa-4bfd-b709-4b0f3b10567f_0_61q4.jpg \
  $PWD/out/avatar-dirk-facewarp.glb '{"gender":"1.0","age":0.55,"weight":0.6}' \
  --mpfb-live --landmarks $PWD/out/landmarks-dirk.json
unset MPFB_DEFAULT_SKIN
./blender/blender -b -P generator_core.py -- placeholder.blend \
  ~/workspace/your_files/puja-headshot-smooth-skin-balanced.png \
  $PWD/out/avatar-adult-facewarp.glb '{"gender":"0.0","age":0.5,"weight":0.5}' \
  --mpfb-live --landmarks $PWD/out/landmarks.json
venv/bin/python render_glb_overlay.py out/preview-head-dirk-facewarp.png \
  out/avatar-dirk-facewarp.glb --head --size=1400x1488
venv/bin/python render_glb_overlay.py out/preview-head-adult-facewarp.png \
  out/avatar-adult-facewarp.glb --head --size=1400x1488
```

## Separate eyeballs + blink morphs (2026-12-10, seventh pass)

Dirk/Puja eyes were dark and half-closed: helper removal deletes the
basemesh helper eyeballs, so eyes were photo texture painted on
eyelid skin. Now proper separate eyeball geometry for both avatars,
integrated into `generator_core.py` (regeneration produces them;
`MPFB_NO_EYES=1` disables, `MPFB_EYE_MATERIAL=<name>` overrides iris
choice, `MPFB_EYE_SCALE`/`MPFB_EYE_SHIFT_Y_MM`/`MPFB_EYE_SHIFT_Z_MM`
tune fit).

### What changed

- `add_eyeballs()`: fits MPFB's local high-poly eyes asset
  (`mpfb-assets/eyes/high-poly`, CC0) via the existing mhclo fit,
  BEFORE helper removal (the .mhclo references helper eye verts
  14598+ of the full basemesh). Separate `Eyeballs` mesh object,
  own opaque Principled material (roughness 0.15), skin weights
  forced to the Head joint (cmu_mb rig has no eye bones), same
  31-joint armature. Clothing/hair fit paths do not add eyes.
- Eye texture is procedural (`_make_eye_texture`, 512x512): warm
  sclera with faint veins, striated iris, limbal ring, pupil,
  subtle baked highlight. Why not the MPFB eye texture: the
  high-poly asset's UVs do not map onto `brown_eye.png` (both
  eyeball fronts sample the pale-blue dot in its corner, verified
  in the exported GLB), and its .mhmat is transparent-flagged.
  UVs are reassigned planar per eyeball (`_assign_eyeball_uvs`),
  iris radius 0.40 of eyeball radius (~12 mm iris on the ~30 mm
  mesh eyeball; 0.48 looked oversized in Dirk's narrower opening).
  Eyeball scale default 0.92. The generated image is packed --
  unpacked GENERATED images were reset to black by later pipeline
  steps before export (pixels mean 0.69 at creation, 0.0 after).
- Iris colour sampled from the photo (`choose_eye_material`):
  median iris-ring colour at landmarks 468/473, classified
  brown/brownlight/grey/green/blue. Puja: RGB (54,32,28) -> brown,
  texture iris (67,40,36). Dirk: RGB (81,79,79) -> grey, texture
  iris (99,97,97) (his photo iris reads grey-hazel; the painted
  version looked greener).
- Face painting masks the eye opening (`mask_eyes` in
  `project_face_texture`): photo eye no longer paints onto eyelid
  skin inside the opening. Mask ellipse covers both the painted
  photo iris (TPS anchor eye_z) and the eyeball centre -- they
  differ by ~9 mm on Dirk (eye_z 1.607 vs eyeball centre 1.616;
  Puja 1.486 vs 1.487). Masked texels are inpainted with photo
  cheek skin tone shaded by local photo luminance, not left as
  base skin (that showed as an orange/dark lid patch). Moving the
  TPS eye anchors up to the eyeball was tried and rejected: it
  compressed the eye-to-brow band and made Dirk's brows wavy.
  Shifting eyeballs down/forward was also tried and rejected:
  they bulge through the lower lid (googly).
- Blink morphs added: `eyeBlinkLeft`/`eyeBlinkRight` from
  `mpfb-assets/targets/targets/faceunits/`, injected with the
  visemes before helper removal.
- **Viseme/blink target transform fixed** (pre-existing bug found
  here): .target deltas are MakeHuman decimetres, MH axes
  (x, y-up, z-front); old code added raw values to Blender axes,
  so morphs were 10x too large and axis-swapped (viseme_aa jaw
  delta 0.17 m). Now `(dx, -dz, dy) * 0.1`, matching MPFB
  TargetService. Basis geometry unchanged.
- `render_glb_overlay.py`: `--morph=name=value,...` (sparse morph
  deltas) and `--side` profile view for verification renders.

### Verification (GLBs read back)

- Dirk `out/avatar-dirk-eyes.glb` 2,790,604 bytes; Puja
  `out/avatar-adult-eyes.glb` 2,650,736 bytes (was 2.59/2.44 MB;
  +512 eye texture and eyeball mesh).
- Both: 31 joints, one skin; meshes `Eyeballs` (1064 verts,
  JOINTS_0/WEIGHTS_0, all weight 1.0 on Head) + `Human`
  (14517 verts); materials `Eyeballs_grey`/`Eyeballs_brown` +
  skin; heights unchanged (Dirk 1.725 m, Puja 1.591 m).
- Morphs: 17 = 15 visemes + eyeBlinkLeft/Right. Max |delta| now
  sane: viseme_aa 0.0171 m, others 0.0028-0.0079 m, blink
  0.0126 m (747 nonzero verts each), viseme_sil 0.
- Visual: Puja eyes open and natural -- brown iris/pupil centred,
  sclera both sides, not bulging/crossed, brows unchanged.
  Dirk eyes open with grey iris/sclera, brows unchanged, profile
  shows no bulge; but the male basemesh eyelid opening is narrow
  and the lower lid still occludes the lower iris, leaving a
  flatter skin-fill lower-lid patch -- reads heavy-lidded/tired
  rather than fully open. Full-body t-shirt overlay still fits
  both; clothing-fit path re-run OK (31 joints).
- Morph renders: viseme_aa=1 opens the mouth plausibly (tongue
  visible). Blink=1 moves the lids down but closure is wavy and
  incomplete over the eyeball -- blink morphs are present and
  deform, but do not claim clean blinking yet.

### Reproduce

```bash
cd ~/workspace/womb-work
export MPFB_ASSET_ROOT=$PWD/mpfb-assets MPFB_DEFAULT_SKIN=middleage_caucasian_male
./blender/blender -b -P generator_core.py -- placeholder.blend \
  ~/workspace/user/files/4171b944-d9aa-4bfd-b709-4b0f3b10567f_0_61q4.jpg \
  $PWD/out/avatar-dirk-eyes.glb '{"gender":"1.0","age":0.55,"weight":0.6}' \
  --mpfb-live --landmarks $PWD/out/landmarks-dirk.json
unset MPFB_DEFAULT_SKIN
./blender/blender -b -P generator_core.py -- placeholder.blend \
  ~/workspace/your_files/puja-headshot-smooth-skin-balanced.png \
  $PWD/out/avatar-adult-eyes.glb '{"gender":"0.0","age":0.5,"weight":0.5}' \
  --mpfb-live --landmarks $PWD/out/landmarks.json
venv/bin/python render_glb_overlay.py out/preview-head-dirk-eyes.png \
  out/avatar-dirk-eyes.glb --head --size=1400x1488
venv/bin/python render_glb_overlay.py out/preview-head-adult-eyes.png \
  out/avatar-adult-eyes.glb --head --size=1400x1488
venv/bin/python render_glb_overlay.py out/preview-head-adult-eyes-blink.png \
  out/avatar-adult-eyes.glb --head --size=1400x1488 \
  --morph=eyeBlinkLeft=1,eyeBlinkRight=1
```

### Remaining limits

- Not photorealistic; photo texture only where the source photo
  covers, sides/back approximated. No hair asset fitted yet
  (bald/scalp texture), beard is texture-only (flat, shorter than
  real), no eyelash geometry, iris is procedural (not the photo
  iris), blink closure wavy/incomplete, Dirk lower-lid occlusion
  as above, sclera slightly stark white in the flat preview
  renderer. No eye bones, so gaze direction cannot be animated
  (eyeballs follow Head only).

## Puja nose + hair + Dirk lower lid (2026-12-10, eighth pass)

Dirk: do both (hair AND lower-lid opening); Puja's nose looked like a
pig's nose, not her real nose.

### Puja nose
Diagnosis: two compounding causes. (1) Texture: the TPS anchored the
mesh nose tip (front-most vertex, ~0.05 head heights above where the
photo tip reads frontally) to the photo tip, stretching the nostril
band ~3x vertically -> huge dark nostril ovals. (2) Geometry: MPFB
female tip is narrow/pointed/upturned with flared nostril rims;
Puja's real nose is broader, rounder, flatter, nostrils small
shadows under the tip.
Fix: nose anchors revised (42 -> 46): frontal tip bottom
(nose_z-0.025hh) -> photo tip (1), subnasale nose_z-0.075hh -> (2),
wings 0.24hw/nose_z-0.065hh -> 327/98, alar groove 0.28hw -> 358/129,
nostril outer 0.13hw -> 294/64. Plus `_adjust_face_geometry()` basis
warp for female macros (before morph injection, so visemes/blink
stay consistent; `MPFB_NOSE_WARP` env override): tip down 6 mm, back
5 mm, lobule widened ~3 mm/side, nostril rims in 4.2 mm and down
2 mm, gaussian falloff, helper verts untouched.
Result: nostrils small, nose broader/flatter, no longer pig-like.
Remaining: a brown philtrum smudge right of the nose (photo
shadow/mole stretched by TPS asymmetry) and mouth still slightly
wide/flat vs photo.

### Hair (both)
Existing `--hair-fit` path with local CC0 system-assets hair (no
download needed): Puja `ponytail01` (tied back, as in her photos),
Dirk `short01`. New `MPFB_HAIR_TINT="r,g,b"` multiplies the diffuse:
ponytail01 is mid-brown (mean RGB 86,58,41) tinted 0.32,0.30,0.30 ->
near-black; short01 is black (27,27,27) tinted 2.4,2.4,2.45 ->
salt-and-pepper grey like Dirk's. Hair material alpha wired
(diffuse Alpha -> Principled Alpha, dithered) so cards export with
alpha; preview renderer now alpha-tests texels (was RGB-only, hair
would render as opaque slabs). Hair GLBs are separate files sharing
the same 31-joint skeleton, like clothing. short04 was tried for
Dirk first (slicked, bare temples); short01 reads better.
Remaining: hairline/temple skin triangles still show on Dirk;
ponytail tail is behind the head (not visible frontally); hair is
card geometry, no strand physics.

### Dirk lower lid
`_adjust_face_geometry()` male branch (`MPFB_LID_OPEN` override):
lower-lid margin lowered with gaussian falloff under the iris.
3.8 mm was too much (lower sclera exposed, surprised look); shipped
2.0 mm + 1.2 mm tuck back. More iris shows, no eyeball bulge (eyeball
unmoved). Remaining: the eye-mask inpaint patch / photo under-eye
wrinkles below the eyeball are now more visible; blink morphs still
present (17 morphs) and deform as before (closure still wavy).

### Verification / reproduce
Avatars: 31 joints, 17 morphs (15 visemes + 2 blink), Puja 2.65 MB,
Dirk 2.80 MB. Hair: 31 joints each, Puja 4.15 MB, Dirk 3.63 MB,
alphaMode BLEND. Clothing refitted both, 31 joints, previews with
avatar+clothing+hair overlay correct.

```bash
cd ~/workspace/womb-work
export MPFB_ASSET_ROOT=$PWD/mpfb-assets
./blender/blender -b -P generator_core.py -- placeholder.blend \
  ~/workspace/your_files/puja-headshot-smooth-skin-balanced.png \
  $PWD/out/avatar-adult-nosehair.glb '{"gender":"0.0","age":0.5,"weight":0.5}' \
  --mpfb-live --landmarks $PWD/out/landmarks.json
MPFB_HAIR_TINT=0.32,0.30,0.30 ./blender/blender -b -P generator_core.py -- \
  placeholder.blend /dev/null $PWD/out/hair-puja-ponytail.glb \
  '{"gender":"0.0","age":0.5,"weight":0.5}' --hair-fit ponytail01
export MPFB_DEFAULT_SKIN=middleage_caucasian_male
./blender/blender -b -P generator_core.py -- placeholder.blend \
  ~/workspace/user/files/4171b944-d9aa-4bfd-b709-4b0f3b10567f_0_61q4.jpg \
  $PWD/out/avatar-dirk-nosehair.glb '{"gender":"1.0","age":0.55,"weight":0.6}' \
  --mpfb-live --landmarks $PWD/out/landmarks-dirk.json
MPFB_HAIR_TINT=2.4,2.4,2.45 ./blender/blender -b -P generator_core.py -- \
  placeholder.blend /dev/null $PWD/out/hair-dirk-short01.glb \
  '{"gender":"1.0","age":0.55,"weight":0.6}' --hair-fit short01
venv/bin/python render_glb_overlay.py out/preview-head-adult-nosehair.png \
  out/avatar-adult-nosehair.glb out/hair-puja-ponytail.glb --head --size=1400x1488
venv/bin/python render_glb_overlay.py out/preview-head-dirk-nosehair.png \
  out/avatar-dirk-nosehair.glb out/hair-dirk-short01.glb --head --size=1400x1488
```

## Likeness pass vs the real photos (2026-12-10, ninth pass)

Dirk: "Vergelijk met de echte foto en maak ze 1 op 1 hetzelfde."
Method: MediaPipe FaceLandmarker (stub-EGL setup) run on the frontal
head renders as well as the photos; metrics normalized by
inter-ocular distance (IOD = 1), iris-aligned. New helpers
`likeness_measure.py` (metric table + key-landmark RMS) and
`make_comparison.py` (photo | avatar, iris-aligned, matched IOD).
Three render-compare-adjust iterations per avatar; every render
inspected visually (two iterations were partly reverted for looking
wrong despite better numbers: Puja hair lowered 5 mm opened scalp
patches between cards, Dirk beard painted below the chin formed a
grey collar ring on the neck).

### Mismatch table (photo / before / after, IOD = 1)

Puja (key-landmark RMS 0.116 -> 0.065 IOD, all-468 0.109 -> 0.074):

| metric | photo | before | after |
|---|---|---|---|
| eye width | 0.443 | 0.486 (+10%) | 0.434 (-2%) |
| brow above iris | 0.390 | 0.277 (-29%) | 0.373 (-4%) |
| brow tail above iris | 0.265 | 0.157 (-41%) | 0.254 (-4%) |
| nose width (wings) | 0.534 | 0.523 (-2%) | 0.480 (-10%) |
| iris to subnasale | 0.739 | 0.812 (+10%) | 0.719 (-3%) |
| mouth width | 0.738 | 0.825 (+12%) | 0.726 (-2%) |
| lip height | 0.235 | 0.290 (+23%) | 0.260 (+11%) |
| iris to chin | 1.663 | 1.753 (+5%) | 1.598 (-4%) |
| cheek width | 1.922 | 2.247 (+17%) | 2.012 (+5%) |
| jaw width | 1.499 | 1.793 (+20%) | 1.601 (+7%) |
| ear oval width | 1.994 | 2.294 (+15%) | 2.070 (+4%) |
| face width/height | 0.774 | 0.887 (+15%) | 0.850 (+10%) |

Dirk (key-landmark RMS 0.088 -> 0.059 IOD, all-468 0.075 -> 0.046):

| metric | photo | before | after |
|---|---|---|---|
| eye width | 0.435 | 0.479 (+10%) | 0.450 (+3%) |
| eye height | 0.111 | 0.162 (+47%) | 0.143 (+29%) |
| brow above iris | 0.342 | 0.286 (-17%) | 0.360 (+5%) |
| nose width (wings) | 0.577 | 0.548 (-5%) | 0.560 (-3%) |
| iris to subnasale | 0.690 | 0.785 (+14%) | 0.739 (+7%) |
| mouth width | 0.888 | 0.828 (-7%) | 0.900 (+1%) |
| lip height | 0.298 | 0.226 (-24%) | 0.267 (-10%) |
| iris to chin | 1.877 | 1.769 (-6%) | 1.855 (-1%) |
| cheek width | 2.255 | 2.241 (-1%) | 2.322 (+3%) |
| jaw width | 1.964 | 1.823 (-7%) | 1.908 (-3%) |
| face height | 2.680 | 2.559 (-5%) | 2.681 (0%) |
| face width/height | 0.841 | 0.876 (+4%) | 0.866 (+3%) |

Photo asymmetry (Puja chin/nose offset +0.10 IOD, head slightly
turned) was deliberately not copied into the symmetric avatar.

### Changes in `generator_core.py`

- `_adjust_face_geometry()` likeness warp (`MPFB_LIKENESS_WARP=0`
  disables; gaussian falloffs, helper verts untouched, before morph
  injection): cheeks forward 7 mm (F) / 6 mm (M); jaw silhouette in
  6.5 mm (F) / out 4 mm (M); temples in 2.5 mm (F); ears tucked in
  6/4 mm; chin up+rounder (F) / down+broader (M); eye sockets out
  2 mm (F, eyeballs follow via `MPFB_EYE_SHIFT_X_MM`), outer canthi
  in, upper lids down; mouth corners in+flatter lips (F) / out+
  fuller lips (M); male nose tip up 5 mm, wings out. Male lower-lid
  opening reduced 2.0 -> 0 mm (eye height was +47%).
- Texture TPS anchors (`project_face_texture(..., gender_value)`):
  brow band raised (brow_z eye+0.142hh F / +0.098hh M, gendered
  tail/inner/bottom offsets), glabella up, eye corners in, male lid
  anchors closer, lip anchors scaled 0.80 (F) / 1.35 (M) about the
  mouth, mouth corner width 0.93x (F) / 1.00x (M), nose anchors up
  (more for M) and wider (F), cheek/jaw silhouette anchors follow
  the warp, female hairline anchor up.
- Texture cleanup blends toward photo skin tone: Puja philtrum
  smudge, red turtleneck sampled along the jaw/neck, nostril
  darkness; both under-eye bags/wrinkles and eye-canthis lash
  darkness; Dirk lower-lip highlight streak. Eye-opening mask
  slightly smaller, fill shading narrower (under-eye patch).
- Base skin tone-matched to the photo cheek colour (per-channel
  damped gain; Puja 1.53x -- neck/body no longer far darker than
  the painted face; Dirk ~0.93-1.11x).
- Eyeballs: iris radius 0.40 -> 0.44 of eyeball, pupil 0.185,
  sclera less stark, iris lowered in the opening via UV v-offset
  (photo irises touch the lower lid; centred irises showed white
  below = staring), grey iris given a slight green-hazel shift.
- Hair: `MPFB_HAIR_SHIFT_Z_MM` / `MPFB_HAIR_SCALE` transform after
  fit. Shipped Puja ponytail01 shift -2 mm scale 1.04, Dirk short01
  shift -4 mm scale 1.04 (covers temple skin triangles).

### Verification / reproduce

Avatars 31 joints, 17 morphs (15 visemes + 2 blink): Puja
2,696,612 bytes, Dirk 2,789,932 bytes. Hair 31 joints each
(4.15 / 3.63 MB), clothing refitted 31 joints each (1.35 MB).
Side profile and blink=1 renders checked (blink closes over the
eyeball, still slightly wavy). Deliverables include
`comparison-puja.png` / `comparison-dirk.png` (photo | avatar,
iris-aligned, matched framing, labeled).

```bash
cd ~/workspace/womb-work
export MPFB_ASSET_ROOT=$PWD/mpfb-assets
./blender/blender -b -P generator_core.py -- placeholder.blend \
  ~/workspace/your_files/puja-headshot-smooth-skin-balanced.png \
  $PWD/out/avatar-puja-like3.glb '{"gender":"0.0","age":0.5,"weight":0.5}' \
  --mpfb-live --landmarks $PWD/out/landmarks.json
MPFB_HAIR_TINT=0.32,0.30,0.30 MPFB_HAIR_SHIFT_Z_MM=-2 MPFB_HAIR_SCALE=1.04 \
  ./blender/blender -b -P generator_core.py -- placeholder.blend /dev/null \
  $PWD/out/hair-puja-like3.glb '{"gender":"0.0","age":0.5,"weight":0.5}' \
  --hair-fit ponytail01
./blender/blender -b -P generator_core.py -- placeholder.blend /dev/null \
  $PWD/out/clothing-puja-like3.glb '{"gender":"0.0","age":0.5,"weight":0.5}' \
  --clothing-fit toigo_basic_tucked_t-shirt
MPFB_DEFAULT_SKIN=middleage_caucasian_male \
  ./blender/blender -b -P generator_core.py -- placeholder.blend \
  ~/workspace/user/files/4171b944-d9aa-4bfd-b709-4b0f3b10567f_0_61q4.jpg \
  $PWD/out/avatar-dirk-like3.glb '{"gender":"1.0","age":0.55,"weight":0.6}' \
  --mpfb-live --landmarks $PWD/out/landmarks-dirk.json
MPFB_HAIR_TINT=2.4,2.4,2.45 MPFB_HAIR_SHIFT_Z_MM=-4 MPFB_HAIR_SCALE=1.04 \
  ./blender/blender -b -P generator_core.py -- placeholder.blend /dev/null \
  $PWD/out/hair-dirk-like3.glb '{"gender":"1.0","age":0.55,"weight":0.6}' \
  --hair-fit short01
./blender/blender -b -P generator_core.py -- placeholder.blend /dev/null \
  $PWD/out/clothing-dirk-like3.glb '{"gender":"1.0","age":0.55,"weight":0.6}' \
  --clothing-fit toigo_basic_tucked_t-shirt
venv/bin/python render_glb_overlay.py out/preview-head-puja-like3.png \
  out/avatar-puja-like3.glb out/hair-puja-like3.glb --head --size=1400x1488
venv/bin/python render_glb_overlay.py out/preview-head-dirk-like3.png \
  out/avatar-dirk-like3.glb out/hair-dirk-like3.glb --head --size=1400x1488
LD_LIBRARY_PATH=$PWD/egl-libs venv/bin/python extract_face_landmarks.py \
  out/preview-head-puja-like3.png out/landmarks-render-puja-like3.json
venv/bin/python likeness_measure.py Puja out/landmarks.json \
  out/landmarks-render-puja-before.json out/landmarks-render-puja-like3.json
venv/bin/python make_comparison.py out/comparison-puja.png \
  ~/workspace/your_files/puja-headshot-smooth-skin-balanced.png \
  out/landmarks.json out/preview-head-puja-like3.png \
  out/landmarks-render-puja-like3.json Puja
# (same three commands with dirk files / label Dirk)
```

### Still different, and why

Not 1:1. Remaining: Puja nose width -10% and nostrils still read
darker/rounder than the photo; her face width/height +10% (photo
oval is partly hidden by coat/hair, render silhouette includes
ears); sclera still more visible than in the photo (no eyelash
geometry, eyeball opening is basemesh-shaped); Dirk eye height
+29% (basemesh opening vs his narrow, heavy-lidded eyes), beard is
texture-only so far less volume/length than the real full beard,
hair is a neat card style vs his messy volume and her wispy
hairline. Single frontal photos cannot give head depth/side shape,
ear shape, hair/beard volume, or remove baked lighting/shadow and
expression (Puja's slight head turn, Dirk's close-up selfie
perspective enlarging the nose). Further gains need side photos or
a scan, eyelash/beard geometry, and better hair assets.

## Nose / under-nose focus pass (2026-12-10, tenth pass)

Dirk: "Super de neus, en vooral eronder gaat het nog niet goed."
New helper `make_nose_zoom.py` (iris-aligned zoomed nose/mouth
comparison crops). Four render-compare iterations, every zoom
inspected visually.

Diagnosis from the zoom: Puja's nostril openings faced the camera
as tall dark holes with a narrow pointed columella hanging below a
pinched alar base, plus a dark shadow shelf across the philtrum;
her photo base is flat and wide, nostrils horizontal slit shadows,
columella short and wide. The eighth-pass "nostril rims in" move
had made the base narrower (nose width -10%). Dirk had the same
class of problem: exposed nostril rims above the moustache with a
pale skin gap where the photo moustache reaches the nose base.

### Changes in `generator_core.py`
- Female nose geometry: tip down 8 mm / back 7 mm (was 6/5),
  lobule wider, alar base OUT 2.8 mm and down (reversing rims-in),
  underside tucked back 6 mm so openings foreshorten, columella
  back 15 mm + up 4.5 mm level with the alar base and widened.
- Male nose geometry: wings out 3.8 mm, underside/columella/
  nostril-rim tuck back (4/9/8 mm).
- Texture anchors: female wing/alar/nostril anchors wider
  (0.305/0.345/0.165 hw); mouth-corner anchor 0.85x (wider nose
  anchors had spread the mouth +9%); philtrum-centre anchor (164)
  male only. Philtrum side anchors (37/267) tried in iteration 1
  wrecked both mouths (lip height +39% F) and were reverted;
  female 164 anchor regressed mouth width and was removed.
- Texture cleanup: female nostril softening 0.45 -> 0.78, under-
  nose philtrum shadow shelf softened, alar-groove softening;
  male nostril softening plus a moustache fill (darken/desaturate
  philtrum band) closing the skin gap under the nostrils.

### Results (photo / before -> after, IOD=1)
Puja: nose wings -10% -> -4%, alar -9% -> -4%, iris-subnasale
-3% -> -1%, mouth width -2% -> +3%, lip height +11% -> +8%;
key RMS 0.065 -> 0.066 (nose region visibly much closer; RMS is
dominated by unchanged regions). Dirk: nose wings -3% -> -4%,
alar -2% -> -3%, iris-subnasale +7% -> +4%, subnasale-mouth
-4% -> +2%, mouth width +1% -> -2%; key RMS 0.059 -> 0.065
(landmark detector reads the moustache fill differently; zoom
visually closer at the nose/moustache junction).

Verified: avatars 31 joints, 17 morphs (15 visemes + 2 blink),
Puja 2,695,544 bytes, Dirk 2,787,808 bytes; hair/clothing 31
joints each. Deliverables add `nose-zoom-puja.png` /
`nose-zoom-dirk.png`; comparisons, head/full previews, GLBs,
`generator_core.py`, `make_nose_zoom.py` synced to both folders.

```bash
cd ~/workspace/womb-work
export MPFB_ASSET_ROOT=$PWD/mpfb-assets
./blender/blender -b -P generator_core.py -- placeholder.blend \
  ~/workspace/your_files/puja-headshot-smooth-skin-balanced.png \
  $PWD/out/avatar-puja-nose4.glb '{"gender":"0.0","age":0.5,"weight":0.5}' \
  --mpfb-live --landmarks $PWD/out/landmarks.json
MPFB_DEFAULT_SKIN=middleage_caucasian_male \
  ./blender/blender -b -P generator_core.py -- placeholder.blend \
  ~/workspace/user/files/4171b944-d9aa-4bfd-b709-4b0f3b10567f_0_61q4.jpg \
  $PWD/out/avatar-dirk-nose4.glb '{"gender":"1.0","age":0.55,"weight":0.6}' \
  --mpfb-live --landmarks $PWD/out/landmarks-dirk.json
venv/bin/python render_glb_overlay.py out/preview-head-puja-nose4.png \
  out/avatar-puja-nose4.glb out/hair-puja-like3.glb --head --size=1400x1488
LD_LIBRARY_PATH=$PWD/egl-libs venv/bin/python extract_face_landmarks.py \
  out/preview-head-puja-nose4.png out/landmarks-render-puja-nose4.json
venv/bin/python make_nose_zoom.py out/nose-zoom-puja-4.png \
  ~/workspace/your_files/puja-headshot-smooth-skin-balanced.png \
  out/landmarks.json out/preview-head-puja-nose4.png \
  out/landmarks-render-puja-nose4.json Puja
# (same render/landmark/zoom commands with dirk files / label Dirk)
```

### Still different, and why
Puja: a central columella notch and philtrum crease shading
remain (basemesh underside topology), alar grooves still read
deeper than the photo, nose still -4% narrow. Dirk: nostril rims
still partly exposed above the moustache and the moustache fill is
flat texture, not hair volume. Single frontal photos cannot give
true nose underside depth; further gains need side/below photos
or a scan, plus beard/moustache geometry.

## Nose surgical pass (2026-12-10, eleventh pass)

Dirk: "Beter, maar nog niet goed genoeg" (Puja nose / under-nose).
Remaining differences listed from the zoom: nostrils washed out by
10th-pass softening (photo: defined dark horizontal ovals), central
columella notch, horizontal philtrum shelf/crease band, deep alar
grooves running diagonally to the mouth corners, nose still -4%
narrow, over-red upper-lip band, wavy mouth line.

Stronger interventions in `generator_core.py` (female path):
- Direct mesh sculpt (`MPFB_NOSE_SCULPT=0` disables): alar groove
  floor pushed forward 6 mm, philtrum band forward 4.5 mm,
  underside verts pulled toward a flat base plane, then 14
  iterations of adjacency Laplacian smoothing over underside +
  philtrum + wings (removes notch/crease shading).
- Reverted harmful 10th-pass tucks: columella back 15 -> 6 mm,
  underside back 6 -> 2 mm (they created the shelf step).
- Alar base out 4.2 mm, lobule wider, wing/alar TPS anchors wider:
  nose width wings/alar -4% -> 0% vs photo.
- Texture: nostril softening 0.78 -> 0.35 and nostrils repainted
  as defined dark slit/oval shadows; philtrum/groove inpaint
  strengthened (0.88/0.90) with near-flat skin fill (luminance
  shading was preserving the shelf); upper-lip red muted.

Four render-compare iterations (nose5-nose8 zooms, all inspected);
nose8 kept. Puja GLB 2,704,636 bytes, 31 joints, 17 morphs. Dirk
regenerated unchanged in size (2,787,808 bytes, female-only
changes) as sanity check.

### Topology limit (honest)
A faint horizontal under-nose band and diagonal groove shading
remain. They are the basemesh's underside/nasolabial topology:
the MPFB nose underside is a shallow folded surface with no real
nostril cavity, so frontal shading there cannot match a real
nose base, and painted nostrils are texture on that fold. Local
options (sculpt, smoothing, inpaint, repaint) are exhausted;
breaking this needs side + below-nose photos or a scan to build
true underside depth, or a different basemesh with nostril
cavities. Mouth line waviness is likewise basemesh lip topology
under the painted mouth.

## Nostril registration pass (2026-12-10, twelfth pass)

Dirk: "De neusgaten van het texture komen niet met het model
overeen" (the texture nostrils do not line up with the model).
Measured on the nose8 GLB with a marked overlay (red = down-facing
mesh underside/rim verts, blue = painted dark verts, frontal
projection): mesh opening centroid x=+/-11.0 mm, 8.8 mm below tip
height; painted dark centroid x=+/-9-10 mm, only 5.5-6.1 mm below
tip. Root cause: three inconsistent heights -- the painted slit
gaussian was centred at nz=0.303 (~2 mm below tip, on the front of
the lobule), the TPS nostril anchor at nose_z-0.062*head_h, and
the actual geometry fold lower still.

Fix in `generator_core.py`: the mesh nostril opening centre is now
measured from the geometry at texture-projection time (mean of
down-facing rim verts in the front underside band; Puja
x=+/-11.1 mm, Dirk x=+/-8.3 mm) and everything registers to it:
TPS nostril anchor (294/64), painted slit gaussian (both genders;
male weaker under the moustache), and nostril softening. The old
misregistered slit band above the opening is inpainted away so no
second dark nostril remains on the lobule.

Result (same overlay measurement): Puja painted centroid
x=+/-10.1-10.6 mm, 8.2-8.5 mm below tip vs mesh x=+/-11.0 mm,
8.8 mm -- offset 0.4-0.9 mm horizontally, 0.3-0.6 mm vertically
(was ~3 mm vertical, gaussian centre ~6.5 mm). Dirk regenerated
with the same registration; nostril slits now sit at the mesh
base above the moustache. Verified: both avatars 31 joints,
17 morphs (15 visemes + 2 blink), Puja 2,704,528 bytes,
Dirk 2,788,556 bytes. Deliverables add
`nostril-overlay-puja-after.png` / `nostril-overlay-dirk-after.png`
(red mesh rim vs blue painted nostril) plus updated nose zooms,
comparisons, head/full previews and GLBs, synced to both folders.
New helper `nostril_overlay.py`.

```bash
cd ~/workspace/womb-work
export MPFB_ASSET_ROOT=$PWD/mpfb-assets
./blender/blender -b -P generator_core.py -- placeholder.blend \
  ~/workspace/your_files/puja-headshot-smooth-skin-balanced.png \
  $PWD/out/avatar-puja-nose9.glb '{"gender":"0.0","age":0.5,"weight":0.5}' \
  --mpfb-live --landmarks $PWD/out/landmarks.json
MPFB_DEFAULT_SKIN=middleage_caucasian_male \
  ./blender/blender -b -P generator_core.py -- placeholder.blend \
  ~/workspace/user/files/4171b944-d9aa-4bfd-b709-4b0f3b10567f_0_61q4.jpg \
  $PWD/out/avatar-dirk-nose9.glb '{"gender":"1.0","age":0.55,"weight":0.6}' \
  --mpfb-live --landmarks $PWD/out/landmarks-dirk.json
venv/bin/python nostril_overlay.py out/avatar-puja-nose9.glb \
  out/nostril-overlay-puja-after.png Puja-after
venv/bin/python render_glb_overlay.py out/preview-head-puja-nose9.png \
  out/avatar-puja-nose9.glb out/hair-puja-like3.glb --head --size=1400x1488
# (same render/landmark/zoom/comparison commands as eleventh pass,
# with nose9 files; dirk likewise)
```

### Still different, and why
Registration is now sub-mm, but the nostril is still a painted
slit on a shallow folded underside with no real cavity (eleventh
pass topology limit unchanged): from below/side angles there is
no true opening depth. That still needs side + below-nose photos
or a scan, or a basemesh with nostril cavities.

## Nose texture widen pass (2026-12-10, thirteenth pass)

Dirk: "Ik denk dat de texture bij de neus 3 of 4 keer zo breed
moet. Nu zijn er 4 neusgaten in plaats van 2." Diagnosis from the
zoom: inner dark pair = geometry fold shading near the columella,
outer pair = painted nostril slits at the measured mesh rim; the
two pairs read as four nostrils.

Fix in `generator_core.py`: localized horizontal stretch of the
photo texture in the nose band (`NOSE_TEXTURE_WIDEN`, default
2.5): sample u is compressed toward the photo nose centre with a
tight gaussian falloff (centre nostril row +0.012 head-heights,
sigma_z 0.034, sigma_x 27 mm) so the photo nostril spans the full
mesh nose width and merges with the geometry opening. Painted
slit sigma widened proportionally (registration centroid from the
twelfth pass kept), slit vertical sigma tightened, and a lit
columella strip painted between the nostrils (female) so they
read as two, not one shadow band.

Tested 2x / 2.5x / 3x / 4x with zoomed crops (first falloff was
too broad and washed out the nose tip at all factors; tightened
and retested): 2x still showed a hint of doubling, 3-4x merged
into a horizontal shadow band, 2.5x gives exactly two wide
nostril slits matching the photo. Dirk regenerated with the same
default; no doubling there (nostrils merge into moustache shadow).
Verified: both avatars 31 joints, 17 morphs (15 visemes + 2
blink), Puja 2,704,984 bytes, Dirk 2,788,540 bytes.

```bash
cd ~/workspace/womb-work
export MPFB_ASSET_ROOT=$PWD/mpfb-assets
./blender/blender -b -P generator_core.py -- placeholder.blend \
  ~/workspace/your_files/puja-headshot-smooth-skin-balanced.png \
  $PWD/out/avatar-puja-final.glb '{"gender":"0.0","age":0.5,"weight":0.5}' \
  --mpfb-live --landmarks $PWD/out/landmarks.json
MPFB_DEFAULT_SKIN=middleage_caucasian_male \
  ./blender/blender -b -P generator_core.py -- placeholder.blend \
  ~/workspace/user/files/4171b944-d9aa-4bfd-b709-4b0f3b10567f_0_61q4.jpg \
  $PWD/out/avatar-dirk-nosew.glb '{"gender":"1.0","age":0.55,"weight":0.6}' \
  --mpfb-live --landmarks $PWD/out/landmarks-dirk.json
# render/landmark/zoom/comparison commands as twelfth pass
```

### Still different, and why
Nostrils are still painted slits on a shallow folded underside
with no real cavity (eleventh-pass topology limit): frontal
reading is now two nostrils, but from below/side there is no true
opening depth. Needs side + below-nose photos or a scan, or a
basemesh with nostril cavities.

## Nose widen tweak + upper-lip centre pass (2026-12-10, fourteenth pass)

Dirk: "Beter, de texture mag iets minder breed. En de bovenlip
minder extreem" -- then corrected: "De kleur van de bovenlip is
oke, alleen te hoog opgetrokken in het midden" (upper-lip colour
is fine; only the centre is pulled up too high).

Tested NOSE_TEXTURE_WIDEN 2.1 / 2.2 / 2.3 in zoomed crops: all
read as exactly two nostrils without doubling; default lowered
2.5 -> 2.2 ("iets minder breed"). Upper lip: colour untouched
(an interim stronger red-muting was reverted before the final
render); shape only -- female upper-lip TPS anchor band compressed
harder (lip_top_scale 0.45 vs lower-lip 0.80), upper-lip geometry
band pushed back 2.5 mm, and the centre peak (Cupid's bow) lowered
2.2 mm with a tight gaussian so the centre sits flatter like the
photo. Dirk regenerated with the same 2.2 default and checked in
zoom: no nostril doubling, upper lip under moustache unchanged.
Verified: both avatars 31 joints, 17 morphs (15 visemes + 2
blink), Puja 2,702,964 bytes, Dirk 2,788,520 bytes.

```bash
cd ~/workspace/womb-work
export MPFB_ASSET_ROOT=$PWD/mpfb-assets
# factor tests: NOSE_TEXTURE_WIDEN=2.1|2.2|2.3 with the Puja
# command below (out/avatar-puja-nw<f>.glb), zoom each
./blender/blender -b -P generator_core.py -- placeholder.blend \
  ~/workspace/your_files/puja-headshot-smooth-skin-balanced.png \
  $PWD/out/avatar-puja-final2.glb '{"gender":"0.0","age":0.5,"weight":0.5}' \
  --mpfb-live --landmarks $PWD/out/landmarks.json
MPFB_DEFAULT_SKIN=middleage_caucasian_male \
  ./blender/blender -b -P generator_core.py -- placeholder.blend \
  ~/workspace/user/files/4171b944-d9aa-4bfd-b709-4b0f3b10567f_0_61q4.jpg \
  $PWD/out/avatar-dirk-final2.glb '{"gender":"1.0","age":0.55,"weight":0.6}' \
  --mpfb-live --landmarks $PWD/out/landmarks-dirk.json
# render/landmark/zoom/comparison commands as thirteenth pass,
# with final2 files
```

## Nose too wide pass (2026-12-10, fifteenth pass)

Dirk: "Nog steeds is de neus te breed. Hij is ongeveer 2x te
breed." Re-examined from scratch: landmark alar/wings width
measured ~0% vs photo, but the nose's visual mass was ~2x --
verts within 15 mm of tip depth spanned ~79 mm (photo alar
~41 mm) after the lobule/alar widening, groove-fill and
cheek-forward warps, and the dark groove/shadow band at
nostril height extended to the cheeks, amplified by the
NOSE_TEXTURE_WIDEN=2.2 texture stretch. Widen 1.0/1.2/1.4
alone barely changed the read (geometry/shading dominated).

Fixes in `generator_core.py`:
- New `NOSE_NARROW` (default 0.25): compresses the female nose
  band horizontally toward the centreline (peak 25% x-scale,
  gaussian falloff) and pushes the outer flanks back 10 mm at
  0.40 scale, restoring a compact prominence. Tested
  0.25/0.40/0.55: 0.40+ pinched the nostrils into tall narrow
  holes; 0.25 keeps slit nostrils. 0 disables.
- `NOSE_TEXTURE_WIDEN` default 2.2 -> 1.2 (tested 1.0/1.2/1.4
  at narrow 0.25; 1.2 keeps exactly two nostrils, no doubling,
  without the wide shadow band).
- Female wing/alar TPS anchors pulled in (0.325/0.365 -> 0.27/
  0.31 of head half-width) so photo nostril/groove texture is
  no longer spread over a wider mesh span than the photo nose.
- Lateral shadow-band inpaint at nostril/philtrum height
  outside |x|>19 mm; painted slit sigma 8.5 -> 6.5 mm.

Result: Puja nose wings/alar now -8% vs photo landmarks
(deliberately slightly narrow, matching the visual read),
key-landmark RMS 0.067 IOD; zoom + full-face comparison show a
compact nose with exactly two nostrils, no 4-nostril doubling.
Dirk regenerated with widen 1.2 (narrow is female-path only):
nose -6%, no doubling, nostrils merge into moustache.
Verified: both avatars 31 joints, 17 morphs (15 visemes +
2 blink), Puja 2,699,044 bytes, Dirk 2,788,524 bytes.

```bash
cd ~/workspace/womb-work
export MPFB_ASSET_ROOT=$PWD/mpfb-assets
# factor tests: NOSE_TEXTURE_WIDEN=1.0|1.2|1.4 and
# NOSE_NARROW=0.25|0.40|0.55 with the Puja command below
./blender/blender -b -P generator_core.py -- placeholder.blend \
  ~/workspace/your_files/puja-headshot-smooth-skin-balanced.png \
  $PWD/out/avatar-puja-final3.glb '{"gender":"0.0","age":0.5,"weight":0.5}' \
  --mpfb-live --landmarks $PWD/out/landmarks.json
MPFB_DEFAULT_SKIN=middleage_caucasian_male \
  ./blender/blender -b -P generator_core.py -- placeholder.blend \
  ~/workspace/user/files/4171b944-d9aa-4bfd-b709-4b0f3b10567f_0_61q4.jpg \
  $PWD/out/avatar-dirk-final3.glb '{"gender":"1.0","age":0.55,"weight":0.6}' \
  --mpfb-live --landmarks $PWD/out/landmarks-dirk.json
# render/landmark/zoom/comparison commands as fourteenth pass,
# with final3 files
```

### Still different, and why
Nostrils are still painted slits on a shallow folded underside
with no real cavity; frontal width/reading now matches the
photo, but from below/side there is no true opening depth.
Needs side + below-nose photos or a scan, or a basemesh with
nostril cavities.

## Diagnostic sheets + model nose widen pass (2026-12-10, sixteenth pass)

Dirk was confused by the nose iterations ("nu zijn we weer terug
bij af en is de neus te smal. Voor mij is het lastig te zien wat
het model doet of dat het juist de texture is"). First produced
diagnostic sheets separating model from texture, without changing
the avatar: `diagnostic-puja.png` (echte foto | model zonder
texture (clay) | texture plat, upright atlas crop with painted
nostrils marked blue | model + texture) and
`diagnostic-nose-puja.png` (zoomed: foto | clay | combined |
wireframe + markers, red = mesh underside verts, blue = painted
dark nostril verts). New helper `make_diagnostic_puja.py`
(renders delivered GLBs as-is; clay = plain grey, texture colour
off, hair alpha cutout kept).

Dirk then confirmed: texture is good, the MODEL nose is too
narrow. Fix is geometry-only: `NOSE_NARROW` default 0.25 -> 0
(fifteenth-pass horizontal compression removed, alar/lobule
width restored). Tested 0.15 / 0.10 / 0 in clay + combined nose
zooms (`make_nose_variants.py`); 0 reads closest to the photo.
Texture settings exactly unchanged: `NOSE_TEXTURE_WIDEN=1.2`,
painted slits, anchors. Painted-nostril registration is measured
from the geometry at projection time and followed the widened
openings automatically (mesh-down centroid x +/-7.8 -> +/-11.3 mm;
painted-dark centroid x -11.0/+10.3 mm, dy vs tip -8.7/-8.6 mm
vs mesh -8.9 mm; offset <=1.0 mm). Landmark nose width
-8% -> -6% vs photo; key-landmark RMS unchanged 0.067 IOD.
Verified Puja GLB 2,702,188 bytes, 31 joints, 17 morphs
(15 visemes + 2 blink). Deliverables updated in both folders,
including regenerated diagnostics for the widened model and
`clay-before-after-puja.png` (clay row + combined row,
voor/na). Dirk's avatar unchanged (narrow was female-path only).

```bash
cd ~/workspace/womb-work
venv/bin/python make_diagnostic_puja.py   # diagnostic sheets
export MPFB_ASSET_ROOT=$PWD/mpfb-assets
# variants: NOSE_NARROW=0.15|0.10|0 with the Puja command below
./blender/blender -b -P generator_core.py -- placeholder.blend \
  ~/workspace/your_files/puja-headshot-smooth-skin-balanced.png \
  $PWD/out/avatar-puja-final4.glb '{"gender":"0.0","age":0.5,"weight":0.5}' \
  --mpfb-live --landmarks $PWD/out/landmarks.json
venv/bin/python render_glb_overlay.py out/preview-head-puja-final4.png \
  out/avatar-puja-final4.glb out/hair-puja-like3.glb --head --size=1400x1488
LD_LIBRARY_PATH=$PWD/egl-libs venv/bin/python extract_face_landmarks.py \
  out/preview-head-puja-final4.png out/landmarks-render-puja-final4.json
venv/bin/python make_comparison.py out/comparison-puja-final4.png \
  ~/workspace/your_files/puja-headshot-smooth-skin-balanced.png \
  out/landmarks.json out/preview-head-puja-final4.png \
  out/landmarks-render-puja-final4.json Puja
venv/bin/python make_nose_zoom.py out/nose-zoom-puja-final4.png \
  ~/workspace/your_files/puja-headshot-smooth-skin-balanced.png \
  out/landmarks.json out/preview-head-puja-final4.png \
  out/landmarks-render-puja-final4.json Puja
venv/bin/python nostril_overlay.py out/avatar-puja-final4.glb \
  out/nostril-overlay-puja-final4.png Puja-final4
venv/bin/python make_nose_variants.py out/clay-before-after-puja.png \
  "voor (smal model)=out/avatar-puja-nn0.25-current.glb" \
  "na (breder model)=out/avatar-puja-final4.glb"
```

### Still different, and why
Nostrils are still painted slits on a shallow folded underside
with no real cavity; frontal registration is ~1 mm, but from
below/side there is no true opening depth. Needs side/below
photos or a scan, or a basemesh with nostril cavities.

## Friend test photo + glasses removal (2026-12-10, seventeenth pass)

Test run on a friend's beach selfie (with his permission; man with
glasses, short grey-blond hair, light stubble) to check whether
Puja's nose problems are pipeline-wide or photo-specific.
Parameters male, age 0.5, weight 0.55,
`MPFB_DEFAULT_SKIN=middleage_caucasian_male`, hair `short01`
tinted grey-blond (`MPFB_HAIR_TINT=3.4,3.1,2.6`, shift -4 mm,
scale 1.04), t-shirt fitted. MediaPipe found all 478 landmarks
despite the glasses.

First run on the original photo: glasses painted into the texture
and warped by the TPS (frame bent around the eye sockets, lenses
as dark patches on the cheeks) — recognizable but clearly wrong
around the eyes. Nose width/nostrils read correctly (two
nostrils, no doubling, no 2x-wide read).

Dirk then asked to remove the glasses first. AI inpaint edit
produced `friend-no-glasses.png`: frame/lenses gone, eyes, brows,
nose bridge and temples reconstructed naturally, identity and
sunset lighting kept, slight skin smoothing. Pipeline rerun on
the cleaned photo with fresh landmarks; delivered
`avatar-friend.glb` is the no-glasses version. Eyes/brows now
clean, no frame warp. Nose still reads correct width with two
nostrils; remaining shared pipeline traits visible here too:
dark under-nose shadow shelf, upper lip centre pulled up /
mouth exaggerated, face texture darker/redder than the photo
(backlit sunset photo, base-skin gain 0.71), stubble texture-only.
Conclusion: Puja's extreme nose-width oscillation was largely
photo/proportion-specific (plus our successive overcorrections);
the under-nose shelf and mouth exaggeration are pipeline-wide.

Verified: avatar 2,649,692 bytes, 31 joints, 17 morphs
(15 visemes + 2 blink); hair 3,731,064 and clothing 1,351,448
bytes, 31 joints each. Deliverables in both folders:
`friend-no-glasses.png`, `avatar-friend.glb`,
`hair-friend-short01.glb`, `clothing-tshirt-friend.glb`,
`preview-head-friend.png`, `preview-friend.png`,
`comparison-friend.png` (echte foto | zonder bril | avatar),
`nose-zoom-friend.png`, `diagnostic-friend.png`,
`diagnostic-nose-friend.png`, `landmarks-friend.json`
(from the cleaned photo), `make_diagnostic_friend.py`.

```bash
cd ~/workspace/womb-work
export MPFB_ASSET_ROOT=$PWD/mpfb-assets
LD_LIBRARY_PATH=$PWD/egl-libs venv/bin/python \
  extract_face_landmarks.py out/friend-no-glasses.png \
  out/landmarks-friend-noglasses.json
MPFB_DEFAULT_SKIN=middleage_caucasian_male \
  ./blender/blender -b -P generator_core.py -- placeholder.blend \
  $PWD/out/friend-no-glasses.png $PWD/out/avatar-friend-noglasses.glb \
  '{"gender":"1.0","age":0.5,"weight":0.55}' \
  --mpfb-live --landmarks $PWD/out/landmarks-friend-noglasses.json
MPFB_HAIR_TINT=3.4,3.1,2.6 MPFB_HAIR_SHIFT_Z_MM=-4 MPFB_HAIR_SCALE=1.04 \
  ./blender/blender -b -P generator_core.py -- placeholder.blend /dev/null \
  $PWD/out/hair-friend-short01.glb \
  '{"gender":"1.0","age":0.5,"weight":0.55}' --hair-fit short01
./blender/blender -b -P generator_core.py -- placeholder.blend /dev/null \
  $PWD/out/clothing-friend.glb \
  '{"gender":"1.0","age":0.5,"weight":0.55}' \
  --clothing-fit toigo_basic_tucked_t-shirt
venv/bin/python render_glb_overlay.py out/preview-head-friend-noglasses.png \
  out/avatar-friend-noglasses.glb out/hair-friend-short01.glb \
  --head --size=1400x1488
DIAG_AVATAR=$HOME/workspace/your_files/womb-fixed/avatar-friend.glb \
  venv/bin/python make_diagnostic_friend.py
```

## Mouth / lips + moustache pass (2026-12-10, eighteenth pass)

Dirk, on the friend avatar: "Bij de lippen gaat het mis, komt het
door zijn snor?" (the lips go wrong, is it because of his
moustache?) Answer with evidence: partly, but mostly no -- the
male mouth settings were tuned on Dirk alone and the upper-lip
dome is pipeline-wide; the friend's light moustache amplified it
and merged into it. New helpers `make_mouth_zoom.py` (zoomed
mouth comparison, optional landmark-ring overlay) and
`mouth_measure.py` (mouth metrics, IOD=1).

### Diagnosis (photo vs render landmarks, IOD=1, before fix)

| metric | friend photo -> render | Dirk | Puja |
|---|---|---|---|
| mouth width | 0.843 -> 1.015 (+20%) | -3% | +8% |
| lip height (0-17) | 0.254 -> 0.533 (+109%) | -24% | -5% |
| upper-lip centre above corners | 0.150 -> 0.319 (+113%) | +48% | +59% |
| mouth centre (13) above corners | 0.044 -> 0.207 (+376%) | +224% | -- |
| subnasale -> lip top | 0.219 -> 0.166 (-24%) | -29% | -14% |

- Photo landmarks are NOT the problem: on the cleaned photo the
  lip ring (red overlay in `mouth-zoom-friend-before-dots.png`)
  sits correctly on the lip boundary, landmark 0 below the
  moustache. On the render the detector reads the moustache arch
  as the lip top and the dome's lower edge as the mouth line --
  that inflates the +109%, but the dome itself is real and
  visible in the plain zoom.
- Pipeline-wide part: Puja (no moustache) and Dirk show the same
  pulled-up upper-lip centre (+59% / +48%). Causes: only lip
  centre (0/17) + corners were TPS-anchored, so the upper-lip
  boundary interpolated as a smooth dome; basemesh mouth crease
  peaks in the centre; upper lip protrudes.
- Male-specific part (tuned on Dirk's full beard, where the
  detector cannot see the lower lip): lip anchor scale 1.35
  (upper AND lower), mouth-corner width 1.00, geometry corners
  out + lips 2 mm forward, no upper-lip flattening (female-only).
  On the friend's thin lips that painted a tall dark dome.
- Moustache part: the fixed-strength moustache fill (0.62,
  darkening a 48 mm-wide philtrum band) was tuned on Dirk's dark
  moustache (photo philtrum/cheek luminance 0.45). The friend's
  is light (0.79), so the fill painted a dark arch merging nose,
  moustache and upper lip; the TPS also warped the moustache
  texture down into the dome because no lip-ring anchors pinned
  the boundary between them.

### Fix in `generator_core.py`

- Lip ring side anchors (12 new TPS anchors, 58-59 total):
  Cupid peaks 37/267, upper sides 39/269, 40/270, lower sides
  84/314, 181/405, 91/321, at anatomical mesh positions
  (x = fraction of corner anchor, z = fraction of centre lip
  band). The painted lip boundary now follows the photo ring
  and facial hair stays above it. (Not the tenth-pass mistake:
  37/267 pinned at philtrum height; here they sit at lip-top
  height.) `MPFB_LIP_RING_ANCHORS=0` disables.
- Anchor scales: male lip scale 1.35 -> 0.60, male upper-lip
  scale 1.35 -> 0.70 (female 0.80/0.45 unchanged), male mouth
  width 1.00 -> 0.88. Env: `MPFB_LIP_SCALE`,
  `MPFB_LIP_TOP_SCALE`, `MPFB_MOUTH_WIDTH_SCALE`.
- Geometry (both genders, male stronger, `MPFB_MOUTH_FLATTEN`
  scales): corners in (male was out), lips back (male was
  2 mm forward), upper-lip band back 3.5 mm (M) / 2.5 mm (F),
  Cupid centre down 3.0/2.2 mm, mouth-line centre peak down
  1.8/1.0 mm, lower-lip band back 2.0/1.0 mm.
- Adaptive moustache fill: strength scaled by measured photo
  philtrum darkness (friend ratio 0.79 -> fill 0.06; Dirk 0.45
  -> 0.62, unchanged), centred on the philtrum anchor height
  and narrower (sigma x 20 mm, z 0.020 head-heights).
  `MPFB_MOUSTACHE_FILL` multiplies (0 disables).

Four friend iterations inspected in mouth zooms (upper lip
-27% at top-scale 0.55, -3..-8% at 0.70; lower lip +82% at
lip-scale 0.75, +36% at 0.60), then all three regenerated.

### Results (before -> after, vs photo)

- Friend: mouth width +20% -> -1%, lip height +109% -> +10%,
  upper-lip centre +113% -> -8%, outer ring height +89% -> +4%.
  Moustache is now a separate thin band above a flat upper lip,
  as in the photo. Remaining: mouth sits lower than in the
  photo (corners +17% below iris; his photo lower face is short
  / camera angle, mesh proportions are generic), lower lip
  still +36% by detector (chin-crease shadow), face darker/
  redder than the backlit photo.
- Dirk: lip height -24% -> -7%, upper-lip centre +48% -> -21%
  (detector reads through the moustache; zoom shows a natural
  flat mouth line under the moustache), mouth width -3% -> -7%,
  lip height/width -22% -> +1%. Key-landmark RMS 0.066 IOD.
- Puja: essentially unchanged visually (female scales kept);
  lip height -5% -> -4%, width +8% -> +7%; upper-lip centre
  detector reading +59% -> +69% is the dark upper-lip line,
  zoom shows no dome regression. Key RMS 0.069 IOD.

Verified: all three avatars 31 joints, 17 morphs (15 visemes +
2 blink); friend 2,648,792, Dirk 2,791,732, Puja 2,701,344
bytes. Hair/clothing GLBs unchanged, 31 joints each.
Deliverables in both folders add `mouth-zoom-{friend,dirk,puja}.png`,
`mouth-zoom-friend-before-dots.png`, `make_mouth_zoom.py`,
`mouth_measure.py`; comparisons (friend comparison uses the
glasses-removed photo), nose zooms, head/full previews and
avatar GLBs updated.

```bash
cd ~/workspace/womb-work
export MPFB_ASSET_ROOT=$PWD/mpfb-assets
MPFB_DEFAULT_SKIN=middleage_caucasian_male \
  ./blender/blender -b -P generator_core.py -- placeholder.blend \
  $PWD/out/friend-no-glasses.png $PWD/out/avatar-friend-final.glb \
  '{"gender":"1.0","age":0.5,"weight":0.55}' \
  --mpfb-live --landmarks $PWD/out/landmarks-friend-noglasses.json
MPFB_DEFAULT_SKIN=middleage_caucasian_male \
  ./blender/blender -b -P generator_core.py -- placeholder.blend \
  ~/workspace/user/files/4171b944-d9aa-4bfd-b709-4b0f3b10567f_0_61q4.jpg \
  $PWD/out/avatar-dirk-final.glb '{"gender":"1.0","age":0.55,"weight":0.6}' \
  --mpfb-live --landmarks $PWD/out/landmarks-dirk.json
./blender/blender -b -P generator_core.py -- placeholder.blend \
  ~/workspace/your_files/puja-headshot-smooth-skin-balanced.png \
  $PWD/out/avatar-puja-final.glb '{"gender":"0.0","age":0.5,"weight":0.5}' \
  --mpfb-live --landmarks $PWD/out/landmarks.json
venv/bin/python render_glb_overlay.py out/preview-head-friend-final.png \
  out/avatar-friend-final.glb out/hair-friend-short01.glb --head --size=1400x1488
LD_LIBRARY_PATH=$PWD/egl-libs venv/bin/python \
  extract_face_landmarks.py out/preview-head-friend-final.png \
  out/landmarks-render-friend-final.json
venv/bin/python mouth_measure.py Vriend out/landmarks-friend-noglasses.json \
  out/landmarks-render-friend-noglasses.json out/landmarks-render-friend-final.json
venv/bin/python make_mouth_zoom.py out/mouth-zoom-friend-final.png \
  out/friend-no-glasses.png out/landmarks-friend-noglasses.json \
  out/preview-head-friend-final.png out/landmarks-render-friend-final.json Vriend
# (same render/landmark/measure/zoom/comparison commands for Dirk
#  and Puja with their files; nose zooms via make_nose_zoom.py)
```

### Still different, and why
Mouth position/proportions still follow the generic basemesh
(friend's mouth lower than his photo), lips/moustache/beard are
texture-only with no hair volume, the mouth-line centre still
shows a slight crease peak, and Puja's dark upper-lip line reads
taller to the detector than it looks. True lip/moustache shape
needs side photos or a scan plus facial-hair geometry.

## Nineteenth pass — friend nose a bit too small: model, not texture (2026-12-10)

Dirk: mouth good now; nose still a bit too small in the model,
texture good (or vice versa, one of the two).

### Which side

Geometry. Rendered nose width already measured +2% (wings
98-327) / +4% (alar 129-358) vs the friend photo (IOD=1), so
the texture span is not too small; iris-to-tip is +21% and
iris-to-subnasale +11% (nose long, not short). The nose reads
small because the male likeness warp pushes tip/underside/
columella/nostril rims 2-8 mm back, flattening the prominence,
and the lobule is narrow. Dirk's own nose width measured
-6/-7%, so a modest male-only geometry enlargement is a
correct general default rather than a friend-specific tweak.
Puja's female path is untouched.

### Fix in `generator_core.py`

Male nose enlarge in the likeness warp: lobule/alar widened
1.5 mm per side and tip/lobule brought 2.5 mm forward, tight
gaussian around the tip/alar band ending well above the lip
band. Env: `MPFB_MALE_NOSE_WIDEN_MM` (default 1.5),
`MPFB_MALE_NOSE_FORWARD_MM` (default 2.5); 0/0 restores the
previous geometry. Texture settings untouched
(`NOSE_TEXTURE_WIDEN=1.2`, same anchors/slits); painted-nostril
registration is measured from the geometry at projection
time, so it follows the enlarged openings. Variants tested on
the friend: 0/0, 1.5/2.5, 2.5/4.0 in nose zooms; 1.5/2.5 chosen
("a bit" too small, not a lot).

### Results

- Friend: wings +2%, alar +5% vs photo (width essentially
  unchanged, as intended); fuller lobule/prominence in zoom
  and comparison; mouth unchanged (width -1% -> +1% detector
  noise, lip height +9% both, mouth zoom visually identical).
- Dirk regenerated with the same default: nose wings -7% ->
  -4%, alar -6% -> -4%, mouth width -7% -> -5%, lip height
  -7% -> 0%; no regression.
- Puja not regenerated (female path unchanged).
- Verified: friend 2,646,580 bytes, Dirk 2,796,436 bytes, both
  31 joints, 17 morphs (15 visemes + 2 blink). Diagnostic
  sheets regenerated for the friend.

```bash
cd ~/workspace/womb-work
export MPFB_ASSET_ROOT=$PWD/mpfb-assets
MPFB_DEFAULT_SKIN=middleage_caucasian_male \
  ./blender/blender -b -P generator_core.py -- placeholder.blend \
  $PWD/out/friend-no-glasses.png $PWD/out/avatar-friend-final.glb \
  '{"gender":"1.0","age":0.5,"weight":0.55}' \
  --mpfb-live --landmarks $PWD/out/landmarks-friend-noglasses.json
MPFB_DEFAULT_SKIN=middleage_caucasian_male \
  ./blender/blender -b -P generator_core.py -- placeholder.blend \
  ~/workspace/user/files/4171b944-d9aa-4bfd-b709-4b0f3b10567f_0_61q4.jpg \
  $PWD/out/avatar-dirk-final.glb '{"gender":"1.0","age":0.55,"weight":0.6}' \
  --mpfb-live --landmarks $PWD/out/landmarks-dirk.json
venv/bin/python render_glb_overlay.py out/preview-head-friend-final.png \
  out/avatar-friend-final.glb out/hair-friend-short01.glb --head --size=1400x1488
LD_LIBRARY_PATH=$PWD/egl-libs venv/bin/python \
  extract_face_landmarks.py out/preview-head-friend-final.png \
  out/landmarks-render-friend-final.json
venv/bin/python likeness_measure.py Vriend out/landmarks-friend-noglasses.json \
  out/landmarks-render-friend-final.json
venv/bin/python make_nose_zoom.py out/nose-zoom-friend-final.png \
  out/friend-no-glasses.png out/landmarks-friend-noglasses.json \
  out/preview-head-friend-final.png out/landmarks-render-friend-final.json Vriend
DIAG_AVATAR=$HOME/workspace/your_files/womb-fixed/avatar-friend.glb \
  venv/bin/python make_diagnostic_friend.py
# (same render/landmark/zoom/comparison commands for Dirk)
```

### Still different, and why

Nose length still reads long vs the friend photo (iris-to-tip
+21%; his photo lower face is short / camera angle, mesh
proportions generic), nostrils remain painted slits on a
shallow folded underside with no real cavity depth from
below/side, and the face texture is darker/redder than the
backlit photo. True nose shape needs side photos or a scan.

## Twentieth pass — friend: texture nose smaller, model nose a tiny bit bigger (2026-12-10)

Dirk: "Ik denk dat de texture te groot is en de modelneus
ongeveer goed, mag iets, klein beetje groter denk ik."

### Fix in `generator_core.py`

Small steps both ways. `NOSE_TEXTURE_WIDEN` default is now
gender-aware: female keeps 1.2 (Puja verified there), male
1.2 -> 1.05. Tested male 1.0/1.05/1.1 in nose zooms (all
exactly two nostrils, no doubling); 1.05 chosen as the small
step Dirk asked for. Male model nose defaults raised a touch:
`MPFB_MALE_NOSE_WIDEN_MM` 1.5 -> 2.0,
`MPFB_MALE_NOSE_FORWARD_MM` 2.5 -> 3.0. Mouth untouched.

### Results

- Friend: wings +3%, alar +5% vs photo; mouth width +1%,
  lip height +10% (unchanged); two nostrils, no doubling.
- Dirk regenerated with same defaults: wings -4% -> -3%,
  alar -4% -> -3%, mouth width -5%, lip height -3%; no
  regression.
- Puja untouched: female texture default still 1.2 and the
  male nose enlarge is male-path only, so her delivered GLB
  is unchanged.
- Verified: friend 2,656,788 bytes, Dirk 2,789,268 bytes,
  both 31 joints, 17 morphs (15 visemes + 2 blink).
  Comparison (echte foto | zonder bril | avatar), nose zooms
  and diagnostic sheets regenerated.

```bash
cd ~/workspace/womb-work
export MPFB_ASSET_ROOT=$PWD/mpfb-assets
MPFB_DEFAULT_SKIN=middleage_caucasian_male \
  ./blender/blender -b -P generator_core.py -- placeholder.blend \
  $PWD/out/friend-no-glasses.png $PWD/out/avatar-friend-final.glb \
  '{"gender":"1.0","age":0.5,"weight":0.55}' \
  --mpfb-live --landmarks $PWD/out/landmarks-friend-noglasses.json
MPFB_DEFAULT_SKIN=middleage_caucasian_male \
  ./blender/blender -b -P generator_core.py -- placeholder.blend \
  ~/workspace/user/files/4171b944-d9aa-4bfd-b709-4b0f3b10567f_0_61q4.jpg \
  $PWD/out/avatar-dirk-final.glb '{"gender":"1.0","age":0.55,"weight":0.6}' \
  --mpfb-live --landmarks $PWD/out/landmarks-dirk.json
# variants: NOSE_TEXTURE_WIDEN=1.0|1.05|1.1 with
# MPFB_MALE_NOSE_WIDEN_MM=2.0 MPFB_MALE_NOSE_FORWARD_MM=3.0
venv/bin/python render_glb_overlay.py out/preview-head-friend-final.png \
  out/avatar-friend-final.glb out/hair-friend-short01.glb --head --size=1400x1488
LD_LIBRARY_PATH=$PWD/egl-libs venv/bin/python \
  extract_face_landmarks.py out/preview-head-friend-final.png \
  out/landmarks-render-friend-final.json
venv/bin/python make_nose_zoom.py out/nose-zoom-friend-final.png \
  out/friend-no-glasses.png out/landmarks-friend-noglasses.json \
  out/preview-head-friend-final.png out/landmarks-render-friend-final.json Vriend
DIAG_AVATAR=$HOME/workspace/your_files/womb-fixed/avatar-friend.glb \
  venv/bin/python make_diagnostic_friend.py
# (same render/landmark/zoom/comparison commands for Dirk)
```

### Still different, and why

Same limits as nineteenth pass: nose length reads long vs the
friend photo, nostrils are painted slits on a shallow fold
with no cavity depth from below/side, face texture darker/
redder than the backlit photo.

## Twenty-first pass — friend: groove contours aligned (2026-12-10)

Dirk annotated the friend nose zoom with 4 red lines: an inner
pair following the texture philtrum/alar-groove edge at
|x|~10 mm (the photo groove position) and an outer pair
following a dark groove/shadow contour at |x|~18.5 mm
descending from the wing -- a double contour per side. The
pairs should coincide.

Diagnosis: filling the model alar groove forward
(`MPFB_MALE_ALAR_GROOVE_FILL_MM` 3/6/9 tested in nose zooms)
barely changed the render, proving the outer contour is
painted texture shadow spread too lateral, not geometry
shading. Groove-fill default therefore stays 0.

Fix in `generator_core.py`: male lateral groove-shadow
inpaint below the nostril row (`MPFB_MALE_GROOVE_INPAINT`
default 0.92, threshold `MPFB_MALE_GROOVE_INPAINT_X_MM`
default 13.0; tested 11/13/15). The outer contour disappears
onto the inner photo edge; nostril slits (exactly two) and
mouth untouched.

Results: friend wings +2%, alar +5% vs photo; mouth width
+1%, lip height +11% (unchanged). Dirk regenerated with the
same default: wings/alar -2%, mouth width -5%, lip height
-3%; no regression. Puja untouched (male-path only).
Verified: friend 2,656,332 bytes, Dirk 2,786,912 bytes, both
31 joints, 17 morphs (15 visemes + 2 blink). Marker zoom
(`nose-zoom-friend-markers.png`, green = coincident
model+texture groove edge), comparison and diagnostic
sheets regenerated.

```bash
cd ~/workspace/womb-work
export MPFB_ASSET_ROOT=$PWD/mpfb-assets
MPFB_DEFAULT_SKIN=middleage_caucasian_male \
  ./blender/blender -b -P generator_core.py -- placeholder.blend \
  $PWD/out/friend-no-glasses.png $PWD/out/avatar-friend-final.glb \
  '{"gender":"1.0","age":0.5,"weight":0.55}' \
  --mpfb-live --landmarks $PWD/out/landmarks-friend-noglasses.json
# variants: MPFB_MALE_GROOVE_INPAINT_X_MM=11|13|15
# (same commands for Dirk; diagnostic via make_diagnostic_friend.py)
```

## Twenty-second pass — friend: texture groove widened to red contour (2026-12-10)

Dirk annotated again: green inner lines (texture groove edge,
|x|~11 mm) vs his red outer lines (|x|~19-20 mm), then clarified:
"De rode is de goede maat. De groene is te smal" -- red is the
correct size, green/texture is too narrow. So the 21st-pass groove
inpaint (which erased the outer contour) was the wrong direction.

Fix in `generator_core.py`: new male groove-band texture widen
`MPFB_MALE_GROOVE_TEXTURE_WIDEN` (default 1.7; tested 1.5/1.7/1.9
in nose zooms) compressing sample-u toward the photo nose centre
in the band below the nostril row, tapered to zero above the lip
so the mouth is untouched; `MPFB_MALE_GROOVE_INPAINT` default
0.92 -> 0. Model geometry untouched. Raising the nostril-row
`NOSE_TEXTURE_WIDEN` alone (1.4/1.8 tested) did not move the
groove edge below the nostrils and merged the nostrils into a
band, so the separate groove band is needed.

Results: friend texture groove/moustache edge now lands on the
red/model contour (marker zoom regenerated, green lines at Dirk's
red positions); exactly two nostrils; detector nose wings +9%,
alar +10%, mouth width +6%, lip height +19% vs photo (detector
reads the widened moustache/groove shadow; mouth geometry
unchanged). Dirk regenerated with same defaults: wings/alar -2%,
mouth width -2%, lip height -3%, no regression. Puja untouched
(male-path only). Verified friend 2,656,972 bytes, Dirk
2,789,856 bytes, both 31 joints, 17 morphs (15 visemes + 2 blink).
Comparison, nose zooms, marker zoom and diagnostic sheets
regenerated.

```bash
cd ~/workspace/womb-work
export MPFB_ASSET_ROOT=$PWD/mpfb-assets
MPFB_DEFAULT_SKIN=middleage_caucasian_male \
  ./blender/blender -b -P generator_core.py -- placeholder.blend \
  $PWD/out/friend-no-glasses.png $PWD/out/avatar-friend-final.glb \
  '{"gender":"1.0","age":0.5,"weight":0.55}' \
  --mpfb-live --landmarks $PWD/out/landmarks-friend-noglasses.json
# variants: MPFB_MALE_GROOVE_TEXTURE_WIDEN=1.5|1.7|1.9
# (same commands for Dirk; diagnostic via make_diagnostic_friend.py)
```

## Twenty-third pass — Puja: friend lessons applied (2026-12-10)

Dirk: friend nose still not quite right, switch to Puja, "we
zijn er bijna". Applied the friend-test diagnostic method to
Puja: nose zoom with edge markers (`nose-zoom-puja-markers.png`,
green = model contour |x|~20 mm, red = texture groove
|x|~13 mm), diagnostic sheets regenerated.

Assessment: nostrils exactly two and registered (mesh opening
centroid x=+-11.3 mm, dy_tip=-8.9 mm; painted-dark centroid
x=-10.7/+10.8 mm, dy_tip=-9.0/-8.9 mm -- sub-mm). Upper-lip
centre and mouth unchanged/good. Remaining mismatch is the
dark under-nose shelf and small nostril slits vs the photo's
larger horizontal openings -- not a groove-width error.

Tested female groove-band texture widen (new
`MPFB_FEMALE_GROOVE_TEXTURE_WIDEN`, mirroring the male 22nd-pass
control) at 1.3/1.5/1.7: all made the under-nose shadow wider/
darker, worse vs photo, so default stays 1.0 (off). Instead
small steps: female inpaint fill lighten
`MPFB_FEMALE_FILL_LIGHTEN` 1.02 -> 1.30 and painted nostril
slit sigma `MPFB_FEMALE_NOSTRIL_SIGMA_MM` 6.5 -> 8.5 (variants
1.15/8.5, 1.30/10, 1.30/8.5 compared; last chosen). Philtrum
reads lighter, nostril slits slightly wider, mouth untouched.

Results: Puja wings 0.494 vs photo 0.534 IOD, alar 0.601 vs
0.647, mouth 0.794 vs 0.737 (detector, unchanged class).
Verified Puja 2,701,740 bytes, 31 joints, 17 morphs
(15 visemes + 2 blink). Dirk/friend unchanged (female-path
only; their GLBs untouched). Comparison, nose/mouth zooms,
marker zoom, diagnostic sheets and previews regenerated.

```bash
cd ~/workspace/womb-work
export MPFB_ASSET_ROOT=$PWD/mpfb-assets
./blender/blender -b -P generator_core.py -- placeholder.blend \
  ~/workspace/your_files/puja-headshot-smooth-skin-balanced.png \
  $PWD/out/avatar-puja-final.glb '{"gender":"0.0","age":0.5,"weight":0.5}' \
  --mpfb-live --landmarks $PWD/out/landmarks.json
# variants: MPFB_FEMALE_GROOVE_TEXTURE_WIDEN=1.3|1.5|1.7 (rejected)
#           MPFB_FEMALE_FILL_LIGHTEN / MPFB_FEMALE_NOSTRIL_SIGMA_MM
venv/bin/python render_glb_overlay.py out/preview-head-puja-final.png \
  out/avatar-puja-final.glb out/hair-puja-like3.glb --head --size=1400x1488
DIAG_AVATAR=$PWD/out/avatar-puja-final.glb venv/bin/python make_diagnostic_puja.py
```

Still different: dark under-nose shelf remains (geometry
shading on the shallow folded underside, no real nostril
cavity), nostrils still smaller than photo openings. True
underside depth needs side/below photos or a scan.

## Twenty-fourth pass — Dirk assessment + Puja double-eye / nostril-end (2026-12-10)

Dirk: "En mijn foto?" (same assessment for his avatar), then on
Puja: "Zie je die ogen, ik zie er 4, 2 wat vaag en gedeeltelijk
onder de andere" (4 eyes, 2 vague/partial under the others), and
on the Puja markers: "De buitenkant van de neusgaten horen te
eindigen bij rood, ze eindigen bij groen nu" (nostril outer side
should end at red |x|~13 mm, currently ends at green |x|~20 mm).

### Dirk
Diagnostic sheets created (`make_diagnostic_dirk.py`, adapted from
the friend script): clay model groove/shelf wide, texture nostril
slits small dots, dark shelf above the moustache. Variants tested
in nose zooms: male groove texture widen 1.4 / 2.0, and wider/
stronger nostril slits + fill lighten. Chosen small steps, now
defaults: male nostril sigma 6.5 -> 8.5 mm
(`MPFB_MALE_NOSTRIL_SIGMA_MM`), strength 0.55 -> 0.75
(`MPFB_MALE_NOSTRIL_STRENGTH`), male fill lighten 1.05 -> 1.20
(`MPFB_MALE_FILL_LIGHTEN`), and groove texture widen is now
adaptive to measured moustache darkness (Dirk ratio 0.45 -> 1.4,
friend 0.79 -> 1.7, interpolated; env still overrides), so the
friend keeps his verified 1.7. Mouth/beard unchanged. Dirk final:
wings -1%, alar -0%, mouth width -2% vs photo; mesh nostril
centroid x=+-8.9 mm, dy_tip -6.2 mm.

### Puja eyes (double-eye fix)
Eye zoom confirmed a vague semicircular painted/geometry eye
under each eyeball. Larger eyeball scale (1.0/1.05) and lower-lid
geometry fill/raise (tested, env controls
`MPFB_FEMALE_UNDER_EYE_FORWARD_MM` / `MPFB_FEMALE_LOWER_LID_UP_MM`,
default off) barely changed it; the ghost sits below the old eye
mask feather and the fill preserved its luminance outline.
Fix defaults: eye mask rz scale 2.0 (`MPFB_EYE_MASK_RZ_SCALE`),
inner 0.55, feather 0.30, fill luminance floor 0.97
(`MPFB_EYE_FILL_LUM_LO`), under-eye blend 0.42 -> 0.70
(`MPFB_UNDER_EYE_BLEND`). Exactly two eyes now read on Puja;
Dirk and friend checked with eye zooms and regenerated with the
same defaults, no double-eye effect (Dirk under-eye wrinkles
remain natural, friend clean).

### Puja nostril outer end at red
Female nostril sigma 8.5 -> 4.0 mm, lateral shadow inpaint
threshold 19 -> 10 mm (`MPFB_FEMALE_LATERAL_X_MM`), female nose
texture widen 1.2 -> 1.0. Dark nostril extent now ends at the
red line in `nose-zoom-puja-markers.png`; a faint geometry shelf
shadow still reaches toward green (shallow folded underside, no
real cavity). Painted-dark centroid x=-10.9/+10.8 mm,
dy_tip -8.9/-8.8 mm vs mesh x=+-11.3 mm, dy_tip -8.9 mm.

Verified: Dirk 2,788,096, Puja 2,700,800, friend 2,656,692
bytes; all 31 joints, 17 morphs (15 visemes + 2 blink).
Comparisons, nose/mouth/eye zooms, marker zooms, diagnostic
sheets and previews regenerated for all three.

```bash
cd ~/workspace/womb-work
export MPFB_ASSET_ROOT=$PWD/mpfb-assets
MPFB_DEFAULT_SKIN=middleage_caucasian_male \
  ./blender/blender -b -P generator_core.py -- placeholder.blend \
  ~/workspace/user/files/4171b944-d9aa-4bfd-b709-4b0f3b10567f_0_61q4.jpg \
  $PWD/out/avatar-dirk-final.glb '{"gender":"1.0","age":0.55,"weight":0.6}' \
  --mpfb-live --landmarks $PWD/out/landmarks-dirk.json
./blender/blender -b -P generator_core.py -- placeholder.blend \
  ~/workspace/your_files/puja-headshot-smooth-skin-balanced.png \
  $PWD/out/avatar-puja-final.glb '{"gender":"0.0","age":0.5,"weight":0.5}' \
  --mpfb-live --landmarks $PWD/out/landmarks.json
MPFB_DEFAULT_SKIN=middleage_caucasian_male \
  ./blender/blender -b -P generator_core.py -- placeholder.blend \
  $PWD/out/friend-no-glasses.png $PWD/out/avatar-friend-final.glb \
  '{"gender":"1.0","age":0.5,"weight":0.55}' \
  --mpfb-live --landmarks $PWD/out/landmarks-friend-noglasses.json
DIAG_AVATAR=$PWD/out/avatar-dirk-final.glb venv/bin/python make_diagnostic_dirk.py
DIAG_AVATAR=$PWD/out/avatar-puja-final.glb venv/bin/python make_diagnostic_puja.py
DIAG_AVATAR=$PWD/out/avatar-friend-final.glb venv/bin/python make_diagnostic_friend.py
```

## Twenty-fifth pass — profile: upper-lip projection + nostril cavities (2026-12-10)

Dirk viewed the GLBs from the side in a GLB viewer: "de
bovenlip is te ver naar achteren" (upper lip too far back in
profile), and Puja's nostrils don't add up from 3/4-below.
One more profile-focused attempt.

Assessment (new renderer yaw/pitch in `render_glb_overlay.py`,
`--yaw=90` profile, `--yaw=30 --pitch=-22` 3/4 from below;
midline projection measured from the GLBs): the frontal passes
had pushed the upper-lip band back 2.5 mm (female) / 3.5 mm
(male) on top of the generic mouth band, leaving the male
upper lip ~6 mm behind the lower lip (Dirk upper z=144.0 vs
lower 150.3 mm; friend 145.6 vs 152.2), flattening the
philtrum. Puja was closer (134.1 vs 133.0) but still flat.

Fix in `generator_core.py`: upper-lip backward push mostly
removed and the band brought forward to natural projection —
defaults `MPFB_UPPER_LIP_BACK_MM` female 0 / male 0.5,
`MPFB_UPPER_LIP_FORWARD_MM` female 1.5 / male 3.5 (variants
female 0/1/2, male 2/3/4.5 rendered in profile; chosen values
put the upper lip just ahead of / level with the lower lip
without a frontal dome, which the lipring anchors now control).
Resulting midline: Dirk upper ~150 vs lower 150.3, friend
similar, Puja upper ~133-134 vs lower 133.0. Frontal renders
checked: mouth unchanged, no dome regression.

Puja nostril underside: real nostril pit geometry
(`_add_nostril_cavities`, displacement only so indices/UVs/
weights/morphs stay valid): verts inside a horizontal ellipse
at each measured opening displaced up+back with cosine
falloff, slight rim raise. `MPFB_NOSTRIL_CAVITY_MM` depth
(default 5.0; 0/3/5 compared in 3/4-from-below renders, 5
reads as defined dark openings, 3 subtle, 0 painted slits
only), radii 6.5x4.0 mm, rim 0.7 mm. Applied to all three.
Honest limit: pits are scoops in the shallow fold, not true
cavities with an inner wall; from directly below they read as
depressions, not holes. True underside still needs side/below
photos or a scan.

Verified: Puja 2,701,212, Dirk 2,786,748, friend 2,656,428
bytes; all 31 joints, 17 morphs (15 visemes + 2 blink).
Profile before/after + 3/4-below sheets
(`profile-comparison-{puja,dirk,friend}.png`), frontal head
previews regenerated.

```bash
cd ~/workspace/womb-work
export MPFB_ASSET_ROOT=$PWD/mpfb-assets
./blender/blender -b -P generator_core.py -- placeholder.blend \
  ~/workspace/your_files/puja-headshot-smooth-skin-balanced.png \
  $PWD/out/avatar-puja-final.glb '{"gender":"0.0","age":0.5,"weight":0.5}' \
  --mpfb-live --landmarks $PWD/out/landmarks.json
MPFB_DEFAULT_SKIN=middleage_caucasian_male \
  ./blender/blender -b -P generator_core.py -- placeholder.blend \
  ~/workspace/user/files/4171b944-d9aa-4bfd-b709-4b0f3b10567f_0_61q4.jpg \
  $PWD/out/avatar-dirk-final.glb '{"gender":"1.0","age":0.55,"weight":0.6}' \
  --mpfb-live --landmarks $PWD/out/landmarks-dirk.json
MPFB_DEFAULT_SKIN=middleage_caucasian_male \
  ./blender/blender -b -P generator_core.py -- placeholder.blend \
  $PWD/out/friend-no-glasses.png $PWD/out/avatar-friend-final.glb \
  '{"gender":"1.0","age":0.5,"weight":0.55}' \
  --mpfb-live --landmarks $PWD/out/landmarks-friend-noglasses.json
venv/bin/python render_glb_overlay.py out/profile-puja-final.png \
  out/avatar-puja-final.glb --head --yaw=90 --size=900x950
venv/bin/python render_glb_overlay.py out/threequarter-below-puja-final.png \
  out/avatar-puja-final.glb --head --yaw=30 --pitch=-22 --size=900x950
# variants: MPFB_UPPER_LIP_FORWARD_MM / MPFB_NOSTRIL_CAVITY_MM
```

## Twenty-sixth pass — dressed merged GLBs + friend glasses + code package (2026-12-10)

Dirk: good for now, he'll continue later himself. Dress the
avatars with hair, give the friend glasses, hand over all code.
Clothing from the MakeHuman Community CC0 asset packs
(files.makehumancommunity.org; system assets + shirts01 already
local in `mpfb-assets/`).

Outfits fitted with the existing `--clothing-fit` pipeline:
Puja `female_elegantsuit01` (striped blouse + skirt) + `shoes03`,
Dirk `male_casualsuit01` (blue shirt + jeans) + `shoes01`,
friend `male_casualsuit02` (blue longsleeve + jeans) + `shoes02`.
Tight female suits let the avatar body poke through at
bust/torso/thighs; new `MPFB_CLOTHING_INFLATE_MM` offsets garment
verts along normals — Puja 7 mm fixed it, shoes 4 mm. Male suits
needed no inflation. Hair as before: Puja `ponytail01` near-black,
Dirk/friend `short01` grey / grey-blond.

Friend glasses: no glasses asset in the local packs, so
`make_glasses.py` builds procedural black rectangular frames
(rims, bridge, temples, nose pads; frame only, no lens plane —
some viewers render it opaque), positioned from the avatar's
Eyeballs bbox, skinned 100% to the Head joint, skeleton copied
from the avatar GLB.

Merged single GLBs per person via `merge_glbs_python.py`
(avatar + hair + clothing + shoes [+ glasses]):
`avatar-puja-dressed.glb` 11,647,400 B, `avatar-dirk-dressed.glb`
18,128,420 B, `avatar-friend-dressed.glb` 17,656,160 B.
Verified: body mesh keeps 17 morphs (15 visemes + 2 blink),
every skin 31 joints, meshes Eyeballs/Human/hair/clothing/shoes
(+Glasses). Note: merge duplicates the skeleton per part (same
joint names/transforms), as with the earlier separate files.
Front + profile dressed previews rendered for all three and
visually checked: outfits sit correctly, glasses on the nose
with temples to the ears.

Code package `womb-code-alle-code.zip`: all project .py files
(generator_core.py, server.py, extract_face_landmarks.py,
remove_background.py, merge_glbs_python.py, make_glasses.py,
install_mpfb.py, render/diagnostic/measure helpers), Dockerfile,
requirements.txt, README, CHANGELOG.md, landmarks JSONs.
Dressed package `womb-avatars-gekleed.zip`: merged GLBs +
dressed previews. Friend's original photo not included.

```bash
cd ~/workspace/womb-work
export MPFB_ASSET_ROOT=$PWD/mpfb-assets
MPFB_CLOTHING_INFLATE_MM=7 ./blender/blender -b -P generator_core.py -- \
  placeholder.blend /dev/null $PWD/out/clothing-puja-elegant-infl7.glb \
  '{"gender":"0.0","age":0.5,"weight":0.5}' --clothing-fit female_elegantsuit01
./blender/blender -b -P generator_core.py -- placeholder.blend /dev/null \
  $PWD/out/clothing-dirk-male_casualsuit01.glb \
  '{"gender":"1.0","age":0.55,"weight":0.6}' --clothing-fit male_casualsuit01
./blender/blender -b -P generator_core.py -- placeholder.blend /dev/null \
  $PWD/out/clothing-friend-male_casualsuit02.glb \
  '{"gender":"1.0","age":0.5,"weight":0.55}' --clothing-fit male_casualsuit02
# shoes likewise: shoes03/shoes01/shoes02 with MPFB_CLOTHING_INFLATE_MM=4
venv/bin/python make_glasses.py out/avatar-friend-final.glb out/glasses-friend.glb
venv/bin/python merge_glbs_python.py out/avatar-puja-final.glb \
  hair-puja-ponytail.glb tmp.glb   # repeat per part, see CHANGELOG
venv/bin/python render_glb_overlay.py out/dressed-puja-final.png \
  out/avatar-puja-dressed.glb --size=800x1100
venv/bin/python render_glb_overlay.py out/dressed-puja-profile.png \
  out/avatar-puja-dressed.glb --size=800x1100 --yaw=90
```

## Twenty-seventh pass — Puja's dress + rounded upper-lip profile (2026-12-10)

Dirk: "Geef Puja de mooiste jurk", plus upper lip still
slightly too far back and may run a little rounded instead
of straight ("het mag best een klein beetje rond aflopen
ipv recht").

Dress01 CC0 pack downloaded from MakeHuman Community
(files2.makehumancommunity.org/asset_packs/dress01/
dress01_cc0.zip, 44 MB) into `mpfb-assets/clothes/`.
Four candidates fitted on Puja (inflate 4 mm) and rendered:
`toigo_halter_dress_with_fluted_skirt` (long maroon halter
gown), `toigo_camisole_dress_with_full_skirt` (purple),
`toigo_bodice_dress_with_lace_ruffle_skirt` (pink lace),
`toigo_dress_with_tiered_skirt` (floral tiered). Chosen:
the long maroon halter gown — most elegant, fits with no
body poke-through. Merged avatar + ponytail + dress +
shoes03 into `avatar-puja-jurk.glb`, also overwriting
`avatar-puja-dressed.glb`.

Upper lip: forward default female 1.5 -> 2.5 mm, male
3.5 -> 4.5 mm, vertical falloff widened (sigma 8 -> 12 mm,
centred mouth_z+10 mm) so the philtrum-to-lip profile
curves gently instead of running straight/flat. All three
avatars regenerated; frontal mouth unchanged (lipring
anchors), profile renders checked for all three. Dressed
merged GLBs rebuilt for Dirk/friend too (same outfits,
friend keeps glasses).

Verified: Puja jurk 10,815,896 B, Dirk dressed
18,129,160 B, friend dressed 17,652,312 B; body mesh
17 morphs (15 visemes + 2 blink), every skin 31 joints.

```bash
cd ~/workspace/womb-work
curl -L -o downloads/dress01_cc0.zip \
  https://files2.makehumancommunity.org/asset_packs/dress01/dress01_cc0.zip
unzip -o downloads/dress01_cc0.zip -d mpfb-assets
export MPFB_ASSET_ROOT=$PWD/mpfb-assets
MPFB_CLOTHING_INFLATE_MM=4 ./blender/blender -b -P generator_core.py -- \
  placeholder.blend /dev/null \
  $PWD/out/dress-puja-toigo_halter_dress_with_fluted_skirt.glb \
  '{"gender":"0.0","age":0.5,"weight":0.5}' \
  --clothing-fit toigo_halter_dress_with_fluted_skirt
# regenerate avatars (upper-lip defaults now F2.5/M4.5 mm),
# merge avatar+hair+dress+shoes, render front + profile
venv/bin/python render_glb_overlay.py out/dressed-puja-jurk-final.png \
  out/avatar-puja-jurk.glb --size=800x1100
venv/bin/python render_glb_overlay.py out/dressed-puja-jurk-profile.png \
  out/avatar-puja-jurk.glb --size=800x1100 --yaw=90
```

## Twenty-eighth pass — friend new photo + tougher outfit (2026-12-10)

Dirk supplied a better photo of the same friend (no glasses,
straight, no backlight) and asked to try again with tougher
clothing ("stoerdere kleding"). Fresh 478 landmarks, full
pipeline rerun (male, age 0.5, weight 0.55,
`middleage_caucasian_male` skin). Skin tone now natural
(base-skin gain 0.88/0.84/0.92 vs the backlit sunset shot's
darker/redder result); mouth width +4% vs photo, nose wings
+8%; dark under-nose shelf remains (shallow-fold limit).

Tougher outfit from MakeHuman Community CC0 packs
(pants01/shoes01/shirts01 downloaded): black-tinted
`elvs_crude_t-shirt_male` (baseColorFactor 0.08 grey-black),
`cortu_cargo_pants`, `toigo_ankle_boots_male` (inflate 4 mm),
`short01` grey-blond hair, procedural black rectangular
glasses rebuilt on the new avatar. Merged dressed GLB
18,136,808 B; avatar 2,666,400 B; 31 joints, 17 morphs
(15 visemes + 2 blink) verified.

```bash
cd ~/workspace/womb-work
LD_LIBRARY_PATH=$PWD/egl-libs venv/bin/python extract_face_landmarks.py \
  ~/workspace/user/files/1000070445_6_tss1.jpg out/landmarks-friend-new.json
export MPFB_ASSET_ROOT=$PWD/mpfb-assets
MPFB_DEFAULT_SKIN=middleage_caucasian_male \
  ./blender/blender -b -P generator_core.py -- placeholder.blend \
  ~/workspace/user/files/1000070445_6_tss1.jpg out/avatar-friend-new.glb \
  '{"gender":"1.0","age":0.5,"weight":0.55}' \
  --mpfb-live --landmarks $PWD/out/landmarks-friend-new.json
# clothing-fit cortu_cargo_pants / elvs_crude_t-shirt_male /
# toigo_ankle_boots_male (inflate 4), tint tee black via pygltflib,
# make_glasses.py, merge avatar+hair+tee+cargo+boots+glasses
venv/bin/python render_glb_overlay.py out/dressed-friend-new.png \
  out/avatar-friend-dressed-new.glb --size=800x1100
```

## Twenty-ninth pass — wearables API: hair/shoes/glasses (2026-12-10)

Dirk asked for the latest code with hair, glasses and shoes as API
options like clothing, as separate wearables he can swap in his app.

- Hair endpoint already existed (`GET /v1/avatar/{id}/hair/{name}`,
  `--hair-fit`); verified.
- New `GET /v1/avatar/{id}/shoes/{name}` + generator `--shoes-fit`
  (shoes live in the `clothes` asset subdir; separate route/cache
  under `<avatar>/shoes/` is what makes them independently swappable).
- New `GET /v1/avatar/{id}/glasses/{style}` + generator
  `--glasses-fit STYLE`: procedural frames built in Blender from the
  fitted eyeball bbox (make_glasses.py construction integrated),
  skinned 100% to Head, exported with the same 31-joint armature.
  Styles: rectangular_black/brown/red, round_black, round_tortoise,
  sunglasses_black. Unknown style -> 404 with the list.
- New `GET /v1/wearables` catalog (hair/clothing/shoes names from
  installed packs under MPFB_ASSET_ROOT + glasses styles) for app menus.
- Fixed malformed `pygltflib0.166.0` line in requirements.txt.

Verified: real Blender generation of hair (short01), shoes
(toigo_ankle_boots_male) and glasses (rectangular_black) wearables
for male age 0.5/weight 0.55 — each a single-mesh GLB with 31-joint
skin; overlay render on the friend avatar shows hair/glasses/boots
aligned. FastAPI TestClient with mocked Blender: catalog 200,
shoes/glasses/hair/clothing 200, second shoes request served from
cache (no Blender call), unknown glasses style 404, unknown
avatar 404.

```bash
cd ~/workspace/womb-work
export MPFB_ASSET_ROOT=$PWD/mpfb-assets BLENDER_USER_CONFIG=$PWD/blender-config
./blender/blender -b -P generator_core.py -- placeholder.blend /dev/null \
  $PWD/out/wearable-glasses-test.glb '{"gender":"1.0","age":0.5,"weight":0.55}' \
  --glasses-fit rectangular_black
./blender/blender -b -P generator_core.py -- placeholder.blend /dev/null \
  $PWD/out/wearable-shoes-test.glb '{"gender":"1.0","age":0.5,"weight":0.55}' \
  --shoes-fit toigo_ankle_boots_male
curl -s http://localhost:8090/v1/wearables
curl -sS -o glasses.glb http://localhost:8090/v1/avatar/<ID>/glasses/round_black
```

## Thirtieth pass — detail back in the code: MPFB_DETAIL (2026-12-10)

Dirk noticed an early Puja version (pig-nose era) had better
detail than the current one and wanted those details back IN
THE CODE. Correct diagnosis: shape fixes were bought with
detail removal -- nostril/groove/philtrum/lateral inpaint at
0.88-0.92, under-eye blend 0.70, eye-corner 0.45-0.55,
fill-lighten 1.30/1.20 flattening fill luminance, upper-lip
red muting 0.85, paint alpha 0.97, JPEG q92.

New `MPFB_DETAIL` env (0..1, default 0.85; 0 = previous
behaviour exactly) in `project_face_texture()`:
- Scales down only detail-killing softening/inpaint blends
  (soften_keep = 1-0.9*detail = 0.23 at default): nostril
  softening, alar groove, lateral shadow, philtrum smudge,
  male nostril/lower-lip blends. Under-eye/eye-corner and
  under-nose shelf blends scale gentler (1-0.35/0.5*detail)
  because full removal brought back bags/shelf in testing.
- Correctness masks stay full: eye mask (double eyes),
  turtleneck neck stripe, old misregistered slit erase.
- Fill-lighten pulled back toward 1.0; lip muting halved;
  paint alpha 0.97 -> 1.0; JPEG q92 -> q96 at default.
- Unsharp reinjection of photo high frequencies over the
  painted head region (amount 0.40*detail, radius 2 texels).
Geometry, anchors, registration, mouth, eyes untouched.

Measured (face-crop Laplacian mean, higher = more detail):
early 6.95, current softened 6.62, detail-restored 7.21 --
detail now exceeds the early version while keeping current
shape. Tradeoff honestly: some under-eye/nose-shelf shading
returns with the detail (it is photo detail); MPFB_DETAIL
0.5-0.6 is softer, 1.0 maximum. All three avatars
regenerated at default; Dirk beard/moustache detail visibly
crisper, no mouth/eye regression. Dressed merged GLBs not
rebuilt this pass (rebuild via merge_glbs_python.py).

```bash
cd ~/workspace/womb-work
export MPFB_ASSET_ROOT=$PWD/mpfb-assets BLENDER_USER_CONFIG=$PWD/blender-config
# MPFB_DETAIL defaults to 0.85; set 0 for old softened look
./blender/blender -b -P generator_core.py -- placeholder.blend \
  ~/workspace/your_files/puja-headshot-smooth-skin-balanced.png \
  $PWD/out/avatar-puja-detail.glb \
  '{"gender":"0.0","age":0.5,"weight":0.5}' \
  --mpfb-live --landmarks $PWD/out/landmarks.json
```

## Thirty-first pass — dressed merged GLBs rebuilt with detail avatars (2026-12-10)

Follow-up to the thirtieth pass, which regenerated the bare
avatars with `MPFB_DETAIL` but did not rebuild the dressed
merged GLBs, so those still carried the old softened faces.
Rebuilt all three dressed GLBs swapping in only the new
detail avatar bodies; outfits unchanged (Puja ponytail +
long maroon `toigo_halter_dress_with_fluted_skirt` + shoes03,
Dirk short01 + `male_casualsuit01` + shoes01, friend short01
+ black tee + `cortu_cargo_pants` + `toigo_ankle_boots_male`
+ glasses). Hair GLBs taken from
`~/workspace/your_files/womb-fixed/hair-*.glb`. Friend
glasses rebuilt on the new avatar with `make_glasses.py`;
result byte-identical to `glasses-friend-new.glb` (eye bbox
unchanged), so fit is unchanged. No generator/geometry/
texture changes. Old dressed files kept in `out/` as
`*-pre-detail.glb`.

Verified: `avatar-puja-jurk.glb` = `avatar-puja-dressed.glb`
10,821,488 B (meshes Eyeballs/Human/ponytail01/
dress_long_fluted_skirt/shoes03), `avatar-dirk-dressed.glb`
18,138,284 B (Eyeballs/Human/short01/male_casualsuit01/
shoes01), `avatar-friend-dressed.glb` 18,138,692 B
(Eyeballs/Human/short01/crude_male_shirt/cargo_pants/
boots_ankle_male/Glasses); Human mesh keeps 17 morphs
(15 visemes + eyeBlinkLeft/Right), every skin 31 joints.
Front + profile previews (800x1100) rendered and checked:
outfits/glasses sit correctly, faces show the sharper
detail. Copied to `~/workspace/your_files/womb-fixed/` and
`~/workspace/goals/womb-avatar-creator/files/womb-fixed/`
(in sync, `diff -rq` clean); `womb-avatars-gekleed.zip`
refreshed with the three dressed GLBs + front/profile
previews (Puja previews now the jurk renders).

```bash
cd ~/workspace/womb-work
H=~/workspace/your_files/womb-fixed
venv/bin/python make_glasses.py out/avatar-friend-detail.glb \
  out/glasses-friend-detail.glb
# Puja
venv/bin/python merge_glbs_python.py out/avatar-puja-detail.glb \
  $H/hair-puja-ponytail.glb out/tmp-puja1.glb
venv/bin/python merge_glbs_python.py out/tmp-puja1.glb \
  out/dress-puja-toigo_halter_dress_with_fluted_skirt.glb out/tmp-puja2.glb
venv/bin/python merge_glbs_python.py out/tmp-puja2.glb \
  out/shoes-puja.glb out/avatar-puja-jurk.glb
cp out/avatar-puja-jurk.glb out/avatar-puja-dressed.glb
# Dirk
venv/bin/python merge_glbs_python.py out/avatar-dirk-detail.glb \
  $H/hair-dirk-short01.glb out/tmp-dirk1.glb
venv/bin/python merge_glbs_python.py out/tmp-dirk1.glb \
  out/clothing-dirk-male_casualsuit01.glb out/tmp-dirk2.glb
venv/bin/python merge_glbs_python.py out/tmp-dirk2.glb \
  out/shoes-dirk.glb out/avatar-dirk-dressed.glb
# Friend
venv/bin/python merge_glbs_python.py out/avatar-friend-detail.glb \
  $H/hair-friend-short01.glb out/tmp-friend1.glb
venv/bin/python merge_glbs_python.py out/tmp-friend1.glb \
  out/clothing-friend-black-tee.glb out/tmp-friend2.glb
venv/bin/python merge_glbs_python.py out/tmp-friend2.glb \
  out/clothing-friend-cortu_cargo_pants.glb out/tmp-friend3.glb
venv/bin/python merge_glbs_python.py out/tmp-friend3.glb \
  out/clothing-friend-toigo_ankle_boots_male.glb out/tmp-friend4.glb
venv/bin/python merge_glbs_python.py out/tmp-friend4.glb \
  out/glasses-friend-detail.glb out/avatar-friend-dressed-new.glb
cp out/avatar-friend-dressed-new.glb out/avatar-friend-dressed.glb
venv/bin/python render_glb_overlay.py out/dressed-puja-jurk-final.png \
  out/avatar-puja-jurk.glb --size=800x1100
venv/bin/python render_glb_overlay.py out/dressed-dirk-final.png \
  out/avatar-dirk-dressed.glb --size=800x1100
venv/bin/python render_glb_overlay.py out/dressed-friend-final.png \
  out/avatar-friend-dressed.glb --size=800x1100
# profiles likewise with --yaw=90
```
