"""P9-2l: `tools simplify` — fewer threads, no unsewable details, fewer trims,
with a before/after table read from the machine file the engine writes.

The table is itself a measurement (CLAUDE.md 4a), so it is checked against a
control whose answer is known: with every step off the two rows must match,
and the "after" row must equal what a real export of the result decodes to.
"""

from __future__ import annotations

import hashlib
import json
import pathlib

import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.embroidery import simplify as S
from cli_anything_inkstitch.engine_output import decode_machine_file

needs_binary = pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
NS = 'xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"'
V4 = '<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'
K = 96 / 25.4          # px-unit document: 1 mm = K user units


def _cli(*a):
    return CliRunner().invoke(root, ["--json", *a])


def _ok(*a):
    r = _cli(*a)
    assert r.exit_code == 0, r.output
    return json.loads(r.stdout)


def _mm(*xs):
    return " ".join(f"{x * K:.3f}" for x in xs)


# two close reds sewn one after the other, then blue; the first red run is
# trimmed before a 1 mm gap to the second; a 1 x 1 mm speck nobody can sew
DESIGN = (
    f'<path id="r1" d="M {_mm(10, 10)} L {_mm(30, 10)}" style="fill:none;stroke:#cc0000;'
    f'stroke-width:{0.3 * K:.3f}" inkstitch:trim_after="True"/>'
    f'<path id="r2" d="M {_mm(31, 10)} L {_mm(50, 10)}" style="fill:none;stroke:#d81010;'
    f'stroke-width:{0.3 * K:.3f}"/>'
    f'<path id="speck" d="M {_mm(60, 40)} h {_mm(1)} v {_mm(1)} h {_mm(-1)} Z" '
    'style="fill:#0000cc;stroke:none"/>'
    f'<path id="blue" d="M {_mm(60, 10)} H {_mm(80)} V {_mm(30)} H {_mm(60)} Z" '
    'style="fill:#0000cc;stroke:none"/>'
)


def _project(tmp_path, name="d"):
    svg = tmp_path / f"{name}.svg"
    svg.write_text(f'<svg {NS} width="100mm" height="60mm" viewBox="0 0 {100 * K:.4f} '
                   f'{60 * K:.4f}">{V4}{DESIGN}</svg>')
    proj = str(tmp_path / f"{name}.json")
    _ok("document", "open", "--project", proj, "--svg", str(svg))
    return proj, svg


def _sha(p):
    return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()


def _row(payload, key):
    r = next(x for x in payload["table"] if x["measure"] == key)
    return r["before"], r["after"]


# ---- pure parts ----

def test_merge_keeps_the_thread_that_sews_more():
    threads = [{"rgb": "#cc0000", "stitches": 100}, {"rgb": "#d81010", "stitches": 500},
               {"rgb": "#0000cc", "stitches": 50}]
    mapping, steps = S.merge_plan(threads, 2)
    assert mapping == {"#cc0000": "#d81010"}
    assert steps[0]["stitches_moved"] == 100


def test_merge_chains():
    threads = [{"rgb": "#ff0000", "stitches": 10}, {"rgb": "#f00000", "stitches": 20},
               {"rgb": "#0000ff", "stitches": 30}, {"rgb": "#000000", "stitches": 5}]
    mapping, _ = S.merge_plan(threads, 1)
    assert set(mapping.values()) == {"#0000ff"} and len(mapping) == 3


def test_recolor_style_and_attributes():
    from lxml import etree
    svg = etree.fromstring(f'<svg {NS}><path id="a" style="fill:#C00;stroke:none"/>'
                           '<path id="b" fill="#cc0000"/><path id="c" style="fill:#00f"/></svg>')
    assert S.recolor(svg, {"#cc0000": "#123456"}) == ["a", "b"]
    assert "fill:#123456" in svg[0].get("style") and svg[1].get("fill") == "#123456"


# ---- against the engine ----

@needs_binary
def test_dry_run_table_and_nothing_changed(tmp_path):
    proj, svg = _project(tmp_path)
    before = _sha(svg)
    p = _ok("tools", "simplify", "--project", proj, "--threads", "2", "--dry-run")
    assert _sha(svg) == before and p["changed"]
    assert _row(p, "threads") == (3, 2)
    assert _row(p, "color_changes") == (2, 1)      # the reds now sew as one block
    b, a = _row(p, "trims")
    assert a < b                                    # the 1 mm gap is sewn through
    assert p["steps"]["cleanup"]["removed"] == ["speck"]
    assert p["steps"]["trims"]["stripped"] == ["r1"]


