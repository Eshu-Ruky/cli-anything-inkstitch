"""P7-5: `tools laydown` sews an open fill under the design first (pile fabrics)."""

from __future__ import annotations

import json

import pytest
from lxml import etree

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.embroidery import laydown as ld

from test_resize import _attrs, _cli, _points, _project

TWO = ('<path id="a" d="M10,10 H20 V40 H10 Z" fill="#c00" inkstitch:angle="0"/>'
       '<path id="b" d="M24,10 H34 V40 H24 Z" fill="#00c" inkstitch:angle="0"/>')


def _lay(proj, *a):
    r = _cli("tools", "laydown", "--project", proj, *a)
    assert r.exit_code == 0, r.output
    return json.loads(r.output)


def _ids(svg):
    return [e.get("id") for e in etree.parse(str(svg)).getroot().iter()
            if isinstance(e.tag, str) and e.get("id")]


def _geom(svg):
    from shapely.geometry import Polygon
    from cli_anything_inkstitch.artifact.design_model import split_subpaths
    from cli_anything_inkstitch.artifact.gate import flatten_path
    el = next(e for e in etree.parse(str(svg)).getroot().iter() if e.get("id") == "laydown")
    return [Polygon(flatten_path(s)) for s in split_subpaths(el.get("d"))]


class TestCommand:
    def test_sews_first_in_the_first_thread_and_covers_the_gap(self, tmp_path):
        proj, svg = _project(tmp_path, TWO)
        d = _lay(proj)
        assert _ids(svg)[:4] == ["laydown", "laydown_edge", "a", "b"]
        assert d["laydown"]["color"] == "#c00" and d["laydown"]["style"] == "open"
        assert d["laydown"]["color_source"] == "first thread"
        assert "#00c" in d["warnings"][0]          # the margin frames b in red
        (poly,) = _geom(svg)                         # one shape: the 4 mm gap is bridged
        x0, y0, x1, y1 = poly.bounds
        assert (x0, y0, x1, y1) == pytest.approx((8.5, 8.5, 35.5, 41.5), abs=0.05)
        from shapely.geometry import Point
        assert poly.contains(Point(22, 25))
        a = _attrs(svg, "laydown")
        assert a["row_spacing_mm"] == "1.5" and a["fill_underlay"].lower() == "false"

    def test_no_bridge_follows_each_shape(self, tmp_path):
        proj, svg = _project(tmp_path, TWO)
        d = _lay(proj, "--bridge-mm", "0")
        assert d["laydown"]["pieces"] == ["laydown", "laydown_edge",          # one path per piece
                                          "laydown_part1", "laydown_part1_edge"]

    def test_rerun_replaces_and_remove_and_dry_run(self, tmp_path):
        proj, svg = _project(tmp_path, TWO)
        before = svg.read_bytes()
        d = _lay(proj, "--dry-run")
        assert d["laydown"]["area_mm2"] > 800 and svg.read_bytes() == before
        _lay(proj)
        d = _lay(proj, "--style", "grid", "--spacing-mm", "2")
        assert d["removed"] == 2 and _ids(svg).count("laydown") == 1   # fill + its edge
        a = _attrs(svg, "laydown")
        assert a["fill_underlay"].lower() == "true" and a["fill_underlay_angle"] == "135"
        assert a["fill_underlay_row_spacing_mm"] == "2"
        d = _lay(proj, "--remove")
        assert d["removed"] == 2 and "laydown" not in _ids(svg)

    def test_fabric_presets(self, tmp_path):
        proj, svg = _project(tmp_path, TWO)
        r = _cli("document", "set-fabric", "towel", "--project", proj)
        assert "tools laydown" in json.loads(r.output)["next"]
        d = _lay(proj)
        assert (d["fabric"], d["laydown"]["style"], d["laydown"]["spacing_mm"]) == \
            ("towel", "grid", 1.5)
        assert ld.preset("twill") == ld.DEFAULT

    def test_running_stitch_has_a_footprint(self, tmp_path):
        body = '<path id="r" d="M10,30 L50,30" fill="none" stroke="#000" stroke-width="0.3"/>'
        proj, svg = _project(tmp_path, body)
        _lay(proj, "--margin-mm", "1", "--bridge-mm", "0")
        (poly,) = _geom(svg)
        assert poly.bounds[1] == pytest.approx(30 - 1.5, abs=0.05)   # 0.5 line + 1 margin

    def test_refuses_a_dense_fill(self, tmp_path):
        proj, _ = _project(tmp_path, TWO)
        assert _cli("tools", "laydown", "--project", proj, "--spacing-mm", "0.4").exit_code != 0


