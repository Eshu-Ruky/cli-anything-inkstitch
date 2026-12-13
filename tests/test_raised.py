"""P8-4: `tools raise-lettering` raises satin lettering, padded or puffed.

Rules and sources: src/cli_anything_inkstitch/embroidery/raised.py. Engine
tests are differential (CLAUDE.md rule 3) and check the measure on a known
control first (rule 4a).
"""

from __future__ import annotations

import json
import math

import pytest
from click.testing import CliRunner
from lxml import etree
from shapely.geometry import Polygon

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.embroidery import raised as rs

NS = ('xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace" '
      'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape"')
INK = "{http://inkstitch.org/namespace}"
V4 = '<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'


def _col(i, d, extra=""):
    return (f'<path id="{i}" d="{d}" fill="none" stroke="#1565c0" stroke-width="0.3" '
            f'inkstitch:satin_column="True" {extra}/>')


# a "T" (bar sewn first, stem running 0.2 mm onto it) and an "I"
T = (_col("bar", "M5,10 L25,10 M5,14 L25,14") +
     _col("stem", "M13,13.8 L13,34 M17,13.8 L17,34"))
I = _col("i", "M33,10 L33,34 M37,10 L37,34")
LINE = (f'<g id="line"><g id="lt" inkscape:label="T">{T}</g>'
        f'<g id="li" inkscape:label="I">{I}</g></g>')


def _cli(*a):
    return CliRunner().invoke(root, ["--json", *a])


def _project(tmp_path, body, name="d"):
    svg = tmp_path / f"{name}.svg"
    svg.write_text(f'<svg {NS} width="60mm" height="60mm" viewBox="0 0 60 60">{V4}{body}</svg>')
    proj = str(tmp_path / f"{name}.json")
    assert _cli("document", "open", "--project", proj, "--svg", str(svg)).exit_code == 0
    return proj, svg


def _elem(svg, i):
    return next(x for x in etree.parse(str(svg)).getroot().iter() if x.get("id") == i)


def _ids(svg):
    return [e.get("id") for e in etree.parse(str(svg)).getroot().iter()
            if isinstance(e.tag, str) and e.get("id")]


def _raise(proj, *extra):
    r = _cli("tools", "raise-lettering", "--project", proj, *extra)
    assert r.exit_code == 0, r.output
    return json.loads(r.output)


class TestRules:
    def test_pads_get_narrower_towards_the_base(self):
        assert rs.pad_settings(1, 3)["pull_compensation_percent"] == "-20"
        assert rs.pad_settings(2, 3)["pull_compensation_percent"] == "-10"
        assert rs.pad_settings(1, 4)["pull_compensation_percent"] == "-30"
        assert rs.pad_settings(1, 3)["center_walk_underlay"] == "True"
        assert rs.pad_settings(2, 3)["center_walk_underlay"] == "False"
        assert rs.top_settings()["zigzag_spacing_mm"] == "0.3"

    @pytest.mark.parametrize("n,w,split,flat", [
        (4, 4, False, False), (4, 8, False, True), (1.2, 3, False, True), (4, 4, True, True)])
    def test_width_reason(self, n, w, split, flat):
        assert (rs.width_reason(n, w, split) is not None) == flat

    def test_clip_cuts_across_the_column(self):
        bar = Polygon([(5, 10), (25, 10), (25, 14), (5, 14)])
        stem = [[(13, 13.8), (13, 34)], [(17, 13.8), (17, 34)]]
        rails, rungs, clipped = rs.clip_pad(stem, [], [bar], 1.0)
        assert clipped
        # both rails start at the same place, 0.5 mm past the bar
        assert rails[0][0][1] == pytest.approx(rails[1][0][1], abs=0.15)
        assert rails[0][0][1] == pytest.approx(14.5, abs=0.15)

    def test_edge_overlap_alone_does_not_skew_the_pad(self):
        # a neighbour over one rail only (an F's bar 0.2 mm onto the stem):
        # cutting each rail on its own would start them 5 mm apart
        nb = Polygon([(16.8, 20), (30, 20), (30, 24), (16.8, 24)])
        stem = [[(13, 10), (13, 34)], [(17, 10), (17, 34)]]
        rails, _, clipped = rs.clip_pad(stem, [], [nb], 1.0)
        assert not clipped and rails == stem

    def test_column_inside_an_earlier_one_has_no_pad(self):
        big = Polygon([(0, 0), (30, 0), (30, 30), (0, 30)])
        assert rs.clip_pad([[(5, 5), (5, 6)], [(9, 5), (9, 6)]], [], [big], 1.0) is None


