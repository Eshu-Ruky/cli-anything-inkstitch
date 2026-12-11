"""P7-9d: `tools wide-satins` sews too-wide satins without a straight seam.

The review of wide_shape saw a seam down the split satin: the engine's default
split cuts every zigzag into equal parts, so the cuts line up. The fix is a
split into equal parts whose cuts move at random each row
(embroidery/wide_shapes.py split_settings). A golden-ratio staggered split
spread the cuts best but put some right beside the rail (pieces down to
0.11 mm, Ruky's review), so it is not used. A column whose width at least
doubles becomes a guided fill along its centre line.

The seam measure (nearest cut to each cut, along/across the column) is run
against controls whose answer is known first (CLAUDE.md rule 4a): an unsplit
column has no cuts, the equal split lines them up row after row (a neighbour
one row away), the engine's staggered default repeats every 4 rows.
"""

from __future__ import annotations

import json
import math
import statistics
from pathlib import Path

import pytest
from click.testing import CliRunner
from lxml import etree
from shapely.geometry import Polygon

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.embroidery import spacing as sp
from cli_anything_inkstitch.embroidery import wide_shapes as ws

NS = 'xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"'
INK = "{http://inkstitch.org/namespace}"
V4 = '<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'
NO_UNDERLAY = ('inkstitch:center_walk_underlay="False" inkstitch:contour_underlay="False" '
               'inkstitch:zigzag_underlay="False"')
WIDE = Path(__file__).parent / "fixtures" / "reference" / "wide_shape.svg"


def _col(i, w, extra="", y=10, length=30):
    # a straight column, rails at y and y + w (mm user units), no underlay
    return (f'<path id="{i}" d="M5,{y} L{5 + length},{y} M5,{y + w} L{5 + length},{y + w}" '
            f'fill="none" stroke="#1565c0" stroke-width="0.3" inkstitch:satin_column="True" '
            f'{NO_UNDERLAY} {extra}/>')


def _wedge(i="wedge"):
    # a 40 mm column whose width runs 4 -> 16 mm: element describe calls it a fill
    a = "M5,30 L45,30"
    b = "M5,34 L45,46"
    return (f'<path id="{i}" d="{a} {b}" fill="none" stroke="#6a1b9a" stroke-width="0.3" '
            f'inkstitch:satin_column="True" {NO_UNDERLAY}/>')


def _cli(*a):
    return CliRunner().invoke(root, ["--json", *a])


def _project(tmp_path, body, name="d", w=60, h=60):
    svg = tmp_path / f"{name}.svg"
    svg.write_text(f'<svg {NS} width="{w}mm" height="{h}mm" viewBox="0 0 {w} {h}">{V4}{body}</svg>')
    proj = str(tmp_path / f"{name}.json")
    assert _cli("document", "open", "--project", proj, "--svg", str(svg)).exit_code == 0
    return proj, svg


def _elem(svg, i):
    return next(x for x in etree.parse(str(svg)).getroot().iter() if x.get("id") == i)


def _attrs(svg, i):
    return {k[len(INK):]: v for k, v in _elem(svg, i).attrib.items() if k.startswith(INK)}


# ---- the rule ---------------------------------------------------------------

class TestPlan:
    def test_unsplit_wide_column_is_split(self):
        p = ws.plan_wide_satin({}, 14, 14, 14)
        assert p["action"] == "split" and "14.0 mm stitches" in p["reason"]

    def test_equal_split_is_a_seam(self):
        p = ws.plan_wide_satin({"max_stitch_length_mm": "7"}, 14, 14, 14)
        assert p["action"] == "split" and "seam" in p["reason"]

    def test_simple_split_is_a_seam_too(self):
        # every row cut the split length from rail A (staggered, one stagger)
        assert sp.has_seam(14, 7, method="simple")
        p = ws.plan_wide_satin({"max_stitch_length_mm": "7", "split_method": "simple"}, 14, 14, 14)
        assert p["action"] == "split"

    def test_jittered_and_narrow_columns_are_left_alone(self):
        jit = ws.split_settings(14, 7, zigzag_underlay=False)
        assert ws.plan_wide_satin({k: v for k, v in jit.items() if v}, 14, 14, 14)["action"] is None
        assert ws.plan_wide_satin({}, 5, 5, 5)["action"] is None

    def test_cuts_placed_from_the_rail_are_redone(self):
        # staggered / random-phase cuts can land beside the rail
        stag = {"max_stitch_length_mm": "7", "split_method": "staggered",
                "split_staggers": "1.618"}
        rnd = {"max_stitch_length_mm": "7", "random_split_phase": "True"}
        for p in (stag, rnd):
            got = ws.plan_wide_satin(p, 14, 14, 14)
            assert got["action"] == "split" and "edge" in got["reason"]
        # a staggered split on a column narrower than the split cuts nothing
        assert ws.plan_wide_satin(stag, 6, 6, 6)["action"] is None

    def test_jitter_spreads_the_default_split(self):
        assert sp.has_seam(14, 4) and not sp.has_seam(14, 4, jitter_percent=40)
        # 14 mm in 4 parts, each cut moved by up to 40 % of a part
        assert sp.sewn_length_mm(14, 4, jitter_percent=40) == pytest.approx(3.5 * 1.8)
        assert ws.split_parts(14, 7) == 4 and ws.split_parts(7.5, 7) == 2

    def test_width_that_doubles_becomes_a_fill(self):
        assert ws.plan_wide_satin({}, 10, 4, 16)["action"] == "fill"
        assert ws.plan_wide_satin({}, 14, 14, 14, to="fill")["action"] == "fill"
        assert ws.plan_wide_satin({}, 10, 4, 16, to="split")["action"] == "split"

    def test_split_settings_clear_the_default_method_extras(self):
        s = ws.split_settings(14, 7, zigzag_underlay=True)
        # 4 parts: split length = widest / (n - 0.5), so every row near the
        # widest is cut in 4
        assert (s["split_method"], s["random_split_jitter_percent"], s["max_stitch_length_mm"],
                s["zigzag_underlay_max_stitch_length_mm"]) == ("default", "40", "4.00", "4.00")
        assert s["random_split_phase"] == "" and s["split_staggers"] == ""
        assert "zigzag_underlay_max_stitch_length_mm" not in ws.split_settings(14, 7, False)


