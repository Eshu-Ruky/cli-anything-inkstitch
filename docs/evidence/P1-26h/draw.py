"""Planned columns of letters (bold: first rail; thin: second; rungs), over the outline, one panel each.
python draw.py OUT.png FONT:CH:H[:off] ...   (:off plans with ball_dots=False)"""
import sys, numpy as np
from PIL import Image, ImageDraw
from cli_anything_inkstitch.trace import glyph_columns as G
from cli_anything_inkstitch.regress import census as C
COL=[(220,30,30),(30,120,220),(30,160,60),(200,120,0),(150,0,200),(0,150,150)]
def panel(lt, W=700, title=""):
    pts=np.vstack([np.array(c) for c in lt.contours]); x0,y0=pts.min(0); x1,y1=pts.max(0)
    s=(W-40)/max(x1-x0,y1-y0); im=Image.new("RGB",(W,W),"white"); d=ImageDraw.Draw(im)
    T=lambda p:(20+(p[0]-x0)*s, W-20-(p[1]-y0)*s)
    for c in lt.contours: d.line([T(p) for p in list(c)+[c[0]]],fill=(0,0,0),width=1)
    for i,c in enumerate(lt.columns):
        k=COL[i%6]
        d.line([T(p) for p in c.left],fill=k,width=3); d.line([T(p) for p in c.right],fill=k,width=1)
        for a,b in zip(c.left,c.right): d.line([T(a),T(b)],fill=k,width=1)
        d.text(T(c.left[0]),str(i),fill=k)
    d.text((5,5),title,fill=(0,0,0)); return im
if __name__=="__main__":
    out=sys.argv[1]; ims=[]
    for s in sys.argv[2:]:
        font,ch,h,*off=s.split(":"); lt=G.plan_text(C.find_font(font),ch,float(h),ball_dots=not off)[0]
        ims.append(panel(lt,title=f"{font} {ch} {h} mm {'before' if off else 'ball dot'}"))
    W=sum(i.width for i in ims); big=Image.new("RGB",(W,ims[0].height),"white"); x=0
    for i in ims: big.paste(i,(x,0)); x+=i.width
    big.save(out)
