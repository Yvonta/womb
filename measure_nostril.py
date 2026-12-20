import sys, numpy as np
sys.path.insert(0,'.')
from render_glb_overlay import meshes, sample_tex
for path in sys.argv[1:]:
    ms = meshes(path)
    # body = mesh with most verts and texture
    pos,nrm,idx,col,uv,tex,factor = max(ms, key=lambda m: len(m[0]))
    print(path, "verts", len(pos), "tex", None if tex is None else tex.shape)
    top = pos[:,1].max()
    # nose tip: front-most (max z) near centre, upper head
    cand = np.where((np.abs(pos[:,0])<0.01)&(pos[:,1]>top-0.20)&(pos[:,1]<top-0.08))[0]
    tip = cand[np.argmax(pos[cand,2])]
    tx,ty,tz = pos[tip]
    print(f" top={top:.4f} tip=({tx:.4f},{ty:.4f},{tz:.4f})")
    # chin approx: lowest front centre vert above shoulders
    fc = pos[(np.abs(pos[:,0])<0.02)&(pos[:,2]>tz-0.09)&(pos[:,1]>top-0.30)]
    chin = fc[:,1].min(); head_h = top-chin
    print(f" chin~{chin:.4f} head_h~{head_h:.4f} tip nz={(ty-chin)/head_h:.3f}")
    # mesh nostril opening: underside-facing verts in nose region
    for name,sel in [
        ("down-facing ny<-0.25", nrm[:,1]<-0.25),
        ("down-facing ny<-0.5", nrm[:,1]<-0.5),
        ("down+front ny<-0.25,nz>0", (nrm[:,1]<-0.25)&(nrm[:,2]>0)),
    ]:
        m = sel & (np.abs(pos[:,0])<0.032)&(np.abs(pos[:,0])>0.003)&(pos[:,1]<ty+0.002)&(pos[:,1]>ty-0.045)&(pos[:,2]>tz-0.045)
        for sgn,label in [(1,'+x'),(-1,'-x')]:
            mm = m & (np.sign(pos[:,0])==sgn)
            if mm.sum():
                p=pos[mm]
                print(f"  {name} {label}: n={mm.sum()} centroid x={p[:,0].mean()*1000:.1f}mm y={p[:,1].mean():.4f} (nz={(p[:,1].mean()-chin)/head_h:.3f}, dy_tip={(p[:,1].mean()-ty)*1000:.1f}mm) z={p[:,2].mean():.4f} x_range=[{p[:,0].min()*1000:.1f},{p[:,0].max()*1000:.1f}] y_range=[{p[:,1].min():.4f},{p[:,1].max():.4f}]")
    # painted dark nostril: sample texture at verts in nose region, darkness weight
    if uv is not None and tex is not None:
        rgba = sample_tex(tex, uv[:,0], uv[:,1])
        lum = rgba[:,:3].mean(1)
        m = (np.abs(pos[:,0])<0.030)&(np.abs(pos[:,0])>0.002)&(pos[:,1]<ty+0.005)&(pos[:,1]>ty-0.050)&(pos[:,2]>tz-0.050)&(nrm[:,2]>-0.2)
        for sgn,label in [(1,'+x'),(-1,'-x')]:
            mm = np.where(m & (np.sign(pos[:,0])==sgn))[0]
            dark = np.clip(0.35-lum[mm],0,None)**2
            if dark.sum()>0:
                p=pos[mm]; w=dark/dark.sum()
                cx,cy,cz = (p*w[:,None]).sum(0)
                print(f"  painted-dark {label}: centroid x={cx*1000:.1f}mm y={cy:.4f} (nz={(cy-chin)/head_h:.3f}, dy_tip={(cy-ty)*1000:.1f}mm) z={cz:.4f} minlum={lum[mm].min():.3f}")
            # darkest single verts
            order = mm[np.argsort(lum[mm])[:8]]
            print("   darkest verts:", [(round(float(pos[i,0])*1000,1), round(float(pos[i,1]),4), round(float(lum[i]),3)) for i in order])
