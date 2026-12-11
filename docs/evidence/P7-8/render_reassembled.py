import sys, json
import pyembroidery as pe
from PIL import Image, ImageDraw
from lxml import etree
from cli_anything_inkstitch.binary import discover, run_extension_full
from cli_anything_inkstitch.embroidery import multihoop as mh
from cli_anything_inkstitch.embroidery.multihoop import Frame
orig, outdir, png, title = sys.argv[1:5]
res = json.load(open(outdir + "/hoops.json"))
B = discover()
t = etree.parse(orig); mh.set_origin(t, Frame(0, 0, 0, 0, 0, 0, 0)); t.write(outdir + "/orig0.svg")
data, _ = run_extension_full(B, "output", outdir + "/orig0.svg", args={"format": "dst"}, capture_stdout=True)
open(outdir + "/orig0.dst", "wb").write(data)
def runs(p, dx=0, dy=0):
    pat = pe.read(p); cur, col, out = [], 0, []
    for x, y, c in pat.stitches:
        cmd = c & pe.COMMAND_MASK
        if cmd == pe.STITCH: cur.append((x/10+dx, y/10+dy))
        else:
            if len(cur) > 1: out.append((col, cur))
            cur = []
            if cmd == pe.COLOR_CHANGE: col += 1
    if len(cur) > 1: out.append((col, cur))
    return out
S = 4; M = 10
fr = [h["frame_mm"] for h in res["hoops"]]
X1 = max(f[2] for f in fr) + M; Y1 = max(f[3] for f in fr) + M
X0 = min(min(f[0] for f in fr) - M, 0); Y0 = min(min(f[1] for f in fr) - M, 0)
W, H = int((X1 - X0) * S), int((Y1 - Y0) * S)
img = Image.new("RGB", (2 * W + 30, H + 40), "white"); d = ImageDraw.Draw(img)
P = lambda x, y, ox=0: (ox + (x - X0) * S, 40 + (y - Y0) * S)
d.text((10, 10), "original (one file)", fill="black"); d.text((W + 40, 10), title, fill="black")
po = pe.read(outdir + "/orig0.dst")
shade = [(60, 60, 60), (150, 150, 150), (20, 20, 20), (110, 110, 110)]
for col, r in runs(outdir + "/orig0.dst"):
    d.line([P(x, y) for x, y in r], fill=shade[col % 4], width=1)
cols = [(200, 40, 40), (40, 90, 220), (20, 150, 60), (200, 130, 0), (130, 40, 160), (0, 140, 140)]
for h in res["hoops"]:
    x0, y0, x1, y1 = h["frame_mm"]; cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    c = cols[(h["hoop"] - 1) % len(cols)]
    for col, r in runs(h["files"][0]["path"], cx, cy):
        d.line([P(x, y, W + 30) for x, y in r], fill=c, width=1)
    d.rectangle([P(x0, y0, W + 30), P(x1, y1, W + 30)], outline=c, width=2)
    d.text(P(x0 + 2, y0 + 2, W + 30), f"hoop {h['hoop']}", fill=c)
for m in res["marks"]:
    x, y = m["design_mm"]; px, py = P(x, y, W + 30)
    d.ellipse([px - 18, py - 18, px + 18, py + 18], outline=(0, 0, 0), width=2)
img.save(png)
print(png, img.size)
