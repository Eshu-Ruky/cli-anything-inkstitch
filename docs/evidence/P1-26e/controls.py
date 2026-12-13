"""Known-answer controls for satin_sim.crossing_clusters depth."""
import math, json
from cli_anything_inkstitch.trace import satin_sim as ss

def rails(centre, w, tilt_end=0.0):
    L, R = [], []
    n = len(centre)
    for i, p in enumerate(centre):
        a = centre[max(i-1,0)]; b = centre[min(i+1,n-1)]
        tx, ty = b[0]-a[0], b[1]-a[1]; t = math.hypot(tx,ty); tx, ty = tx/t, ty/t
        nx, ny = -ty, tx
        L.append((p[0]+nx*w/2, p[1]+ny*w/2)); R.append((p[0]-nx*w/2, p[1]-ny*w/2))
    if tilt_end:   # the counter-side (right) rail's last point runs on along the stroke
        tx, ty = centre[-1][0]-centre[-2][0], centre[-1][1]-centre[-2][1]; t=math.hypot(tx,ty)
        R[-1] = (R[-1][0]+tx/t*tilt_end, R[-1][1]+ty/t*tilt_end)
    return L, R

def seg(p, q, step=0.5):
    n = max(1, round(math.dist(p,q)/step))
    return [(p[0]+(q[0]-p[0])*k/n, p[1]+(q[1]-p[1])*k/n) for k in range(n)]

def arc(c, r, a0, a1, step=0.5):
    n = max(2, round(abs(a1-a0)*r/step))
    return [(c[0]+r*math.cos(a0+(a1-a0)*k/n), c[1]+r*math.sin(a0+(a1-a0)*k/n)) for k in range(n)]

def tbutt(d, w=1.4, spike=0.0):
    # right along y=0, round the top, then down at x=3 into the start band, stopping d inside its top edge
    c = seg((0,0),(6,0)) + arc((6,2.5),2.5,-math.pi/2,math.pi/2) + seg((6,5),(4.5,5)) + arc((4.5,3.5),1.5,math.pi/2,math.pi) + seg((3,3.5),(3,w/2-d+0.0001),0.4) + [(3, w/2-d)]
    return rails(c, w, spike)

def ring(d, r=3.0, w=1.2):
    a1 = 2*math.pi + d/r
    c = arc((0,0), r, 0, a1, 0.4)+[(r*math.cos(a1), r*math.sin(a1))]
    return rails(c, w)

def deepest(L, R):
    cl = ss.crossing_clusters(ss.stitches(L, R))
    return (max(c["depth_mm"] for c in cl) if cl else 0.0, sum(c["n"] for c in cl))

out = {}
for d in (0.0, 0.2, 0.4, 0.6, 0.8, 1.0, 1.2):
    out[f"tbutt d={d}"] = deepest(*tbutt(d))
    out[f"ring d={d}"] = deepest(*ring(d))
for s in (0.2, 0.4, 0.6, 0.8, 1.2):
    out[f"tbutt d=0.4 spike={s}"] = deepest(*tbutt(0.4, spike=s))
for k, v in out.items(): print(f"{k:28s} depth {v[0]:.3f}  crossings {v[1]}")
