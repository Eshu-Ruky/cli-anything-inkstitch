"""G-1 to G-6: raised puff previews, trapunto, ripple fills, French knots, fixed
hoop positions and cutwork. The engine tests are differential (CLAUDE.md rule 3):
each setting must change the plan against a control that lacks it."""

from __future__ import annotations

import csv
import io
import itertools
import json
import math
import random
import shutil

import pytest
from click.testing import CliRunner
from lxml import etree
from PIL import Image, ImageDraw
from shapely.geometry import LineString, Point, Polygon, box

from cli_anything_inkstitch.binary import discover, run_extension_full
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.commands import cutwork as cw
from cli_anything_inkstitch.commands import open_fills as of
from cli_anything_inkstitch.embroidery import knots as K
from cli_anything_inkstitch.embroidery import multihoop as mh
from cli_anything_inkstitch.embroidery import puff_relief as pr

NS = 'xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"'
INK = "{http://inkstitch.org/namespace}"
V4 = '<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'
U_SHAPE = "M5,5 H45 V45 H32 V20 H18 V45 H5 Z"

needs_engine = pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
needs_inkscape = pytest.mark.skipif(discover() is None or shutil.which("inkscape") is None,
                                    reason="needs Ink/Stitch and Inkscape")


def _cli(*a, ok=True):
    r = CliRunner().invoke(root, ["--json", *a])
    if not ok:
        assert r.exit_code != 0, r.output
        return r.output
    assert r.exit_code == 0, r.output
    return json.loads(r.output)


def _project(tmp_path, body, w=60, h=60):
    svg = tmp_path / "d.svg"
    svg.write_text(f'<svg {NS} width="{w}mm" height="{h}mm" viewBox="0 0 {w} {h}">{V4}{body}</svg>',
                   encoding="utf-8")
    proj = str(tmp_path / "d.json")
    _cli("document", "open", "--project", proj, "--svg", str(svg))
    return proj, svg


def _elem(svg, i):
    return next((e for e in etree.parse(str(svg)).getroot().iter() if e.get("id") == i), None)


def _sewn(svg, shift=(0.0, 0.0)):
    """Lines of needle points in mm (moved by `shift`), split where the plan jumps."""
    out, err = run_extension_full(discover(), "output", str(svg), args={"format": "csv"},
                                  capture_stdout=True)
    lines, line = [], []
    for r in csv.reader(io.StringIO((out or b"").decode())):
        if not r or r[0] != "*":
            continue
        if r[2] == "STITCH":
            line.append((float(r[3]) / 10 + shift[0], float(r[4]) / 10 + shift[1]))
        elif line:
            lines.append(line)
            line = []
    return lines + ([line] if line else [])


def _trims(svg):
    out, _err = run_extension_full(discover(), "output", str(svg), args={"format": "csv"},
                                   capture_stdout=True)
    return sum(1 for r in csv.reader(io.StringIO(out.decode())) if r and r[0] == "*" and r[2] == "TRIM")


# ---- G-1 raised look -------------------------------------------------------------

