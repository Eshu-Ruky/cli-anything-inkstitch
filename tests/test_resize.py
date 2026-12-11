"""P6-6: `document resize` scales the design and recalculates size-made settings."""

from __future__ import annotations

import json
import statistics

import pytest
from click.testing import CliRunner
from lxml import etree

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.embroidery import resize as rz

NS = ('xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace" '
      'xmlns:xlink="http://www.w3.org/1999/xlink" '
      'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape"')
V4 = '<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'
I = "{http://inkstitch.org/namespace}"


def _cli(*a):
    return CliRunner().invoke(root, ["--json", *a])


def _project(tmp_path, body, name="d", w=60, h=60):
    svg = tmp_path / f"{name}.svg"
    svg.write_text(f'<svg {NS} width="{w}mm" height="{h}mm" viewBox="0 0 {w} {h}">{V4}{body}</svg>')
    proj = str(tmp_path / f"{name}.json")
    r = _cli("document", "open", "--project", proj, "--svg", str(svg))
    assert r.exit_code == 0, r.output
    return proj, svg


def _resize(proj, *a):
    r = _cli("document", "resize", "--project", proj, *a)
    assert r.exit_code == 0, r.output
    return json.loads(r.output)


def _el(svg, i):
    return next(x for x in etree.parse(str(svg)).getroot().iter() if x.get("id") == i)


def _attrs(svg, i):
    return {k.split("}")[1]: v for k, v in _el(svg, i).attrib.items() if k.startswith(I)}


def _col(i, y, w, extra="", x0=5, x1=45):
    # a straight column, rails at y and y + w (mm user units)
    return (f'<path id="{i}" d="M{x0},{y} L{x1},{y} M{x0},{y + w} L{x1},{y + w}" fill="none" '
            f'stroke="#000" stroke-width="0.3" inkstitch:satin_column="True" {extra}/>')


SQUARE = ('<path id="sq" d="M10,10 H40 V40 H10 Z" fill="#c00" stroke="none" '
          'inkstitch:fill_underlay="False" inkstitch:angle="0"/>')


# ---- geometry (svg/units.py scale_design) ----

class TestScaleGeometry:
    def test_paths_and_canvas_scale_together(self, tmp_path):
        proj, svg = _project(tmp_path, SQUARE)
        d = _resize(proj, "--scale", "0.5")
        assert d["size_mm"] == {"before": [30.0, 30.0], "after": [15.0, 15.0]}
        r = etree.parse(str(svg)).getroot()
        assert (r.get("width"), r.get("height"), r.get("viewBox")) == ("30mm", "30mm", "0 0 30 30")
        assert _el(svg, "sq").get("transform") is None

    def test_target_size_options(self, tmp_path):
        proj, _ = _project(tmp_path, SQUARE)
        assert _resize(proj, "--width-mm", "45", "--dry-run")["scale"] == 1.5
        assert _resize(proj, "--height-mm", "15", "--dry-run")["scale"] == 0.5
        assert _resize(proj, "--fit", "60x90", "--dry-run")["scale"] == 2.0
        r = _cli("document", "resize", "--project", proj, "--scale", "2", "--width-mm", "4")
        assert r.exit_code != 0

    def test_stroke_width_follows_the_geometry(self, tmp_path):
        # engine stroke_width = declared width x the transform's scale
        # (lib/elements/element.py stroke_scale): inherited and own transform both count
        body = ('<g style="stroke-width:2" transform="scale(1.5)">'
                '<path id="p" d="M5,5 L20,5" fill="none" stroke="#000"/></g>'
                '<path id="q" d="M5,30 L40,30" fill="none" stroke="#000" stroke-width="0.4"/>')
        proj, svg = _project(tmp_path, body)
        _resize(proj, "--scale", "2", "--no-recalc")
        assert "stroke-width:6" in _el(svg, "p").get("style")
        assert "stroke-width:0.8" in _el(svg, "q").get("style")

    def test_command_marker_moves_but_keeps_its_size(self, tmp_path):
        body = ('<defs><symbol id="inkstitch_starting_point"><circle r="2"/></symbol></defs>'
                + SQUARE +
                '<use id="u" xlink:href="#inkstitch_starting_point" x="12" y="14" '
                'transform="scale(0.5)"/>')
        proj, svg = _project(tmp_path, body)
        _resize(proj, "--scale", "3", "--no-recalc")
        from cli_anything_inkstitch.svg.geometry import apply_matrix, parse_transform
        u = _el(svg, "u")
        m = parse_transform(u.get("transform"))
        assert m[:4] == pytest.approx((0.5, 0, 0, 0.5))          # icon size kept
        assert apply_matrix(m, 12, 14) == pytest.approx((18, 21))  # point moved x3