# ---- the engine sews it (CLAUDE.md rule 3) ----

def _in_gap(pts):
    # the 4 mm gap between the two shapes, away from their ends
    return [p for p in pts if 20.5 < p[0] < 23.5 and 15 < p[1] < 35]


def _gap_directions(pts):
    """Directions of stitches whose MIDPOINT is in the gap: filtering points first
    would pair stitches that are not consecutive (CLAUDE.md rule 4a)."""
    import math
    from collections import Counter
    c = Counter()
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        if 20.5 < mx < 23.5 and 15 < my < 35 and math.hypot(x1 - x0, y1 - y0) >= 1.0:
            c[round(math.degrees(math.atan2(y1 - y0, x1 - x0)) / 15) * 15 % 180] += 1
    return c


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
class TestEngine:
    def test_laydown_sews_first_past_the_art_and_in_the_gap(self, tmp_path):
        ctl, _ = _project(tmp_path, TWO, name="ctl")
        proj, _ = _project(tmp_path, TWO, name="ld")
        _lay(proj)
        c, p = _points(ctl), _points(proj)
        # control: nothing sews past the art (rows end on the outline) or in the gap
        assert min(x for x, _ in c) > 9.5 and len(_in_gap(c)) < 3
        assert min(x for x, _ in p) < 9.0                 # the 1.5 mm margin
        assert len(_in_gap(p)) > 10
        # it sews first: the first 20 points are all laydown (outside the art or at 45)
        first = p[:20]
        assert any(x < 10 or 20 < x < 24 or x > 34 or y < 10 or y > 40 for x, y in first)
        assert len(p) - len(c) < 400                      # light: a few hundred stitches

    def test_grid_crosses_open_does_not(self, tmp_path):
        op, _ = _project(tmp_path, TWO, name="open")
        _lay(op, "--style", "open")
        gr, _ = _project(tmp_path, TWO, name="grid")
        _lay(gr, "--style", "grid")
        o, g = _gap_directions(_points(op)), _gap_directions(_points(gr))
        # the engine's angle 45 runs at 135 in SVG's y-down frame (measured: open
        # 10 stitches at 135, 1 at 45; grid 10 and 11)
        assert o[135] > 5 and o[45] < 3
        assert g[135] > 5 and g[45] > 5


# ---- P7-9 gate findings ----

FAR = ('<path id="a" d="M5,10 H15 V20 H5 Z" fill="#c00" inkstitch:angle="0"/>'
       '<path id="b" d="M40,10 H50 V20 H40 Z" fill="#c00" inkstitch:angle="0"/>')


class TestGateFindings:
    def test_garment_colour_from_the_context(self, tmp_path):
        proj, svg = _project(tmp_path, TWO)
        r = _cli("document", "set-context", "--project", proj, "--set", "garment_color=#f0f0f0")
        assert r.exit_code == 0, r.output
        d = _lay(proj)
        assert d["laydown"]["color"] == "#f0f0f0" and "warnings" not in d
        assert d["laydown"]["color_source"] == "context garment_color"

    def test_separate_pieces_are_separate_paths_each_trimmed(self, tmp_path):
        proj, svg = _project(tmp_path, FAR)
        d = _lay(proj)
        ids = ["laydown", "laydown_edge", "laydown_part1", "laydown_part1_edge"]
        assert d["laydown"]["pieces"] == ids
        assert _ids(svg)[:6] == ids + ["a", "b"]
        # the fill ends at its edge's start (no trim); the edge trims before the next piece
        for i in ("laydown_edge", "laydown_part1_edge"):
            assert _attrs(svg, i)["trim_after"].lower() == "true"
        for i in ("laydown", "laydown_part1"):
            assert "trim_after" not in _attrs(svg, i)
        d = _lay(proj, "--remove")                      # both pieces and edges go
        assert d["removed"] == 4 and not any(i.startswith("laydown") for i in _ids(svg))
        d = _lay(proj, "--no-edge")                     # without edges each fill trims
        assert d["laydown"]["pieces"] == ["laydown", "laydown_part1"]
        for i in ("laydown", "laydown_part1"):
            assert _attrs(svg, i)["trim_after"].lower() == "true"

    def test_sequence_never_moves_the_laydown(self, tmp_path):
        # same colour as the art: --branch used to treat it as a cover and sew it last
        body = ''.join(f'<path id="p{i}" d="M{5 + 12 * i},10 h8 v8 h-8 Z" fill="#c00"/>'
                       for i in range(3))
        proj, svg = _project(tmp_path, body)
        _lay(proj)
        r = _cli("tools", "sequence", "--project", proj, "--branch")
        assert r.exit_code == 0, r.output
        assert _ids(svg)[0] == "laydown"

    def test_knockout_and_overlap_leave_it_alone(self, tmp_path):
        from cli_anything_inkstitch.embroidery import overlap as ov
        proj, svg = _project(tmp_path, TWO)
        _lay(proj)
        items = {i.id: i for i in ov.collect(etree.parse(str(svg)).getroot())}
        assert not items["laydown"].editable and "laydown" in items["laydown"].why_not


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
class TestGateFindingsEngine:
    def test_no_thread_across_bare_fabric_between_pieces(self, tmp_path):
        from cli_anything_inkstitch.engine_output import decode_machine_file

        def longest(proj, name):
            out = tmp_path / f"{name}.dst"
            r = _cli("export", "file", "--project", proj, "--format", "dst", "--out", str(out),
                     "--no-engine-check")
            assert r.exit_code == 0, r.output
            return decode_machine_file(str(out))["longest_thread_mm"]
        # control: the two pieces in ONE path, no trim (the first version)
        both = ('<path id="laydown" d="M3.5,8.5 H16.5 V21.5 H3.5 Z M38.5,8.5 H51.5 V21.5 H38.5 Z" '
                'fill="#c00" inkstitch:row_spacing_mm="1.5" inkstitch:angle="45" '
                'inkstitch:fill_underlay="false"/>')
        ctl, _ = _project(tmp_path, both + FAR, name="ctl")
        proj, _ = _project(tmp_path, FAR, name="fix")
        _lay(proj)
        assert longest(ctl, "ctl") > 20          # the jump between the pieces, untrimmed
        assert longest(proj, "fix") < 10


