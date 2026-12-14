"""Measure an engraving row's thread coverage on the engine's own plan.

Checks trace/engrave.py's tone model (stitch_for / coverage_of): one
20 x 20 mm patch of rows per target coverage, sewn by `sew` from a flat
coverage map, planned by the engine (manual stitch), and measured with
two ways: embroidery/coverage.py coverage_grid over the inner 14 x 14 mm
(1 mm cells, the raster the P8-8 tables were measured with), and exact
geometry (shapely: each stitch a 0.37 mm line, round joins) over the
patch's whole rows.  Controls: tatami at 0.30 mm rows reads 1.000 and
1.20 mm reads 0.301 on the raster (docs/evidence/P8-8/calibrate.py), and
parallel lines read within 0.01 of t / spacing at any angle.  The raster
drew each needle point as a 9 px disc in an 8 px line (PIL ellipse bounds
are inclusive), which on a satin's dense turns read 0.02-0.04 over the
exact area; drawn 8 px (P9-2m) it reads within 0.016, and the tatami table
above is unchanged to 0.001.  The model is the exact geometry.

    python docs/evidence/P9-2m/calibrate.py [pitch_mm] [pull_comp_mm]
"""
import statistics
import sys
import tempfile
from pathlib import Path

import numpy as np
from shapely.geometry import LineString, box
from shapely.ops import unary_union

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.embroidery import coverage as cov
from cli_anything_inkstitch.trace import engrave as e
from cli_anything_inkstitch.trace import photo_stitch as ps

PX = 96 / 25.4
TARGETS = [0.25, 0.3, 0.35, 0.4, 0.45, 0.5, 0.55, 0.6, 0.7, 0.8, 0.9, 1.0]


def main(pitch=e.DEFAULT_PITCH_MM, pull=0.0, out_dir=None):
    out_dir = Path(out_dir or tempfile.mkdtemp())
    lo = e.row_coverage_bounds(pitch)[0]
    targets = [t for t in TARGETS if t >= lo] or [lo]
    body = []
    for i, c in enumerate(targets):
        pts, _r, _l = e.sew(np.full((80, 80), c), 0.25, 20, 20, pitch, 0.0, pull_comp_mm=pull)
        d = "M " + " L ".join(f"{(x + 5 + 25 * i) * PX:.3f} {(y + 5) * PX:.3f}" for x, y in pts)
        body.append(f'<path id="c{i}" d="{d}" style="fill:none;stroke:#000000" '
                    'inkstitch:stroke_method="manual_stitch"/>')
    # controls: tatami squares
    x0 = 5 + 25 * len(targets)
    for j, s in enumerate((0.30, 1.20)):
        x = x0 + 25 * j
        body.append(f'<path id="t{j}" d="M {x * PX} {5 * PX} h {20 * PX} v {20 * PX} h {-20 * PX} z" '
                    f'style="fill:#000000" inkstitch:row_spacing_mm="{s}" inkstitch:fill_underlay="false" '
                    'inkstitch:underpath="false" inkstitch:angle="45"/>')
    W = x0 + 50
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace" '
           f'width="{W}mm" height="30mm" viewBox="0 0 {W * PX} {30 * PX}"><metadata>'
           f'<inkstitch:inkstitch_svg_version>3</inkstitch:inkstitch_svg_version></metadata>'
           + "".join(body) + "</svg>")
    f = out_dir / "calibrate.svg"
    f.write_text(svg)
    paths = [p for b in ps.plan_blocks(str(f), discover()) for p in b["paths"]]

    def measure(x):
        g = cov.coverage_grid(paths, box((x + 3) * PX, 8 * PX, (x + 17) * PX, 22 * PX), PX, 1.0)
        return statistics.mean(g.covered[r][c] for r in range(g.rows) for c in range(g.cols)
                               if g.inside[r][c] >= 0.99)

    def exact(x):
        # the same plan as exact geometry: every stitch a 0.37 mm line,
        # round joins (shapely), over the rows' own bands (sew centres
        # int(20 / pitch) whole rows in the 20 mm patch)
        span = int(20 / pitch) * pitch
        y0 = 5 + (20 - span) / 2
        win = box((x + 3) * PX, y0 * PX, (x + 17) * PX, (y0 + span) * PX)
        th = unary_union([LineString(p).buffer(cov.THREAD_WIDTH_MM * PX / 2, quad_segs=8)
                          for p in paths if len(p) > 1]).intersection(win)
        return th.area / win.area
    print(f"pitch {pitch} mm, pull {pull} mm")
    for j, s in enumerate((0.30, 1.20)):
        print(f"control tatami {s:.2f} mm: raster {measure(x0 + 25 * j):.3f}")
    rows = []
    for i, c in enumerate(targets):
        mode, swing, step = e.stitch_for(c, pitch)
        m, x = measure(5 + 25 * i), exact(5 + 25 * i)
        rows.append((c, mode, swing, step, m, x))
        print(f"target {c:.2f}  {mode:6s} swing {swing:.2f} step {step:.2f}  "
              f"raster {m:.3f}  exact {x:.3f}")
    return rows


if __name__ == "__main__":
    a = sys.argv[1:]
    main(float(a[0]) if a else e.DEFAULT_PITCH_MM, float(a[1]) if len(a) > 1 else 0.0)
