"""P8-1: `tools puff` sews satin columns over 3D foam.

Rules and sources: src/cli_anything_inkstitch/embroidery/puff.py. The engine
tests are differential (CLAUDE.md rule 3): each puff setting must change the
plan against a control that lacks it, and each measure is first run on a
control whose answer is known (rule 4a).
"""

from __future__ import annotations

import json
import math
import statistics

import pytest
from click.testing import CliRunner
from lxml import etree
from shapely.geometry import Polygon

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.embroidery import puff as pf

NS = 'xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"'
INK = "{http://inkstitch.org/namespace}"
V4 = '<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'


def _col(i, x0=5, x1=35, y=10, w=4, colour="#1565c0", extra=""):
    return (f'<path id="{i}" d="M{x0},{y} L{x1},{y} M{x0},{y + w} L{x1},{y + w}" fill="none" '
            f'stroke="{colour}" stroke-width="0.3" inkstitch:satin_column="True" {extra}/>')


def _cli(*a):
    return CliRunner().invoke(root, ["--json", *a])


def _project(tmp_path, body, name="d"):
    svg = tmp_path / f"{name}.svg"
    svg.write_text(f'<svg {NS} width="60mm" height="60mm" viewBox="0 0 60 60">{V4}{body}</svg>')
    proj = str(tmp_path / f"{name}.json")
    assert _cli("document", "open", "--project", proj, "--svg", str(svg)).exit_code == 0
    return proj, svg


def _root(svg):
    return etree.parse(str(svg)).getroot()


def _ids(svg):
    return [e.get("id") for e in _root(svg).iter() if isinstance(e.tag, str) and e.get("id")]


def _attrs(svg, i):
    e = next(x for x in _root(svg).iter() if x.get("id") == i)
    return {k[len(INK):]: v for k, v in e.attrib.items() if k.startswith(INK)}


def _puff(proj, *extra):
    r = _cli("tools", "puff", "--project", proj, *extra)
    assert r.exit_code == 0, r.output
    return json.loads(r.output)


# ---- the rules -------------------------------------------------------------

class TestSettings:
    def test_puff_satin_settings(self):
        s = pf.satin_settings()
        assert s["zigzag_spacing_mm"] == "0.18"
        assert s["contour_underlay"] == s["zigzag_underlay"] == "False"
        assert s["center_walk_underlay"] == "True"
        assert s["center_walk_underlay_stitch_length_mm"] == "4"
        assert s["center_walk_underlay_repeats"] == "1"
        assert s["pull_compensation_mm"] == "0"
        assert s["max_stitch_length_mm"] == ""          # no split: it would cut the foam
        # shortening only where penetrations bunch closer than the spacing
        assert float(s["short_stitch_distance_mm"]) < 0.18

    def test_cap_settings_tight_and_clean(self):
        # Ruky's 2nd review: a standard tight cap (0.25-0.30 mm), a clean edge
        c = pf.cap_settings()
        assert c["zigzag_spacing_mm"] == "0.28"
        assert c["random_width_decrease_percent"] == ""
        assert pf.cap_settings(feather_percent=20)["random_width_decrease_percent"] == "0 20"
        assert c["center_walk_underlay"] == "False"
        assert c["short_stitch_distance_mm"] == "0"

    @pytest.mark.parametrize("narrow,wide,checks", [
        (4, 6, []), (2.5, 4, ["narrow"]), (1.5, 4, ["too_narrow"]),
        (4, 9, ["wide"]), (4, 13, ["split"]), (4, 21, ["too_wide"])])
    def test_width_findings(self, narrow, wide, checks):
        assert [f["check"] for f in pf.width_findings(narrow, wide)] == checks


def _arc(r, cx=30.0, cy=40.0, n=72):
    return [(cx - r * math.cos(math.pi * i / n), cy - r * math.sin(math.pi * i / n))
            for i in range(n + 1)]


ARC = (_arc(12), _arc(17))     # an arch, 5 mm wide, crown at (30, 23..28)


