"""P8-2: `applique convert` turns filled shapes into placement line, tack-down
and cover satin, with stops between, plus a cutting outline."""

from __future__ import annotations

import itertools
import json
import math

import pytest
from lxml import etree
from shapely.geometry import LineString, Point, Polygon
from test_resize import _attrs, _cli, _project

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.embroidery import applique as ap

SQ = '<path id="sq" d="M10,10 H40 V40 H10 Z" fill="#c00"/>'
STAR_PTS = [(30, 5), (33, 15), (44, 15), (35, 21), (38, 30), (30, 24), (22, 30), (25, 21),
            (16, 15), (27, 15)]
STAR = '<path id="star" d="M' + " L".join(f"{x},{y}" for x, y in STAR_PTS) + ' Z" fill="#2a2"/>'
DONUT = ('<path id="donut" d="M10,10 H40 V40 H10 Z M20,20 V30 H30 V20 Z" fill="#26c" '
         'fill-rule="evenodd"/>')
TWO = SQ + '<path id="tri" d="M45,40 L55,10 L58,40 Z" fill="#00c"/>'


def _conv(proj, *a, ok=True):
    r = _cli("applique", "convert", "--project", proj, *a)
    if ok:
        assert r.exit_code == 0, r.output
        return json.loads(r.output)
    return r


def _root(svg):
    return etree.parse(str(svg)).getroot()


def _el(svg, i):
    return next(e for e in _root(svg).iter() if e.get("id") == i)


def _ids(svg):
    return [e.get("id") for e in _root(svg).iter() if isinstance(e.tag, str) and e.get("id")]


def _rails_rungs(d):
    from cli_anything_inkstitch.artifact.design_model import split_subpaths
    from cli_anything_inkstitch.artifact.gate import flatten_path
    subs = [LineString(flatten_path(s)) for s in split_subpaths(d)]
    return subs[:2], subs[2:]


# ---- geometry ---------------------------------------------------------------------------------

class TestRingSatin:
    @pytest.mark.parametrize("pts", [[(10, 10), (40, 10), (40, 40), (10, 40)], STAR_PTS])
    def test_engine_reading_of_rails_and_rungs(self, pts):
        """What SatinColumn.rail_indices / flattened_sections need: the two rails
        cross every rung, every rung crosses exactly the two rails (once each,
        no other rung), and rungs cut both rails in the same order."""
        loop = ap.loops(Polygon(pts), 1.0)[0]
        outer, inner, rungs = ap.ring_satin(loop, 3.4, 1.0)
        O, I = LineString(outer), LineString(inner)
        assert outer[0] == outer[-1] and inner[0] == inner[-1]        # closed, no Z
        assert len(rungs) >= 3
        Rs = [LineString(r) for r in rungs]
        for k, r in enumerate(Rs):
            assert r.intersection(O).geom_type == "Point"
            assert r.intersection(I).geom_type == "Point"
            assert not any(r.intersects(q) for j, q in enumerate(Rs) if j != k)
        po = [O.project(r.intersection(O)) for r in Rs]
        pi = [I.project(r.intersection(I)) for r in Rs]
        assert po == sorted(po) and pi == sorted(pi)

    def test_centred_on_the_outline(self):
        loop = ap.loops(Polygon([(10, 10), (40, 10), (40, 40), (10, 40)]), 1.0)[0]
        outer, inner, _ = ap.ring_satin(loop, 3.4, 1.0)
        C = LineString(loop + [loop[0]])
        for rail in (outer, inner):
            ds = [C.distance(Point(p)) for p in rail]
            assert min(ds) == pytest.approx(1.7, abs=0.01)
        assert Polygon(outer).area > Polygon(loop).area > Polygon(inner).area

    def test_a_rung_at_every_star_corner(self):
        # without one at each tip and notch the engine pairs the rails in
        # proportion and the stitches cut across the corners (seen in review)
        loop = ap.loops(Polygon(STAR_PTS), 1.0)[0]
        _o, _i, rungs = ap.ring_satin(loop, 3.4, 1.0)
        for x, y in STAR_PTS:
            assert min(LineString(r).distance(Point(x, y)) for r in rungs) < 0.05, (x, y)

    def test_too_narrow(self):
        # a 2 mm strip can't take a 3.4 mm cover centred on its edge
        loop = ap.loops(Polygon([(0, 0), (30, 0), (30, 2), (0, 2)]), 1.0)[0]
        assert ap.ring_satin(loop, 3.4, 1.0) is None


# ---- command ----------------------------------------------------------------------------------