# ---- the recalculation rules (embroidery/resize.py) ----

UL_STD_WIDE = {"contour_underlay": "true", "zigzag_underlay": "true"}


class TestSatinRules:
    def test_shrunk_wide_column_gets_centre_walk_and_open_spacing(self):
        r = rz.recalc_satin(dict(UL_STD_WIDE), {"median": 6, "widest": 6},
                            {"median": 1.2, "widest": 1.2}, fabric="standard")
        assert r["set"] == {"center_walk_underlay": "true", "contour_underlay": "false",
                            "zigzag_underlay": "false", "zigzag_spacing_mm": "0.45"}

    def test_grown_column_gets_zigzag_split_and_closed_spacing(self):
        r = rz.recalc_satin({"contour_underlay": "true"}, {"median": 3, "widest": 3},
                            {"median": 7, "widest": 7}, fabric="standard")
        assert r["set"] == {"zigzag_underlay": "true", "zigzag_spacing_mm": "0.36"}
        r = rz.recalc_satin({"contour_underlay": "true"}, {"median": 3, "widest": 3},
                            {"median": 9, "widest": 9}, fabric="standard")
        # split at 7: the engine sews two 4.5 mm stitches, so the spacing stays standard
        assert r["set"] == {"zigzag_underlay": "true", "max_stitch_length_mm": "7",
                            "zigzag_underlay_max_stitch_length_mm": "7"}

    def test_hand_set_values_are_kept_unless_overwrite(self):
        hand = {"center_walk_underlay": "true", "zigzag_underlay": "true",
                "zigzag_spacing_mm": "0.5", "pull_compensation_mm": "0.33"}
        old, new = {"median": 6, "widest": 6}, {"median": 1.2, "widest": 1.2}
        r = rz.recalc_satin(dict(hand), old, new, fabric="standard")
        assert r["set"] == {} and set(r["kept"]) == {"underlay", "spacing", "pull_compensation"}
        r = rz.recalc_satin(dict(hand), old, new, fabric="standard", overwrite=True)
        assert r["set"]["zigzag_underlay"] == "false" and r["set"]["pull_compensation_mm"] == "0.2"

    def test_pull_comp_follows_width_when_it_followed_the_fabric(self):
        p = {"contour_underlay": "true", "pull_compensation_mm": "0.2"}
        r = rz.recalc_satin(p, {"median": 3, "widest": 3}, {"median": 6, "widest": 6},
                            fabric="standard")
        assert r["set"]["pull_compensation_mm"] == "0.3"     # skill section 6: +0.1 from 5 mm
        back = rz.recalc_satin({**p, "pull_compensation_mm": "0.3", "zigzag_underlay": "true"},
                               {"median": 6, "widest": 6}, {"median": 3, "widest": 3},
                               fabric="standard")
        assert back["set"]["pull_compensation_mm"] == "0.2"

    def test_never_invents_underlay_or_compensation(self):
        r = rz.recalc_satin({}, {"median": 6, "widest": 6}, {"median": 1.2, "widest": 1.2},
                            fabric="standard")
        assert set(r["unmanaged"]) == {"underlay", "pull_compensation"}
        assert "center_walk_underlay" not in r["set"] and "pull_compensation_mm" not in r["set"]

    def test_fabric_ladder_contour_inset(self):
        # knit: 25 % per side up to 1 mm (commands/tools.py FABRICS contour_inset_mm)
        p = rz.ladder(3, 3, "knit")
        r = rz.recalc_satin({k: p[k] for k in p if "underlay" in k}, {"median": 3, "widest": 3},
                            {"median": 8, "widest": 8}, fabric="knit")
        assert r["set"]["contour_underlay_inset_mm"] == "1"
        assert r["set"]["contour_underlay_inset_percent"] == "0"

    def test_detect_fabric(self):
        sat = [(rz.ladder(w, w, "twill"), {"median": w, "widest": w}) for w in (1.8, 3, 4.5)]
        assert rz.detect_fabric(sat) == "twill"
        assert rz.detect_fabric([]) == "standard"