class TestEvenRungs:
    def test_rungs_are_square_to_the_centre_line_and_never_cross(self):
        from shapely.geometry import LineString
        a, b = ARC
        rungs = pf.even_rungs(a, b, 1.0)
        assert len(rungs) > 35                        # ~ every 1 mm of a 46 mm centre line
        for r in rungs:
            mx, my = (r[0][0] + r[1][0]) / 2, (r[0][1] + r[1][1]) / 2
            radial = math.atan2(my - 40, mx - 30)
            along = math.atan2(r[1][1] - r[0][1], r[1][0] - r[0][0])
            d = abs((along - radial + math.pi / 2) % math.pi - math.pi / 2)
            assert d < math.radians(2)
        lines = [LineString(r) for r in rungs]
        assert not any(x.intersects(y) for i, x in enumerate(lines) for y in lines[i + 1:])

    def test_a_corner_tighter_than_the_column_drops_crossing_rungs(self):
        from shapely.geometry import LineString
        a = [(0, 0), (20, 0), (20, -20)]
        b = [(0, 5), (25, 5), (25, -20)]
        rungs = pf.even_rungs(a, b, 1.0)
        lines = [LineString(r) for r in rungs]
        assert not any(x.intersects(y) for i, x in enumerate(lines) for y in lines[i + 1:])


class TestCaps:
    A = [(5.0, 10.0), (35.0, 10.0)]
    B = [(5.0, 14.0), (35.0, 14.0)]

    def test_straight_column_has_two_caps(self):
        caps = pf.end_caps(self.A, self.B, 1.0)
        assert [c["end"] for c in caps] == ["start", "end"]
        inner, outer = caps[0]["rails"]
        # outer rail 0.5 mm past the end, across the full width
        assert all(abs(p[0] - 4.5) < 1e-6 for p in outer)
        assert {round(p[1], 6) for p in outer} == {10.0, 14.0}
        # inner rail 1.5 mm in, the column's full width: the cap never narrows it
        assert all(abs(p[0] - 6.5) < 1e-6 for p in inner)
        assert sorted(round(p[1], 6) for p in inner) == [10.0, 14.0]
        # the feather spans only the 0.5 mm past the end: 0.5 of a 2.0 mm cap
        assert caps[0]["feather_percent"] == 25.0
        inner, outer = caps[1]["rails"]
        assert all(abs(p[0] - 35.5) < 1e-6 for p in outer)
        assert all(abs(p[0] - 33.5) < 1e-6 for p in inner)

    def test_curved_end_cap_is_square_to_the_column(self):
        # the legs of an arch: the inner points sit on the rails, on the
        # normal of the centre line (global x/y and equal arc length on each
        # rail pinched the U's legs)
        from shapely.geometry import LineString, Point
        a, b = ARC
        caps = pf.end_caps(a, b, 1.0)
        for c in caps:
            inner, outer = c["rails"]
            assert LineString(a).distance(Point(inner[0])) < 0.02
            assert LineString(b).distance(Point(inner[1])) < 0.02
            w = math.dist(*inner)
            assert 4.9 < w < 5.1                      # full 5 mm width, no pinch

    def test_reversed_second_rail_gives_the_same_caps(self):
        a = pf.end_caps(self.A, self.B, 1.0)
        b = pf.end_caps(self.A, self.B[::-1], 1.0)
        assert [c["rails"] for c in a] == [c["rails"] for c in b]

    def test_closed_ring_and_pointed_end_get_none(self):
        ring_a = [(10, 10), (20, 10), (20, 20), (10, 20), (10, 10)]
        ring_b = [(12, 12), (18, 12), (18, 18), (12, 18), (12, 12)]
        assert all(c["rails"] is None for c in pf.end_caps(ring_a, ring_b, 1.0))
        point = pf.end_caps([(5, 12), (35, 10)], [(5, 12.5), (35, 14)], 1.0)
        assert point[0]["rails"] is None and "pointed" in point[0]["reason"]
        assert point[1]["rails"] is not None

    def test_end_that_runs_into_another_column_is_joined(self):
        stem = pf.end_caps([(18, 14), (18, 24)], [(22, 14), (22, 24)], 1.0)
        bar = Polygon([(5, 10), (35, 10), (35, 14), (5, 14)])
        assert pf.joined(stem[0]["probe"], [bar])
        assert not pf.joined(stem[1]["probe"], [bar])

    def test_join_extends_the_rail_end_and_keeps_its_curve(self):
        d = pf.extend_end("M5,10 C10,10 20,10 35,10", (5.2, 10), (-0.8, 0))
        assert d.startswith("M 4.2000,10.0000 L 5.0000,10.0000 C")
        d = pf.extend_end("M35,14 L5,14", (5.2, 14), (-0.8, 0))
        assert d.endswith("L 4.2000,14.0000")

    def test_bars_sew_before_the_stem_they_run_into(self):
        assert pf.sew_order(["stem", "b1", "x", "b2"], {"stem": {"b1", "b2"}}) == \
            ["b1", "b2", "stem", "x"]
        assert sorted(pf.sew_order(["a", "b"], {"a": {"b"}, "b": {"a"}})) == ["a", "b"]

    def test_wide_column_split_with_moving_cuts(self):
        s = pf.split_settings(14.0)
        assert float(s["max_stitch_length_mm"]) < 7 and s["random_split_jitter_percent"] == "40"

    def test_cap_path_has_a_rung_across_both_rails(self):
        d = pf.cap_d(pf.end_caps(self.A, self.B, 1.0)[0]["rails"])
        assert d.count("M") == 3


