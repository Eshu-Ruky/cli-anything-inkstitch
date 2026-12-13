"""Whole letters with one column's zigzag; a cluster's early (blue) and late (red) stitches."""
import sys, json
from PIL import Image, ImageDraw
from cli_anything_inkstitch.regress import census as C
from cli_anything_inkstitch.trace import glyph_columns as gc, satin_sim as ss
import os; TAG = os.environ.get("TAG", "")
specs = [s.split(":") for s in sys.argv[2:]]
S = 45; tiles = []
for spec in specs:
    font, ch, size, ci = spec[:4]; clamp = len(spec) < 5
    (lt,) = gc.plan_text(str(C.find_font(font)), ch, float(size), clamp_pinches=clamp); ci = int(ci)
    xs = [p[0] for ct in lt.contours for p in ct]; ys = [p[1] for ct in lt.contours for p in ct]
    s = S * 15 / float(size)
    x0, y1 = min(xs) - .5, max(ys) + .5
    im = Image.new("RGB", (int((max(xs) - x0 + .5) * s), int((y1 - min(ys) + .5) * s) + 16), "white"); d = ImageDraw.Draw(im)
    T = lambda p: ((p[0] - x0) * s, (y1 - p[1]) * s + 16)
    for ct in lt.contours: d.line([T(p) for p in ct] + [T(ct[0])], fill=(120, 120, 120), width=2)
    for k, c in enumerate(lt.columns):
        if k == ci: continue
        pts = ss.stitches(c.left, c.right)
        d.line([T(p) for p in pts], fill=(215, 215, 215), width=1)
    c = lt.columns[ci]; pts = ss.stitches(c.left, c.right)
    cls = ss.crossing_clusters(pts)
    cl = max(cls, key=lambda c: c["depth_mm"]) if cls else {"early": [-99, -99], "late": [-99, -99], "depth_mm": 0}
    for i in range(len(pts) - 1):
        col = (40, 40, 230) if cl["early"][0] - 4 <= i <= cl["early"][1] + 4 else (230, 40, 40) if cl["late"][0] - 4 <= i <= cl["late"][1] + 4 else (60, 160, 60)
        d.line([T(pts[i]), T(pts[i + 1])], fill=col, width=1)
    d.text((3, 2), f"{TAG} {font[:16]} {ch} {size}mm c{ci}{"" if clamp else " clamp off"} depth {cl['depth_mm']}", fill=(0, 0, 0))
    tiles.append(im)
W = sum(t.width for t in tiles); H = max(t.height for t in tiles)
sh = Image.new("RGB", (W, H), "white"); x = 0
for t in tiles: sh.paste(t, (x, 0)); x += t.width
sh.save(sys.argv[1])
