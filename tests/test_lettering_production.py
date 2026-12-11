"""P7-9b / P7-9a (Ruky's gate review): fewer trims between letters, wider letter
spacing for small text on pile, narrow-column pull compensation on pile."""

from __future__ import annotations

import json

import pytest
from lxml import etree

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.embroidery import resize as rz
from cli_anything_inkstitch.embroidery.trims import plan_letter_connectors

from test_resize import I, _attrs, _cli, _project


def _letter(lid, label, x, *, w=1.0, top=10, bottom=16, trim=True):
    """One letter group: a vertical satin column drawn bottom -> top, fixed ends
    (the shapes-to-satin one-pass settings), trimmed after."""
    t = ' inkstitch:trim_after="True"' if trim else ""
    return (f'<g id="{lid}" inkscape:label="{label}">'
            f'<path id="{lid}_c0" d="M{x},{bottom} L{x},{top} M{x + w},{bottom} L{x + w},{top}" '
            f'fill="none" stroke="#000" stroke-width="0.3" inkstitch:satin_column="True" '
            f'inkstitch:start_at_nearest_point="False" inkstitch:end_at_nearest_point="False"{t}/>'
            f'</g>')


# letters 1 mm wide; gaps 2 mm (I -> I) and 5 mm (I -> L)
LINE = ('<g id="t" inkscape:label="III">'
        + _letter("t_l0", "I", 10) + _letter("t_l1", "I", 13) + _letter("t_l2", "L", 19, trim=False)
        + '</g>')


def _run(proj, *a):
    r = _cli(*a, "--project", proj)
    assert r.exit_code == 0, r.output
    return json.loads(r.output)


class TestConnectorPlan:
    def test_routes_short_and_keeps_long(self, tmp_path):
        _proj, svg = _project(tmp_path, LINE)
        plan = {r["id"]: r for r in plan_letter_connectors(etree.parse(str(svg)), mm_per_px=1.0)}
        # exit = top centre of the first I (10.5, 10); the next I's nearest point is (13, 10)
        assert plan["t_l0_c0"]["action"] == "route"
        assert plan["t_l0_c0"]["connector_mm"] == pytest.approx(2.5, abs=0.01)
        assert plan["t_l1_c0"]["action"] == "keep"          # 5.5 mm to the L
        assert plan["t_l1_c0"]["connector_mm"] == pytest.approx(5.5, abs=0.01)

    def test_command_strips_the_trim_and_frees_the_start(self, tmp_path):
        proj, svg = _project(tmp_path, LINE)
        d = _run(proj, "tools", "optimize-trims", "--lettering")
        assert [r["id"] for r in d["lettering"]["routed"]] == ["t_l0_c0"]
        a0, a1 = _attrs(svg, "t_l0_c0"), _attrs(svg, "t_l1_c0")
        assert "trim_after" not in a0                        # trimmed no more
        assert "start_at_nearest_point" not in a1            # engine default: nearest start
        assert a1["trim_after"] == "True"                    # 5.5 mm: still trimmed

    def test_threshold_and_colour_change(self, tmp_path):
        body = LINE.replace('id="t_l1_c0" d=', 'id="t_l1_c0" style="stroke:#c00" d=')
        proj, svg = _project(tmp_path, body)
        d = _run(proj, "tools", "optimize-trims", "--lettering", "--dry-run")
        assert d["lettering"]["routed"] == []                # a colour change keeps its trim
        proj2, _ = _project(tmp_path, LINE, name="wide")
        d = _run(proj2, "tools", "optimize-trims", "--lettering", "--max-connector-mm", "6")
        assert len(d["lettering"]["routed"]) == 2
        assert "warnings" in d                               # 6 mm > collapse_len: jumps


def _dst(proj, tmp_path, name):
    out = tmp_path / f"{name}.dst"
    r = _cli("export", "file", "--project", proj, "--format", "dst", "--out", str(out),
             "--no-engine-check")
    assert r.exit_code == 0, r.output
    from cli_anything_inkstitch.engine_output import decode_machine_file
    return decode_machine_file(str(out))


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
class TestConnectorEngine:
    def test_fewer_trims_and_no_long_stitch(self, tmp_path):
        ctl, _ = _project(tmp_path, LINE, name="ctl")
        proj, _ = _project(tmp_path, LINE, name="routed")
        _run(proj, "tools", "optimize-trims", "--lettering")
        c, p = _dst(ctl, tmp_path, "ctl"), _dst(proj, tmp_path, "routed")
        assert c["trims"] == 2 and p["trims"] == 1
        # the 2.5 mm connector is sewn as a stitch (under collapse_len), and the next
        # letter starts at its nearest corner: nothing longer than the column's zigzag
        # plus that connector
        assert p["longest_thread_mm"] <= 3.0
        assert c["stitches"] != p["stitches"]