# ---- the command -----------------------------------------------------------

BODY = (_col("flat", y=30, colour="#cc0000") + _col("p") +
        '<path id="t" d="M18,14 L18,24 M22,14 L22,24" fill="none" stroke="#1565c0" '
        'stroke-width="0.3" inkstitch:satin_column="True"/>' +
        '<path id="late" d="M5,45 L35,45" fill="none" stroke="#009900" stroke-width="0.3"/>')


class TestCommand:
    def test_puff_writes_settings_caps_order_and_stop(self, tmp_path):
        proj, svg = _project(tmp_path, BODY)
        out = _puff(proj, "--ids", "p,t")
        assert out["reordered"] and out["stop_after"] == "late"
        # caps sew before their column (tucked under); t runs into p, so t sews
        # first and p covers t's end (Ruky's 2nd review)
        assert _ids(svg) == ["flat", "late", "t_puff_cap_end", "t",
                             "p_puff_cap_start", "p_puff_cap_end", "p"]
        t_caps = out["columns"][1]["caps"]
        assert t_caps[0]["cap"] is None and "another puff column" in t_caps[0]["reason"]
        assert t_caps[0]["joins"] == "p" and t_caps[0]["overlap_mm"] == 0.8
        t_d = next(e for e in _root(svg).iter() if e.get("id") == "t").get("d")
        assert "18.0000,13.2000" in t_d and "22.0000,13.2000" in t_d
        assert out["sew_order"]["moved"][0]["after"] == ["t", "p"]
        assert _attrs(svg, "late")["stop_after"] == "True"
        a = _attrs(svg, "p")
        assert a["zigzag_spacing_mm"] == "0.18" and a["contour_underlay"] == "False"
        cap = _attrs(svg, "p_puff_cap_end")
        assert cap["zigzag_spacing_mm"] == "0.28" and "random_width_decrease_percent" not in cap
        ctx = json.loads(_cli("document", "get-context", "--project", proj).output)
        assert ctx["context"]["puff"]["ids"] == ["p", "t"]

    def test_even_rungs_keep_the_rails_own_curves(self, tmp_path):
        """Rebuilding the rungs must not flatten curved rails: a 12-point
        polygon put corners in the rails and the stitches kinked into wedges
        at every corner of the demo arch."""
        rails = "M12,44 C12,20 48,20 48,44 M17,44 C17,26 43,26 43,44"
        body = (f'<path id="arc" d="{rails}" fill="none" stroke="#1565c0" stroke-width="0.3" '
                f'inkstitch:satin_column="True"/>')
        proj, svg = _project(tmp_path, body)
        out = _puff(proj, "--ids", "arc", "--no-caps")
        d = next(e for e in _root(svg).iter() if e.get("id") == "arc").get("d")
        assert d.startswith("M12,44 C12,20 48,20 48,44 M17,44 C17,26 43,26 43,44 M ")
        assert out["columns"][0]["rungs"] > 30

    def test_rerun_rebuilds_the_caps(self, tmp_path):
        proj, svg = _project(tmp_path, BODY)
        _puff(proj, "--ids", "p,t")
        first = _ids(svg)
        _puff(proj, "--ids", "p,t")
        assert _ids(svg) == first

    def test_no_caps_no_stop(self, tmp_path):
        proj, svg = _project(tmp_path, BODY)
        out = _puff(proj, "--ids", "p", "--no-caps", "--no-stop")
        assert out["stop_after"] is None
        assert not [i for i in _ids(svg) if "_puff_cap_" in i]
        assert "stop_after" not in _attrs(svg, "late")

    def test_fill_and_thin_columns_are_skipped(self, tmp_path):
        body = (_col("p") + _col("thin", y=20, w=1.5) +
                '<rect id="box" x="5" y="40" width="10" height="10" fill="#333"/>')
        proj, svg = _project(tmp_path, body)
        out = _puff(proj, "--ids", "p,thin,box")
        reasons = {s["id"]: s["reason"] for s in out["skipped"]}
        assert "satin" in reasons["box"] and "under 2 mm" in reasons["thin"]
        r = _cli("tools", "puff", "--project", proj, "--ids", "box")
        assert r.exit_code != 0

    def test_dry_run_changes_nothing(self, tmp_path):
        proj, svg = _project(tmp_path, BODY)
        before = svg.read_bytes()
        out = _puff(proj, "--ids", "p", "--dry-run")
        assert out["columns"][0]["caps"][0]["cap"] == "p_puff_cap_start"
        assert svg.read_bytes() == before

    def test_undo_restores_the_design(self, tmp_path):
        proj, svg = _project(tmp_path, BODY)
        before = _ids(svg)
        _puff(proj, "--ids", "p")
        assert _cli("session", "undo", "--project", proj).exit_code == 0
        assert _cli("session", "undo", "--project", proj).exit_code == 0
        assert _ids(svg) == before
        assert "stop_after" not in _attrs(svg, "late")

    def test_moved_column_keeps_its_place_and_caps_follow_its_transform(self, tmp_path):
        from cli_anything_inkstitch.svg.geometry import apply_matrix, ctm_for
        body = ('<g id="g" transform="translate(10,5) scale(0.5)">'
                + _col("p", y=10, w=8) + '</g>' + _col("flat", y=40, colour="#cc0000"))
        proj, svg = _project(tmp_path, body)
        r0 = _root(svg)
        p0 = next(e for e in r0.iter() if e.get("id") == "p")
        before = apply_matrix(ctm_for(p0), 5, 10)
        out = _puff(proj, "--ids", "p")
        assert out["reordered"]
        r1 = _root(svg)
        p1 = next(e for e in r1.iter() if e.get("id") == "p")
        assert p1.getparent().get("id") != "g"
        after = apply_matrix(ctm_for(p1), 5, 10)
        assert math.dist(before, after) < 1e-6
        cap = next(e for e in r1.iter() if e.get("id") == "p_puff_cap_start")
        assert cap.get("transform") == p1.get("transform")
        # 0.5 mm overhang in the document, 1 mm in the half-scale local frame
        x = apply_matrix(ctm_for(cap), 4.0, 10)[0]
        assert abs(x - apply_matrix(ctm_for(p1), 5, 10)[0] + 0.5) < 1e-6
        assert out["columns"][0]["narrowest_mm"] == pytest.approx(4.0, abs=0.01)


