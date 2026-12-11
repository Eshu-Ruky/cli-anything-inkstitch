"""P7-4: branching — hidden travel runs instead of trims (embroidery/branching.py).

The differential (CLAUDE.md rule 3): the same design sequenced with and
without --branch must sew differently in the engine — the trims between
units of one colour go, and every needle segment the travel adds lies under
stitching sewn later. The measurement is checked against a control first
(rule 4a): a travel drawn straight across open fabric must be reported as
exposed by the very same function.
"""

from __future__ import annotations

import json
import math

import pytest
from click.testing import CliRunner
from lxml import etree

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root

NS = ('xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace" '
      'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape"')
V4 = '<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'
MM = 96 / 25.4
needs_engine = pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")


def _cli(*a):
    return CliRunner().invoke(root, ["--json", *a])


def _doc(body, *, size_mm=100, viewbox=None, wrap=None):
    vb = viewbox or f"0 0 {size_mm * MM:.3f} {size_mm * MM:.3f}"
    if wrap:
        body = f'<g id="layer" transform="{wrap}">{body}</g>'
    return f'<svg {NS} width="{size_mm}mm" height="{size_mm}mm" viewBox="{vb}">{V4}{body}</svg>'


def _project(tmp_path, svg_text, name="d"):
    svg = tmp_path / f"{name}.svg"
    svg.write_text(svg_text)
    proj = str(tmp_path / f"{name}.json")
    assert _cli("document", "open", "--project", proj, "--svg", str(svg)).exit_code == 0
    return proj, svg


def flower(centre=True, trims=True, centre_color="#f2c200"):
    """Six red petal fills, each reaching under a centre disc sewn after them."""
    cx = cy = 50 * MM
    out = []
    for i in range(6):
        a = i * 60
        ex, ey = cx + 16 * MM * math.cos(math.radians(a)), cy + 16 * MM * math.sin(math.radians(a))
        t = ' inkstitch:trim_after="True"' if trims else ""
        out.append(f'<ellipse id="petal{i}" cx="{ex:.2f}" cy="{ey:.2f}" rx="{9.1 * MM:.2f}" '
                   f'ry="{4.8 * MM:.2f}" transform="rotate({a} {ex:.2f} {ey:.2f})" fill="#cc2222"{t}/>')
    if centre:
        out.append(f'<circle id="centre" cx="{cx:.2f}" cy="{cy:.2f}" r="{11 * MM:.2f}" fill="{centre_color}"/>')
    return "".join(out)


def _ids(svg, prefix):
    return [e.get("id") for e in etree.parse(str(svg)).getroot().iter()
            if (e.get("id") or "").startswith(prefix)]


def _branch(proj, *extra):
    r = _cli("tools", "sequence", "--project", proj, "--branch", *extra)
    assert r.exit_code == 0, r.output
    return json.loads(r.output)


# ------------------------------------------------------------- no engine

def test_route_goes_round_the_corner_and_stays_hidden():
    """An L of hidden ground: the straight line leaves it, the route must not."""
    from shapely.geometry import LineString, Point, box

    from cli_anything_inkstitch.embroidery.branching import route
    hidden = box(0, 0, 10, 2).union(box(8, 0, 10, 10))          # L, 2 wide
    r = route((False, None, (1, 1)), (False, None, (9, 9)), hidden,
              uu_per_mm=1.0, inset_mm=0.5, gap_mm=1.0, max_travel_mm=100)
    line = LineString(r["points"])
    assert hidden.buffer(-0.25).covers(line)
    assert r["length_mm"] > Point(1, 1).distance(Point(9, 9))   # went round, not across


def test_route_refuses_open_fabric_and_overlong_routes():
    from shapely.geometry import box

    from cli_anything_inkstitch.embroidery.branching import route
    two_islands = box(0, 0, 4, 4).union(box(10, 0, 14, 4))
    r = route((False, None, (2, 2)), (False, None, (12, 2)), two_islands,
              uu_per_mm=1.0, inset_mm=0.5, gap_mm=1.0, max_travel_mm=100)
    assert "reason" in r
    r = route((False, None, (1, 1)), (False, None, (49, 1)), box(0, 0, 50, 2),
              uu_per_mm=1.0, inset_mm=0.5, gap_mm=1.0, max_travel_mm=20)
    assert "over the 20 mm limit" in r["reason"]