class TestFillAndRippleRules:
    def test_fill_underlay_over_five_mm(self):
        assert rz.recalc_fill({}, (20, 20), (4, 4))["set"] == {"fill_underlay": "false"}
        assert rz.recalc_fill({"fill_underlay": "false"}, (4, 4), (12, 3))["set"] == \
            {"fill_underlay": "true"}
        kept = rz.recalc_fill({"fill_underlay": "false"}, (20, 20), (30, 30))
        assert kept["set"] == {} and kept["kept"] == ["fill_underlay"]

    def test_ripple_count_scales_and_keeps_parity(self):
        def n(count, s):
            p = {"stroke_method": "ripple_stitch", "line_count": str(count)}
            return int(rz.recalc_ripple(p, s)["set"].get("line_count", count))
        assert n(10, 0.5) == 6 or n(10, 0.5) == 4
        assert n(10, 0.5) % 2 == 0 and n(9, 2) % 2 == 1 and n(9, 2) in (17, 19)
        assert n(3, 0.1) == 1 and n(4, 0.1) == 2
        assert rz.recalc_ripple({"stroke_method": "ripple_stitch", "line_count": "10",
                                 "min_line_dist_mm": "1"}, 0.5)["set"] == {}


# ---- the command ----

class TestCommand:
    def test_dry_run_writes_nothing(self, tmp_path):
        proj, svg = _project(tmp_path, _col("c", 5, 6, 'inkstitch:contour_underlay="true" '
                                                       'inkstitch:zigzag_underlay="true"'))
        before = svg.read_bytes()
        d = _resize(proj, "--scale", "0.2", "--dry-run")
        assert d["recalculated"]["c"]["center_walk_underlay"] == "true"
        assert svg.read_bytes() == before

    def test_writes_recalc_and_one_undo_reverts_all(self, tmp_path):
        proj, svg = _project(tmp_path, _col("c", 5, 6, 'inkstitch:contour_underlay="true" '
                                                       'inkstitch:zigzag_underlay="true"'))
        before = svg.read_bytes()
        d = _resize(proj, "--scale", "0.2")
        a = _attrs(svg, "c")
        assert a["center_walk_underlay"] == "true" and a["zigzag_underlay"] == "false"
        assert d["fabric"] == "standard"
        assert _cli("session", "undo", "--project", proj).exit_code == 0
        assert etree.tostring(etree.parse(str(svg)).getroot(), method="c14n") == \
            etree.tostring(etree.fromstring(before), method="c14n")

    def test_no_recalc_keeps_every_setting(self, tmp_path):
        proj, svg = _project(tmp_path, _col("c", 5, 6, 'inkstitch:contour_underlay="true" '
                                                       'inkstitch:zigzag_underlay="true"'))
        before = _attrs(svg, "c")
        d = _resize(proj, "--scale", "0.2", "--no-recalc")
        assert d["recalculated"] == {} and _attrs(svg, "c") == before

    def test_type_advice_and_hoop(self, tmp_path):
        proj, _ = _project(tmp_path, _col("c", 5, 3, 'inkstitch:contour_underlay="true"'))
        d = _resize(proj, "--scale", "4", "--dry-run")
        assert d["type_advice"][0]["was"] == "satin"
        assert d["type_advice"][0]["now"] == "split_satin"       # split written by the recalc
        assert d["recalculated"]["c"]["max_stitch_length_mm"] == "7"
        assert any("hoop" in w for w in d["warnings"])           # 160 mm > the 100 mm hoop