# ---- engine ----------------------------------------------------------------

def _plan(proj):
    from cli_anything_inkstitch.artifact.design_model import stitch_sequence
    return stitch_sequence(proj)["blocks"]


def _pts(blocks, colour=None):
    return [p for b in blocks if colour is None or (b.get("color") or "").lower() == colour
            for path in b["paths"] for p in path]


def _inset_count(pts, y0=10.0, y1=14.0):
    """Penetrations strictly between the rails, away from the centre walk:
    stitch shortening (or anything else) pulling a stitch off the rail."""
    mid = (y0 + y1) / 2
    return sum(1 for x, y in pts if 7 < x < 33 and y0 + 0.2 < y < y1 - 0.2
               and abs(y - mid) > 0.2)


def _rail_gap(pts, y=10.0):
    xs = sorted(x for x, yy in pts if abs(yy - y) < 0.05 and 7 < x < 33)
    return statistics.median(b - a for a, b in zip(xs, xs[1:]))


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
class TestEngine:
    NO_UL = ('inkstitch:center_walk_underlay="False" inkstitch:contour_underlay="False" '
             'inkstitch:zigzag_underlay="False"')

    def test_measures_on_known_controls(self, tmp_path):
        # 0.4 default spacing: rail penetrations 0.4 apart, none pulled in
        plain, _ = _project(tmp_path, _col("p", extra=self.NO_UL), name="plain")
        pts = _pts(_plan(plain))
        assert _rail_gap(pts) == pytest.approx(0.4, abs=0.01)
        assert _inset_count(pts) == 0
        # 0.18 spacing with the engine's 0.25 short-stitch distance: every
        # other penetration on a straight column is pulled in (measured)
        dense, _ = _project(tmp_path, _col("p", extra=self.NO_UL +
                                           ' inkstitch:zigzag_spacing_mm="0.18"'), name="dense")
        assert _inset_count(_pts(_plan(dense))) > 50

    def test_puff_column_is_dense_with_a_clean_edge(self, tmp_path):
        proj, _ = _project(tmp_path, _col("p"))
        before = _pts(_plan(proj))
        _puff(proj, "--ids", "p", "--no-caps")
        pts = _pts(_plan(proj))
        assert _rail_gap(before) == pytest.approx(0.4, abs=0.01)
        assert _rail_gap(pts) == pytest.approx(0.18, abs=0.01)
        assert _inset_count(pts) <= 4                 # start/end ties at most

    def test_tack_down_is_one_centre_run_of_4mm(self, tmp_path):
        proj, _ = _project(tmp_path, _col("p"))
        _puff(proj, "--ids", "p", "--no-caps")
        pts = _pts(_plan(proj))
        walk = [(a, b) for a, b in zip(pts, pts[1:])
                if abs(a[1] - 12) < 0.05 and abs(b[1] - 12) < 0.05 and math.dist(a, b) > 1]
        assert walk and statistics.median(math.dist(a, b) for a, b in walk) == \
            pytest.approx(4.0, abs=0.3)
        # one pass, not the engine's default two
        assert sum(math.dist(a, b) for a, b in walk) < 30 * 1.3

    def test_caps_cut_past_the_end_with_a_clean_edge(self, tmp_path):
        nocap, _ = _project(tmp_path, _col("p"), name="nocap")
        _puff(nocap, "--ids", "p", "--no-caps")
        assert min(x for x, _ in _pts(_plan(nocap))) > 4.95
        proj, _ = _project(tmp_path, _col("p"), name="cap")
        _puff(proj, "--ids", "p")
        pts = _pts(_plan(proj))
        assert min(x for x, _ in pts) == pytest.approx(4.5, abs=0.05)
        assert max(x for x, _ in pts) == pytest.approx(35.5, abs=0.05)
        # the start cap (Ruky's 2nd review): inner ends on one line 1.5 mm in,
        # across the full width; outer ends on one clean line 0.5 mm past the
        # end, no scatter; 0.28 mm apart, not the column's 0.18
        cap = [p for p in pts if p[0] < 7]
        inner = [p for p in cap if abs(p[0] - 6.5) < 0.02]
        outer = sorted(y for x, y in cap if x < 5.0 - 1e-6)
        assert inner and min(y for _, y in inner) < 10.3 and max(y for _, y in inner) > 13.7
        assert len(outer) > 10
        assert max(x for x, _ in cap if x < 5.0 - 1e-6) < 4.55          # one straight edge
        gaps = [b - a for a, b in zip(outer, outer[1:]) if b - a > 0.05]
        assert statistics.median(gaps) == pytest.approx(0.28, abs=0.03)
        # the cap sews first: the column's own stitches come after it
        first_cap = next(k for k, p in enumerate(pts) if p[0] < 4.9)
        first_col = next(k for k, p in enumerate(pts) if 15 < p[0] < 25)
        assert first_cap < first_col

    def test_wide_column_is_split_without_a_straight_cut(self, tmp_path):
        """Ruky's 2nd review: over 10 mm a puff column is split, and the cuts
        move every row so the needle never perforates one line through the
        foam. Control: unsplit, no penetration lies inside the column."""
        body = _col("w", w=14)
        inside = lambda pts: [p for p in pts if 7 < p[0] < 33 and 11.5 < p[1] < 22.5  # noqa
                              and abs(p[1] - 17) > 0.1]
        ctrl, _ = _project(tmp_path, body, name="ctrl")
        assert inside(_pts(_plan(ctrl))) == []
        proj, _ = _project(tmp_path, body, name="w")
        out = _puff(proj, "--ids", "w", "--no-caps", "--no-stop")
        assert out["columns"][0]["split_mm"] < 7
        assert [f["check"] for f in out["findings"]] == ["split"]
        pts = _pts(_plan(proj))
        cuts = inside(pts)
        assert len(cuts) > 100
        # spread across the column, not on a few lines
        assert len({round(y * 2) for _, y in cuts}) >= 12
        longest = max(math.dist(a, b) for a, b in zip(pts, pts[1:])
                      if 7 < a[0] < 33 and 7 < b[0] < 33)
        assert longest < 7.5

    def test_bar_runs_into_the_stem_and_the_stem_covers_it(self, tmp_path):
        """Ruky's 2nd review: at a T-junction the joining column runs 0.8 mm
        into the other and sews first. Control: the same T with --keep-rungs
        is still extended (joins always are), so compare against the drawn
        geometry: before, t's stitches stop at y = 14."""
        body = (_col("p") + '<path id="t" d="M18,14 L18,24 M22,14 L22,24" fill="none" '
                'stroke="#1565c0" stroke-width="0.3" inkstitch:satin_column="True"/>')
        ctrl, _ = _project(tmp_path, body, name="ctrl")
        stem = lambda pts: [p for p in pts if 18.1 < p[0] < 21.9 and p[1] > 14.5]  # noqa
        before = _pts(_plan(ctrl))
        proj, _ = _project(tmp_path, body, name="t")
        _puff(proj, "--ids", "p,t", "--no-stop")
        pts = _pts(_plan(proj))
        # the stem's zigzag reaches 0.8 mm into the bar
        idx_stem = [k for k, p in enumerate(pts) if 18.1 < p[0] < 21.9 and p[1] > 14.5]
        lo, hi = idx_stem[0], idx_stem[-1]
        reach = min(p[1] for p in pts[lo:hi + 1] if 17.9 <= p[0] <= 22.1)
        assert reach == pytest.approx(13.2, abs=0.1)
        assert min(p[1] for p in stem(before) + [(0, 99)]) > 14.4
        # and the bar sews after the stem: its stitches across x 5-35 come last
        last = pts[-200:]
        assert all(9.4 < p[1] < 14.6 for p in last)

    def test_arch_stitches_turn_smoothly(self, tmp_path):
        """Ruky's review of PR 44: no seam at the crown of an arch. Measure the
        stitch angle against the radius along the arch; the control is the
        same arch with one rung skewed 15 degrees at the crown."""
        a, b = ARC
        f = lambda ln: "M " + " L ".join(f"{x:.4f},{y:.4f}" for x, y in ln)  # noqa: E731

        def rung(deg, tilt=0.0):
            t1, t2 = math.radians(deg), math.radians(deg + tilt)
            return [(30 - 11.8 * math.cos(t1), 40 - 11.8 * math.sin(t1)),
                    (30 - 17.2 * math.cos(t2), 40 - 17.2 * math.sin(t2))]
        d = " ".join([f(a), f(b), f(rung(30)), f(rung(90, 15)), f(rung(150))])
        body = (f'<path id="arch" d="{d}" fill="none" stroke="#1565c0" stroke-width="0.3" '
                f'inkstitch:satin_column="True"/>')

        def worst_turn(proj):
            pts = _pts(_plan(proj))
            ang = []
            for p, q in zip(pts, pts[1:]):
                rp, rq = math.dist(p, (30, 40)), math.dist(q, (30, 40))
                if not ({round(rp), round(rq)} == {12, 17}):
                    continue
                mx, my = (p[0] + q[0]) / 2, (p[1] + q[1]) / 2
                if my > 39:
                    continue
                radial = math.atan2(my - 40, mx - 30)
                along = math.atan2(q[1] - p[1], q[0] - p[0])
                dev = (along - radial + math.pi / 2) % math.pi - math.pi / 2
                ang.append((math.atan2(my - 40, mx - 30), math.degrees(dev)))
            ang.sort()
            # zigzag alternates direction: compare every other stitch
            return max(abs(ang[i + 2][1] - ang[i][1]) for i in range(len(ang) - 2))
        ctrl, _ = _project(tmp_path, body, name="ctrl")
        proj, _ = _project(tmp_path, body, name="puff")
        _puff(proj, "--ids", "arch", "--no-caps")
        assert worst_turn(ctrl) > 3 * worst_turn(proj)
        assert worst_turn(proj) < 3.0

    def test_stop_before_the_puff_reaches_the_machine_file(self, tmp_path):
        from cli_anything_inkstitch.engine_output import decode_machine_file

        def changes(name, *extra):
            proj, _ = _project(tmp_path, _col("flat", y=30, colour="#1565c0") + _col("p"),
                               name=name)
            _puff(proj, "--ids", "p", *extra)
            out = str(tmp_path / f"{name}.dst")
            r = _cli("export", "file", "--project", proj, "--format", "dst", "--out", out)
            assert r.exit_code == 0, r.output
            d = decode_machine_file(out)
            return d["color_changes"] + d["stops"]
        # one thread colour: only the stop can pause the machine (DST writes
        # a stop as a colour change)
        assert changes("stop") == changes("nostop", "--no-stop") + 1