class TestRaisedLook:
    def _scene(self, mode="RGB", back=(200, 200, 200)):
        img = Image.new(mode, (120, 80), back)
        mask = Image.new("L", (120, 80), 0)
        ImageDraw.Draw(img).rectangle([30, 20, 80, 60], fill=(30, 60, 160) + ((255,) if mode == "RGBA" else ()))
        ImageDraw.Draw(mask).rectangle([30, 20, 80, 60], fill=255)
        return img, mask

    def test_light_top_left_shade_bottom_right_shadow_outside(self):
        img, mask = self._scene()
        out, pad = pr.add_relief(img, mask, 10, fabric="#c8c8c8")
        assert out.size == (120 + 2 * pad, 80 + 2 * pad)

        def at(x, y):
            return sum(out.getpixel((x + pad, y + pad)))
        assert at(31, 40) > at(55, 40) > at(79, 40)             # lit edge, middle, shaded edge
        assert at(85, 45) < 0.9 * 600                           # shadow right of the shape
        assert at(22, 40) == 600                                # and none on the lit side
        assert out.getpixel((0, 0)) == (200, 200, 200)          # the margin is fabric

    def test_a_design_on_transparent_gets_a_translucent_shadow(self):
        img, mask = self._scene("RGBA", (0, 0, 0, 0))
        out, pad = pr.add_relief(img, mask, 10)
        r, g, b, a = out.getpixel((85 + pad, 45 + pad))
        assert (r, g, b) == (0, 0, 0) and 30 < a < 200
        assert out.getpixel((22 + pad, 40 + pad))[3] == 0

    def test_mask_paints_only_what_is_sewn_and_reads_the_cascade(self):
        svg = (f'<svg {NS}><style>.b{{stroke:#123456}}</style>'
               '<path id="p" class="b" fill="none" d="M0,0 L5,5"/>'
               '<g fill="#ff0000"><path id="f" d="M0,0 L5,5 L0,5 Z"/></g></svg>').encode()
        out, found = pr.paint_mask(svg, ["p", "gone"])
        by = {e.get("id"): e.get("style") for e in etree.fromstring(out).iter() if e.get("id")}
        assert found == ["p"]
        assert by["p"] == "stroke:#FFFFFF !important"
        assert by["f"] == "fill:#000000 !important"

    def test_mask_of_another_size_is_refused(self):
        buf = io.BytesIO()
        Image.new("RGB", (10, 10)).save(buf, "PNG")
        assert pr.mask_from_render(buf.getvalue(), (11, 10)) is None

    BODY = ('<path id="p1" d="M8,6 L8,24 M13,6 L13,24" fill="none" stroke="#1565c0" '
            'stroke-width="0.3" inkstitch:satin_column="True"/>'
            '<path id="flat" d="M20,8 L40,8 M20,13 L40,13" fill="none" stroke="#1565c0" '
            'stroke-width="0.3" inkstitch:satin_column="True"/>')

    @needs_inkscape
    def test_previews(self, tmp_path):
        proj, _svg = _project(tmp_path, self.BODY)
        out = str(tmp_path / "o.png")
        r = _cli("preview", "realistic", "--project", proj, "--out", out, "--raised")
        assert r["raised"] is False and "no 3D puff" in r["warning"]
        _cli("tools", "puff", "--project", proj, "--ids", "p1")
        plain = _cli("preview", "realistic", "--project", proj, "--out", out, "--dpi", "200")
        assert "raised" not in plain                # the default picture is unchanged
        before = Image.open(out).convert("RGB")
        shaded = _cli("preview", "realistic", "--project", proj, "--out", out, "--dpi", "200",
                      "--raised")
        assert shaded["raised"] is True and shaded["design_mm"] == plain["design_mm"]
        pad = shaded["margin_px"]
        after = Image.open(out).convert("RGB").crop(
            (pad, pad, pad + before.width, pad + before.height))
        diff = [[sum(abs(a - b) for a, b in zip(after.getpixel((x, y)), before.getpixel((x, y))))
                 for x in range(0, before.width, 3)] for y in range(0, before.height, 3)]
        split = len(diff[0]) * 13 // 35              # puff ends left of here, flat satin is right
        assert max(max(row[:split]) for row in diff) > 60
        assert max(max(row[split:]) for row in diff) == 0
        cap = _cli("preview", "cap-mockup", "--project", proj, "--out", out, "--px-per-mm", "1")
        flat = _cli("preview", "cap-mockup", "--project", proj, "--out", out, "--px-per-mm", "1",
                    "--flat")
        assert (cap["raised"], flat["raised"]) == (True, False)
        assert cap["design_mm"] == flat["design_mm"]
        assert cap["bottom_above_seam_mm"] == flat["bottom_above_seam_mm"]


# ---- G-2 trapunto ----------------------------------------------------------------