# ---- P7-9 review: one smooth outline per piece, with a running edge ----

ELL = ('<path id="a" d="M10,10 H16 V40 H10 Z" fill="#c00"/>'
       '<path id="b" d="M16,34 H40 V40 H16 Z" fill="#c00"/>')


class TestShape:
    def test_hull_is_convex_and_covers_follow(self, tmp_path):
        out = {}
        for shape in ("follow", "smooth", "hull"):
            proj, svg = _project(tmp_path, ELL, name=shape)
            d = _lay(proj, "--shape", shape, "--no-edge")
            assert d["laydown"]["shape"] == shape
            (poly,) = _geom(svg)
            out[shape] = poly
        assert out["hull"].area == pytest.approx(out["hull"].convex_hull.area, rel=0.01)
        assert out["follow"].area < out["hull"].area * 0.75     # the L's notch stays bare
        assert out["hull"].buffer(0.01).contains(out["follow"])
        assert out["follow"].area <= out["smooth"].area <= out["hull"].area + 0.01

    def test_default_is_the_contour(self, tmp_path):
        # second review: a hull bridges the negative space, which shows unless the
        # laydown thread matches the garment exactly
        proj, svg = _project(tmp_path, ELL)
        d = _lay(proj, "--no-edge")
        assert d["laydown"]["shape"] == "contour"
        (poly,) = _geom(svg)
        assert poly.area < poly.convex_hull.area * 0.75

    def test_edge_is_a_running_line_inside_the_piece(self, tmp_path):
        proj, svg = _project(tmp_path, ELL)
        _lay(proj)
        a = _attrs(svg, "laydown_edge")
        assert a["trim_after"].lower() == "true"
        root = etree.parse(str(svg)).getroot()
        e = next(x for x in root.iter() if x.get("id") == "laydown_edge")
        assert "fill:none" in e.get("style") and "stroke:" in e.get("style")
        from shapely.geometry import Polygon
        from cli_anything_inkstitch.artifact.gate import flatten_path
        (poly,) = _geom(svg)
        ring = Polygon(flatten_path(e.get("d")))
        assert poly.contains(ring) and poly.area - ring.area < poly.length * 0.35


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
class TestShapeEngine:
    def test_edge_sews_along_the_outline(self, tmp_path):
        from shapely.geometry import Point
        no, _ = _project(tmp_path, ELL, name="no")
        _lay(no, "--no-edge")
        ed, svg = _project(tmp_path, ELL, name="ed")
        _lay(ed)
        (poly,) = _geom(svg)
        edge = poly.exterior

        def near_edge(pts):   # needle points within 0.15 mm of 0.3 mm inside the outline
            return sum(1 for x, y in pts if abs(edge.distance(Point(x, y)) - 0.3) < 0.15)
        # the rows' ends touch the outline only every 1.5 mm; the edge adds a line
        # of points all the way round
        assert near_edge(_points(ed)) > near_edge(_points(no)) + 30