# ---- the engine sews it (CLAUDE.md rules 3, 4a) ----

def _points(proj):
    from cli_anything_inkstitch.artifact.design_model import stitch_sequence
    seq = stitch_sequence(proj)
    return [p for b in seq["blocks"] for path in b["paths"] for p in path]


def _row_spacing(pts, x_lo, x_hi):
    # tatami at angle 0 lays horizontal rows: distinct row heights, median gap
    ys = sorted({round(p[1], 2) for p in pts if x_lo < p[0] < x_hi})
    gaps = [b - a for a, b in zip(ys, ys[1:]) if b - a > 0.05]
    return statistics.median(gaps)


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
class TestEngine:
    def test_row_spacing_measure_known_answer(self, tmp_path):
        for s in (0.25, 0.5):
            body = SQUARE.replace('/>', f' inkstitch:row_spacing_mm="{s}"/>')
            proj, _ = _project(tmp_path, body, name=f"k{s}")
            assert _row_spacing(_points(proj), 15, 35) == pytest.approx(s, rel=0.05)

    def test_density_survives_the_resize(self, tmp_path):
        # the point of resizing elements rather than the stitch file: the engine
        # re-lays the same 0.25 mm rows over the smaller square
        proj, _ = _project(tmp_path, SQUARE)
        pts0 = _points(proj)
        rows0 = _row_spacing(pts0, 15, 35)
        _resize(proj, "--scale", "0.5")
        pts1 = _points(proj)
        assert _row_spacing(pts1, 7.5, 17.5) == pytest.approx(rows0, rel=0.05)
        # scaling the stitches instead halves the spacing: the control
        assert _row_spacing([(x / 2, y / 2) for x, y in pts0], 7.5, 17.5) == \
            pytest.approx(rows0 / 2, rel=0.05)
        assert len(pts1) < len(pts0) / 2       # fewer stitches, same density

    def test_zigzag_stroke_width_follows(self, tmp_path):
        body = ('<path id="z" d="M5,20 L45,20" fill="none" stroke="#000" stroke-width="2" '
                'inkstitch:stroke_method="zigzag_stitch"/>')

        def amp(proj, xlo, xhi):
            ys = [p[1] for p in _points(proj) if xlo < p[0] < xhi]
            return max(ys) - min(ys)

        proj, _ = _project(tmp_path, body)
        a0 = amp(proj, 10, 40)
        hand, _ = _project(tmp_path, body.replace('stroke-width="2"', 'stroke-width="4"'),
                           name="hand")
        assert amp(hand, 10, 40) == pytest.approx(2 * a0, rel=0.05)   # the measure, by hand
        _resize(proj, "--scale", "2", "--no-recalc")
        assert amp(proj, 20, 80) == pytest.approx(2 * a0, rel=0.05)

    def test_start_marker_moves_with_the_design(self, tmp_path):
        from cli_anything_inkstitch.artifact.design_model import apply_edits
        proj, _ = _project(tmp_path, SQUARE)
        apply_edits(proj, [{"op": "attach_command", "id": "sq", "command": "starting_point",
                            "x": 38, "y": 38}])
        first = _points(proj)[0]
        assert first == pytest.approx((38, 38), abs=1.5)
        _resize(proj, "--scale", "1.5", "--no-recalc")
        assert _points(proj)[0] == pytest.approx((57, 57), abs=2)

    def test_recalculated_underlay_is_what_the_engine_sews(self, tmp_path):
        # 6 mm column (contour + zigzag on the standard ladder) shrunk to 1.2 mm:
        # recalculated, the underlay is a centre walk, so needle points sit on
        # the centre line; kept as it was, none do (contour and zigzag sit at insets)
        col = _col("c", 10, 6, 'inkstitch:contour_underlay="true" inkstitch:zigzag_underlay="true"')

        def on_centre(proj, y, xlo, xhi):
            return sum(1 for p in _points(proj) if abs(p[1] - y) < 0.03 and xlo < p[0] < xhi)

        ctl, _ = _project(tmp_path, _col("c", 2, 1.2, 'inkstitch:center_walk_underlay="true"'),
                          name="ctl")
        assert on_centre(ctl, 2.6, 2, 8) > 3                  # the measure sees a centre walk
        kept, _ = _project(tmp_path, col, name="kept")
        _resize(kept, "--scale", "0.2", "--no-recalc")
        recalc, _ = _project(tmp_path, col, name="recalc")
        _resize(recalc, "--scale", "0.2")
        assert on_centre(kept, 2.6, 2, 8) == 0
        assert on_centre(recalc, 2.6, 2, 8) > 3


