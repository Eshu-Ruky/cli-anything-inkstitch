import sys
from lxml import etree
from PIL import Image, ImageDraw
from cli_anything_inkstitch.artifact.design_model import stitch_plan_svg, extract_stitch_blocks
def render(proj, scale=4):
    plan = stitch_plan_svg(proj)
    blocks = extract_stitch_blocks(plan)["blocks"]
    pts=[q for b in blocks for p in b["paths"] for q in (p["points"] if isinstance(p,dict) else p)]
    x0=min(p[0] for p in pts); y0=min(p[1] for p in pts); x1=max(p[0] for p in pts); y1=max(p[1] for p in pts)
    W=int((x1-x0)*scale)+20; H=int((y1-y0)*scale)+20
    im=Image.new('RGB',(W,H),'#f5f5f5'); d=ImageDraw.Draw(im)
    for b in blocks:
        col=b.get("color") or "#000"
        for p in b["paths"]:
            pp=p["points"] if isinstance(p,dict) else p
            d.line([((x-x0)*scale+10,(y-y0)*scale+10) for x,y in pp], fill=col, width=1)
    return im
render(sys.argv[1]).save(sys.argv[2])
