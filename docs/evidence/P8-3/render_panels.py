import sys, tempfile
from PIL import Image, ImageDraw
from cli_anything_inkstitch.binary import discover, run_extension_full
import pyembroidery as pe
def panels(svg_path, scale=8, title=""):
    out, err = run_extension_full(discover(), "output", svg_path, args={"format": "vp3"}, capture_stdout=True)
    q = tempfile.mktemp(suffix=".vp3"); open(q,"wb").write(out)
    pat = pe.read(q)
    xs=[x for x,y,c in pat.stitches]; ys=[y for x,y,c in pat.stitches]
    x0,y0=min(xs)-20,min(ys)-20
    W=int((max(xs)-x0+20)/10*scale); H=int((max(ys)-y0+20)/10*scale)
    blocks=[(b,t) for b,t in pat.get_as_colorblocks() if any(c & pe.COMMAND_MASK==pe.STITCH for *_,c in b)]
    ims=[]
    def draw(d, blk, col):
        prev=None
        for x,y,c in blk:
            p=((x-x0)/10*scale,(y-y0)/10*scale)
            if c & pe.COMMAND_MASK==pe.STITCH:
                if prev: d.line([prev,p],fill=col,width=1)
                prev=p
            else: prev=None
    allim=Image.new("RGB",(W,H),"white"); da=ImageDraw.Draw(allim)
    for b,t in blocks:
        im=Image.new("RGB",(W,H),"white"); d=ImageDraw.Draw(im); draw(d,b,t.hex_color()); draw(da,b,t.hex_color())
        d.text((3,3),f"{t.hex_color()} {sum(1 for *_,c in b if c & pe.COMMAND_MASK==pe.STITCH)} st",fill="black"); ims.append(im)
    ImageDraw.Draw(allim).text((3,3),title+" (all)",fill="black")
    ims=[allim]+ims
    sheet=Image.new("RGB",(W*len(ims)+6*(len(ims)-1),H),"#888")
    for i,im in enumerate(ims): sheet.paste(im,(i*(W+6),0))
    return sheet
if __name__=="__main__":
    rows=[panels(p, title=p) for p in sys.argv[2:]]
    W=max(r.width for r in rows); H=sum(r.height+6 for r in rows)
    s=Image.new("RGB",(W,H),"#888"); y=0
    for r in rows: s.paste(r,(0,y)); y+=r.height+6
    s.save(sys.argv[1])
