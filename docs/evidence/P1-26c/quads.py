import sys, json
sys.path.insert(0,'/tmp/p126c')
from shapely.geometry import Polygon, LineString
from cli_anything_inkstitch.trace import glyph_columns as gc
def cross(o,a,b): return (a[0]-o[0])*(b[1]-o[1])-(a[1]-o[1])*(b[0]-o[0])
def quad_bad(a0,b0,a1,b1):
    P=[a0,a1,b1,b0]
    s=[cross(P[i],P[(i+1)%4],P[(i+2)%4]) for i in range(4)]
    s=[x for x in s if abs(x)>1e-9]
    if not s: return 0
    return 0 if all(x>0 for x in s) or all(x<0 for x in s) else 1
def adj_cross(a0,b0,a1,b1):
    return 1 if LineString([a0,b0]).crosses(LineString([a1,b1])) else 0
def feats(lt):
    nc=na=0
    for c in lt.columns:
        P=list(zip(c.left,c.right))
        if c.closed: P=P+[P[0]]
        for (a0,b0),(a1,b1) in zip(P,P[1:]):
            nc+=quad_bad(a0,b0,a1,b1); na+=adj_cross(a0,b0,a1,b1)
    return nc,na
res=json.load(open(sys.argv[1]))
for r in res:
    font,ch,h=r['spec'].rsplit(':',2); f=gc.static_font(font,None); out=[]
    for j in (False,True):
        gc.JOIN_PASSING=j; lt=gc.plan_text(f,ch,float(h))[0]; out.append(feats(lt))
    print(f"{r['spec'].split('/')[-1]:32s} eng within {r['off'][0]:3d}->{r['on'][0]:3d} whole {r['off'][2]:3d}->{r['on'][2]:3d} | nonconvex {out[0][0]}->{out[1][0]} adjcross {out[0][1]}->{out[1][1]}")