@needs_binary
def test_after_row_is_what_the_result_exports(tmp_path):
    proj, svg = _project(tmp_path)
    p = _ok("tools", "simplify", "--project", proj, "--threads", "2")
    out = str(tmp_path / "after.dst")
    _ok("export", "file", "--project", proj, "--format", "dst", "--out", out,
        "--no-engine-check")
    dec = decode_machine_file(out)
    for key in ("color_changes", "trims", "jumps", "stitches"):
        assert _row(p, key)[1] == dec[key], key
    # one undo step brings the design back
    _ok("session", "undo", "--project", proj)
    text = svg.read_text()
    assert 'id="speck"' in text and "#d81010" in text and 'trim_after="True"' in text


@needs_binary
def test_control_with_every_step_off_measures_the_same_twice(tmp_path):
    proj, svg = _project(tmp_path)
    before = _sha(svg)
    p = _ok("tools", "simplify", "--project", proj, "--no-cleanup", "--no-trims")
    assert not p["changed"] and _sha(svg) == before
    for row in p["table"]:
        assert row["before"] == row["after"], row


def _two_blues(gap_mm):
    x2 = 30 + gap_mm
    return (f'<path id="b1" d="M {_mm(10, 10)} H {_mm(30)} V {_mm(30)} H {_mm(10)} Z" '
            'style="fill:#1428aa;stroke:none"/>'
            f'<path id="b2" d="M {_mm(x2, 10)} H {_mm(x2 + 20)} V {_mm(30)} H {_mm(x2)} Z" '
            'style="fill:#2846c8;stroke:none"/>')


def _plan_sews_between(proj, a, b):
    """True when the engine's plan has one continuous section (no needle-up)
    with consecutive drops near `a` then `b` (mm): the thread runs a->b."""
    import math

    from cli_anything_inkstitch.artifact.design_model import (extract_stitch_blocks,
                                                               stitch_plan_svg)
    k = 25.4 / 96
    for blk in extract_stitch_blocks(stitch_plan_svg(proj))["blocks"]:
        for path in blk["paths"]:
            for p, q in zip(path, path[1:]):
                if math.dist([p[0] * k, p[1] * k], a) < 0.6 and \
                        math.dist([q[0] * k, q[1] * k], b) < 0.6:
                    return True
    return False


@needs_binary
@pytest.mark.parametrize("gap_mm,through", [(1.5, True), (10.0, False)])
def test_merge_reports_the_travel_it_creates(tmp_path, gap_mm, through):
    svg = tmp_path / "b.svg"
    svg.write_text(f'<svg {NS} width="100mm" height="60mm" viewBox="0 0 {100 * K:.4f} '
                   f'{60 * K:.4f}">{V4}{_two_blues(gap_mm)}</svg>')
    proj = str(tmp_path / "b.json")
    _ok("document", "open", "--project", proj, "--svg", str(svg))
    p = _ok("tools", "simplify", "--project", proj, "--threads", "1", "--no-cleanup",
            "--no-trims")
    (join,) = p["steps"]["threads"]["new_connections"]
    assert join["sewn_through"] is through
    assert bool(p.get("warnings")) is through
    # check the report against the engine's plan of the result: a sewn-through
    # join is one needle-down stitch from the reported start to the reported end
    assert _plan_sews_between(proj, join["from_mm"], join["to_mm"]) is through


class TestLightThread:
    """The plan draws light thread darker (lib/threads/color.py visible_on_white)."""

    def test_white_is_found_again(self):
        colors = {"#ffffff", "#c8102e", "#1f3a5f"}
        assert S.element_color_of("#d8d8d8", colors) == "#ffffff"
        assert S.element_color_of("#c8102d", colors) == "#c8102e"
        assert S.element_color_of("#00aa00", colors) == "#00aa00"      # nothing near it

    def test_a_grey_of_its_own_wins_over_white(self):
        assert S.element_color_of("#d8d8d8", {"#ffffff", "#d8d8d8"}) == "#d8d8d8"

    @needs_binary
    def test_stats_name_the_thread_that_sews(self, tmp_path):
        svg = tmp_path / "d.svg"
        svg.write_text(f'<svg {NS} width="200" height="100" viewBox="0 0 200 100">{V4}'
                       '<rect id="a" x="10" y="10" width="60" height="60" fill="#F8FAFC"/>'
                       '<rect id="b" x="90" y="10" width="60" height="60" fill="#c8102e"/></svg>')
        p = str(tmp_path / "p.json")
        assert _cli("document", "open", "--project", p, "--svg", str(svg)).exit_code == 0
        r = _cli("preview", "stats", "--project", p)
        assert r.exit_code == 0, r.output
        assert [s["rgb"] for s in json.loads(r.stdout)["color_stops"]] == ["#F8FAFC", "#C8102E"]
