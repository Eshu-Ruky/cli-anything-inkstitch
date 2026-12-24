"""K-1 picture: draws engine plans (run through the test file's own reader) as an SVG.

    python docs/evidence/K-1/draw.py out.svg
"""
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tests"))
import test_fill_underlay_and_layers as t  # noqa: E402

tmp = Path(tempfile.mkdtemp())
plan = lambda *els: t._runs(tmp, *els)  # noqa: E731
layer = lambda a: t._fill(t.SQUARE, row_spacing_mm="0.75", angle=a, fill_underlay="false")  # noqa: E731
top = plan(t._fill(t.SQUARE, fill_underlay="false"))


def lines(runs, color):
    return "".join(f'<polyline points="{" ".join(f"{x:.2f},{y:.2f}" for x, y in r)}" fill="none" '
                   f'stroke="{color}" stroke-width="{t.THREAD_MM}" stroke-linejoin="round" '
                   'stroke-linecap="round"/>' for r in runs)


def underlay(**p):       # the whole plan in orange, then the top rows alone over it
    return lines(plan(t._fill(t.SQUARE, **p)), "#f28c28") + lines(top, "#1f4e8c")


PANELS = [
    ("Engine default: underlay (orange) shows", underlay()),
    ("New preset: underlay stops 0.4 mm inside", underlay(fill_underlay_inset_mm="0.4")),
    ("3 blend layers, same angle: gaps stay", "".join(
        lines(r, c) for r, c in ((plan(layer(0)), "#d9480f"), (plan(layer(0), layer(0), layer(0)), "#1f4e8c")))),
    ("3 blend layers, angles 0/30/60: covered", lines(plan(layer(0), layer(30), layer(60)), "#1f4e8c")),
]
out = ['<svg xmlns="http://www.w3.org/2000/svg" width="1160" height="320" viewBox="0 0 116 32">',
       '<rect width="116" height="32" fill="#fff"/>']
for i, (label, body) in enumerate(PANELS):
    x = 2 + i * 28.5
    out.append(f'<text x="{x}" y="4" font-family="sans-serif" font-size="1.25" fill="#222">{label}</text>'
               f'<svg x="{x}" y="6" width="25" height="25" viewBox="-11 -11 22 22">{body}</svg>')
Path(sys.argv[1]).write_text("".join(out) + "</svg>")
