#!/usr/bin/env python3
"""Zoomed mouth comparison: photo | avatar, iris-aligned, optional landmark dots.
Usage: make_mouth_zoom.py out.png photo photo_lm render render_lm label [--dots]"""
import json, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont
RING=[61,185,40,39,37,0,267,269,270,409,291,375,321,405,314,17,84,181,91,146]
INNER=[78,191,80,81,82,13,312,311,310,415,308,324,318,402,317,14,87,178,88,95]
def panel(path, lm_path, dots, W=620, H=520, iod_px=760):
    im = Image.open(path).convert('RGB')
    d = json.load(open(lm_path)); lm = d['landmarks']
    iw, ih = im.size
    def pt(i): return np.array([lm[i]['x']*iw, lm[i]['y']*ih])
    iod = np.linalg.norm(pt(473)-pt(468)); scale = iod_px/iod
    centre = (pt(2)+pt(17))/2 + np.array([0, -0.02*iod])
    # centre on photo-anatomy equivalent: use subnasale..lower lip of THIS image
    im2 = im.resize((round(iw*scale), round(ih*scale)), Image.LANCZOS)
    canvas = Image.new('RGB', (W, H), (255,255,255))
    off = np.array([W/2-centre[0]*scale, H/2-centre[1]*scale])
    canvas.paste(im2, (round(off[0]), round(off[1])))
    if dots:
        dr = ImageDraw.Draw(canvas)
        for ring, col in ((RING,(255,40,40)),(INNER,(40,120,255))):
            pts=[tuple(pt(i)*scale+off) for i in ring]
            dr.line(pts+[pts[0]], fill=col, width=3)
            for p in pts: dr.ellipse([p[0]-4,p[1]-4,p[0]+4,p[1]+4], fill=col)
        for i,col in ((2,(0,200,0)),(164,(0,200,0)),(0,(255,200,0)),(17,(255,200,0))):
            p=tuple(pt(i)*scale+off); dr.ellipse([p[0]-6,p[1]-6,p[0]+6,p[1]+6], outline=col, width=3)
    return canvas
if __name__=='__main__':
    out, photo, plm, render, rlm, label = sys.argv[1:7]
    dots = '--dots' in sys.argv
    img = Image.new('RGB', (1240, 580), (255,255,255))
    img.paste(panel(photo, plm, dots), (0,60)); img.paste(panel(render, rlm, dots), (620,60))
    dr = ImageDraw.Draw(img)
    try: font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 32)
    except Exception: font = ImageFont.load_default()
    dr.rectangle([0,0,1240,60], fill=(30,30,30))
    dr.text((20,12), f'{label} mond — echte foto', fill=(255,255,255), font=font)
    dr.text((640,12), f'{label} mond — avatar', fill=(255,255,255), font=font)
    dr.line([620,60,620,580], fill=(180,180,180), width=2)
    img.save(out); print(out, img.size)
