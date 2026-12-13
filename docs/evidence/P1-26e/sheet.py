"""Columns of letters (rails + rungs, outline grey). python sheet.py out.png TAG FONT:CH:H ..."""
import sys
from PIL import Image, ImageDraw
from cli_anything_inkstitch.regress import census as C
from cli_anything_inkstitch.trace import glyph_columns as gc
S = 40; tiles = []
for a in sys.argv[3:]:
    font, ch, h = a.split(":"); h = float(h); s = S * 8 / h
    (lt,) = gc.plan_text(str(C.find_font(font)), ch, h)
    xs = [p[0] for ct in lt.contours for p in ct]; ys = [p[1] for ct in lt.contours for p in ct]
    x0, y1 = min(xs) - .3, max(ys) + .3
    im = Image.new("RGB", (max(int((max(xs) - x0 + .3) * s), 150), int((y1 - min(ys) + .3) * s) + 14), "white"); d = ImageDraw.Draw(im)
    T = lambda p: ((p[0] - x0) * s, (y1 - p[1]) * s + 14)
    for ct in lt.contours: d.polygon([T(p) for p in ct], outline=(130, 130, 130))
    cols = [(220,40,40),(40,40,220),(40,160,40),(200,120,0),(150,0,150),(0,150,150),(100,100,0)]
    for k, c in enumerate(lt.columns):
        cc = cols[k % len(cols)]
        d.polygon([T(p) for p in list(c.left) + list(reversed(c.right))], outline=cc)
        for p, q in zip(c.left, c.right): d.line([T(p), T(q)], fill=cc)
    d.text((2, 1), f"{sys.argv[2]} {font[:12]} {ch} {h:g} cols {len(lt.columns)}", fill=(0, 0, 0))
    tiles.append(im)
W = 6; tw = max(t.width for t in tiles); th = max(t.height for t in tiles)
sh = Image.new("RGB", (W * tw, ((len(tiles) + W - 1) // W) * th), "white")
for k, t in enumerate(tiles): sh.paste(t, ((k % W) * tw, (k // W) * th))
sh.save(sys.argv[1])
