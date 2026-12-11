"""Zoom on the vertical fill seam of a reassembled split, with hooping 2
landed off by a given shift: python render_seam.py EV_DIR OUT.png
(EV_DIR from run_seams.py). Rows: variants; columns: shift 0 / +1.5 mm
(away: gap) / -1.5 mm (towards: ridge). Thread of hooping 1 only: green;
hooping 2 only: orange; both (overlap, a ridge): dark brown; none: white."""
import itertools
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tests"))
from multihoop_measure import read_csv_plan

ev, png = Path(sys.argv[1]), sys.argv[2]
# optional: "h" zooms on the horizontal seam (hoopings 1 and 3, shift in y);
# then variant directory names follow
HORIZ = len(sys.argv) > 3 and sys.argv[3] == "h"
WIN = (30.0, 70.0, 60.0, 100.0) if HORIZ else (70.0, 30.0, 100.0, 60.0)   # design mm
S = 16                              # px per mm
THREAD_MM = 0.35
SHIFTS = (0.0, 1.5, -1.5)
VARS = tuple(sys.argv[4:]) or ("old", "straight_2mm", "staggered")
OTHER = 3 if HORIZ else 2
W, H = int((WIN[2] - WIN[0]) * S), int((WIN[3] - WIN[1]) * S)


def mask(hd, shift):
    """Thread of one hooping's fill + border, placed by its frame centre."""
    m = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(m)
    x0, y0, x1, y1 = hd["frame_mm"]
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    cx, cy = (cx, cy + shift) if HORIZ else (cx + shift, cy)
    pl = read_csv_plan(Path(hd["svg"]).with_suffix(".csv"))
    for a, b in itertools.pairwise(pl):
        if a[2] != "STITCH" or b[2] != "STITCH" or a[3] != b[3]:
            continue
        pa = ((a[0] + cx - WIN[0]) * S, (a[1] + cy - WIN[1]) * S)
        pb = ((b[0] + cx - WIN[0]) * S, (b[1] + cy - WIN[1]) * S)
        d.line([pa, pb], fill=255, width=max(1, round(THREAD_MM * S)))
    return np.asarray(m) > 0


img = Image.new("RGB", (len(SHIFTS) * (W + 20) + 20, len(VARS) * (H + 40) + 20), "white")
d = ImageDraw.Draw(img)
for r, name in enumerate(VARS):
    res = json.loads((ev / name / "hoops.json").read_text())
    for c, shift in enumerate(SHIFTS):
        ox, oy = 20 + c * (W + 20), 40 + r * (H + 40)
        d.text((ox, oy - 16), f"{name}: hooping {OTHER} lands {shift:+.1f} mm off", fill="black")
        a = mask(res["hoops"][0], 0.0)
        b = mask(res["hoops"][OTHER - 1], shift)
        px = np.full((H, W, 3), 255, np.uint8)
        px[a & ~b] = (40, 140, 70)
        px[b & ~a] = (240, 150, 40)
        px[a & b] = (90, 50, 20)
        img.paste(Image.fromarray(px), (ox, oy))
        d.rectangle([ox - 1, oy - 1, ox + W, oy + H], outline="black")
img.save(png)
print(png, img.size)
