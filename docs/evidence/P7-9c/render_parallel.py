"""Why a seam the rows run along gets long bands: the same fill with rows
at 20 degrees, its horizontal seam staggered in 10 mm bands stepped across
(default) and in 2 mm bands stepped along the rows (short bands, forced).
Hooping 1's fill near that seam; travel (>1 mm, off the rows and their
perpendicular) in red: stitched, under the rows, but every tab needs some.
python render_parallel.py DEFAULT.csv SHORT.csv OUT.png"""
import itertools
import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tests"))
from multihoop_measure import read_csv_plan

S, WIN, ROW = 14, (-30.0, 12.0, 10.0, 30.0), -20.0   # hooping-relative mm
W, H = int((WIN[2] - WIN[0]) * S), int((WIN[3] - WIN[1]) * S)
out = Image.new("RGB", (2 * W + 30, H + 40), "white")
for k, (title, path) in enumerate((("10 mm bands, steps across (default)", sys.argv[1]),
                                   ("2 mm bands, steps along the rows", sys.argv[2]))):
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    pl = read_csv_plan(path)
    for a, b in itertools.pairwise(pl):
        if a[2] != "STITCH" or b[2] != "STITCH" or b[3] != 0:
            continue
        L = math.dist(a[:2], b[:2])
        ang = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) - ROW
        ang = abs((ang + 90) % 180 - 90)
        travel = L > 1 and 12 < ang < 78
        d.line([((a[0] - WIN[0]) * S, (a[1] - WIN[1]) * S), ((b[0] - WIN[0]) * S, (b[1] - WIN[1]) * S)],
               fill=(220, 0, 0) if travel else (150, 150, 150), width=2 if travel else 1)
    out.paste(img, (10 + k * (W + 10), 30))
    ImageDraw.Draw(out).text((10 + k * (W + 10), 10), title, fill="black")
out.save(sys.argv[3])
print(sys.argv[3], out.size)
