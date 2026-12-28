"""P7-2 automatic overlaps and P7-3 knockouts (embroidery/overlap.py).

Known answers on squares, where the right result can be written down, then
the engine differential (CLAUDE.md rule 3): the grown/knocked-out shapes must
change where the engine actually puts the needle, not just the SVG.
"""

from __future__ import annotations

import json

import pytest
from click.testing import CliRunner
from lxml import etree
from shapely.geometry import Polygon, box

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root as cli_root
from cli_anything_inkstitch.embroidery import overlap as ov

NS = 'xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"'
HEAD = f'<svg {NS} width="60mm" height="40mm" viewBox="0 0 60 40">' \
       '<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'
STD = ov.fabric_preset("standard")

BUTT = HEAD + """
<path id="red" d="M5,5 L25,5 L25,25 L5,25 Z" fill="#ff0000"/>
<path id="blue" d="M25,5 L45,5 L45,25 L25,25 Z" fill="#0000ff"/>
</svg>"""

LAYERS = HEAD + """
<path id="bg" d="M5,5 L45,5 L45,35 L5,35 Z" fill="#00ff00"/>
<path id="top" d="M15,10 L35,10 L35,30 L15,30 Z" fill="#0000ff"/>
</svg>"""


def _root(svg):
    return etree.fromstring(svg.encode())


def _area(root, i):
    items = {it.id: it for it in ov.collect(root)}
    return items[i].area


def _cli(*a):
    return CliRunner().invoke(cli_root, ["--json", *a])


def _proj(tmp_path, svg_text):
    svg = tmp_path / "d.svg"
    svg.write_text(svg_text)
    p = str(tmp_path / "d.json")
    assert _cli("document", "open", "--project", p, "--svg", str(svg)).exit_code == 0
    return p, svg


class TestOverlap:
    def test_earlier_grows_into_later_by_margin_only(self):
        r = _root(BUTT)
        items = ov.collect(r)
        changes, _ = ov.plan_overlaps(items, STD, uu=ov.uu_per_mm(r))
        assert [c.id for c in changes] == ["red"]     # blue is on top: it doesn't grow
        grown = changes[0].after
        assert grown.equals_exact(box(5, 5, 25.4, 25), 1e-6) or \
            grown.symmetric_difference(box(5, 5, 25.4, 25)).area < 1e-6
        assert changes[0].margin_mm == pytest.approx(0.4)

    def test_never_grows_outside_the_neighbour(self):
        r = _root(HEAD + """
<path id="a" d="M5,5 L25,5 L25,25 L5,25 Z" fill="#ff0000"/>
<path id="b" d="M25,10 L35,10 L35,20 L25,20 Z" fill="#0000ff"/></svg>""")
        items = ov.collect(r)
        (c,), _ = ov.plan_overlaps(items, STD, uu=1.0)
        extra = c.after.difference(box(5, 5, 25, 25))
        assert extra.area == pytest.approx(0.4 * 10, rel=1e-3)
        assert extra.within(box(25, 10, 35, 20).buffer(1e-6))

    def test_same_colour_and_far_shapes_left_alone(self):
        r = _root(HEAD + """
<path id="a" d="M5,5 L25,5 L25,25 L5,25 Z" fill="#ff0000"/>
<path id="b" d="M25,5 L45,5 L45,25 L25,25 Z" fill="#ff0000"/>
<path id="c" d="M50,5 L55,5 L55,25 L50,25 Z" fill="#0000ff"/></svg>""")
        changes, _ = ov.plan_overlaps(ov.collect(r), STD, uu=1.0)
        assert changes == []

    def test_hairline_gap_is_closed(self):
        r = _root(HEAD + """
<path id="a" d="M5,5 L25,5 L25,25 L5,25 Z" fill="#ff0000"/>
<path id="b" d="M25.1,5 L45,5 L45,25 L25.1,25 Z" fill="#0000ff"/></svg>""")
        (c,), _ = ov.plan_overlaps(ov.collect(r), STD, uu=1.0)
        assert c.after.bounds[2] == pytest.approx(25.4, abs=1e-3)   # across the gap, under b
        assert c.after.geom_type == "Polygon"

    def test_margin_scales_with_pull_compensation_and_fabric(self):
        r = _root(BUTT.replace('id="red"', 'id="red" inkstitch:pull_compensation_mm="0.5"'))
        (c,), _ = ov.plan_overlaps(ov.collect(r), STD, uu=1.0)
        assert c.margin_mm == pytest.approx(1.0)
        r = _root(BUTT)
        (c,), _ = ov.plan_overlaps(ov.collect(r), ov.fabric_preset("knit"), uu=1.0)
        assert c.margin_mm == pytest.approx(0.6)
        (c,), _ = ov.plan_overlaps(ov.collect(_root(BUTT)), ov.fabric_preset("cap"), uu=1.0)
        assert c.margin_mm == pytest.approx(0.8)     # 2 x the cap preset's 0.4 pull comp

    def test_satin_neighbour_counts_and_satin_itself_is_reported(self):
        r = _root(HEAD + """
<path id="f" d="M5,5 L25,5 L25,25 L5,25 Z" fill="#ff0000"/>
<path id="s" d="M25,5 L25,25 M28,5 L28,25" fill="none" stroke="#0000ff"
      stroke-width="0.3" inkstitch:satin_column="true"/>
<path id="g" d="M28,5 L40,5 L40,25 L28,25 Z" fill="#00ff00"/></svg>""")
        changes, skipped = ov.plan_overlaps(ov.collect(r), STD, uu=1.0)
        assert [c.id for c in changes] == ["f"]
        assert changes[0].neighbours == ["s"]
        assert [s["id"] for s in skipped] == ["s"]

    def test_transformed_element_writes_back_in_its_own_space(self):
        svg = HEAD + """
<g transform="translate(10,0) scale(0.5)">
<path id="red" d="M0,10 L30,10 L30,50 L0,50 Z" fill="#ff0000"/></g>
<path id="blue" d="M25,5 L45,5 L45,25 L25,25 Z" fill="#0000ff"/></svg>"""
        r = _root(svg)
        items = ov.collect(r)
        changes, _ = ov.plan_overlaps(items, STD, uu=1.0)
        ov.apply(r, items, changes)
        again = _area(r, "red")      # re-read through the group's transform
        assert again.symmetric_difference(box(10, 5, 25.4, 25)).area < 1e-3

    def test_cli_dry_run_then_apply_then_undo(self, tmp_path):
        p, svg = _proj(tmp_path, BUTT)
        before = svg.read_text()
        r = _cli("tools", "auto-overlap", "--project", p, "--dry-run")
        assert r.exit_code == 0, r.output
        assert json.loads(r.stdout)["changes"][0]["id"] == "red"
        assert svg.read_text() == before
        r = _cli("tools", "auto-overlap", "--project", p)
        assert r.exit_code == 0, r.output
        assert "25.4000" in svg.read_text()
        assert _cli("session", "undo", "--project", p).exit_code == 0
        assert "25.4000" not in svg.read_text()

    def test_fabric_comes_from_project_context(self, tmp_path):
        p, _ = _proj(tmp_path, BUTT)
        assert _cli("document", "set-context", "--project", p, "--set", "fabric=fleece").exit_code == 0
        out = json.loads(_cli("tools", "auto-overlap", "--project", p, "--dry-run").stdout)
        assert out["fabric"] == "fleece" and out["changes"][0]["margin_mm"] == 0.6


