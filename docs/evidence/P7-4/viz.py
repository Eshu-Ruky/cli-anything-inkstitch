"""Whole design: art outlines (grey), first colour's needle path (thin), the
part of it outside its own art (bold green = under later cover, bold red = open fabric)."""
import sys
from lxml import etree
from PIL import Image, ImageDraw
from shapely.geometry import LineString
from shapely.ops import unary_union
from cli_anything_inkstitch.artifact.design_model import extract_stitch_blocks, stitch_plan_svg
from cli_anything_inkstitch.embroidery.branching import _uu_per_mm, coverage
def panel(proj, svg, art_prefix, cover_ids, title, S=6):
    root = etree.parse(svg).getroot(); uu=_uu_per_mm(root)
    arts=[coverage(e,uu) for e in root.iter() if (e.get("id") or "").startswith(art_prefix)]
    covs=[coverage(root.find(f".//*[@id='{i}']"),uu) for i in cover_ids]
    art=unary_union(arts); hide=unary_union(covs) if covs else None
    blocks=extract_stitch_blocks(stitch_plan_svg(proj))["blocks"]
    allg=unary_union(arts+covs); x0,y0,x1,y1=allg.bounds; pad=5*uu
    k=S/uu; W=int((x1-x0+2*pad)*k); H=int((y1-y0+2*pad)*k)+30
    im=Image.new("RGB",(W,H),"white"); d=ImageDraw.Draw(im)
    T=lambda p:((p[0]-x0+pad)*k,(p[1]-y0+pad)*k+30)
    for g in arts+covs:
        for poly in getattr(g,"geoms",[g]):
            d.line([T(p) for p in poly.exterior.coords],fill=(170,170,170),width=2)
    b=blocks[0]
    for path in b["paths"]:
        d.line([T(p) for p in path],fill=(120,140,200),width=1)
    for j in b["jumps"]:
        d.line([T(j[:2]),T(j[2:])],fill=(230,120,0),width=3)
    for path in b["paths"]:
        for p,q in zip(path,path[1:]):
            if p==q: continue
            out=LineString([p,q]).difference(art.buffer(0.3*uu))
            if out.is_empty: continue
            for part in getattr(out,"geoms",[out]):
                vis = hide is None or not hide.buffer(-0.1*uu).covers(part)
                d.line([T(c) for c in part.coords],fill=(220,0,0) if vis else (0,160,0),width=4)
    d.text((6,6),title+f"  | jumps in colour 1: {len(b['jumps'])} (orange)",fill="black")
    return im
pairs=[a.split(":",2) for a in sys.argv[3:]]
ims=[panel(p,s,sys.argv[1],[c for c in sys.argv[2].split(",") if c],t) for p,s,t in pairs]
W=sum(i.width for i in ims)+10*(len(ims)-1); H=max(i.height for i in ims)
out=Image.new("RGB",(W,H),"white"); x=0
for i in ims: out.paste(i,(x,0)); x+=i.width+10
out.save("/tmp/p74/viz.png"); print(out.size)
