"""P6-8a: satin width measured the way the engine pairs the rails.

lib/elements/satin_column.py plot_points_on_rails cuts both rails at the
rungs and walks each pair of sections at equal fractions of their length.
Nearest-point width ignores that pairing and reads any part of the other
rail that happens to come close: TT Directors' R (rail wraps the counter)
read 0.28 mm where the engine sews a full column.
"""

from __future__ import annotations

import json
import math

import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.artifact import gate as g
from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root

# 2 mm column whose second rail juts 1.7 mm toward the first and back at
# y = 9.2: nearest-point width there is 0.3 mm, but the engine pairs that
# spike with a point 0.5 mm further down the first rail.
RAIL_A = "M 5,2 L 5,18"
RAIL_B = "M 7,2 L 7,9 L 7,9.2 L 5.3,9.2 L 7,9.2 L 7,18"
RUNGS = ["M 4.5,8 L 7.5,8", "M 4.5,11 L 7.5,11"]


def _obj(rungs):
    return {"id": "s", "kind": "satin", "params": {}, "rails": [RAIL_A, RAIL_B], "rungs": rungs}


def _width_min(findings):
    return [f for f in findings if f["check"] == "width_min"]


def test_sectioned_pairing_reads_the_spike_as_the_engine_sews_it():
    flat = [g.flatten_path(RAIL_A), g.flatten_path(RAIL_B)]
    nearest = min(g.point_to_poly_dist(p, flat[1]) for p in g.sample_poly(flat[0], 200))
    paired = min(g.sectioned_widths(flat, RUNGS, samples=400))
    assert nearest == pytest.approx(0.3, abs=0.01)                    # control
    assert 0.33 <= paired <= 0.37          # paired is never below nearest; engine sews 0.45


def test_no_rungs_keeps_the_nearest_point_width():
    assert g.sectioned_widths([g.flatten_path(RAIL_A), g.flatten_path(RAIL_B)], []) is None
    got = _width_min(g.check_satin(_obj([]), 1.0))
    assert got and got[0]["width_mm"] < 0.5


def test_rungs_in_a_different_order_on_each_rail_fall_back():
    crossed = ["M 4.5,8 L 7.5,12", "M 4.5,12 L 7.5,8"]
    flat = [g.flatten_path(RAIL_A), g.flatten_path(RAIL_B)]
    assert g.sectioned_widths(flat, crossed) is None


def test_a_wide_column_with_rungs_still_passes_and_a_real_pinch_still_fails():
    ok = {"id": "w", "kind": "satin", "params": {}, "rails": ["M 0,0 L 0,10", "M 3,0 L 3,10"],
          "rungs": ["M -1,5 L 4,5"]}
    assert not _width_min(g.check_satin(ok, 1.0))
    pinch = {"id": "p", "kind": "satin", "params": {},
             "rails": ["M 0,0 L 0,10", "M 3,0 L 3,4 L 0.2,5 L 3,6 L 3,10"],
             "rungs": ["M -1,2 L 4,2", "M -1,8 L 4,8"]}
    got = _width_min(g.check_satin(pinch, 1.0))
    assert got and got[0]["width_mm"] < 0.5                # paired at the pinch: 0.2 mm


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
def test_engine_sews_the_width_the_sectioned_reading_gives(tmp_path):
    """Export the spike satin with no underlay and measure the engine's
    stitches in the column's middle. Both readings are lower bounds of what
    the engine sews (its stitches land at the zigzag spacing, not exactly on
    the narrowest pair); the sectioned one is the closer of the two."""
    import pyembroidery as pe
    svg = tmp_path / "s.svg"
    svg.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace" '
        'width="20mm" height="20mm" viewBox="0 0 20 20"><path id="sat" '
        'style="fill:none;stroke:#000;stroke-width:0.1" inkstitch:satin_column="True" '
        'inkstitch:center_walk_underlay="False" inkstitch:contour_underlay="False" '
        f'inkstitch:zigzag_underlay="False" d="{RAIL_A} {RAIL_B} {" ".join(RUNGS)}"/></svg>',
        encoding="utf-8")
    proj = str(tmp_path / "p.json")
    for args in (["document", "open", "--project", proj, "--svg", str(svg)],
                 ["export", "file", "--project", proj, "--format", "dst",
                  "--out", str(tmp_path / "s.dst"), "--no-engine-check"]):
        r = CliRunner().invoke(root, ["--json", *args])
        assert r.exit_code == 0, r.output
    st = [(x / 10, y / 10) for x, y, c in pe.read(str(tmp_path / "s.dst")).stitches
          if (c & pe.COMMAND_MASK) == pe.STITCH]
    y0 = min(y for _x, y in st)
    # the middle of the 16 mm column, clear of the tie-in/tie-off locks at its ends
    mid = [math.dist(st[i - 1], st[i]) for i in range(1, len(st))
           if 5 <= st[i][1] - y0 <= 11 and 5 <= st[i - 1][1] - y0 <= 11]
    engine = min(mid)
    flat = [g.flatten_path(RAIL_A), g.flatten_path(RAIL_B)]
    paired = min(g.sectioned_widths(flat, RUNGS, samples=400))
    nearest = min(g.point_to_poly_dist(p, flat[1]) for p in g.sample_poly(flat[0], 400))
    assert nearest < paired <= engine + 0.01


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
def test_tt_directors_r_is_not_called_too_narrow(tmp_path):
    """The gate's false positive: the engine's own R at 64 %. Lint now passes
    it; the nearest-point width of its wrapping satin is the control."""
    from lxml import etree
    from cli_anything_inkstitch.artifact.design_model import read_design
    names = tmp_path / "n.txt"
    names.write_text("R\n", encoding="utf-8")
    r = CliRunner().invoke(root, ["--json", "font", "batch", "--font", "TT Directors",
                                  "--names", str(names), "--max-height-mm", "12",
                                  "--out-dir", str(tmp_path / "o"), "--formats", "svg"])
    assert r.exit_code == 0, r.output
    svg = next((tmp_path / "o").glob("*.svg"))
    proj = str(tmp_path / "p.json")
    CliRunner().invoke(root, ["--json", "document", "open", "--project", proj, "--svg", str(svg)])
    design = read_design(proj)
    scale = g.mm_per_unit(design.get("width"), design.get("viewBox"))
    sats = [o for o in design["objects"] if o["kind"] == "satin" and len(o.get("rungs") or []) >= 3]
    assert sats
    nearest = min(min(g.point_to_poly_dist(p, g.flatten_path(o["rails"][1]))
                      for p in g.sample_poly(g.flatten_path(o["rails"][0]), 24)[3:-3]) * scale
                  for o in sats)
    assert nearest < 0.5                                                # control
    lint = CliRunner().invoke(root, ["--json", "validate", "lint", "--project", proj])
    assert not [f for f in json.loads(lint.output)["errors"] if f["check"] == "width_min"]
    assert etree.parse(str(svg)) is not None