def test_flower_branches_under_the_later_centre(tmp_path):
    proj, svg = _project(tmp_path, _doc(flower()))
    out = _branch(proj, "--keep-order")
    b = out["branch"]
    assert len(b["travels"]) == 5 and b["replaced_trims"] == 5
    root_ = etree.parse(str(svg)).getroot()
    trimmed = [e.get("id") for e in root_.iter()
               if e.get("{http://inkstitch.org/namespace}trim_after") == "True"]
    assert trimmed == ["petal5"]                        # the run's boundary keeps its trim
    # document order: each travel sits right after the petal it leaves
    order = [e.get("id") for e in root_ if e.get("id")]
    assert order[:4] == ["petal0", "branch_travel_1", "petal1", "branch_travel_2"]


def test_nothing_later_means_nothing_changes(tmp_path):
    proj, svg = _project(tmp_path, _doc(flower(centre=False)))
    before = svg.read_bytes()
    b = _branch(proj, "--keep-order")["branch"]
    assert b["travels"] == [] and len(b["not_branched"]) == 5
    assert svg.read_bytes() == before


def test_same_color_only_refuses_a_different_colour_cover(tmp_path):
    proj, _ = _project(tmp_path, _doc(flower()))
    assert _branch(proj, "--keep-order", "--same-color-only")["branch"]["travels"] == []
    proj2, _ = _project(tmp_path, _doc(flower(centre_color="#cc2222")), name="same")
    # the centre is now the run's own last unit: it still hides the five
    # travels, and the last petal joins it too (a 1.5 mm step inside it)
    travels = _branch(proj2, "--keep-order", "--same-color-only")["branch"]["travels"]
    assert len(travels) == 6 and travels[-1]["to"] == "centre"


def test_rerun_is_identical_and_undo_restores(tmp_path):
    proj, svg = _project(tmp_path, _doc(flower()))
    original = svg.read_bytes()
    _branch(proj)
    once = svg.read_bytes()
    out = _branch(proj)
    assert out["branch"]["stripped_old_travels"] == 5
    assert svg.read_bytes() == once
    assert _cli("session", "undo", "--project", proj).exit_code == 0
    assert svg.read_bytes() == original


def test_strip_puts_the_trims_back(tmp_path):
    from cli_anything_inkstitch.embroidery.branching import strip
    proj, svg = _project(tmp_path, _doc(flower()))
    _branch(proj, "--keep-order")
    tree = etree.parse(str(svg))
    assert strip(tree.getroot()) == 5
    trimmed = [e.get("id") for e in tree.getroot().iter()
               if e.get("{http://inkstitch.org/namespace}trim_after") == "True"]
    assert trimmed == [f"petal{i}" for i in range(6)]


def test_mm_document_with_group_transform_plans_the_same_travel(tmp_path):
    """CLAUDE.md rule 5: a non-px document must give the same travel in mm,
    and its coordinates must be written in the group's own space."""
    from cli_anything_inkstitch.embroidery.branching import _subpaths_root
    px_proj, _ = _project(tmp_path, _doc(flower()), name="px")
    mm_proj, mm_svg = _project(
        tmp_path, _doc(flower(), viewbox="0 0 100 100", wrap="translate(5,3) scale(0.2645833)"),
        name="mm")
    a = [t["length_mm"] for t in _branch(px_proj, "--keep-order")["branch"]["travels"]]
    b = [t["length_mm"] for t in _branch(mm_proj, "--keep-order")["branch"]["travels"]]
    assert a == pytest.approx(b, abs=0.05)
    root_ = etree.parse(str(mm_svg)).getroot()
    travel = root_.find(".//*[@id='branch_travel_1']")
    centre = root_.find(".//*[@id='centre']")
    assert travel.getparent().get("id") == "layer"
    from shapely.geometry import Point
    from cli_anything_inkstitch.embroidery.branching import coverage
    disc = coverage(centre, 1.0)                         # mm document: 1 uu = 1 mm
    end = _subpaths_root(travel, 0.1)[0][-1]
    assert disc.buffer(0.5).contains(Point(end))       # both in root (mm) space


