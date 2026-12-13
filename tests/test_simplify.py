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