class TestConvert:
    def test_sequence_stops_and_hidden_fabric(self, tmp_path):
        proj, svg = _project(tmp_path, TWO)
        d = _conv(proj, "--ids", "sq,tri")
        g = "applique_sq_tri"
        assert d["group"] == g and d["stops"] == 2 and d["outlines"] == 2
        assert _ids(svg) == [g, f"{g}_place1", f"{g}_place2", f"{g}_tack1", f"{g}_tack2",
                             f"{g}_cover1", f"{g}_cover2", "sq", "tri"]
        # only the last placement line and the last tack-down stop; the others trim
        assert _attrs(svg, f"{g}_place1")["trim_after"].lower() == "true"
        assert "stop_after" not in _attrs(svg, f"{g}_place1")
        assert _attrs(svg, f"{g}_place2")["stop_after"].lower() == "true"
        assert _attrs(svg, f"{g}_tack1")["trim_after"].lower() == "true"
        assert _attrs(svg, f"{g}_tack2")["stop_after"].lower() == "true"
        t = _attrs(svg, f"{g}_tack2")
        assert t["stroke_method"] == "zigzag_stitch" and t["zigzag_spacing_mm"] == "1"
        c = _attrs(svg, f"{g}_cover1")
        assert c["satin_column"].lower() == "true" and c["zigzag_spacing_mm"] == "0.3"
        assert "stop_after" not in c
        for i in ("sq", "tri"):
            assert "display:none" in _el(svg, i).get("style")
        # placement and tack-down in one thread; covers keep their own
        assert "#c00" in _el(svg, f"{g}_tack2").get("style")
        assert "#00c" in _el(svg, f"{g}_cover2").get("style")

    def test_each_and_rerun_and_remove(self, tmp_path):
        proj, svg = _project(tmp_path, TWO)
        _conv(proj, "--ids", "sq,tri")
        d = _conv(proj, "--ids", "sq,tri", "--sequence", "each")
        assert d["replaced_previous"] and d["stops"] == 4
        assert sum(1 for i in _ids(svg) if i.startswith("applique_") and "_" not in i[9:]) <= 1
        stops = [i for i in _ids(svg) if (_attrs(svg, i).get("stop_after") or "").lower() == "true"]
        assert len(stops) == 4
        r = _cli("applique", "remove", "--project", proj)
        assert json.loads(r.output)["restored"] == ["sq", "tri"]
        assert _ids(svg) == ["sq", "tri"]
        assert "display" not in (_el(svg, "sq").get("style") or "")

    def test_holes_get_their_own_outline(self, tmp_path):
        proj, _svg = _project(tmp_path, DONUT)
        d = _conv(proj, "--ids", "donut")
        assert d["outlines"] == 2

    def test_too_narrow_is_refused(self, tmp_path):
        proj, _svg = _project(tmp_path, '<path id="s" d="M5,5 H40 V7 H5 Z" fill="#000"/>')
        r = _conv(proj, "--ids", "s", ok=False)
        assert r.exit_code != 0 and "cover-width-mm" in r.output
        _conv(proj, "--ids", "s", "--cover-width-mm", "1.6", "--tackdown-width-mm", "0.8")

    def test_tackdown_width_is_physical_in_any_document_unit(self, tmp_path):
        # EmbroideryElement.stroke_width multiplies by the viewBox scale: in a
        # mm document 1.5 mm is 1.5 user units, in a px one 5.67
        mm, svg_mm = _project(tmp_path, SQ, name="mm")
        _conv(mm, "--ids", "sq")
        w = float(_el(svg_mm, "applique_sq_tack1").get("style").split("stroke-width:")[1])
        assert w == pytest.approx(1.5, abs=0.01)
        px, svg_px = _project_px(tmp_path)
        _conv(px, "--ids", "sq")
        w = float(_el(svg_px, "applique_sq_tack1").get("style").split("stroke-width:")[1])
        assert w == pytest.approx(1.5 * 96 / 25.4, abs=0.01)

    def test_cut_file(self, tmp_path):
        proj, _svg = _project(tmp_path, TWO)
        out = tmp_path / "cut.svg"
        d = _conv(proj, "--ids", "sq,tri", "--cut-file", str(out))
        assert d["cut_file"]["pieces"] == 2
        r = etree.parse(str(out)).getroot()
        assert r.get("width").endswith("mm")
        from cli_anything_inkstitch.artifact.gate import flatten_path
        sq = next(e for e in r.iter() if e.get("id") == "cut_1")
        p = Polygon(flatten_path(sq.get("d")))
        assert p.area == pytest.approx(900, rel=0.01)                  # 30 x 30 mm
        _conv(proj, "--ids", "sq,tri", "--cut-file", str(out), "--mirror-cut")
        r = etree.parse(str(out)).getroot()
        tri = next(e for e in r.iter() if e.get("id") == "cut_2")
        xs = [x for x, _ in flatten_path(tri.get("d"))]
        assert max(xs) < 30                                            # was on the right

    def test_sequence_keeps_the_applique_order(self, tmp_path):
        proj, svg = _project(tmp_path, TWO.replace("#00c", "#c00"))
        _conv(proj, "--ids", "sq,tri")
        before = _ids(svg)
        r = _cli("tools", "sequence", "--project", proj, "--cap", "--branch")
        assert r.exit_code == 0, r.output
        assert _ids(svg) == before


