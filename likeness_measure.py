#!/usr/bin/env python3
"""Compare photo vs render MediaPipe landmarks, normalized IOD=1.
Usage: likeness_measure.py label photo.json render.json [render2.json ...]"""
import json, sys
import numpy as np

def load(p):
    d=json.load(open(p)); W,H=d['image_width'],d['image_height']
    pts=np.array([[l['x']*W,l['y']*H] for l in d['landmarks']],float)
    iod=np.linalg.norm(pts[473]-pts[468])
    # normalize: origin iris midpoint, scale iod, y down
    return (pts-(pts[468]+pts[473])/2)/iod

def metrics(P):
    def d(a,b): return float(np.linalg.norm(P[a]-P[b]))
    def dy(a,b): return float(P[b][1]-P[a][1])  # b below a
    def dx(a,b): return float(P[b][0]-P[a][0])
    m={}
    m['eye_width']=(d(33,133)+d(263,362))/2
    m['eye_height']=(d(159,145)+d(386,374))/2
    m['inner_canthal']=d(133,362)
    m['outer_canthal']=d(33,263)
    m['brow_above_iris']=-( (P[105][1]+P[334][1])/2 - (P[468][1]+P[473][1])/2 )
    m['brow_inner_above_iris']=-((P[107][1]+P[336][1])/2)
    m['brow_tail_above_iris']=-((P[70][1]+P[300][1])/2)
    m['brow_length']=(d(107,70)+d(336,300))/2
    m['brow_thickness']=(d(105,52)+d(334,282))/2
    m['brow_inner_gap']=d(107,336)
    m['nose_width_wings']=d(98,327)
    m['nose_width_alar']=d(129,358)
    m['iris_to_subnasale']=dy(468,2)  # approx, iris y~0
    m['iris_to_nosetip']=float(P[1][1])
    m['mouth_width']=d(61,291)
    m['lip_height']=d(0,17)
    m['mouth_below_iris']=float((P[61][1]+P[291][1])/2)
    m['subnasale_to_mouth']=float((P[61][1]+P[291][1])/2-P[2][1])
    m['lowerlip_to_chin']=dy(17,152)
    m['iris_to_chin']=float(P[152][1])
    m['forehead10_above_iris']=-float(P[10][1])
    m['glabella_above_iris']=-float(P[168][1])
    m['face_height_10_chin']=dy(10,152)
    m['cheek_width_93_323']=dx(93,323)
    m['cheekbone_50_280']=dx(50,280)
    m['jaw_width_172_397']=dx(172,397)
    m['jaw234_454']=dx(234,454)
    m['ear_oval_127_356']=dx(127,356)
    m['ear_y_vs_iris']=float((P[127][1]+P[356][1])/2)
    m['width_over_height']=m['cheek_width_93_323']/m['face_height_10_chin']
    m['chin_x_offset']=float(P[152][0])
    m['nosetip_x_offset']=float(P[1][0])
    m['mouth_center_x']=float((P[61][0]+P[291][0])/2)
    return m

KEY=[10,152,1,2,0,17,61,291,33,133,263,362,159,145,386,374,105,334,107,336,70,300,98,327,93,323,172,397,50,280,127,356,168,151]
def rms(photo,render,idx):
    # already iris-aligned, iod-scaled; no further alignment (that IS the framing)
    diff=render[idx]-photo[idx]
    return float(np.sqrt((diff**2).sum(1).mean())), float(np.abs(diff).mean())

if __name__=='__main__':
    label=sys.argv[1]; photo=load(sys.argv[2]); pm=metrics(photo)
    renders=[(p,load(p)) for p in sys.argv[3:]]
    print(f"== {label} (IOD=1) ==")
    hdr=f"{'metric':28s} {'photo':>7s}"+"".join(f" {('r'+str(i+1)):>7s} {'diff%':>7s}" for i in range(len(renders)))
    print(hdr)
    for k,v in pm.items():
        row=f"{k:28s} {v:7.3f}"
        for _,r in renders:
            rv=metrics(r)[k]; row+=f" {rv:7.3f} {(rv-v)/abs(v)*100 if v else 0:+6.0f}%"
        print(row)
    for p,r in renders:
        rk,_=rms(photo,r,KEY); ra,_=rms(photo,r,list(range(468)))
        print(f"{p}: key-landmark RMS={rk:.3f} IOD, all-468 RMS={ra:.3f} IOD")
