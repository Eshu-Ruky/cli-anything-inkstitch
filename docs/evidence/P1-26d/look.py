"""Whole letter (outline, rails, rungs, satin_sim zigzag) and a zoom on each pinch cluster.
usage: python look.py FONT CHAR SIZE OUT.png [clamp_pinches=1]"""
import sys
from PIL import Image, ImageDraw
from cli_anything_inkstitch.regress import census as C
from cli_anything_inkstitch.trace import glyph_columns as gc, satin_sim as ss

def draw(lt, cx, cy, H, S, hi=None):
    im = Image.new("RGB", (int(2 * H * S), int(2 * H * S)), "white")
    d = ImageDraw.Draw(im)
    T = lambda p: ((p[0] - cx + H) * S, (cy - p[1] + H) * S)
    for ct in lt.contours:
        d.line([T(p) for p in ct] + [T(ct[0])], fill=(150, 150, 150), width=1)
    cols = [(30, 30, 220), (200, 30, 30), (20, 150, 20), (180, 100, 0), (140, 0, 160), (0, 140, 160)]
    for k, c in enumerate(lt.columns):
        col = cols[k % len(cols)]
        pts = ss.stitches(c.left, c.right)
        light = tuple(int(v * 0.35 + 255 * 0.65) for v in col)
        for i in range(len(pts) - 1):
            d.line([T(pts[i]), T(pts[i + 1])], fill=light, width=1)
        d.line([T(p) for p in c.left], fill=col, width=2)
        d.line([T(p) for p in c.right], fill=col, width=2)
        for i, (a, b) in enumerate(zip(c.left, c.right)):
            d.line([T(a), T(b)], fill=col, width=1)
            if S > 30:
                d.text(T(a), str(i), fill=col)
    if hi:
        for (x, y) in hi:
            X, Y = T((x, y)); d.ellipse([X - 6, Y - 6, X + 6, Y + 6], outline=(255, 0, 0), width=2)
    return im

if __name__ == "__main__":
    font, ch, h, out = sys.argv[1], sys.argv[2], float(sys.argv[3]), sys.argv[4]
    clamp = len(sys.argv) < 6 or sys.argv[5] != "0"
    (lt,) = gc.plan_text(str(C.find_font(font)), ch, h, clamp_pinches=clamp)
    xs = [p[0] for c in lt.contours for p in c]; ys = [p[1] for c in lt.contours for p in c]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    H = max(max(xs) - min(xs), max(ys) - min(ys)) / 2 + 0.5
    whole = draw(lt, cx, cy, H, 600 / (2 * H))
    tiles = [whole]
    for k, c in enumerate(lt.columns):
        if c.closed: continue
        for p in ss.column_pinches(c, depth_mm=0.4):
            print("col", k, p)
            tiles.append(draw(lt, p["at"][0], p["at"][1], 1.5, 200, hi=[p["at"]]))
    W = sum(t.width for t in tiles); Hh = max(t.height for t in tiles)
    im = Image.new("RGB", (W, Hh), "white"); x = 0
    for t in tiles:
        im.paste(t, (x, 0)); x += t.width
    im.save(out)