class TestCompanions:
    def test_satin_router_travel_moves_with_the_puff(self, tmp_path):
        body = ('<g id="letter">' + _col("p") +
                '<path id="run" d="M6,12 L20,12" fill="none" stroke="#1565c0" '
                'stroke-width="0.3" inkstitch:path_type="satin-underpath"/></g>' +
                _col("flat", y=30, colour="#cc0000"))
        proj, svg = _project(tmp_path, body)
        out = _puff(proj, "--ids", "p")
        assert out["travel_with_puff"] == ["run"] and out["stop_after"] == "flat"
        order = [i for i in _ids(svg) if i in ("flat", "p", "run")]
        assert order == ["flat", "p", "run"]


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
def test_move_between_a_columns_two_caps_is_trimmed(tmp_path):
    """P9-3c: the two caps sit at opposite ends, so the move from the first
    to the second is the column's length; it was an untrimmed 18 mm jump on
    a 20 mm column. Measured on the engine's DST: the jump is now preceded by
    a trim (control: the measure reads the old file's jump as untrimmed)."""
    import math
    import pyembroidery as pe
    svg = tmp_path / "d.svg"
    svg.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace" '
        'width="40mm" height="40mm" viewBox="0 0 40 40"><metadata><inkstitch_svg_version>4'
        '</inkstitch_svg_version></metadata><path id="col" d="M 10,10 L 10,30 M 14,10 L 14,30" '
        'inkstitch:satin_column="True" style="fill:none;stroke:#e53935;stroke-width:0.3"/></svg>')
    proj = str(tmp_path / "p.json")
    run = lambda *a: CliRunner().invoke(root, ["--json", *a])  # noqa: E731
    assert run("document", "open", "--project", proj, "--svg", str(svg)).exit_code == 0
    assert run("tools", "puff", "--project", proj, "--ids", "col").exit_code == 0

    def long_moves(path):
        last, trimmed, jumping, out = None, False, False, []
        for x, y, c in pe.read(str(path)).stitches:
            c &= pe.COMMAND_MASK
            if c == pe.TRIM:
                trimmed = True
            elif c == pe.JUMP:
                jumping = True
            elif c == pe.STITCH:
                if last and jumping and math.dist(last, (x, y)) > 30:   # > 3 mm
                    out.append(trimmed)
                last, jumping, trimmed = (x, y), False, False
        return out

    r = run("export", "file", "--project", proj, "--format", "dst",
            "--out", str(tmp_path / "on.dst"), "--no-engine-check")
    assert r.exit_code == 0, r.output
    assert long_moves(tmp_path / "on.dst") == [True]
    # control: without the cap's trim the same move reads as untrimmed
    text = svg.read_text()
    assert text.count('trim_after="True"') == 1
    svg.write_text(text.replace(' inkstitch:trim_after="True"', ""))
    assert run("document", "open", "--project", proj, "--svg", str(svg), "--force").exit_code == 0
    r = run("export", "file", "--project", proj, "--format", "dst",
            "--out", str(tmp_path / "off.dst"), "--no-engine-check")
    assert r.exit_code == 0, r.output
    assert long_moves(tmp_path / "off.dst") == [False]
