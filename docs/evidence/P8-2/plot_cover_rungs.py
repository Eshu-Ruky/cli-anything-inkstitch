import sys, pyembroidery as pe
from lxml import etree
from PIL import Image, ImageDraw
from cli_anything_inkstitch.artifact.design_model import split_subpaths
from cli_anything_inkstitch.artifact.gate import flatten_path
svg, pes, eid, out = sys.argv[1:5]; S=float(sys.argv[5]); phase=int(sys.argv[6])
el=[e for e in etree.parse(svg).getroot().iter() if e.get('id')==eid][0]
subs=[flatten_path(s,24) for s in split_subpaths(el.get('d'))]
pat=pe.read(pes); ph=0; segs=[]; prev=None
for x,y,c in pat.stitches:
    c&=pe.COMMAND_MASK
    if c in (pe.STOP,pe.COLOR_CHANGE): ph+=1; prev=None; continue
    if c!=pe.STITCH: prev=None; continue
    p=(x/10,y/10)
    if ph==phase and prev: segs.append((prev,p))
    prev=p
pts=[p for s in subs for p in s]
x0=min(p[0] for p in pts)-2; y0=min(p[1] for p in pts)-2; x1=max(p[0] for p in pts)+2; y1=max(p[1] for p in pts)+2
# pes coords are centred: align by bbox of segments
sx=[p[0] for s in segs for p in s]; sy=[p[1] for s in segs for p in s]
dx=(min(sx)+max(sx))/2-(x0+x1)/2; dy=(min(sy)+max(sy))/2-(y0+y1)/2
img=Image.new('RGB',(int((x1-x0)*S),int((y1-y0)*S)),'white'); d=ImageDraw.Draw(img)
for a,b in segs:
    d.line([((a[0]-dx-x0)*S,(a[1]-dy-y0)*S),((b[0]-dx-x0)*S,(b[1]-dy-y0)*S)],fill=(150,150,150),width=1)
for i,s in enumerate(subs):
    d.line([((x-x0)*S,(y-y0)*S) for x,y in s],fill=(220,0,0) if i<2 else (0,0,220),width=2)
d.ellipse([(subs[0][0][0]-x0)*S-5,(subs[0][0][1]-y0)*S-5,(subs[0][0][0]-x0)*S+5,(subs[0][0][1]-y0)*S+5],outline=(0,150,0),width=3)
img.save(out)
