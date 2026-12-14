"""Draw the whole-letter engine stitch plan (needle drops as dots), plus the outline.
python engine_draw.py OUT.png FONT:CH:H[:extra text-to-satin args comma-separated] ..."""
import sys, json
from PIL import Image, ImageDraw
from pathlib import Path
from lxml import etree
import engine_whole as E
tiles = []
for spec in sys.argv[2:]:
    f, ch, h, *rest = spec.split(":")
    extra = rest[0].split(",") if rest and rest[0] else []
    proj, svgp = E.make(f, ch, float(h), extra)
    st = E.stitches(E.plan(proj))
    pts = [p for s in st for p in s]
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    s = 90 * 8 / float(h); x0, y0 = min(xs) - .3, min(ys) - .3
    im = Image.new("RGB", (int((max(xs) - x0 + .3) * s), int((max(ys) - y0 + .3) * s) + 18), "white"); d = ImageDraw.Draw(im)
    T = lambda p: ((p[0] - x0) * s, (p[1] - y0) * s + 18)
    for path in st:
        d.line([T(p) for p in path], fill=(60, 90, 200), width=1)
        for i, p in enumerate(path):
            x, y = T(p); c = (0, 170, 0) if i < 6 else (230, 120, 0) if i >= len(path) - 6 else (200, 30, 30)
            r = 3 if c != (200, 30, 30) else 2
            d.ellipse([x - r, y - r, x + r, y + r], fill=c)
    d.text((3, 2), f"{f[:18]} {ch} {h}mm {' '.join(extra)}  {len(pts)} stitches", fill=(0, 0, 0))
    tiles.append(im)
W = sum(t.width for t in tiles) + 6 * len(tiles); H = max(t.height for t in tiles)
out = Image.new("RGB", (W, H), "white"); x = 0
for t in tiles: out.paste(t, (x, 0)); x += t.width + 6
out.save(sys.argv[1])