class TestOutline:
    A = [(0, 0), (10, 0), (20, 0)]
    B = [(0, 5), (10, 6), (20, 8)]

    def test_outline_is_the_area_between_the_rails(self):
        for b in (self.B, self.B[::-1]):           # either rail direction
            ring = Polygon(ws.satin_outline(self.A, b))
            assert ring.is_valid and ring.area == pytest.approx(10 * 5.5 + 10 * 7)

    def test_centre_line_runs_down_the_middle(self):
        # midpoints at equal arc-length fractions of each rail (B is longer)
        c = ws.centre_line(self.A, self.B[::-1], n=2)
        assert c[0] == (0, 2.5) and c[-1] == (20, 4.0)
        assert c[1] == pytest.approx((10, 3.0), abs=0.05)


# ---- the command ------------------------------------------------------------

class TestCommand:
    def test_wide_shape_plan(self, tmp_path):
        import shutil
        svg = tmp_path / "w.svg"
        shutil.copy(WIDE, svg)
        proj = str(tmp_path / "w.json")
        assert _cli("document", "open", "--svg", str(svg), "--project", proj).exit_code == 0
        before = svg.read_text()
        d = json.loads(_cli("tools", "wide-satins", "--project", proj, "--dry-run").output)
        assert svg.read_text() == before
        acts = {e["id"]: e["action"] for e in d["elements"]}
        assert acts == {"wide_satin": "split", "wide_split": "split"}   # wide_fill is a fill
        assert all(e["set"]["random_split_jitter_percent"] == "40" for e in d["elements"])

    def test_split_writes_the_engine_settings_and_undoes(self, tmp_path):
        proj, svg = _project(tmp_path, _col("eq", 14, 'inkstitch:max_stitch_length_mm="7" '
                                                    'inkstitch:random_split_jitter_percent="5"')
                             + _col("ok", 5, y=40))
        d = json.loads(_cli("tools", "wide-satins", "--project", proj).output)
        assert d["split"] == 1 and d["elements"][1]["action"] is None
        a = _attrs(svg, "eq")
        assert (a["split_method"], a["random_split_jitter_percent"], a["max_stitch_length_mm"]) == \
            ("default", "40", "4.00")
        assert "split_method" not in _attrs(svg, "ok")
        # a second run finds nothing to do
        assert json.loads(_cli("tools", "wide-satins", "--project", proj).output)["split"] == 0
        assert _cli("session", "undo", "--project", proj).exit_code == 0
        a = _attrs(svg, "eq")
        assert "split_method" not in a and a["random_split_jitter_percent"] == "5"
        assert a["max_stitch_length_mm"] == "7"

    def test_auto_split_defaults_to_the_golden_staggers(self, tmp_path):
        proj, svg = _project(tmp_path, _col("w", 14))
        assert _cli("params", "auto-split", "--project", proj).exit_code == 0
        assert _attrs(svg, "w")["split_staggers"] == "1.618"
        assert _cli("params", "auto-split", "--project", proj, "--overwrite",
                    "--staggers", "4").exit_code == 0
        assert _attrs(svg, "w")["split_staggers"] == "4"


# ---- engine: the seam is gone, the fill flows -----------------------------

def _plan_points(proj):
    from cli_anything_inkstitch.artifact.design_model import stitch_sequence
    return [p for b in stitch_sequence(proj)["blocks"] for path in b["paths"] for p in path]


def _rows(pts, min_len):
    """Rail-to-rail passes of a satin plan: the zigzag turns back at each rail."""
    q = [pts[0]]
    for p in pts[1:]:
        if math.dist(p, q[-1]) > 1e-6:
            q.append(p)
    turns = [0] + [i for i in range(1, len(q) - 1)
                   if (q[i][0] - q[i - 1][0]) * (q[i + 1][0] - q[i][0])
                   + (q[i][1] - q[i - 1][1]) * (q[i + 1][1] - q[i][1]) < 0] + [len(q) - 1]
    rows = [q[a:b + 1] for a, b in zip(turns, turns[1:])]
    return [r for r in rows if math.dist(r[0], r[-1]) > min_len]


