"""Measure thread coverage per tatami row spacing on the engine's own plan.

Source of trace/photo_stitch.py MEASURED_COVERAGE.  One 20 x 20 mm square
per spacing (underlay off, angle 45, underpath off as the sparse photo
levels have it); coverage = embroidery/coverage.py coverage_grid over the
inner 16 x 16 mm, 1 mm cells.  Control: 0.30 mm must read 1.000 (rows
closer than the 0.37 mm render thread).

    python docs/evidence/P8-8/calibrate.py [out_dir]
"""
import statistics
import sys
import tempfile
from pathlib import Path

from shapely.geometry import box

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.embroidery import coverage as cov
from cli_anything_inkstitch.trace import photo_stitch as ps

SPACINGS = [0.30, 0.33, 0.35, 0.37, 0.40, 0.45, 0.50, 0.60, 0.80, 1.00,
            1.20, 1.60, 2.00, 2.40, 3.20]
PX = 96 / 25.4


def main(out_dir):
    W = 5 + 25 * len(SPACINGS)
    body = "".join(
        f'<path id="s{i}" d="M {(5 + i * 25) * PX} {5 * PX} h {20 * PX} v {20 * PX} '
        f'h {-20 * PX} z" style="fill:#000000" inkstitch:row_spacing_mm="{s}" '
        f'inkstitch:fill_underlay="false" inkstitch:underpath="false" inkstitch:angle="45"/>'
        for i, s in enumerate(SPACINGS))
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace" '
           f'width="{W}mm" height="30mm" viewBox="0 0 {W * PX} {30 * PX}"><metadata>'
           f'<inkstitch:inkstitch_svg_version>3</inkstitch:inkstitch_svg_version></metadata>{body}</svg>')
    f = Path(out_dir) / "calibrate.svg"
    f.write_text(svg)
    paths = [p for b in ps.plan_blocks(str(f), discover()) for p in b["paths"]]
    for i, s in enumerate(SPACINGS):
        x = 5 + i * 25
        g = cov.coverage_grid(paths, box((x + 2) * PX, 7 * PX, (x + 18) * PX, 23 * PX), PX, 1.0)
        vals = [g.covered[r][c] for r in range(g.rows) for c in range(g.cols)
                if g.inside[r][c] >= 0.99]
        print(f"({s:.2f}, {statistics.mean(vals):.3f}),  # model w/s {min(1, cov.THREAD_WIDTH_MM / s):.3f}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp())
