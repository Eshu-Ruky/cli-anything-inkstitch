"""Whole letter: outline, columns' rungs, satin_sim zigzag; short columns (centre < 1 mm) in red.
python draw.py OUT.png FONT:CH:H[:nodrop] ..."""
import sys
from PIL import Image, ImageDraw
from cli_anything_inkstitch.regress import census as C
from cli_anything_inkstitch.trace import glyph_columns as gc, satin_sim as ss
tiles = []
for spec in sys.argv[2:]:
    f, ch, h, *rest = spec.split(":")
    (lt,) = gc.plan_text(str(C.find_font(f)), ch, float(h), drop_micro="nodrop" not in rest)
    xs = [p[0] for ct in lt.contours for p in ct]; ys = [p[1] for ct in lt.contours for p in ct]
    s = 60 * 8 / float(h); x0, y1 = min(xs) - .4, max(ys) + .4
    im = Image.new("RGB", (int((max(xs) - x0 + .4) * s), int((y1 - min(ys) + .4) * s) + 18), "white"); d = ImageDraw.Draw(im)
    T = lambda p: ((p[0] - x0) * s, (y1 - p[1]) * s + 18)
    for ct in lt.contours: d.line([T(p) for p in ct] + [T(ct[0])], fill=(110, 110, 110), width=2)
    for k, c in enumerate(lt.columns):
        short = not c.closed and gc._centre_length(c) < 1.0
        col = (220, 40, 40) if short else (40, 110, 200)
        pts = ss.stitches(c.left, c.right)
        d.line([T(p) for p in pts], fill=col, width=1)
        d.line([T(p) for p in c.left], fill=(0, 150, 0), width=1); d.line([T(p) for p in c.right], fill=(200, 140, 0), width=1)
        m = c.left[len(c.left)//2]; d.text(T(m), str(k), fill=(0, 0, 0))
    d.text((3, 2), f"{f[:18]} {ch} {h}mm {' '.join(rest)}", fill=(0, 0, 0))
    tiles.append(im)
W = sum(t.width for t in tiles) + 6 * len(tiles); H = max(t.height for t in tiles)
out = Image.new("RGB", (W, H), "white"); x = 0
for t in tiles: out.paste(t, (x, 0)); x += t.width + 6
out.save(sys.argv[1])
