#!/usr/bin/env python3
"""Compare NOSE_NARROW variants: clay row + combined row, nose zoom.
Usage: make_nose_variants.py out.png label:path [label:path ...]"""
import os, sys
os.environ['DIAG_SKIP_SHEETS'] = '1'
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import make_diagnostic_puja as D
from render_glb_overlay import meshes
from PIL import Image, ImageDraw

out = sys.argv[1]
items = []
for a in sys.argv[2:]:
    lab, path = a.split('=', 1); items.append((lab, path))
PW, PH, TH = 520, 520, 56
img = Image.new('RGB', (PW*len(items), TH+2*PH), (255,255,255))
dr = ImageDraw.Draw(img)
dr.rectangle([0,0,PW*len(items),TH], fill=(30,30,30))
# zoom bounds from current tip (same for all variants)
ty = D.TIP_POS[1]
xlim, ylim = (-0.055,0.055), (ty-0.065, ty+0.045)
hair = meshes(D.HAIR)
for i,(lab,path) in enumerate(items):
    D.ALL = meshes(path) + hair
    clay,_ = D.render('clay', PW, PH, xlim, ylim)
    comb,_ = D.render('combined', PW, PH, xlim, ylim)
    img.paste(clay, (i*PW, TH)); img.paste(comb, (i*PW, TH+PH))
    dr.text((i*PW+16, 12), lab, fill=(255,255,255), font=D.font(30))
    dr.text((i*PW+16, TH+10), 'model (klei)', fill=(60,60,60), font=D.font(22))
    dr.text((i*PW+16, TH+PH+10), 'model + texture', fill=(255,255,255), font=D.font(22))
    if i: dr.line([i*PW,0,i*PW,TH+2*PH], fill=(180,180,180), width=2)
img.save(out); print(out, img.size)
