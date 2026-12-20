#!/usr/bin/env python3
"""Diagnostic sheets for Puja: photo | clay model | texture | combined,
plus a zoomed nose sheet with wireframe/marker overlay.
Does not modify the avatar; renders the delivered GLBs as-is.
Usage: make_diagnostic_puja.py"""
import json, os, shutil, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from render_glb_overlay import meshes, sample_tex

ROOT = os.path.expanduser('~/workspace')
AVATAR = os.environ.get('DIAG_AVATAR', f'{ROOT}/your_files/womb-fixed/avatar-adult-age05.glb')
HAIR = f'{ROOT}/your_files/womb-fixed/hair-friend-short01.glb'
PHOTO = f'{ROOT}/your_files/womb-fixed/friend-no-glasses.png'
PHOTO_LM = f'{ROOT}/your_files/womb-fixed/landmarks-friend.json'
OUTDIRS = [f'{ROOT}/your_files/womb-fixed',
           f'{ROOT}/goals/womb-avatar-creator/files/womb-fixed']

FONT_B = '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
FONT_R = '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'
def font(sz, bold=True):
    try: return ImageFont.truetype(FONT_B if bold else FONT_R, sz)
    except Exception: return ImageFont.load_default()

ALL = meshes(AVATAR) + meshes(HAIR)
BODY = max(meshes(AVATAR), key=lambda m: len(m[0]))
pos, nrm, idx, col, uv, tex, factor = BODY
top_body = pos[:, 1].max()
cand = np.where((np.abs(pos[:,0])<0.01)&(pos[:,1]>top_body-0.20)&(pos[:,1]<top_body-0.08))[0]
TIP = cand[np.argmax(pos[cand,2])]
TIP_POS = pos[TIP]

def render(mode, W, H, xlim, ylim):
    """mode: 'clay' (plain grey, no texture colour) or 'combined'."""
    canvas = np.ones((H, W, 3)); zbuf = np.full((H, W), -1e9)
    light = np.array([-0.3, 0.4, 0.86]); light /= np.linalg.norm(light)
    for p, n, ix, c, u, t, f in ALL:
        sx = (p[:,0]-xlim[0])/(xlim[1]-xlim[0])*W
        sy = (ylim[1]-p[:,1])/(ylim[1]-ylim[0])*H
        tx, ty, tz = sx[ix], sy[ix], p[ix,2]
        keep = (tx.max(1)>=0)&(tx.min(1)<W)&(ty.max(1)>=0)&(ty.min(1)<H)
        for fi in np.where(keep)[0]:
            xs, ys, zs = tx[fi], ty[fi], tz[fi]
            x0,x1 = max(int(xs.min()),0), min(int(np.ceil(xs.max())),W-1)
            y0,y1 = max(int(ys.min()),0), min(int(np.ceil(ys.max())),H-1)
            if x1<x0 or y1<y0: continue
            den = (ys[1]-ys[2])*(xs[0]-xs[2])+(xs[2]-xs[1])*(ys[0]-ys[2])
            if abs(den)<1e-9: continue
            gx, gy = np.meshgrid(np.arange(x0,x1+1), np.arange(y0,y1+1))
            w0 = ((ys[1]-ys[2])*(gx-xs[2])+(xs[2]-xs[1])*(gy-ys[2]))/den
            w1 = ((ys[2]-ys[0])*(gx-xs[2])+(xs[0]-xs[2])*(gy-ys[2]))/den
            w2 = 1-w0-w1
            inside = (w0>=-0.01)&(w1>=-0.01)&(w2>=-0.01)
            if not inside.any(): continue
            z = w0*zs[0]+w1*zs[1]+w2*zs[2]
            sub = zbuf[y0:y1+1, x0:x1+1]; upd = inside&(z>sub)
            if not upd.any(): continue
            rgba = None
            if u is not None and t is not None:
                tuv = u[ix[fi]]
                pu = w0*tuv[0,0]+w1*tuv[1,0]+w2*tuv[2,0]
                pv = w0*tuv[0,1]+w1*tuv[1,1]+w2*tuv[2,1]
                rgba = sample_tex(t, pu, pv)
                upd = upd & (rgba[...,3] > 0.45)   # hair-card alpha cutout
                if not upd.any(): continue
            if mode == 'clay':
                colpix = np.full((y1-y0+1, x1-x0+1, 3), 0.72)
            elif rgba is not None:
                colpix = rgba[...,:3]
                if f is not None: colpix = colpix*f
            else:
                cc = c[ix[fi]]
                colpix = w0[...,None]*cc[0]+w1[...,None]*cc[1]+w2[...,None]*cc[2]
            tn = n[ix[fi]]
            nn = w0[...,None]*tn[0]+w1[...,None]*tn[1]+w2[...,None]*tn[2]
            if mode == 'clay':
                shade = 0.32 + 0.68*np.clip(nn@light, 0, 1)
            else:
                shade = 0.55 + 0.45*np.clip(nn@light, 0, 1)
            colpix = np.clip(colpix*shade[...,None], 0, 1)
            canvas[y0:y1+1, x0:x1+1][upd] = colpix[upd]
            sub[upd] = z[upd]
    return Image.fromarray((np.clip(canvas,0,1)*255).astype(np.uint8)), zbuf

