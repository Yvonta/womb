import bpy, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import generator_core as gc
gc.clean_scene()
human = gc.generate_mpfb_human(0.0, 0.5, 0.5, remove_hair_genitals=True)
vs=[v.co for v in human.data.vertices]
def group_pts(name, wmin=0.0):
    g=human.vertex_groups.get(name)
    if not g: return []
    return [v.co for v in human.data.vertices for ge in v.groups if ge.group==g.index and ge.weight>wmin]
for name in ["helper-l-eye","helper-r-eye","joint-l-eye","joint-r-eye","joint-l-upperlid","joint-r-upperlid","joint-l-lowerlid","joint-r-lowerlid","joint-mouth","lips","ears","scalp","joint-head","joint-jaw"]:
    for wmin in (0.0,0.5):
        pts=group_pts(name,wmin)
        if pts:
            c=[sum(p[i] for p in pts)/len(pts) for i in range(3)]
            print(f"[A2] {name} w>{wmin} n={len(pts)} c={[round(x,4) for x in c]} x[{min(p.x for p in pts):.4f},{max(p.x for p in pts):.4f}] y[{min(p.y for p in pts):.4f},{max(p.y for p in pts):.4f}] z[{min(p.z for p in pts):.4f},{max(p.z for p in pts):.4f}]")
# ears split L/R
for sgn,label in [(1,'x>0'),(-1,'x<0')]:
    pts=[p for p in group_pts("ears",0.5) if p.x*sgn>0.01]
    c=[sum(p[i] for p in pts)/len(pts) for i in range(3)]
    print(f"[A2] ear {label} n={len(pts)} c={[round(x,4) for x in c]}")
# lips corners / extremes
pts=group_pts("lips",0.5)
print("[A2] lip leftmost", tuple(round(c,4) for c in max(pts,key=lambda p:p.x)))
print("[A2] lip rightmost", tuple(round(c,4) for c in min(pts,key=lambda p:p.x)))
print("[A2] lip top center", tuple(round(c,4) for c in max([p for p in pts if abs(p.x)<0.005],key=lambda p:p.z)))
print("[A2] lip bottom center", tuple(round(c,4) for c in min([p for p in pts if abs(p.x)<0.005],key=lambda p:p.z)))
# center profile frontmost per fine z
for i in range(30):
    z0=1.36+i*0.008
    band=[v for v in vs if z0<=v.z<z0+0.008 and abs(v.x)<0.006]
    if band:
        f=min(band,key=lambda v:v.y)
        print(f"[A2] profile z={z0:.3f} front y={f.y:.4f} x={f.x:.4f}")
# chin: lowest front-center head vert (y<-0.1)
cand=[v for v in vs if abs(v.x)<0.02 and v.y<-0.10 and v.z>1.30]
print("[A2] chin lowest front", tuple(round(c,4) for c in min(cand,key=lambda v:v.z)))
# nose tip frontmost center between z 1.43-1.48
cand=[v for v in vs if abs(v.x)<0.01 and 1.43<v.z<1.49]
print("[A2] nose tip", tuple(round(c,4) for c in min(cand,key=lambda v:v.y)))
# cheek widest front-facing-ish at z 1.44-1.47, y<-0.08
for zlo,zhi in [(1.42,1.45),(1.45,1.48),(1.48,1.51),(1.51,1.55)]:
    band=[v for v in vs if zlo<=v.z<zhi and v.y<-0.06]
    if band:
        w=max(band,key=lambda v:abs(v.x))
        print(f"[A2] front width z{zlo}-{zhi} xmax={abs(w.x):.4f} at y={w.y:.3f} z={w.z:.3f}")
# UV of head verts: where is face in texture? sample lips/ears/eye groups uv
uv=human.data.uv_layers.active.data
vert_uv={}
for loop in human.data.loops:
    vert_uv.setdefault(loop.vertex_index, uv[loop.index].uv)
for name in ["lips","ears","helper-l-eye","scalp"]:
    g=human.vertex_groups.get(name)
    idx=[v.index for v in human.data.vertices for ge in v.groups if ge.group==g.index and ge.weight>0.5]
    uvs=[vert_uv[i] for i in idx if i in vert_uv]
    if uvs:
        print(f"[A2] uv {name} u[{min(u.x for u in uvs):.3f},{max(u.x for u in uvs):.3f}] v[{min(u.y for u in uvs):.3f},{max(u.y for u in uvs):.3f}]")