class TestTrapunto:
    BODY = f'<path id="u" d="{U_SHAPE}" fill="#1565c0" inkstitch:row_spacing_mm="2" inkstitch:angle="0"/>'

    def test_sets_and_clears_the_engine_settings(self, tmp_path):
        proj, svg = _project(tmp_path, self.BODY + '<path id="s" d="M1,1 L9,9" stroke="#000" fill="none"/>')
        r = _cli("tools", "trapunto", "--project", proj, "--ids", "u,s,nope")
        assert [s["id"] for s in r["skipped"]] == ["s", "nope"]
        assert "warning" not in r["elements"][0]
        e = _elem(svg, "u")
        assert e.get(INK + "underpath") == e.get(INK + "fill_underlay") == "False"
        _cli("tools", "trapunto", "--project", proj, "--ids", "u", "--off")
        e = _elem(svg, "u")
        assert e.get(INK + "underpath") is None and e.get(INK + "fill_underlay") is None
        r = _cli("tools", "trapunto", "--project", proj, "--ids", "u", "--row-spacing-mm", "0.3",
                 "--dry-run")
        assert "cover the fabric" in r["elements"][0]["warning"]
        assert _elem(svg, "u").get(INK + "underpath") is None

    def test_says_when_pull_compensation_makes_it_slow(self, tmp_path):
        slow = self.BODY.replace("<path ", '<path inkstitch:pull_compensation_mm="0.2 0" ')
        proj, _svg = _project(tmp_path, slow + slow.replace("0.2 0", "0").replace('id="u"', 'id="v"'))
        rows = _cli("tools", "trapunto", "--project", proj, "--ids", "u,v", "--dry-run")["elements"]
        assert ["note" in r for r in rows] == [True, False]

    @needs_engine
    def test_travel_leaves_the_inside_of_the_fill(self, tmp_path):
        """Thread inside the fill that is not a row: plenty as the engine sews an
        open fill by default (the control), none with trapunto."""
        inside = Polygon([(5, 5), (45, 5), (45, 45), (32, 45), (32, 20), (18, 20), (18, 45),
                          (5, 45)]).buffer(-0.6)

        def travel(svg):
            return sum(LineString(s).intersection(inside).length
                       for ln in _sewn(svg, (25, 25)) for s in zip(ln, ln[1:])
                       if abs(s[0][1] - s[1][1]) > 0.05 and s[0] != s[1])
        proj, svg = _project(tmp_path, self.BODY.replace("/>", ' inkstitch:fill_underlay="False"/>'))
        assert travel(svg) > 20
        _cli("tools", "trapunto", "--project", proj, "--ids", "u")
        assert travel(svg) < 0.5


# ---- G-3 ripple fill ---------------------------------------------------------------

class TestRippleFill:
    def test_center(self):
        assert of.parse_center(None) is None
        assert of.parse_center("30%, 70%") == ("pct", 30, 70)
        assert of.parse_center("12,40.5") == ("mm", 12, 40.5)
        for bad in ("30%,70", "1", "a,b", "nan,2"):
            with pytest.raises(Exception, match="--center"):
                of.parse_center(bad)

    def test_sees_whole(self):
        sq = Polygon([(0, 0), (10, 0), (10, 10), (0, 10)])
        assert of.sees_whole(sq, 5, 5) and of.sees_whole(sq, 1, 9)
        assert not of.sees_whole(sq, 11, 5)
        assert not of.sees_whole(Polygon([(0, 0), (10, 0), (10, 10), (8, 10), (8, 2), (2, 2),
                                          (2, 10), (0, 10)]), 5, 1.5)
        assert of.sees_whole(Point(0, 0).buffer(5), 1, 1)
        assert not of.sees_whole(sq.difference(box(4, 4, 6, 6)), 2, 2)

    def test_group_redo_and_undo(self, tmp_path):
        proj, svg = _project(tmp_path, '<path id="a" d="M5,5 H45 V45 H5 Z" fill="#1565c0"/>')
        before = etree.tostring(_elem(svg, "a"))
        _cli("tools", "ripple-fill", "--project", proj, "--ids", "a", "--center", "25%,50%")
        assert _elem(svg, "a") is None
        r = _cli("tools", "ripple-fill", "--project", proj, "--ids", "a_ripple", "--spacing-mm", "4")
        assert r["elements"][0]["group"] == "a_ripple"
        # the redo keeps the centre it was given
        assert json.loads(_elem(svg, "a_ripple").get("data-cli-source"))["center"] == ["pct", 25, 50]
        assert len(_elem(svg, "a_ripple").findall("{*}path")) == 1
        for _ in range(2):
            _cli("session", "undo", "--project", proj)
        assert etree.tostring(_elem(svg, "a")) == before

    @needs_engine
    def test_the_centre_moves_the_rings(self, tmp_path):
        """The last stitches of the spiral are where --center says; without the
        target command the engine takes the middle (Stroke.get_ripple_target)."""
        ends = []
        for i, c in enumerate(("50%,50%", "20%,30%")):
            (tmp_path / str(i)).mkdir()
            proj, svg = _project(tmp_path / str(i), '<path id="a" d="M5,5 H45 V45 H5 Z" fill="#1565c0"/>')
            _cli("tools", "ripple-fill", "--project", proj, "--ids", "a", "--center", c)
            ends.append(_sewn(svg, (25, 25))[-1][-1])
        assert math.dist(ends[0], (25, 25)) < 3
        assert math.dist(ends[1], (13, 17)) < 3

    @needs_engine
    def test_rings_stay_out_of_holes_and_gaps(self, tmp_path):
        shape = Polygon([(5, 5), (45, 5), (45, 45), (5, 45)], [[(20, 20), (20, 32), (34, 32), (34, 20)]])
        proj, svg = _project(tmp_path, '<path id="a" d="M5,5 H45 V45 H5 Z M20,20 V32 H34 V20 Z" fill="#1565c0"/>')
        _cli("tools", "ripple-fill", "--project", proj, "--ids", "a", "--center", "25%,25%")

        def outside(svg):
            # 0.8: the csv is centred on the stitches, not on the shape
            return sum(LineString(ln).difference(shape.buffer(0.8)).length
                       for ln in _sewn(svg, (25, 25)) if len(ln) > 1)
        assert outside(svg) < 1.5
        # control: without the clip the same rings run over the hole
        tree = etree.parse(str(svg))
        for e in tree.getroot().iter():
            e.attrib.pop("clip-path", None)
        tree.write(str(svg))
        assert outside(svg) > 20