def proj(p, W, H, xlim, ylim):
    return ((p[...,0]-xlim[0])/(xlim[1]-xlim[0])*W,
            (ylim[1]-p[...,1])/(ylim[1]-ylim[0])*H)

# ---- marker sets (same definitions as nostril_overlay.py) ----
ty, tz = TIP_POS[1], TIP_POS[2]
mesh_down = ((nrm[:,1]<-0.35)&(np.abs(pos[:,0])<0.026)&(np.abs(pos[:,0])>0.004)
             &(pos[:,1]<ty-0.003)&(pos[:,1]>ty-0.016)&(pos[:,2]>tz-0.012))
rgba_v = sample_tex(tex, uv[:,0], uv[:,1]); lum = rgba_v[:,:3].mean(1)
painted_dark = ((lum<0.22)&(np.abs(pos[:,0])<0.026)&(np.abs(pos[:,0])>0.002)
                &(pos[:,1]<ty+0.002)&(pos[:,1]>ty-0.020)&(pos[:,2]>tz-0.050))
for label, sel in [('mesh-down', mesh_down), ('painted-dark', painted_dark)]:
    for sgn in (-1, 1):
        mm = sel & (np.sign(pos[:,0])==sgn)
        c = pos[mm].mean(0)
        print(f'{label} {"L" if sgn<0 else "R"}: n={mm.sum()} '
              f'x={c[0]*1000:.1f}mm dy_tip={(c[1]-ty)*1000:.1f}mm z={c[2]*1000:.1f}mm')

def draw_wireframe_markers(img, zbuf, xlim, ylim):
    W, H = img.size
    ov = Image.new('RGBA', (W, H), (0,0,0,0)); dr = ImageDraw.Draw(ov)
    # wireframe: body triangles in the nose box, front-facing
    cent = pos[idx].mean(1)
    fn = nrm[idx].mean(1)
    sel = ((np.abs(cent[:,0])<0.045)&(cent[:,1]>ty-0.045)&(cent[:,1]<ty+0.045)
           &(cent[:,2]>0.07)&(fn[:,2]>0.15))
    for fi in np.where(sel)[0]:
        pts = [proj(pos[v], W, H, xlim, ylim) for v in idx[fi]]
        # skip edges hidden well behind the surface
        cx, cy = np.mean([p[0] for p in pts]), np.mean([p[1] for p in pts])
        if 0 <= cx < W and 0 <= cy < H and cent[fi,2] < zbuf[int(cy), int(cx)]-0.006:
            continue
        dr.line(pts+[pts[0]], fill=(0,90,140,110), width=1)
    img = Image.alpha_composite(img.convert('RGBA'), ov).convert('RGB')
    dr = ImageDraw.Draw(img)
    for selm, color in [(mesh_down,(230,0,0)), (painted_dark,(0,70,230))]:
        for i in np.where(selm)[0]:
            x, y = proj(pos[i], W, H, xlim, ylim)
            if 0<=x<W and 0<=y<H and pos[i,2] >= zbuf[int(y),int(x)]-0.004:
                r = 4 if color==(230,0,0) else 6
                if color==(230,0,0):
                    dr.ellipse([x-r,y-r,x+r,y+r], fill=color)
                else:
                    dr.ellipse([x-r,y-r,x+r,y+r], outline=color, width=2)
        for sgn in (-1,1):
            mm = selm & (np.sign(pos[:,0])==sgn)
            c = pos[mm].mean(0); x, y = proj(c, W, H, xlim, ylim)
            dr.line([x-16,y,x+16,y], fill=color, width=3)
            dr.line([x,y-16,x,y+16], fill=color, width=3)
    return img

