import json, math, sys
def L(pts): return sum(math.dist(a,b) for a,b in zip(pts,pts[1:]))
d=json.load(open(sys.argv[1]))
R=U=T=0
for (eid,k),f,t in zip(d['els'],d['full'],d['top']):
    if k=='run': R+=L(f)
    else: T+=L(t); U+=L(f)-L(t)
print(f"runs {R:.0f}  satin underlay {U:.0f}  satin top {T:.0f}  total {R+U+T:.0f}")
