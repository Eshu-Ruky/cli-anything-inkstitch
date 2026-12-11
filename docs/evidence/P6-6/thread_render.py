"""Draw DSTs side by side at one scale with thread width (0.38 mm), for a look closer to sewn thread than 1 px needle lines. python thread_render.py PX_PER_MM out.png a.dst b.dst ..."""
import sys, pyembroidery
from PIL import Image, ImageDraw
PX=float(sys.argv[1]); out=sys.argv[2]; files=sys.argv[3:]
pats=[pyembroidery.read(f) for f in files]; boxes=[p.bounds() for p in pats]
k=PX/10; W=int(sum((b[2]-b[0])*k+60 for b in boxes)); H=int(max((b[3]-b[1])*k for b in boxes)+60)
im=Image.new("RGB",(W,H),(235,232,225)); d=ImageDraw.Draw(im)
cols=[(190,40,40),(40,60,170),(40,140,60)]
tw=max(1,round(0.38*PX))
ox=30
for p,b in zip(pats,boxes):
    cur=None;ci=0
    for x,y,c in p.stitches:
        c&=pyembroidery.COMMAND_MASK
        if c==pyembroidery.STITCH:
            if cur is not None:
                a=(ox+(cur[0]-b[0])*k,30+(cur[1]-b[1])*k); z=(ox+(x-b[0])*k,30+(y-b[1])*k)
                col=cols[ci%3]; dark=tuple(int(v*0.6) for v in col)
                d.line([a,z],fill=dark,width=tw+1); d.line([a,z],fill=col,width=max(1,tw-1))
            cur=(x,y)
        elif c==pyembroidery.JUMP: cur=(x,y)
        elif c==pyembroidery.TRIM: cur=None
        elif c==pyembroidery.COLOR_CHANGE: ci+=1;cur=None
    ox+=int((b[2]-b[0])*k+60)
im.save(out); print(im.size)
