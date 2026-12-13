import sys, json, math
sys.path.insert(0,'/tmp/p126c')
from cli_anything_inkstitch.trace import glyph_columns as gc
def turn(p0,p1,p2):
    a=math.atan2(p1[1]-p0[1],p1[0]-p0[0]); b=math.atan2(p2[1]-p1[1],p2[0]-p1[0])
    return abs((b-a+math.pi)%(2*math.pi)-math.pi)
def railrev(c, eps=0.05, lim=100):
    n=0; worst=0
    for rail in (c.left,c.right):
        pts=[rail[0]]
        for q in rail[1:]:
            if math.dist(q,pts[-1])>eps: pts.append(q)
        for p0,p1,p2 in zip(pts,pts[1:],pts[2:]):
            t=math.degrees(turn(p0,p1,p2)); worst=max(worst,t)
            if t>lim: n+=1
    return n, round(worst)
res=json.load(open(sys.argv[1]))
for r in res:
    font,ch,h=r['spec'].rsplit(':',2); f=gc.static_font(font,None); out=[]
    for j in (False,True):
        gc.JOIN_PASSING=j; lt=gc.plan_text(f,ch,float(h))[0]
        rr=[railrev(c) for c in lt.columns]
        out.append((sum(x[0] for x in rr), max(x[1] for x in rr)))
    print(f"{r['spec'].split('/')[-1]:32s} eng within {r['off'][0]:3d}->{r['on'][0]:3d} | railrev {out[0][0]}->{out[1][0]} worstturn {out[0][1]}->{out[1][1]}")
