#!/usr/bin/env python3
"""Zoomed nose/under-nose comparison: photo | avatar, iris-aligned.
Usage: make_nose_zoom.py out.png photo photo_lm render render_lm label"""
import json, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont

def panel(path, lm_path, W=620, H=620, iod_px=520):
    im = Image.open(path).convert('RGB')
    d = json.load(open(lm_path)); lm = d['landmarks']
    iw, ih = im.size
    def pt(i): return np.array([lm[i]['x']*iw, lm[i]['y']*ih])
    mid = (pt(468)+pt(473))/2
    iod = np.linalg.norm(pt(473)-pt(468))
    scale = iod_px/iod
    # centre crop on nose tip / philtrum midpoint, slightly below tip
    centre = (pt(1)+pt(0))/2 + np.array([0, 0.08*iod])
    im2 = im.resize((round(iw*scale), round(ih*scale)), Image.LANCZOS)
    canvas = Image.new('RGB', (W, H), (255,255,255))
    canvas.paste(im2, (round(W/2-centre[0]*scale), round(H/2-centre[1]*scale)))
    return canvas

out, photo, plm, render, rlm, label = sys.argv[1:7]
img = Image.new('RGB', (1240, 680), (255,255,255))
img.paste(panel(photo, plm), (0,60)); img.paste(panel(render, rlm), (620,60))
dr = ImageDraw.Draw(img)
try: font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 32)
except Exception: font = ImageFont.load_default()
dr.rectangle([0,0,1240,60], fill=(30,30,30))
dr.text((20,12), f'{label} neus — echte foto', fill=(255,255,255), font=font)
dr.text((640,12), f'{label} neus — avatar', fill=(255,255,255), font=font)
dr.line([620,60,620,680], fill=(180,180,180), width=2)
img.save(out); print(out, img.size)
