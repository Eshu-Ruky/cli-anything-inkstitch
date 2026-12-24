"""Engine facts about fills and satins the digitizing skill now relies on (K-1).

Each is driven two ways on the engine's own plan (CLAUDE.md rule 3), with the
measure checked on a known answer first. Every document starts with a 60 mm
frame in another colour, dropped again here: a machine file is centred on the
design's extents, so without it a longer underlay would move the whole plan.
Numbers and pictures: docs/evidence/K-1.
"""

from __future__ import annotations

import csv
import io
import math

import pytest

from cli_anything_inkstitch.binary import discover, run_extension

pytestmark = pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")

shapely_geometry = pytest.importorskip("shapely.geometry")
MM = 96 / 25.4
THREAD_MM = 0.4


def _d(pts, close=True):
    return ("M" + " L".join(f"{x * MM:.4f},{y * MM:.4f}" for x, y in pts)
            + (" Z" if close else ""))


def _el(d, style, **params):
    attrs = " ".join(f'inkstitch:{k}="{v}"' for k, v in params.items())
    return f'<path d="{d}" style="{style}" {attrs}/>'


def _fill(pts, **params):
    return _el(_d(pts), "fill:#000;stroke:none", **params)


SQUARE = [(20, 20), (40, 20), (40, 40), (20, 40)]          # 20 mm, centred on the frame
FRAME = _el(_d([(0, 0), (60, 0), (60, 60), (0, 60)]), "fill:none;stroke:#f00",
            trim_after="true")


def _runs(tmp_path, *els):
    """Needle drops after the frame as runs of (x, y) mm, the frame centre at
    (0, 0), broken where the thread jumps or is cut."""
    size = 60 * MM
    svg = tmp_path / "d.svg"
    svg.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace" '
        f'width="{size}" height="{size}" viewBox="0 0 {size} {size}"><metadata>'
        '<inkstitch:inkstitch_svg_version>4</inkstitch:inkstitch_svg_version></metadata>'
        f'{FRAME}{"".join(els)}</svg>')
    out = run_extension(discover(), "output", str(svg), {"format": "csv"}, capture_stdout=True)
    recs = [(r[2], float(r[3]) / 10, float(r[4]) / 10)
            for r in csv.reader(io.StringIO(out.decode())) if len(r) > 4 and r[0] == "*"]
    start = next(i for i, r in enumerate(recs) if r[0].startswith("COLOR_CHANGE"))
    runs = [[]]
    for cmd, x, y in recs[start + 1:]:
        if cmd == "STITCH":
            runs[-1].append((x, y))
        elif runs[-1]:
            runs.append([])
    return [r for r in runs if len(r) > 1]


def _cloth(runs):
    from shapely.ops import unary_union
    return unary_union([shapely_geometry.LineString(r).buffer(THREAD_MM / 2) for r in runs])


def _bare(runs):
    sq = shapely_geometry.box(-10, -10, 10, 10)
    return 1 - _cloth(runs).intersection(sq).area / sq.area


def test_underlay_at_the_default_inset_shows_past_the_top_rows(tmp_path):
    top = _cloth(_runs(tmp_path, _fill(SQUARE, fill_underlay="false")))
    x0, _, x1, _ = top.bounds
    assert x1 - x0 == pytest.approx(20 + THREAD_MM, abs=0.05)        # control: the square

    def shows(**p):
        return _cloth(_runs(tmp_path, _fill(SQUARE, **p))).difference(top.buffer(0.03)).area
    assert shows() > 2.5                                               # mm², engine default
    assert shows(fill_underlay_inset_mm="0.4") < 0.2


def test_inset_over_a_thin_neck_carries_loose_thread(tmp_path):
    # what fabric.underlay_inset_for avoids: 0.4 mm cuts the 0.6 mm neck
    pts = [(18, 26), (26, 26), (26, 29.7), (34, 29.7), (34, 26), (42, 26),
           (42, 34), (34, 34), (34, 30.3), (26, 30.3), (26, 34), (18, 34)]
    pieces = {i: len(_runs(tmp_path, _fill(pts, fill_underlay_inset_mm=i)))
              for i in ("0", "0.2", "0.4")}
    assert pieces == {"0": 1, "0.2": 1, "0.4": 2}


def test_layers_at_one_angle_sew_in_the_same_rows(tmp_path):
    # lib/stitches/fill.py intersect_region_with_grating puts rows on multiples of
    # the spacing from the document origin, so three third-density layers do not
    # interleave: they are one third-density fill sewn three times
    def layer(angle):
        return _fill(SQUARE, row_spacing_mm="0.75", angle=angle, fill_underlay="false")
    one = _bare(_runs(tmp_path, layer(0)))
    assert one == pytest.approx(1 - THREAD_MM / 0.75, abs=0.04)        # control: geometry
    assert _bare(_runs(tmp_path, layer(0), layer(0), layer(0))) > 0.9 * one
    assert _bare(_runs(tmp_path, layer(0), layer(30), layer(60))) < 0.3 * one


def test_skip_last_drops_short_stitches_but_opens_the_edge(tmp_path):
    res = {}
    for skip in ("false", "true"):
        runs = _runs(tmp_path, _fill(SQUARE, fill_underlay="false", skip_last=skip))
        steps = [math.dist(a, b) for r in runs for a, b in zip(r, r[1:])]
        rim = shapely_geometry.box(-10, -10, 10, 10).difference(
            shapely_geometry.box(-9.4, -9.4, 9.4, 9.4))
        res[skip] = (len(steps), sum(s < 0.5 for s in steps),
                     1 - _cloth(runs).intersection(rim).area / rim.area)
    assert res["true"][0] < 0.9 * res["false"][0]
    assert res["false"][1] > 20 > 5 > res["true"][1]
    assert res["true"][2] > res["false"][2] + 0.04


def test_push_compensation_shortens_each_end_of_a_satin(tmp_path):
    def ends(**p):
        d = _d([(28, 20), (28, 40)], False) + _d([(32, 20), (32, 40)], False) \
            + _d([(27, 30), (33, 30)], False)
        ys = [y for r in _runs(tmp_path, _el(
            d, "fill:none;stroke:#000", satin_column="true", contour_underlay="true",
            start_at_nearest_point="false", end_at_nearest_point="false", **p)) for _, y in r]
        return min(ys), max(ys)
    assert ends() == pytest.approx((-10, 10), abs=0.05)
    assert ends(push_compensation_mm="0.2 0.6") == pytest.approx((-9.8, 9.4), abs=0.05)