def test_auto_order_keeps_the_cover_for_last(tmp_path):
    """A sun drawn disc-first: branching sews the rays first so the disc can
    hide every travel between them."""
    cx = cy = 50 * MM
    body = [f'<circle id="disc" cx="{cx:.2f}" cy="{cy:.2f}" r="{12 * MM:.2f}" fill="#f2b000" '
            'inkstitch:trim_after="True"/>']
    for i in (3, 0, 6, 1, 7, 4, 2, 5):
        a = math.radians(i * 45)
        ux, uy, w = math.cos(a), math.sin(a), 1.6 * MM

        def p(r, s):
            return cx + ux * r - uy * s * w, cy + uy * r + ux * s * w
        (x0, y0), (x1, y1) = p(10 * MM, 1), p(24 * MM, 0.3)
        (x2, y2), (x3, y3) = p(10 * MM, -1), p(24 * MM, -0.3)
        body.append(f'<path id="ray{i}" d="M {x0:.2f},{y0:.2f} L {x1:.2f},{y1:.2f} '
                    f'M {x2:.2f},{y2:.2f} L {x3:.2f},{y3:.2f}" style="fill:none;stroke:#f2b000;'
                    'stroke-width:1" inkstitch:satin_column="True" inkstitch:trim_after="True"/>')
    proj, svg = _project(tmp_path, _doc("".join(body)))
    b = _branch(proj)["branch"]
    assert len(b["travels"]) == 8
    order = b["runs_reordered"][0]["order"]
    assert order[-1] == "disc"
    # neighbours sew next to each other: each step is one ray (45 degrees) round
    rays = [int(o[3:]) for o in order[:-1]]
    assert all((b_ - a_) % 8 in (1, 7) for a_, b_ in zip(rays, rays[1:]))


def test_cap_order_is_kept_and_branched(tmp_path):
    def sq(i, x, y):
        return (f'<rect id="{i}" x="{x}" y="{y}" width="8" height="8" fill="#ff0000" '
                'inkstitch:trim_after="True"/>')
    body = (sq("tl", 10, 10) + sq("tc", 46, 10) + sq("tr", 82, 10) +
            sq("bl", 10, 40) + sq("bc", 46, 40) + sq("br", 82, 40) +
            '<rect id="band" x="5" y="5" width="90" height="48" fill="#0000ff"/>')
    proj, svg = _project(tmp_path, f'<svg {NS} width="100mm" height="60mm" viewBox="0 0 100 60">{V4}{body}</svg>')
    r = _cli("tools", "sequence", "--project", proj, "--cap", "--branch")
    assert r.exit_code == 0, r.output
    out = json.loads(r.output)
    squares = [i for i in _ids(svg, "") if i in {"tl", "tc", "tr", "bl", "bc", "br"}]
    assert squares == ["bc", "bl", "br", "tc", "tl", "tr"]          # sequence --cap order
    # centre-out crosses the row twice (left end to right end, 72 mm under
    # the band): over the 60 mm default those keep their trims
    assert len(out["branch"]["travels"]) == 3
    assert {(n["from"], n["to"]) for n in out["branch"]["not_branched"]} == {("bl", "br"), ("tl", "tr")}
    r = _cli("tools", "sequence", "--project", proj, "--cap", "--branch", "--max-travel-mm", "100")
    assert len(json.loads(r.output)["branch"]["travels"]) == 5
    # --cap on its own afterwards leaves the branched run alone and says so
    r = _cli("tools", "sequence", "--project", proj, "--cap")
    assert json.loads(r.output)["moved"] == 0 and "note" in json.loads(r.output)


def test_dry_run_changes_nothing(tmp_path):
    proj, svg = _project(tmp_path, _doc(flower()))
    before = svg.read_bytes()
    out = _branch(proj, "--dry-run")
    assert out["would_change"] and len(out["branch"]["travels"]) == 5
    assert svg.read_bytes() == before


# ---------------------------------------------------------------- engine

def _exposure(proj, svg, art_prefix, cover_ids):
    """Needle segments of the first colour block that leave the art, split
    into those under the named later cover and those on open fabric (mm)."""
    from shapely.geometry import LineString
    from shapely.ops import unary_union

    from cli_anything_inkstitch.artifact.design_model import extract_stitch_blocks, stitch_plan_svg
    from cli_anything_inkstitch.embroidery.branching import _uu_per_mm, coverage
    root_ = etree.parse(str(svg)).getroot()
    uu = _uu_per_mm(root_)
    art = unary_union([coverage(e, uu) for e in root_.iter()
                       if (e.get("id") or "").startswith(art_prefix)])
    hide = unary_union([coverage(root_.find(f".//*[@id='{i}']"), uu) for i in cover_ids])
    block = extract_stitch_blocks(stitch_plan_svg(proj))["blocks"][0]
    exposed = hidden = 0.0
    for path in block["paths"]:
        for p, q in zip(path, path[1:]):
            out = LineString([p, q]).difference(art.buffer(0.3 * uu)) if p != q else None
            if out is None or out.is_empty:
                continue
            vis = out.difference(hide.buffer(-0.1 * uu)).length / uu
            exposed += vis
            hidden += out.length / uu - vis
    return {"jumps": len(block["jumps"]), "exposed_mm": exposed, "hidden_mm": hidden}


