#!/usr/bin/env python3
"""Mouth metrics photo vs render, IOD=1. Usage: mouth_measure.py label photo.json render.json [...]"""
import json, sys
import numpy as np
def load(p):
    d=json.load(open(p)); W,H=d['image_width'],d['image_height']
    pts=np.array([[l['x']*W,l['y']*H] for l in d['landmarks']],float)
    iod=np.linalg.norm(pts[473]-pts[468])
    return (pts-(pts[468]+pts[473])/2)/iod
def metrics(P):
    corner_y=(P[61][1]+P[291][1])/2
    m={}
    m['mouth_width_61_291']=float(np.linalg.norm(P[61]-P[291]))
    m['lip_height_0_17']=float(P[17][1]-P[0][1])
    m['upper_lip_centre_above_corners']=float(corner_y-P[0][1])
    m['upper_lip_37_267_above_corners']=float(corner_y-(P[37][1]+P[267][1])/2)
    m['upper_lip_39_269_above_corners']=float(corner_y-(P[39][1]+P[269][1])/2)
    m['cupid_dip_0_vs_37_267']=float(P[0][1]-(P[37][1]+P[267][1])/2) # + = centre below peaks (normal dip)
    m['lower_lip_below_corners']=float(P[17][1]-corner_y)
    m['mouth_centre13_above_corners']=float(corner_y-P[13][1])
    m['subnasale2_to_liptop0']=float(P[0][1]-P[2][1])
    m['philtrum164_to_liptop0']=float(P[0][1]-P[164][1])
    m['subnasale_to_corners']=float(corner_y-P[2][1])
    m['corner_y_below_iris']=float(corner_y)
    m['liptop_y_below_iris']=float(P[0][1])
    m['lip_height_over_width']=m['lip_height_0_17']/m['mouth_width_61_291']
    # outer lip ring vertical extent sampled
    ring=[61,185,40,39,37,0,267,269,270,409,291,375,321,405,314,17,84,181,91,146]
    m['outer_ring_height']=float(P[ring][:,1].max()-P[ring][:,1].min())
    m['outer_ring_width']=float(P[ring][:,0].max()-P[ring][:,0].min())
    return m
if __name__=='__main__':
    label=sys.argv[1]; pm=metrics(load(sys.argv[2]))
    renders=[(p,metrics(load(p))) for p in sys.argv[3:]]
    print(f"== {label} mouth (IOD=1) ==")
    print(f"{'metric':38s} {'photo':>7s}"+"".join(f" {('r'+str(i+1)):>7s} {'diff%':>7s}" for i in range(len(renders))))
    for k,v in pm.items():
        row=f"{k:38s} {v:7.3f}"
        for _,r in renders:
            rv=r[k]; row+=f" {rv:7.3f} {(rv-v)/abs(v)*100 if abs(v)>1e-6 else 0:+6.0f}%"
        print(row)
    for p,_ in renders: print(" ",p)