# ---- texture atlas crops (face lies sideways in atlas: u=down face, v=across) ----
tex_img = Image.fromarray((np.clip(tex,0,1)*255).astype(np.uint8)).convert('RGB')
def atlas_crop(u0,u1,v0,v1,W,H):
    th, tw = tex.shape[:2]
    crop = tex_img.crop((round(u0*tw), round(v0*th), round(u1*tw), round(v1*th)))
    crop = crop.transpose(Image.Transpose.ROTATE_270)  # 90 CW: forehead to top
    # fit into W x H on white
    s = min(W/crop.width, H/crop.height)
    crop = crop.resize((round(crop.width*s), round(crop.height*s)), Image.LANCZOS)
    canvas = Image.new('RGB', (W,H), (255,255,255))
    canvas.paste(crop, ((W-crop.width)//2, (H-crop.height)//2))
    return canvas, (s, (u0,u1,v0,v1), ((W-crop.width)//2,(H-crop.height)//2), crop.size)

def mark_texture(img, meta):
    s, (u0,u1,v0,v1), (ox,oy), (cw,ch) = meta
    th, tw = tex.shape[:2]
    dr = ImageDraw.Draw(img)
    # painted-dark vertex UVs -> upright crop coords
    for i in np.where(painted_dark)[0]:
        u, v = uv[i]
        if not (u0<=u<=u1 and v0<=v<=v1): continue
        cx, cy = (u-u0)*tw, (v-v0)*th          # in stored crop
        rx, ry = (v1-v0)*th-1-cy, cx           # after ROTATE_90_CLOCKWISE
        x, y = ox+rx*s, oy+ry*s
        dr.ellipse([x-7,y-7,x+7,y+7], outline=(0,70,230), width=3)
    return img

# ---- photo panel, iris-aligned to the render framing ----
lm = json.load(open(PHOTO_LM))['landmarks']
def photo_panel(W,H,iod_px,iris_y,nose_centre=False):
    im = Image.open(PHOTO).convert('RGB'); iw, ih = im.size
    p = lambda i: np.array([lm[i]['x']*iw, lm[i]['y']*ih])
    mid = (p(468)+p(473))/2; iod = np.linalg.norm(p(473)-p(468))
    scale = iod_px/iod
    im2 = im.resize((round(iw*scale), round(ih*scale)), Image.LANCZOS)
    canvas = Image.new('RGB', (W,H), (255,255,255))
    if nose_centre:
        centre = (p(1)+p(0))/2 + np.array([0, 0.08*iod])
        canvas.paste(im2, (round(W/2-centre[0]*scale), round(H/2-centre[1]*scale)))
    else:
        canvas.paste(im2, (round(W/2-mid[0]*scale), round(iris_y-mid[1]*scale)))
    return canvas

def sheet(panels, labels, sublabels, out_name, panel_w, panel_h, title_h=64, sub_h=44):
    W = panel_w*len(panels); H = title_h+panel_h+sub_h
    img = Image.new('RGB', (W,H), (255,255,255))
    dr = ImageDraw.Draw(img)
    dr.rectangle([0,0,W,title_h], fill=(30,30,30))
    for i,(p,lab,sub) in enumerate(zip(panels,labels,sublabels)):
        img.paste(p, (i*panel_w, title_h))
        dr.text((i*panel_w+18, 14), lab, fill=(255,255,255), font=font(34))
        dr.rectangle([i*panel_w, title_h+panel_h, (i+1)*panel_w, H], fill=(245,245,245))
        # wrap sublabel manually on ' / '
        lines = sub.split(' / ')
        for j,line in enumerate(lines[:2]):
            dr.text((i*panel_w+18, title_h+panel_h+6+j*20), line,
                    fill=(40,40,40), font=font(19, bold=False))
        if i: dr.line([i*panel_w,0,i*panel_w,H], fill=(180,180,180), width=2)
    for d in OUTDIRS:
        os.makedirs(d, exist_ok=True)
        img.save(os.path.join(d,out_name))
    print(out_name, img.size)

if os.environ.get('DIAG_SKIP_SHEETS') != '1':
    # ===== main sheet: head framing (same as preview-head) =====
    PW, PH = 640, 760
    top = max(m[0][:,1].max() for m in ALL)
    ylim = (top-0.40, top+0.02)
    half = (ylim[1]-ylim[0])*PW/PH/2; xlim = (-half, half)
    px_per_m = PW/(2*half)
    eye_y_px = (ylim[1]-1.487)/(ylim[1]-ylim[0])*PH
    iod_px = 0.062*px_per_m
    photo = photo_panel(PW,PH,iod_px,eye_y_px)
    clay,_ = render('clay', PW,PH,xlim,ylim)
    combined,_ = render('combined', PW,PH,xlim,ylim)
    texpanel, meta = atlas_crop(0.16,0.82,0.17,0.83,PW,PH)
    texpanel = mark_texture(texpanel, meta)
    sheet([photo,clay,texpanel,combined],
          ['1. echte foto','2. model zonder texture','3. texture (plat)','4. model + texture'],
          ['zoals aangeleverd / (uitgesneden op dezelfde schaal)',
           'alleen de 3D-vorm, grijs / geen kleur, geen foto',
           'de foto als verf op een plat vlak / blauw = geschilderde neusgaten',
           'vorm + verf samen / dit is de huidige avatar'],
          'diagnostic-friend.png', PW, PH)

    # ===== zoom sheet: nose =====
    ZW, ZH = 640, 640
    zxlim = (-0.055, 0.055); zylim = (ty-0.065, ty+0.045)
    zpx_per_m = ZW/(zxlim[1]-zxlim[0])
    zphoto = photo_panel(ZW,ZH,0.062*zpx_per_m,0,nose_centre=True)
    zclay,_ = render('clay', ZW,ZH,zxlim,zylim)
    zcombined,zbuf = render('combined', ZW,ZH,zxlim,zylim)
    zwire = draw_wireframe_markers(zcombined.copy(), zbuf, zxlim, zylim)
    sheet([zphoto,zclay,zcombined,zwire],
          ['1. echte foto (neus)','2. model zonder texture','3. model + texture','4. + lijnen en markers'],
          ['echte neus en neusgaten /',
           'vorm van het model: / neusrug, vleugels, onderkant',
           'met de foto-texture erop /',
           'rood = onderkant model / blauw = geschilderd neusgat'],
          'diagnostic-nose-friend.png', ZW, ZH)
    print('tip', TIP_POS, 'top', top)