def _nearest_cut_mm(pts, min_len=10.0):
    """Median distance from each split cut to the nearest other cut (mm), the
    cuts placed by distance along the column and distance from the first rail."""
    cuts, along, prev = [], 0.0, None
    for i, r in enumerate(_rows(pts, min_len)):
        if i % 2:
            r = r[::-1]
        mid = ((r[0][0] + r[-1][0]) / 2, (r[0][1] + r[-1][1]) / 2)
        if prev is not None:
            along += math.dist(mid, prev)
        prev = mid
        cuts += [(along, math.dist(r[0], p)) for p in r[1:-1]]
    if len(cuts) < 2:
        return None
    return statistics.median(min(math.dist(c, o) for j, o in enumerate(cuts)
                                 if j != i and abs(o[0] - c[0]) < 5)
                             for i, c in enumerate(cuts))


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
class TestEngine:
    def test_seam_measure_known_answers(self, tmp_path):
        plain, _ = _project(tmp_path, _col("w", 14), name="plain")
        assert _nearest_cut_mm(_plan_points(plain)) is None              # no cuts
        eq, _ = _project(tmp_path, _col("w", 14, 'inkstitch:max_stitch_length_mm="7"'),
                         name="eq")
        # equal parts: the next row's cut sits in the same place, one row on
        assert _nearest_cut_mm(_plan_points(eq)) < 0.3
        st4, _ = _project(tmp_path, _col("w", 14, 'inkstitch:max_stitch_length_mm="7" '
                                                  'inkstitch:split_method="staggered"'),
                          name="st4")
        # the engine's 4 staggers: the same place again 4 rows on (~0.7 mm)
        assert 0.5 < _nearest_cut_mm(_plan_points(st4)) < 0.9

    def test_wide_satins_removes_the_seam(self, tmp_path):
        proj, _ = _project(tmp_path, _col("w", 14, 'inkstitch:max_stitch_length_mm="7"'))
        before = _nearest_cut_mm(_plan_points(proj))
        assert _cli("tools", "wide-satins", "--project", proj).exit_code == 0
        pts = _plan_points(proj)
        after = _nearest_cut_mm(pts)
        # measured 0.17 -> 0.39 mm on wide_shape's band (docs/evidence/P7-9d)
        assert before < 0.3 and after > 0.3
        assert max(math.dist(a, b) for a, b in zip(pts, pts[1:])) <= 7.05
        # no short stitch at either edge (a golden-ratio staggered split had
        # pieces down to 0.11 mm there)
        edge = [min(math.dist(r[0], r[1]), math.dist(r[-2], r[-1]))
                for r in _rows(pts, 10.0) if len(r) > 2]
        assert edge and min(edge) > 1.5

    def test_staggered_split_puts_short_stitches_on_the_edge(self, tmp_path):
        # the control for the edge check above
        proj, _ = _project(tmp_path, _col("w", 14, 'inkstitch:max_stitch_length_mm="7" '
                                                   'inkstitch:split_method="staggered" '
                                                   'inkstitch:split_staggers="1.618"'))
        edge = [min(math.dist(r[0], r[1]), math.dist(r[-2], r[-1]))
                for r in _rows(_plan_points(proj), 10.0) if len(r) > 2]
        assert min(edge) < 0.5

    def test_unsplit_column_gets_short_stitches(self, tmp_path):
        proj, _ = _project(tmp_path, _col("w", 14))
        pts = _plan_points(proj)
        assert max(math.dist(a, b) for a, b in zip(pts, pts[1:])) > 13.9
        assert _cli("tools", "wide-satins", "--project", proj).exit_code == 0
        pts = _plan_points(proj)
        assert max(math.dist(a, b) for a, b in zip(pts, pts[1:])) <= 7.05

    def test_fill_runs_along_the_column(self, tmp_path):
        # the satin's stitches cross the column (along y); the guided fill's
        # rows follow its centre line (along x)
        proj, svg = _project(tmp_path, _wedge())

        def share_along(pts):
            segs = [(a, b) for a, b in zip(pts, pts[1:]) if math.dist(a, b) > 0.5]
            return sum(abs(b[0] - a[0]) > abs(b[1] - a[1]) for a, b in segs) / len(segs)

        assert share_along(_plan_points(proj)) < 0.2
        d = json.loads(_cli("tools", "wide-satins", "--project", proj).output)
        assert d["filled"] == 1 and d["elements"][0]["guide"] == "wedge_guide"
        e = _elem(svg, "wedge")
        assert e.get(INK + "satin_column") is None
        assert e.get(INK + "fill_method") == "guided_fill"
        assert "fill:#6a1b9a" in e.get("style")
        # (the fill's underlay crosses its rows, so not every stitch runs along)
        assert share_along(_plan_points(proj)) > 0.65
