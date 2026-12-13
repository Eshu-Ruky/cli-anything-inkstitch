import sys, json, math
sys.path.insert(0,'/tmp/p126c')
from cli_anything_inkstitch.trace import glyph_columns as gc
from cli_anything_inkstitch.trace import column_checks as cc
def ang(a,b): return math.atan2(b[1]-a[1],b[0]-a[0])
def hub(c, pc, sp=0.4):
    P=list(zip(c.left,c.right)); n=0
    for (a0,b0),(a1,b1) in zip(P,P[1:]):
        sl=math.dist(a0,a1); sr=math.dist(b0,b1); s=min(sl,sr); l=max(sl,sr)
        d=abs((ang(a1,b1)-ang(a0,b0)+math.pi)%(2*math.pi)-math.pi)
        k=max(1,math.ceil(l/sp))
        if s < pc*d: n+=k
    return n
def maxratio(c, minlong):
    P=list(zip(c.left,c.right)); best=0
    L=[p[0] for p in P]; R=[p[1] for p in P]
    for i in range(len(P)):
        a=b=0
        for j in range(i,len(P)-1):
            a+=math.dist(L[j],L[j+1]); b+=math.dist(R[j],R[j+1])
            if max(a,b)>=minlong: best=max(best,max(a,b)/max(min(a,b),1e-3)); break
    return best
res=json.load(open(sys.argv[1])); pc=float(sys.argv[2])
for r in res:
    font,ch,h=r['spec'].rsplit(':',2); f=gc.static_font(font,None); out=[]
    for j in (False,True):
        gc.JOIN_PASSING=j; lt=gc.plan_text(f,ch,float(h))[0]
        out.append((sum(hub(c,pc) for c in lt.columns), round(max(maxratio(c,1.0) for c in lt.columns),1), sum(len(cc.fans(list(zip(c.left,c.right)))) for c in lt.columns), sum(len(cc.turns(list(zip(c.left,c.right)))) for c in lt.columns)))
    print(f"{r['spec'].split('/')[-1]:32s} eng within {r['off'][0]:3d}->{r['on'][0]:3d} | hub {out[0][0]}->{out[1][0]} ratio1mm {out[0][1]}->{out[1][1]} fans {out[0][2]}->{out[1][2]} turns {out[0][3]}->{out[1][3]}")
