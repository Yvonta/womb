import sys, numpy as np
from PIL import Image, ImageDraw
sys.path.insert(0,'.')
from render_glb_overlay import meshes, sample_tex

def overlay(path, out, label):
    ms = meshes(path)
    pos,nrm,idx,col,uv,tex,factor = max(ms, key=lambda m: len(m[0]))
    top = pos[:,1].max()
    cand = np.where((np.abs(pos[:,0])<0.01)&(pos[:,1]>top-0.20)&(pos[:,1]<top-0.08))[0]
    tip = cand[np.argmax(pos[cand,2])]; ty,tz = pos[tip,1],pos[tip,2]
    W=H=900; xlim=(-0.055,0.055); ylim=(ty-0.065,ty+0.045)
    def proj(p):
        return ((p[:,0]-xlim[0])/(xlim[1]-xlim[0])*W, (ylim[1]-p[:,1])/(ylim[1]-ylim[0])*H)
    canvas=np.ones((H,W,3)); zbuf=np.full((H,W),-1e9)
    light=np.array([-0.3,0.4,0.86]); light/=np.linalg.norm(light)
    sx,sy=proj(pos)
    tx,tyv,tz2=sx[idx],sy[idx],pos[idx,2]
    for fi in range(len(idx)):
        xs,ys,zs=tx[fi],tyv[fi],tz2[fi]
        if xs.max()<0 or xs.min()>=W or ys.max()<0 or ys.min()>=H: continue
        x0,x1=max(int(xs.min()),0),min(int(np.ceil(xs.max())),W-1)
        y0,y1=max(int(ys.min()),0),min(int(np.ceil(ys.max())),H-1)
        if x1<x0 or y1<y0: continue
        den=(ys[1]-ys[2])*(xs[0]-xs[2])+(xs[2]-xs[1])*(ys[0]-ys[2])
        if abs(den)<1e-9: continue
        gx,gy=np.meshgrid(np.arange(x0,x1+1),np.arange(y0,y1+1))
        w0=((ys[1]-ys[2])*(gx-xs[2])+(xs[2]-xs[1])*(gy-ys[2]))/den
        w1=((ys[2]-ys[0])*(gx-xs[2])+(xs[0]-xs[2])*(gy-ys[2]))/den
        w2=1-w0-w1
        inside=(w0>=-0.01)&(w1>=-0.01)&(w2>=-0.01)
        if not inside.any(): continue
        z=w0*zs[0]+w1*zs[1]+w2*zs[2]
        sub=zbuf[y0:y1+1,x0:x1+1]; upd=inside&(z>sub)
        if not upd.any(): continue
        tuv=uv[idx[fi]]
        pu=w0*tuv[0,0]+w1*tuv[1,0]+w2*tuv[2,0]; pv=w0*tuv[0,1]+w1*tuv[1,1]+w2*tuv[2,1]
        colpix=sample_tex(tex,pu,pv)[...,:3]
        tn=nrm[idx[fi]]; nn=w0[...,None]*tn[0]+w1[...,None]*tn[1]+w2[...,None]*tn[2]
        shade=0.55+0.45*np.clip(nn@light,0,1)
        canvas[y0:y1+1,x0:x1+1][upd]=np.clip(colpix*shade[...,None],0,1)[upd]
        sub[upd]=z[upd]
    img=Image.fromarray((canvas*255).astype(np.uint8)); dr=ImageDraw.Draw(img)
    # mesh opening: down-facing verts in nose box
    m=(nrm[:,1]<-0.35)&(np.abs(pos[:,0])<0.026)&(np.abs(pos[:,0])>0.004)&(pos[:,1]<ty-0.003)&(pos[:,1]>ty-0.016)&(pos[:,2]>tz-0.012)
    for i in np.where(m)[0]:
        x,y=proj(pos[i:i+1]); x,y=float(x[0]),float(y[0])
        if 0<=x<W and 0<=y<H:
            # visible if near zbuf
            if pos[i,2] >= zbuf[int(y),int(x)]-0.004:
                dr.ellipse([x-3,y-3,x+3,y+3],fill=(255,0,0))
    # painted dark verts
    rgba=sample_tex(tex,uv[:,0],uv[:,1]); lum=rgba[:,:3].mean(1)
    m2=(lum<0.22)&(np.abs(pos[:,0])<0.026)&(np.abs(pos[:,0])>0.002)&(pos[:,1]<ty+0.002)&(pos[:,1]>ty-0.020)&(pos[:,2]>tz-0.050)
    for i in np.where(m2)[0]:
        x,y=proj(pos[i:i+1]); x,y=float(x[0]),float(y[0])
        if 0<=x<W and 0<=y<H and pos[i,2]>=zbuf[int(y),int(x)]-0.004:
            dr.ellipse([x-4,y-4,x+4,y+4],outline=(0,80,255),width=2)
    # centroids
    for sel,color in [(m,(255,0,0)),(m2,(0,80,255))]:
        for sgn in (1,-1):
            mm=sel&(np.sign(pos[:,0])==sgn)
            if mm.sum():
                c=pos[mm].mean(0); x,y=proj(c[None]); x,y=float(x[0]),float(y[0])
                dr.line([x-14,y,x+14,y],fill=color,width=3); dr.line([x,y-14,x,y+14],fill=color,width=3)
                print(label, "red=mesh-down" if color==(255,0,0) else "blue=painted-dark", sgn, f"centroid x={c[0]*1000:.1f}mm dy_tip={(c[1]-ty)*1000:.1f}mm n={mm.sum()}")
    dr.text((10,10),label+" red=mesh underside verts, blue=painted dark verts",fill=(0,0,0))
    img.save(out); print(out)
overlay(sys.argv[1],sys.argv[2],sys.argv[3])