class TestCommand:
    def test_padded_builds_stacks_under_every_letter_column(self, tmp_path):
        proj, svg = _project(tmp_path, LINE)
        out = _raise(proj)
        assert out["lines"] == ["line"] and out["flat"] == []
        assert _ids(svg)[:5] == ["line", "lt", "bar_raise_pad1", "bar_raise_pad2", "bar"]
        stem = next(r for r in out["raised"] if r["id"] == "stem")
        assert stem["junction"] and stem["pads"] == ["stem_raise_pad1", "stem_raise_pad2"]
        assert _elem(svg, "stem_raise_pad1").get("d").startswith("M 13.0000,14.")
        assert _elem(svg, "i").get(f"{INK}zigzag_spacing_mm") == "0.3"

    def test_rerun_and_layers(self, tmp_path):
        proj, svg = _project(tmp_path, LINE)
        _raise(proj)
        _raise(proj, "--layers", "4")
        pads = [i for i in _ids(svg) if i.startswith("i_raise_pad")]
        assert pads == ["i_raise_pad1", "i_raise_pad2", "i_raise_pad3"]

    def test_wide_column_stays_flat(self, tmp_path):
        body = ('<g id="line"><g id="a" inkscape:label="A">' +
                _col("w", "M5,10 L25,10 M5,19 L25,19") + '</g><g id="b" inkscape:label="B">' +
                I + '</g></g>')
        proj, svg = _project(tmp_path, body)
        out = _raise(proj)
        assert [f["id"] for f in out["flat"]] == ["w"]
        assert not [i for i in _ids(svg) if i.startswith("w_raise")]

    def test_unknown_line_is_refused(self, tmp_path):
        proj, _ = _project(tmp_path, LINE)
        assert _cli("tools", "raise-lettering", "--project", proj, "--id", "nope").exit_code != 0

    def test_puff_style_uses_tools_puff(self, tmp_path):
        proj, svg = _project(tmp_path, LINE)
        out = _raise(proj, "--style", "puff")
        caps = {c["id"]: [x["cap"] for x in c["caps"]] for c in out["columns"]}
        # the stem's top runs into the bar: no cap there
        assert caps["stem"] == [None, "stem_puff_cap_end"]
        assert _elem(svg, "i").get(f"{INK}zigzag_spacing_mm") == "0.18"

    def test_undo(self, tmp_path):
        proj, svg = _project(tmp_path, LINE)
        before = _ids(svg)
        _raise(proj)
        assert _cli("session", "undo", "--project", proj).exit_code == 0
        assert _ids(svg) == before


def _pts(proj):
    from cli_anything_inkstitch.artifact.design_model import stitch_sequence
    return [p for b in stitch_sequence(proj)["blocks"] for path in b["paths"] for p in path]


def _density_peak(proj):
    r = _cli("tools", "density-map", "--project", proj)
    assert r.exit_code == 0, r.output
    return json.loads(r.output)["peak_per_mm2"]


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
class TestEngine:
    def test_padding_is_narrower_and_the_stack_triples(self, tmp_path):
        proj, _ = _project(tmp_path, f'<g id="line"><g id="li" inkscape:label="I">{I}</g>'
                                     f'<g id="lj" inkscape:label="J">'
                                     f'{_col("j", "M45,10 L45,34 M49,10 L49,34")}</g></g>')
        before = [p for p in _pts(proj) if 30 < p[0] < 40]
        assert min(x for x, _ in before) == pytest.approx(33, abs=0.05)   # control
        _raise(proj)
        after = [p for p in _pts(proj) if 30 < p[0] < 40]
        assert len(after) > 2.5 * len(before)
        # three widths of penetration: the 20 % pad, the 10 % pad, the top
        xs = {round(x, 1) for x, y in after if 15 < y < 30}
        assert {33.0, 33.4, 33.8} <= xs
        assert not any(32.9 > x or x > 37.1 for x in xs)

    def test_junction_padding_does_not_stack(self, tmp_path):
        proj, _ = _project(tmp_path, LINE, name="clip")
        _raise(proj)
        clipped = _density_peak(proj)
        # control: the same stacks with the stem's pads running onto the bar
        proj2, svg2 = _project(tmp_path, LINE, name="noclip")
        _raise(proj2)
        tree = etree.parse(str(svg2))
        for e in tree.getroot().iter():
            if (e.get("id") or "").startswith("stem_raise_pad"):
                e.set("d", "M 13,13.8 L 13,34 M 17,13.8 L 17,34")
        tree.write(str(svg2))
        _cli("document", "open", "--project", proj2, "--svg", str(svg2))
        assert _density_peak(proj2) > clipped
