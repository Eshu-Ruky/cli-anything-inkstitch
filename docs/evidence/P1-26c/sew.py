"""python sew.py out.png spec... : engine stitches (underlay/ties off) per column, off|on, crossings within a column marked."""
import json, sys, tempfile
sys.path.insert(0,'/tmp/p126c')
from pathlib import Path
from PIL import Image, ImageDraw
from click.testing import CliRunner
from lxml import etree
from shapely.geometry import LineString
from shapely.strtree import STRtree
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.artifact.design_model import extract_stitch_blocks
from cli_anything_inkstitch.trace import glyph_columns as gc
pal=[(220,0,0),(0,140,0),(0,0,220),(200,120,0),(160,0,160),(0,150,150)]
def sew(font,ch,h,join,d):
    d.mkdir(parents=True, exist_ok=True); k=96/25.4; W=3*h+10
    svg=d/"t.svg"; svg.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}mm" height="{W}mm" viewBox="0 0 {W*k:.4f} {W*k:.4f}"></svg>')
    proj=str(d/"t.json"); run=CliRunner().invoke
    run(root,["document","open","--project",proj,"--svg",str(svg)])
    real=gc._join_text_seams
    if not join: gc._join_text_seams=lambda *a,**k: None
    run(root,["--json","tools","text-to-satin","--project",proj,"--font",font,"--text",ch,"--height-mm",str(h),"--fallback","satin"],catch_exceptions=False)
    gc._join_text_seams=real
    NS="{http://inkstitch.org/namespace}"
    tree=etree.parse(json.loads(Path(proj).read_text())["svg_path"]); ids=[]
    for e in tree.getroot().iter():
        if (e.get(NS+"satin_column") or "").lower()=="true":
            for a in ("contour_underlay","center_walk_underlay","zigzag_underlay"): e.set(NS+a,"False")
            e.set(NS+"ties","3"); ids.append(e.get("id"))
    m=d/"m.svg"; tree.write(str(m)); mp=str(d/"m.json")
    run(root,["document","open","--project",mp,"--svg",str(m)])
    cols=[]
    for cid in ids:
        with tempfile.NamedTemporaryFile(suffix=".svg") as f:
            run(root,["--json","preview","generate","--project",mp,"--out",f.name,"--id",cid],catch_exceptions=False)
            plan=extract_stitch_blocks(Path(f.name).read_bytes())
        cols.append([p for b in plan["blocks"] for p in b["paths"]])
    return cols, str(m)
tiles=[]; S=float(sys.argv[2]) if sys.argv[2].replace('.','').isdigit() else 12
for spec in sys.argv[3:]:
    font,ch,h=spec.rsplit(':',2)
    for join in (False,True):
        cols,_=sew(font,ch,float(h),join,Path(tempfile.mkdtemp()))
        pts=[q for c in cols for p in c for q in p]
        x0=min(q[0] for q in pts);y0=min(q[1] for q in pts);x1=max(q[0] for q in pts);y1=max(q[1] for q in pts)
        im=Image.new('RGB',(int((x1-x0)*S)+40,int((y1-y0)*S)+50),'white'); dr=ImageDraw.Draw(im)
        T=lambda q:((q[0]-x0)*S+20,(q[1]-y0)*S+20)
        for k,c in enumerate(cols):
            for p in c: dr.line([T(q) for q in p],fill=pal[k%6])
        for c in cols:
            for p in c:
                segs=[LineString([p[i],p[i+1]]) for i in range(len(p)-1) if p[i]!=p[i+1]]; t=STRtree(segs)
                for i,s in enumerate(segs):
                    for j in t.query(s):
                        if int(j)>i+1 and s.crosses(segs[int(j)]):
                            x=s.intersection(segs[int(j)]); X,Y=T((x.x,x.y)); dr.ellipse([X-4,Y-4,X+4,Y+4],outline=(0,0,0),width=2)
        dr.text((5,im.height-14),f"{font.split('/')[-1][:10]} {ch}{h} {'join' if join else 'off'}",fill=(0,0,0)); tiles.append(im)
W=sum(t.width+10 for t in tiles); out=Image.new('RGB',(W,max(t.height for t in tiles)),'white'); x=0
for t in tiles: out.paste(t,(x,0)); x+=t.width+10
out.save(sys.argv[1])