class TestKnockout:
    def test_hidden_area_cut_keeping_margin(self):
        r = _root(LAYERS)
        (c,), _ = ov.plan_knockouts(ov.collect(r), STD, uu=1.0)
        assert c.id == "bg" and c.action == "knockout"
        want = box(5, 5, 45, 35).difference(box(15.4, 10.4, 34.6, 29.6))
        assert c.after.symmetric_difference(want).area < 1e-3
        # engine reading: one polygon, exterior then one hole
        assert c.after.geom_type == "Polygon" and len(c.after.interiors) == 1

    def test_band_under_shared_outer_edge_goes(self):
        r = _root(HEAD + """
<path id="bg" d="M5,5 L45,5 L45,35 L5,35 Z" fill="#00ff00"/>
<path id="edge" d="M40,5 L45,5 L45,35 L40,35 Z" fill="#000000"/></svg>""")
        (c,), _ = ov.plan_knockouts(ov.collect(r), STD, uu=1.0)
        assert c.after.symmetric_difference(box(5, 5, 40.4, 35)).area < 1e-3

    def test_fully_hidden_is_removed_and_split_becomes_parts(self):
        r = _root(HEAD + """
<path id="bg" d="M5,5 L45,5 L45,35 L5,35 Z" fill="#00ff00"/>
<path id="bar" d="M20,0 L30,0 L30,40 L20,40 Z" fill="#0000ff"/>
<path id="hid" d="M22,15 L28,15 L28,25 L22,25 Z" fill="#ff0000"/>
<path id="top" d="M21,12 L29,12 L29,28 L21,28 Z" fill="#ffff00"/></svg>""")
        items = ov.collect(r)
        changes, _ = ov.plan_knockouts(items, STD, uu=1.0)
        acts = {c.id: c.action for c in changes}
        assert acts["bg"] == "knockout" and acts["hid"] == "remove"
        reps = ov.apply(r, items, changes)
        bg = next(x for x in reps if x["id"] == "bg")
        assert bg["split_into"] == ["bg", "bg_part1"]
        ids = [e.get("id") for e in r.iter() if e.get("id")]
        assert "hid" not in ids and ids.index("bg") + 1 == ids.index("bg_part1")

    def test_open_stitching_hides_nothing(self):
        for attr in ('inkstitch:fill_method="meander_fill"', 'inkstitch:row_spacing_mm="1.5"'):
            r = _root(LAYERS.replace('id="top"', f'id="top" {attr}'))
            changes, _ = ov.plan_knockouts(ov.collect(r), STD, uu=1.0)
            assert changes == [], attr

    def test_small_hidden_area_left_alone(self):
        r = _root(HEAD + """
<path id="bg" d="M5,5 L45,5 L45,35 L5,35 Z" fill="#00ff00"/>
<path id="dot" d="M20,20 L22,20 L22,22 L20,22 Z" fill="#0000ff"/></svg>""")
        assert ov.plan_knockouts(ov.collect(r), STD, uu=1.0)[0] == []

    def test_overlap_then_knockout_keeps_the_seam(self):
        r = _root(BUTT)
        items = ov.collect(r)
        ov.plan_overlaps(items, STD, uu=1.0)
        changes, _ = ov.plan_knockouts(items, STD, uu=1.0, min_area_mm2=0)
        # red's 0.4 mm underlap under blue is next to red's visible part: it stays
        assert changes == []


