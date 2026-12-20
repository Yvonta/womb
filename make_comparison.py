#!/usr/bin/env python3
"""Side-by-side photo|avatar, aligned by iris midpoint, same IOD px.
Usage: make_comparison.py out.png photo photo_lm.json render render_lm.json label"""
import json, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont

def panel(img_path, lm_path, W=700, H=900, iod_px=250, iris_y=330):
    im = Image.open(img_path).convert('RGB')
    d = json.load(open(lm_path)); lm = d['landmarks']
    iw, ih = im.size
    p = np.array([[lm[i]['x']*iw, lm[i]['y']*ih] for i in (468, 473)])
    mid = p.mean(0); iod = np.linalg.norm(p[1]-p[0])
    scale = iod_px/iod
    im2 = im.resize((round(iw*scale), round(ih*scale)), Image.LANCZOS)
    canvas = Image.new('RGB', (W, H), (255, 255, 255))
    canvas.paste(im2, (round(W/2-mid[0]*scale), round(iris_y-mid[1]*scale)))
    return canvas

out, photo, plm, render, rlm, label = sys.argv[1:7]
left = panel(photo, plm); right = panel(render, rlm)
img = Image.new('RGB', (1400, 960), (255, 255, 255))
img.paste(left, (0, 60)); img.paste(right, (700, 60))
dr = ImageDraw.Draw(img)
try:
    font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 34)
except Exception:
    font = ImageFont.load_default()
dr.rectangle([0, 0, 1400, 60], fill=(30, 30, 30))
dr.text((20, 12), f'{label} — echte foto', fill=(255, 255, 255), font=font)
dr.text((720, 12), f'{label} — avatar', fill=(255, 255, 255), font=font)
dr.line([700, 60, 700, 960], fill=(180, 180, 180), width=2)
img.save(out); print(out, img.size)