def _project_px(tmp_path):
    from test_resize import NS, V4
    svg = tmp_path / "px.svg"
    svg.write_text(f'<svg {NS} width="60mm" height="60mm" viewBox="0 0 226.77 226.77">{V4}'
                   '<path id="sq" d="M37.8,37.8 H151.2 V151.2 H37.8 Z" fill="#c00"/></svg>')
    proj = str(tmp_path / "px.json")
    r = _cli("document", "open", "--project", proj, "--svg", str(svg))
    assert r.exit_code == 0, r.output
    return proj, svg


# ---- engine -----------------------------------------------------------------------------------

def _parts(proj, tmp_path, name):
    """The exported plan cut at each stop / colour change: [(ends_with, [points mm])]."""
    import pyembroidery as pe
    out = tmp_path / f"{name}.pes"
    r = _cli("export", "file", "--project", proj, "--format", "pes", "--out", str(out),
             "--no-engine-check")
    assert r.exit_code == 0, r.output
    parts, cur = [], []
    for x, y, c in pe.read(str(out)).stitches:
        c &= pe.COMMAND_MASK
        if c in (pe.STOP, pe.COLOR_CHANGE):
            parts.append(("stop" if c == pe.STOP else "color", cur))
            cur = []
        elif c == pe.STITCH:
            cur.append((x / 10, y / 10))
    parts.append(("end", cur))
    return [p for p in parts if p[1]]


def _aligned(parts, outline):
    """Shift the plan (machine files are centred) onto the SVG, using the
    placement line, which the engine sews on the outline."""
    pts = parts[0][1]
    bx = [p[0] for p in pts]
    by = [p[1] for p in pts]
    ox0, oy0, ox1, oy1 = outline.bounds
    dx = (ox0 + ox1) / 2 - (min(bx) + max(bx)) / 2
    dy = (oy0 + oy1) / 2 - (min(by) + max(by)) / 2
    return [(k, [(x + dx, y + dy) for x, y in p]) for k, p in parts]


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
class TestEngine:
    def test_stops_where_written_and_not_otherwise(self, tmp_path):
        """Differential: the engine stops after the placement and the tack-down
        because of stop_after (control: the same document with it removed
        sews the three steps without a stop)."""
        proj, _svg = _project(tmp_path, SQ)
        _conv(proj, "--ids", "sq")
        assert [k for k, _ in _parts(proj, tmp_path, "a")] == ["stop", "stop", "end"]
        ctl, svg2 = _project(tmp_path, SQ, name="ctl")
        _conv(ctl, "--ids", "sq")
        import re
        txt = re.sub(r'inkstitch:stop_after="\w+"', "", svg2.read_text())
        svg2.write_text(txt)
        _cli("document", "open", "--project", ctl, "--svg", str(svg2))
        assert [k for k, _ in _parts(ctl, tmp_path, "b")] == ["end"]

    def test_each_step_sews_where_it_should(self, tmp_path):
        proj, _ = _project(tmp_path, SQ)
        _conv(proj, "--ids", "sq")
        outline = LineString([(10, 10), (40, 10), (40, 40), (10, 40), (10, 10)])
        (_, place), (_, tack), (_, cover) = _aligned(_parts(proj, tmp_path, "p"), outline)

        def dist(pts):
            return sorted(outline.distance(Point(p)) for p in pts)
        # control: the placement line is ON the outline (also proves the alignment)
        assert dist(place)[-1] < 0.15
        # tack-down zigzag: points 0.75 mm either side (1.5 mm wide)
        t = dist(tack)
        assert t[len(t) // 2] == pytest.approx(0.75, abs=0.15) and t[-1] < 1.0
        # cover: 1.7 mm either side, plus 0.3 mm pull compensation split over
        # both sides, on both sides of the edge (it hides the raw fabric edge)
        c = [p for p in cover]
        far = [outline.distance(Point(p)) for p in c]
        assert max(far) < 1.7 + 0.3 + 0.2
        sq = Polygon(outline)
        inside = sum(1 for p in c if sq.contains(Point(p)))
        assert 0.3 < inside / len(c) < 0.7
        # and its stitches go ACROSS the edge, not along it: a satin of a
        # 3.4 mm column, the median stitch is about the column width
        segs = sorted(math.dist(a, b) for a, b in itertools.pairwise(c))
        assert 3.0 < segs[len(segs) // 2] < 4.5

    def test_run_tackdown_differs(self, tmp_path):
        """Differential on --tackdown: a run lies on the outline, the zigzag
        does not."""
        proj, _ = _project(tmp_path, SQ, name="run")
        _conv(proj, "--ids", "sq", "--tackdown", "run")
        outline = LineString([(10, 10), (40, 10), (40, 40), (10, 40), (10, 10)])
        parts = _aligned(_parts(proj, tmp_path, "r"), outline)
        assert max(outline.distance(Point(p)) for p in parts[1][1]) < 0.15
