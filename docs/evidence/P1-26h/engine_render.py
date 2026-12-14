"""Whole-letter engine plan, with and without the ball dot. python engine_render.py OUT FONT:CH:H ..."""
import sys, json; import os; sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../P1-26f"))
import engine_whole as E
from cli_anything_inkstitch.trace import glyph_columns as G
from PIL import Image, ImageDraw
import numpy as np
real=G.dot_ball_columns
def render(spec, on):
    f,ch,h=spec.split(":"); G.dot_ball_columns = real if on else (lambda p:p)
    proj,svg=E.make(f,ch,float(h),[]); st=E.stitches(E.plan(proj))
    return st
def panel(paths,title,W=800):
    pts=np.vstack([np.array(p) for p in paths if p]); x0,y0=pts.min(0); x1,y1=pts.max(0)
    s=(W-40)/max(x1-x0,y1-y0); im=Image.new("RGB",(W,W),"white"); d=ImageDraw.Draw(im)
    T=lambda p:(20+(p[0]-x0)*s,20+(p[1]-y0)*s)
    n=0
    for p in paths:
        if len(p)>1: d.line([T(q) for q in p],fill=(40,60,200),width=1)
        for q in p: d.ellipse([T(q)[0]-1.5,T(q)[1]-1.5,T(q)[0]+1.5,T(q)[1]+1.5],fill=(200,30,30))
        n+=len(p)
    d.text((5,5),f"{title} {n} st",fill=(0,0,0)); return im
if __name__=="__main__":
    ims=[]
    for spec in sys.argv[2:]:
        for on in (False,True):
            ims.append(panel(render(spec,on),f"{spec} {'dot' if on else 'before'}"))
    cols=2; rows=(len(ims)+1)//2; W=ims[0].width
    big=Image.new("RGB",(W*cols,W*rows),"white")
    for i,im in enumerate(ims): big.paste(im,((i%cols)*W,(i//cols)*W))
    big.save(sys.argv[1])
