"""Full-size crops of within-column crossing clusters (current main), plus two control tiles."""
import json, sys
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from PIL import Image, ImageDraw, ImageFont
from cli_anything_inkstitch.regress import census as C
from cli_anything_inkstitch.trace import glyph_columns as gc, satin_sim as ss
import controls as K
R = json.load(open(sys.argv[1])); lo = float(sys.argv[3]); hi = float(sys.argv[4]); KEY = sys.argv[5]
cl = []
for r in R:
    for ci, cs in enumerate(r.get(KEY) or []):
        for c in cs or []:
            if lo <= c["depth_mm"] <= hi:
                cl.append((r["font"], r["size"], r["ch"], ci, c))
cl.sort(key=lambda t: -t[4]["depth_mm"])
S, H = 90, 3.0
def tile(pts, c, contours, label):
    cx, cy = c["at"]
    im = Image.new("RGB", (int(2*H*S), int(2*H*S)+20), "white"); d = ImageDraw.Draw(im)
    T = lambda p: ((p[0]-cx+H)*S, (cy-p[1]+H)*S+20)
    for ct in contours:
        d.line([T(p) for p in ct]+[T(ct[0])], fill=(150,150,150), width=2)
    e0, e1 = c["early"]; l0, l1 = c["late"]
    for i in range(len(pts)-1):
        col = (40,40,230) if e0-6 <= i <= e1+6 else (230,40,40) if l0-6 <= i <= l1+6 else (205,205,205)
        d.line([T(pts[i]), T(pts[i+1])], fill=col, width=2)
    d.line([(4, 18), (4+S, 18)], fill=(0,0,0), width=2)
    d.text((4, 2), f"{label}  depth {c['depth_mm']:.2f} mm  n={c['n']}   (bar 1 mm)", fill=(0,0,0))
    return im
tiles = []
for name, (L, Rr) in (("control: designed joint 0.4 mm", K.tbutt(0.4)), ("control: joint 0.4 + 0.2 spike", K.tbutt(0.4, spike=0.2)), ("control: joint 0.4 + 0.4 spike", K.tbutt(0.4, spike=0.4))):
    pts = ss.stitches(L, Rr); c = max(ss.crossing_clusters(pts), key=lambda c: c["depth_mm"])
    outline = [list(L)+list(reversed(Rr))]
    tiles.append(tile(pts, c, outline, name))
for font, size, ch, ci, c in cl:
    (lt,) = gc.plan_text(str(C.find_font(font)), ch, float(size), clamp_pinches=(KEY == "cols"))
    col = lt.columns[ci]
    tiles.append(tile(ss.stitches(col.left, col.right), c, lt.contours, f"{font.split('.')[0][:14]} {ch} {size:g}mm c{ci}"))
cols = 4
W, Ht = tiles[0].size
sheet = Image.new("RGB", (cols*W, ((len(tiles)+cols-1)//cols)*Ht), "white")
for k, t in enumerate(tiles):
    sheet.paste(t, ((k % cols)*W, (k//cols)*Ht))
    ImageDraw.Draw(sheet).rectangle([(k%cols)*W, (k//cols)*Ht, (k%cols)*W+W-1, (k//cols)*Ht+Ht-1], outline=(0,0,0))
sheet.save(sys.argv[2]); print(len(tiles))
