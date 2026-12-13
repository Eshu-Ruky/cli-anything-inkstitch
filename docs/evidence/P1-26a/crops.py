"""Crops of the deepest within-column crossing clusters (clamp off), for judging by eye which are
pinches. Tiles are numbered in a shuffled order and the key (depth, letter) goes to a separate file,
so the judging is blind. python crops.py depths.json out.png key.json"""
import json, random, sys
from PIL import Image, ImageDraw
from cli_anything_inkstitch.regress import census as C
from cli_anything_inkstitch.trace import glyph_columns as gc, satin_sim as ss
R = json.load(open(sys.argv[1]))
cl = []
for r in R:
    o = r["off"]
    if not o.get("ok"):
        continue
    for ci, cs in enumerate(o["cols"]):
        for c in cs or []:
            if c["depth_mm"] > 0.4:
                cl.append((r["font"], r["size"], r["ch"], ci, c))
random.seed(7)
random.shuffle(cl)
tiles, key = [], []
S, H = 60, 4.0   # px per mm, half-window mm
for k, (font, size, ch, ci, c) in enumerate(cl):
    (lt,) = gc.plan_text(str(C.find_font(font)), ch, float(size), clamp_pinches=False)
    col = lt.columns[ci]
    pts = ss.stitches(col.left, col.right)
    cx, cy = c["at"]
    im = Image.new("RGB", (int(2 * H * S), int(2 * H * S)), "white")
    d = ImageDraw.Draw(im)
    T = lambda p: ((p[0] - cx + H) * S, (cy - p[1] + H) * S)
    for ct in lt.contours:
        d.line([T(p) for p in ct] + [T(ct[0])], fill=(160, 160, 160), width=1)
    e0, e1 = c["early"]
    l0, l1 = c["late"]
    for i in range(len(pts) - 1):
        col_ = (60, 60, 255) if e0 - 4 <= i <= e1 + 4 else (255, 60, 60) if l0 - 4 <= i <= l1 + 4 else (215, 215, 215)
        d.line([T(pts[i]), T(pts[i + 1])], fill=col_, width=1)
    d.text((4, 4), f"#{k}", fill=(0, 0, 0))
    tiles.append(im)
    key.append({"tile": k, "font": font, "size": size, "ch": ch, "col": ci, "depth_mm": c["depth_mm"], "n": c["n"]})
cols = 6
W = cols * tiles[0].width
rows = (len(tiles) + cols - 1) // cols
sheet = Image.new("RGB", (W, rows * tiles[0].height), "white")
for k, t in enumerate(tiles):
    sheet.paste(t, ((k % cols) * t.width, (k // cols) * t.height))
sheet.save(sys.argv[2])
json.dump(key, open(sys.argv[3], "w"), indent=0)
print(len(tiles))