class TestLetterSpacing:
    def test_spreads_letters_about_the_centre(self, tmp_path):
        proj, svg = _project(tmp_path, LINE)
        d = _run(proj, "tools", "letter-spacing", "--add-mm", "0.5")
        assert d["lines"] == [{"id": "t", "letters": 3, "width_change_mm": 1.0}]
        root = etree.parse(str(svg)).getroot()
        tr = {g.get("id"): g.get("transform") for g in root.iter("{http://www.w3.org/2000/svg}g")}
        assert tr["t_l0"] == "translate(-0.5000,0)" and tr["t_l2"] == "translate(0.5000,0)"
        assert tr.get("t_l1") is None                         # the middle letter stays

    def test_no_lettering_is_an_error(self, tmp_path):
        proj, _ = _project(tmp_path, '<path id="a" d="M1,1 H5 V5 Z" fill="#000"/>')
        assert _cli("tools", "letter-spacing", "--project", proj, "--add-mm", "1").exit_code != 0

    @pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
    def test_engine_sews_the_wider_line(self, tmp_path):
        from test_resize import _points
        ctl, _ = _project(tmp_path, LINE, name="ctl")
        proj, _ = _project(tmp_path, LINE, name="spaced")
        _run(proj, "tools", "letter-spacing", "--add-mm", "1")
        xs_c = [x for x, _ in _points(ctl)]
        xs_p = [x for x, _ in _points(proj)]
        # 3 letters, +1 mm each gap: 2 mm wider, 1 mm each way
        assert (max(xs_p) - min(xs_p)) - (max(xs_c) - min(xs_c)) == pytest.approx(2.0, abs=0.15)
        assert min(xs_p) == pytest.approx(min(xs_c) - 1.0, abs=0.15)


class TestPileNarrowComp:
    def test_rule(self):
        assert rz.pull_comp_for(1.2, 0.5, "towel") == 0.15
        assert rz.pull_comp_for(3.0, 0.5, "towel") == 0.5      # wide columns keep it
        assert rz.pull_comp_for(1.2, 0.3, "fleece") == 0.15
        assert rz.pull_comp_for(1.2, 0.4, "cap") == 0.4        # not a pile fabric
        assert rz.pull_comp_for(1.2, 0.2, "standard") == 0.2

    def test_set_fabric_towel_on_small_and_large_columns(self, tmp_path):
        from test_resize import _col
        proj, svg = _project(tmp_path, _col("small", 5, 1.2) + _col("big", 20, 4))
        _run(proj, "document", "set-fabric", "towel")
        assert _attrs(svg, "small")["pull_compensation_mm"] == "0.15"
        assert _attrs(svg, "big")["pull_compensation_mm"] == "0.5"
        assert _attrs(svg, "small")["zigzag_spacing_mm"] == "0.5"     # lighter small text
        assert float(_attrs(svg, "big")["zigzag_spacing_mm"]) < 0.5
        _run(proj, "document", "set-fabric", "standard")       # reversible
        assert _attrs(svg, "small")["pull_compensation_mm"] == "0.2"
        assert float(_attrs(svg, "small")["zigzag_spacing_mm"]) < 0.5

    @pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
    def test_engine_sews_the_narrow_column_narrower(self, tmp_path):
        from test_resize import _col, _points
        body = _col("c", 10, 1.2)
        towel, _ = _project(tmp_path, body, name="towel")
        _run(towel, "document", "set-fabric", "towel")
        ctl, csvg = _project(tmp_path, body, name="ctl")     # towel's old 0.5 a side
        _cli("params", "set", "--project", ctl, "--id", "c", "--pull-compensation-mm", "0.5")
        assert _attrs(csvg, "c").get("pull_compensation_mm") == "0.5"

        def width(pts):
            ys = [y for x, y in pts if 15 < x < 35]
            return max(ys) - min(ys)
        # 1.2 mm drawn: 0.15 a side sews ~1.5, 0.5 a side ~2.2
        assert width(_points(ctl)) - width(_points(towel)) == pytest.approx(0.7, abs=0.12)