def _blocks(project):
    from cli_anything_inkstitch.artifact.design_model import (extract_stitch_blocks,
                                                              stitch_plan_svg)
    return extract_stitch_blocks(stitch_plan_svg(project))["blocks"]


def _points(block):
    return [tuple(q) for path in block["paths"] for q in path]


def test_min_width_leaves_a_ring_whole_and_still_cuts_the_wide_fill(tmp_path):
    p, svg = _proj(tmp_path, HEAD + """
<path id="wide" d="M2,2 L42,2 L42,32 L2,32 Z" fill="#00ff00"/>
<path id="bar" d="M5,14 L40,14 L40,18 L5,18 Z" fill="#ff0000"/>
<path id="top" d="M15,8 L30,8 L30,25 L15,25 Z" fill="#0000ff"/></svg>""")
    def cut(*extra):
        out = json.loads(_cli("tools", "auto-knockout", "--project", p, "--no-verify", "--dry-run", *extra).stdout)
        return sorted(c["id"] for c in out["changes"]), {s["id"]: s["why"] for s in out.get("skipped", [])}
    assert cut()[0] == ["bar", "wide"]
    changed, skipped = cut("--min-width-mm", "7")
    assert changed == ["wide"] and "narrower than 7 mm" in skipped["bar"]


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
class TestEngineDifferential:
    def test_overlap_moves_the_needle_under_the_neighbour(self, tmp_path):
        p, _ = _proj(tmp_path, BUTT)
        red_before = max(x for x, _ in _points(_blocks(p)[0]))
        assert _cli("tools", "auto-overlap", "--project", p).exit_code == 0
        red_after = max(x for x, _ in _points(_blocks(p)[0]))
        # user unit = 1 mm: before the rows end at the seam, after 0.4 mm under blue
        assert red_before < 25.1
        assert red_after > 25.3

    def test_knockout_takes_the_needle_out_of_the_hidden_area(self, tmp_path):
        p, _ = _proj(tmp_path, LAYERS)
        inner = Polygon([(16, 11), (34, 11), (34, 29), (16, 29)])

        def bg_inside():
            from shapely.geometry import Point
            pts = _points(_blocks(p)[0])
            return len(pts), sum(inner.contains(Point(q)) for q in pts)

        n_before, in_before = bg_inside()
        assert _cli("tools", "auto-knockout", "--project", p).exit_code == 0
        n_after, in_after = bg_inside()
        assert in_before > 100 and in_after == 0
        assert n_after < n_before

    def test_engine_judges_each_cut(self, tmp_path):
        """A small hole inside a fill costs the engine more travel than the rows it
        saves (8 mm: 1965 -> 1989 stitches); a large one pays (20 mm: 1965 -> 1732)."""
        def run(side):
            lo, hi = 25 - side / 2, 25 + side / 2
            top = (f'<path id="top" d="M{lo},{20 - side / 2} L{hi},{20 - side / 2} '
                   f'L{hi},{20 + side / 2} L{lo},{20 + side / 2} Z" fill="#0000ff"/>')
            d = tmp_path / str(side)
            d.mkdir()
            p, svg = _proj(d, HEAD + '<path id="bg" d="M5,5 L45,5 L45,35 L5,35 Z" '
                                    f'fill="#00ff00"/>{top}</svg>')
            before = svg.read_text()
            out = json.loads(_cli("tools", "auto-knockout", "--project", p).stdout)
            return out, svg.read_text() != before
        out, changed = run(6)
        assert out["changes"] == [] and not changed
        (rej,) = out["not_worth_it"]
        assert rej["stitches_after"] >= rej["stitches_before"]
        out, changed = run(20)
        (kept,) = out["changes"]
        assert changed and kept["stitches_after"] < kept["stitches_before"]