@needs_engine
def test_engine_sews_the_travel_under_the_centre_not_across_fabric(tmp_path):
    before, b_svg = _project(tmp_path, _doc(flower()), name="before")
    after, a_svg = _project(tmp_path, _doc(flower()), name="after")
    _branch(after, "--keep-order")
    # control for the measurement: a red travel drawn across open fabric
    bad_body = flower(trims=False).replace(
        '<ellipse id="petal1"',
        '<path id="bad" d="M 280,189 L 236,270" style="fill:none;stroke:#cc2222;stroke-width:0.26"/>'
        '<ellipse id="petal1"')
    bad, bad_svg = _project(tmp_path, _doc(bad_body), name="bad")

    m_bad = _exposure(bad, bad_svg, "petal", ["centre"])
    assert m_bad["exposed_mm"] > 10, m_bad                  # the measurement sees it
    m_before = _exposure(before, b_svg, "petal", ["centre"])
    m_after = _exposure(after, a_svg, "petal", ["centre"])
    assert m_before["jumps"] == 5 and m_before["hidden_mm"] == 0
    assert m_after["jumps"] == 0                            # the plans differ: no trims/jumps
    assert m_after["exposed_mm"] < 0.2, m_after             # and nothing lies on open fabric
    assert m_after["hidden_mm"] > 10                        # the travel is really there, buried


@needs_engine
def test_engine_trims_drop_on_the_sun(tmp_path):
    import pyembroidery as pe
    from cli_anything_inkstitch.artifact.design_model import extract_stitch_blocks, stitch_plan_svg
    cx = cy = 50 * MM
    body = [f'<circle id="disc" cx="{cx:.2f}" cy="{cy:.2f}" r="{12 * MM:.2f}" fill="#f2b000" '
            'inkstitch:trim_after="True"/>']
    for i in range(8):
        a = math.radians(i * 45)
        ux, uy, w = math.cos(a), math.sin(a), 1.6 * MM

        def p(r, s):
            return cx + ux * r - uy * s * w, cy + uy * r + ux * s * w
        (x0, y0), (x1, y1) = p(10 * MM, 1), p(24 * MM, 0.3)
        (x2, y2), (x3, y3) = p(10 * MM, -1), p(24 * MM, -0.3)
        body.append(f'<path id="ray{i}" d="M {x0:.2f},{y0:.2f} L {x1:.2f},{y1:.2f} '
                    f'M {x2:.2f},{y2:.2f} L {x3:.2f},{y3:.2f}" style="fill:none;stroke:#f2b000;'
                    'stroke-width:1" inkstitch:satin_column="True" inkstitch:trim_after="True"/>')

    def trims(proj, tmp):
        out = tmp / "o.dst"
        r = _cli("export", "file", "--project", proj, "--format", "dst", "--out", str(out),
                 "--no-engine-check")
        assert r.exit_code == 0, r.output
        return sum(1 for s in pe.read(str(out)).stitches if s[2] & pe.COMMAND_MASK == pe.TRIM)

    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    before, _ = _project(tmp_path / "a", _doc("".join(body)))
    after, a_svg = _project(tmp_path / "b", _doc("".join(body)))
    assert len(_branch(after)["branch"]["travels"]) == 8
    t0, t1 = trims(before, tmp_path / "a"), trims(after, tmp_path / "b")
    assert t1 < t0 and t1 <= 1, (t0, t1)
    # every needle drop stays on the sun: no travel across open fabric
    from shapely.geometry import LineString
    from shapely.ops import unary_union

    from cli_anything_inkstitch.embroidery.branching import coverage
    root_ = etree.parse(str(a_svg)).getroot()
    art = unary_union([coverage(e, MM) for e in root_.iter()
                       if (e.get("id") or "").startswith(("ray", "disc"))]).buffer(0.4 * MM)
    plan = extract_stitch_blocks(stitch_plan_svg(after))["blocks"]
    assert len(plan[0]["jumps"]) == 0
    off = sum(LineString([p, q]).difference(art).length for path in plan[0]["paths"]
              for p, q in zip(path, path[1:]) if p != q) / MM
    assert off < 0.2, off