class TestSewnLength:
    def test_default_split_sews_equal_parts(self):
        from cli_anything_inkstitch.embroidery.spacing import sewn_length_mm
        assert sewn_length_mm(10, 7) == 5                 # split_segment_even_dist: 2 parts
        assert sewn_length_mm(15, 7) == 5                 # 3 parts
        assert sewn_length_mm(6, 7) == 6                  # not split
        assert sewn_length_mm(10, 7, method="staggered") == 7
        assert sewn_length_mm(10, 7, random_phase=True) == 7

    def test_split_column_keeps_standard_spacing(self):
        # a 10 mm column split at 7 sews 5 mm stitches: standard band, 0.4 mm,
        # not the wide band's 0.36 (that closed the 2x round_patch border into a
        # density error at its seam, docs/evidence/P6-6)
        r = rz.recalc_satin(dict(UL_STD_WIDE), {"median": 5, "widest": 5},
                            {"median": 10, "widest": 10}, fabric="standard")
        assert r["set"]["max_stitch_length_mm"] == "7"
        assert "zigzag_spacing_mm" not in r["set"]


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
class TestEngineSplit:
    def test_engine_sews_the_split_in_equal_parts(self, tmp_path):
        # the fact sewn_length_mm rests on, from the engine's own plan: rails 10 mm
        # apart, split at 7 -> every top stitch crossing the column is ~5 mm
        body = _col("c", 10, 10, 'inkstitch:max_stitch_length_mm="7"')
        proj, _ = _project(tmp_path, body)
        pts = [p for p in _points(proj) if 10 < p[0] < 40]
        segs = [abs(b[1] - a[1]) for a, b in zip(pts, pts[1:]) if abs(b[0] - a[0]) < 1]
        assert max(segs) == pytest.approx(5, abs=0.3)

    def test_engine_staggered_split_cuts_at_the_split_length(self, tmp_path):
        # the other branch of sewn_length_mm (P6-6a): staggered cuts at 7, not in halves
        body = _col("c", 10, 10, 'inkstitch:max_stitch_length_mm="7" '
                                 'inkstitch:split_method="staggered"')
        proj, _ = _project(tmp_path, body)
        pts = [p for p in _points(proj) if 10 < p[0] < 40]
        segs = [abs(b[1] - a[1]) for a, b in zip(pts, pts[1:]) if abs(b[0] - a[0]) < 1]
        assert max(segs) > 6


class TestSmallLettering:
    def test_warns_when_lettering_shrinks_under_five_mm(self, tmp_path):
        # Ruky's review of the 0.5x cap logo: the smallest one read worst. Its
        # lettering is 4.7 mm tall there, under skill section 12's 5 mm satin minimum
        import shutil
        from pathlib import Path
        svg = tmp_path / "cap_logo.svg"
        shutil.copy(Path(__file__).parent / "fixtures" / "reference" / "cap_logo.svg", svg)
        proj = str(tmp_path / "c.json")
        assert _cli("document", "open", "--project", proj, "--svg", str(svg)).exit_code == 0
        small = _resize(proj, "--scale", "0.5", "--dry-run")["warnings"]
        assert any("lettering text0" in w and "under 5 mm" in w for w in small)
        assert not any("lettering" in w for w in _resize(proj, "--scale", "1.2",
                                                         "--dry-run")["warnings"])