# ---- G-4 French knots ----------------------------------------------------------------

class TestKnots:
    @pytest.mark.parametrize("size", [1.5, 2.5, 6.0])
    def test_a_knot_is_a_ring_round_a_dimple(self, size):
        pts = K.knot_points(0, 0, size)
        assert pts[0] == pts[-1] == (0, 0)
        ring = pts[1:-1]
        assert max(math.hypot(*p) for p in ring) == pytest.approx(size / 2)
        base = {(round(x, 6), round(y, 6)) for x, y in ring if math.hypot(x, y) > size / 2 - 1e-6}
        gap = min(math.dist(a, b) for a, b in itertools.combinations(base, 2))
        assert 0.35 < gap <= 0.9
        # the chords leave the middle open
        n = len(ring) // 2
        assert 0.25 * size / 2 < LineString(ring[:n]).distance(Point(0, 0)) < 0.55 * size / 2

    def test_along(self):
        assert K.along([(0, 0), (20, 0)], 5) == [(0, 0), (5, 0), (10, 0), (15, 0), (20, 0)]
        ring = [(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]
        pts = K.along(ring, 5, closed=True)
        assert len(pts) == 8 and len(set(pts)) == 8

    def test_scatter_keeps_inside_and_apart_and_repeats(self):
        shape = Point(0, 0).buffer(15).difference(Point(0, 0).buffer(5))
        c = K.scatter([shape], 2.5, 4, "seed")
        assert c == K.scatter([shape], 2.5, 4, "seed") != K.scatter([shape], 2.5, 4, "other")
        assert len(c) > 18
        assert all(shape.buffer(1e-6).contains(Point(p).buffer(1.25)) for p in c)
        assert min(math.dist(a, b) for a, b in itertools.combinations(c, 2)) >= 4

    @needs_engine
    def test_the_engine_sews_every_knot_and_trims_between(self, tmp_path):
        proj, svg = _project(tmp_path, '<path id="l" d="M5,5 L25,5" fill="none" stroke="#c62828"/>')
        r = _cli("knots", "run", "--project", proj, "--ids", "l", "--spacing-mm", "5")
        assert r["elements"][0]["knots"] == 5
        lines = _sewn(svg)
        assert len(lines) == 5
        assert all(len(ln) >= 25 for ln in lines)
        assert _trims(svg) == 4
        _cli("knots", "run", "--project", proj, "--ids", "l_knots", "--no-trims")
        assert len(_sewn(svg)) == 5 and _trims(svg) == 0

    def test_place_and_refusals(self, tmp_path):
        proj, svg = _project(tmp_path, '<path id="t" d="M5,5 L6,5 L6,6 Z" fill="#c62828"/>')
        r = _cli("knots", "place", "--project", proj, "--at", "10,20", "--at", "30,20")
        assert r["elements"][0]["knots"] == 2
        assert _elem(svg, "knots_1").get("d").startswith("M 10.0000,20.0000")
        r = _cli("knots", "fill", "--project", proj, "--ids", "t")
        assert "no room" in r["skipped"][0]["reason"] and _elem(svg, "t") is not None
        assert "--spacing-mm" in _cli("knots", "run", "--project", proj, "--ids", "t",
                                      "--spacing-mm", "2", ok=False)


# ---- G-5 fixed hoop positions -----------------------------------------------------------

class TestPositions:
    def test_offsets_and_pick(self):
        assert mh.even_offsets(172, 100, 3) == [-36, 0, 36]
        assert mh.even_offsets(100, 100, 3) == [0]
        offs = [-36, 0, 36]
        assert mh.pick_positions(offs, 100, 90, 5) == [1]           # the middle one alone
        assert mh.pick_positions(offs, 100, 160, 5) == [0, 2]
        assert mh.pick_positions(offs, 100, 160, 30) == [0, 1, 2]   # ends overlap too little
        assert mh.pick_positions(offs, 100, 180, 5) == []

    BODY = ('<path id="bar" d="M20,10 H50 V170 H20 Z" fill="#1565c0"/>'
            '<path id="top" d="M60,12 H90 V50 H60 Z" fill="#c62828"/>')

    def _run(self, tmp_path, *a, ok=True):
        proj, _svg = _project(tmp_path, self.BODY, 110, 180)
        return _cli("multihoop", "positions", "--project", proj, "--hoop-size", "100x172",
                    "--field", "100x100", *a, ok=ok)

    def test_files_per_position_no_marks(self, tmp_path):
        r = self._run(tmp_path, "--out-dir", str(tmp_path / "o"))
        assert r["positions_used"] == ["a", "c"] and r["marks"] == []
        assert [h["move_mm"] for h in r["hoops"]] == [[0, 0], [0, 72]]
        assert sorted(p.name for p in (tmp_path / "o").iterdir()) == [
            "hoops.json", "position_a.svg", "position_c.svg"]
        assert "hoop_align" not in (tmp_path / "o" / "position_a.svg").read_text()

    def test_given_offsets_and_refusals(self, tmp_path):
        r = self._run(tmp_path, "--offsets", "35,-35,0", "--dry-run")
        assert r["position_offsets_mm"] == {"a": -35, "b": 0, "c": 35}
        assert "past the 172 mm hoop" in self._run(tmp_path, "--offsets", "-60,0,60", "--dry-run", ok=False)
        proj, _svg = _project(tmp_path, '<path id="b" d="M0,0 H150 V170 H0 Z" fill="#1565c0"/>', 160, 180)
        assert "positions reach" in _cli("multihoop", "positions", "--project", proj, "--hoop-size",
                                         "100x172", "--field", "100x100", "--dry-run", ok=False)

    @needs_engine
    def test_machine_files_line_up(self, tmp_path):
        """Each file is written round its position's centre; put back by move_mm the
        two together are the whole design. PES drops the origin and says so."""
        r = self._run(tmp_path, "--out-dir", str(tmp_path / "o"), "--format", "dst",
                      "--format", "pes")
        ys = []
        for h in r["hoops"]:
            dst, pes = h["files"]
            assert dst["fits_field"] and dst["origin_kept"]
            assert pes["fits_field"] and not pes["origin_kept"]
            bb = dst["bounding_box_mm"]
            ys += [bb["min_y_mm"] + h["move_mm"][1], bb["max_y_mm"] + h["move_mm"][1]]
            assert (bb["min_y_mm"] + bb["max_y_mm"]) / 2 == pytest.approx(
                h["stitches_from_center_mm"][1], abs=0.5)
        assert ys[3] - ys[0] == pytest.approx(160, abs=1)
        assert 0.5 < ys[1] - ys[2] < 6           # the pieces overlap across the seam
        assert not r["warnings"]


# ---- G-6 cutwork ------------------------------------------------------------------------

class TestCutwork:
    def test_needle_args(self):
        assert cw.needle_args(()) == {}             # the engine's own set
        a = cw.needle_args(("1:67-113:#ffff00", "3:158-23"))
        assert (a["a_start"], a["a_end"], a["a_color"]) == ("67", "113", "#ffff00")
        assert (a["c_start"], a["c_end"]) == ("158", "23") and "c_color" not in a
        assert a["b_start"] == a["b_end"] and a["d_start"] == a["d_end"]        # off
        for bad in ("5:1-2", "1:10-10", "1:10-200", "x"):
            with pytest.raises(Exception, match="--needle"):
                cw.needle_args((bad,))
        with pytest.raises(Exception, match="twice"):
            cw.needle_args(("1:1-9", "1:10-20"))

    def test_gaps(self):
        ring = {"pts": [(0, 0), (40, 0), (40, 40), (0, 40), (0, 0)], "closed": True}
        out = cw.leave_gaps([ring], 2, 4)
        assert len(out) == 4
        assert sum(LineString(c).length for c in out) == pytest.approx(160 - 8)
        line = {"pts": [(0, 0), (40, 0)], "closed": False}
        assert cw.leave_gaps([line], 2, 4) == [[(0, 0), (40, 0)]]

    BODY = '<path id="sq" d="M10,10 H40 V40 H10 Z" fill="#1565c0"/>'

    @needs_engine
    def test_each_direction_goes_to_one_needle(self, tmp_path):
        proj, svg = _project(tmp_path, self.BODY)
        r = _cli("tools", "cutwork", "--project", proj, "--ids", "sq")
        assert [n["length_mm"] for n in r["needles"]] == [60, 60]       # across, and down
        assert r["cut_lines"] == 4 and _elem(svg, "sq") is None
        for n in r["needles"]:
            d = {round(abs(math.sin(math.atan2(b[1] - a[1], b[0] - a[0]))))
                 for i in n["lines"] for a, b in [_ends(_elem(svg, i))]}
            assert len(d) == 1
        # differential: a set of two diagonal needles cannot cut a square
        (tmp_path / "b").mkdir()
        proj, _svg = _project(tmp_path / "b", self.BODY)
        r = _cli("tools", "cutwork", "--project", proj, "--ids", "sq", "--needle", "1:112-157",
                 "--needle", "2:22-66", "--keep")
        assert r["needles"] == []

    @needs_engine
    def test_the_machine_stops_between_needles(self, tmp_path):
        """`cutwork_needle` turns a line black when the engine caches it, so two needles become one."""
        from cli_anything_inkstitch.engine_output import read_machine_file

        def stops(svg):
            out, _err = run_extension_full(discover(), "output", str(svg), args={"format": "dst"}, capture_stdout=True)
            (tmp_path / "o.dst").write_bytes(out)
            return sum(s[2] & 0xFF == 5 for s in read_machine_file(str(tmp_path / "o.dst")).stitches)

        def square():       # of a size the engine's stitch cache does not know
            side = random.uniform(20, 40)
            return f'<path id="sq" d="M10,10 h{side:.4f} v{side:.4f} h-{side:.4f} Z" fill="#1565c0"/>'
        proj, svg = _project(tmp_path, square())
        _cli("tools", "cutwork", "--project", proj, "--ids", "sq")
        assert [stops(svg), stops(svg)] == [1, 1]            # cold and warm cache

        proj, svg = _project(tmp_path, square())             # the control
        _cli("tools", "cutwork", "--project", proj, "--ids", "sq")
        tree = etree.parse(str(svg))
        for e in tree.getroot().iter():
            if (e.get("id") or "").startswith("cut_needle"):
                e.set(INK + "cutwork_needle", e.get("id")[10])
        tree.write(str(svg))
        assert stops(svg) == 0

    @needs_engine
    def test_bridges_are_not_cut(self, tmp_path):
        """A 2 mm bridge is under the engine's 3 mm collapse_len: without the
        jump length engine_tools sets, the needle cuts straight across it."""
        proj, svg = _project(tmp_path, self.BODY)
        _cli("tools", "cutwork", "--project", proj, "--ids", "sq", "--gaps", "1", "--gap-mm", "2")

        def cut_corner():
            corner = Point(10, 10).buffer(0.8)
            return any(LineString(s).intersects(corner) for ln in _sewn(svg, (25, 25))
                       for s in zip(ln, ln[1:]) if s[0] != s[1])
        assert not cut_corner()

        proj, svg = _project(tmp_path, '<path id="a" d="M10,10 H20 M22,10 H40" fill="none" stroke="#000"/>')
        _cli("tools", "cutwork", "--project", proj, "--ids", "a")
        assert len(_sewn(svg)) == 2
        tree = etree.parse(str(svg))
        for e in tree.getroot().iter():
            e.attrib.pop(INK + "min_jump_stitch_length_mm", None)
        tree.write(str(svg))
        assert len(_sewn(svg)) == 1                                     # the control


def _ends(e):
    from cli_anything_inkstitch.commands.motif import subpaths
    pts = subpaths(e.get("d"))[0]["pts"]
    return pts[0], pts[-1]
