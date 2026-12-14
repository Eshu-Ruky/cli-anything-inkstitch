"""Engine stitch plans of planned-letter SVGs side by side (old dir | new dir), each column's rails as
written in red under the plan. python draw_plans.py OUT.png OLD_DIR NEW_DIR NAME.svg ..."""
import sys, os
from PIL import Image, ImageDraw
from lxml import etree
sys.argv, args = sys.argv[:1] + ["x", "x", "1"], sys.argv
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "rung_noop.py")).read().split("if __name__")[0])
from cli_anything_inkstitch.artifact.gate import flatten_path
import re
out_png, old, new, names = args[1], args[2], args[3], args[4:]
tiles = []
for n in names:
    for lab, dd in (("before", old), ("after", new)):
        f = os.path.join(dd, n); st = plan(f)
        rails = []
        for e in etree.parse(f).iter():
            if (e.get("{http://inkstitch.org/namespace}satin_column") or "").lower() == "true":
                ch = [c for c in re.split(r"(?=[Mm])", e.get("d")) if c.strip()]
                rails += [flatten_path(c) for c in ch[:2]]
        pts = [p for s in st for p in s] + [p for r in rails for p in r]
        xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
        s = 900 / max(max(ys) - min(ys), 1); x0, y0 = min(xs) - 2, min(ys) - 2
        im = Image.new("RGB", (int((max(xs) - x0 + 2) * s), int((max(ys) - y0 + 2) * s) + 22), "white"); d = ImageDraw.Draw(im)
        P = lambda p: ((p[0] - x0) * s, (p[1] - y0) * s + 22)
        for r in rails: d.line([P(p) for p in r], fill=(230, 60, 40), width=3)
        for path in st:
            d.line([P(p) for p in path], fill=(60, 90, 200), width=1)
        d.text((4, 4), f"{n[:-4]}  {lab}  {sum(map(len, st))} st", fill=(0, 0, 0))
        tiles.append(im)
rows = [tiles[i:i + 4] for i in range(0, len(tiles), 4)]
W = max(sum(t.width for t in r) + 8 * len(r) for r in rows); H = sum(max(t.height for t in r) + 8 for r in rows)
out = Image.new("RGB", (W, H), (235, 235, 235)); y = 0
for r in rows:
    x = 0
    for t in r: out.paste(t, (x, y)); x += t.width + 8
    y += max(t.height for t in r) + 8
out.save(out_png)
