"""P9-2i: machine profiles (`document set-machine`, `list-machines`, lint).

Engine facts behind the checks, each proven against the binary here:
* the longest stitch one record of a format holds is pyembroidery's writer
  MAX_STITCH_DISTANCE: the same 15 mm satin keeps 15 mm stitches in PES and
  none over 12.1 mm in DST, with the same thread length;
* a profile's shortest stitch reaches the engine through the SVG metadata
  min_stitch_len_mm (lib/extensions/output.py -> color_block.py
  filter_duplicate_stitches): the same 0.3 mm manual run loses its stitches
  with the machine set and keeps them with --keep-min-stitch.
"""

from __future__ import annotations

import json

import pytest
from click.testing import CliRunner
from lxml import etree

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.embroidery import machines as M
from cli_anything_inkstitch.engine_output import decode_machine_file
from cli_anything_inkstitch.svg.document import get_inkstitch_metadata

needs_binary = pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
NS = ('xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace" '
      'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape"')
V4 = '<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'


def _cli(*a):
    return CliRunner().invoke(root, ["--json", *a])


def _project(tmp_path, body, w=200, h=100, name="d"):
    svg = tmp_path / f"{name}.svg"
    svg.write_text(f'<svg {NS} width="{w}mm" height="{h}mm" viewBox="0 0 {w} {h}">{V4}{body}</svg>')
    proj = str(tmp_path / f"{name}.json")
    r = _cli("document", "open", "--project", proj, "--svg", str(svg))
    assert r.exit_code == 0, r.output
    return proj, svg


def _ok(*a):
    r = _cli(*a)
    assert r.exit_code == 0, r.output
    return json.loads(r.stdout)


SQUARE = '<path id="sq" d="M 10,10 H 20 V 20 H 10 Z" style="fill:#c00;stroke:none"/>'


# ---- the profile data ----

def test_every_profile_reads():
    ps = M.profiles()
    assert len(ps) == 91
    for p in ps:
        rec = M.machine_record(p)
        assert rec["hoops"], p["id"]
        assert p["default_hoop"] in [h["name"] for h in rec["hoops"]], p["id"]
        assert p["source"], p["id"]


def test_record_limits_are_mined_from_the_writers():
    assert M.writer_limits("dst")["max_stitch_mm"] == 12.1
    assert M.writer_limits("jef")["max_stitch_mm"] == 12.7
    assert M.writer_limits("pes")["max_stitch_mm"] == 204.7
    assert M.writer_limits("pen") is None          # no writer: the engine can't write it


def test_find_by_id_or_unique_name():
    assert M.find("tajima-sai")["id"] == "tajima-sai"
    assert M.find("Ricoma")["id"] == "ricoma-em-1010"
    with pytest.raises(LookupError, match="match"):
        M.find("brother")
    with pytest.raises(LookupError, match="no machine"):
        M.find("no-such-machine")


def test_smallest_hoop_and_rotation():
    hoops = [M.parse_hoop(h) for h in ("300x400", "200x300", "130x180", "100x100")]
    fit = M.fit_hoops(150, 60, hoops)
    assert fit[0]["name"] == "130x180" and fit[0]["rotated"]
    assert M.fit_hoops(90, 90, hoops)[0]["name"] == "100x100"
    assert M.fit_hoops(500, 500, hoops) == []


def test_list_machines_filters(tmp_path):
    p = _ok("document", "list-machines", "--brand", "tajima")
    assert {m["id"] for m in p["machines"]} == {"tajima-sai", "tajima-tmez-sc"}
    p = _ok("document", "list-machines", "--fits", "250x150", "--brand", "brother")
    assert p["machines"] and all(m["smallest_hoop"] for m in p["machines"])
    assert "brother-4x4" not in {m["id"] for m in p["machines"]}


# ---- set-machine (no engine) ----

def test_set_machine_sets_hoop_target_and_min_stitch(tmp_path):
    proj, svg = _project(tmp_path, SQUARE)
    p = _ok("document", "set-machine", "brother-pr", "--project", proj)
    assert p["hoop"]["name"] == "300x200"
    assert p["machine_target"] == "pes"
    assert p["min_stitch_len_mm"] == 0.4
    assert get_inkstitch_metadata(etree.parse(str(svg)), "min_stitch_len_mm") == 0.4
    assert p["warnings"]             # untested profile says so


def test_set_machine_is_one_undo_step(tmp_path):
    proj, svg = _project(tmp_path, SQUARE)
    was = get_inkstitch_metadata(etree.parse(str(svg)), "min_stitch_len_mm")
    assert was != 0.4
    _ok("document", "set-machine", "commercial-dst", "--project", proj, "--hoop", "130x180")
    _ok("session", "undo", "--project", proj)
    session = json.loads((tmp_path / "d.json").read_text())["session"]
    assert session["hoop"]["name"] == "100x100"
    assert "machine" not in session or session["machine"] is None
    # the engine-read metadata goes too, not just the session key: back to
    # the session's value, which is the engine's own default (0.1 mm,
    # lib/utils/settings.py DEFAULT_SETTINGS) when the SVG had none
    assert get_inkstitch_metadata(etree.parse(str(svg)), "min_stitch_len_mm") in (was, 0.1)
    _ok("session", "redo", "--project", proj)
    assert get_inkstitch_metadata(etree.parse(str(svg)), "min_stitch_len_mm") == 0.4


def test_unknown_hoop_and_keep_min_stitch(tmp_path):
    proj, svg = _project(tmp_path, SQUARE)
    r = _cli("document", "set-machine", "tajima-sai", "--project", proj, "--hoop", "999x999")
    assert r.exit_code != 0 and "no 999x999 hoop" in r.output
    was = get_inkstitch_metadata(etree.parse(str(svg)), "min_stitch_len_mm")
    p = _ok("document", "set-machine", "brother-pr", "--project", proj, "--keep-min-stitch")
    assert p["min_stitch_len_mm"] != 0.4
    assert get_inkstitch_metadata(etree.parse(str(svg)), "min_stitch_len_mm") == was


def test_custom_machine(tmp_path):
    proj, _svg = _project(tmp_path, SQUARE)
    p = _ok("document", "set-machine", "my shop", "--project", proj,
            "--hoops", "360x200,150x150", "--format", "dst")
    assert p["machine"]["name"] == "my shop"
    assert p["hoop"]["name"] == "360x200" and p["machine_target"] == "dst"
    r = _cli("document", "set-machine", "x", "--project", proj, "--hoops", "10x10")
    assert r.exit_code != 0 and "--format" in r.output


# ---- against the engine ----

def _satin(width_mm, length_mm=30, x0=20, y0=20):
    """A straight satin column `width_mm` wide, underlay off."""
    x1 = x0 + width_mm
    rungs = " ".join(f"M {x0 - 1},{y0 + t} H {x1 + 1}" for t in (5, length_mm - 5))
    return (f'<path id="sat" d="M {x0},{y0} V {y0 + length_mm} M {x1},{y0} V {y0 + length_mm} '
            f'{rungs}" style="fill:none;stroke:#000;stroke-width:0.3" '
            'inkstitch:satin_column="True" inkstitch:center_walk_underlay="False" '
            'inkstitch:contour_underlay="False" inkstitch:zigzag_underlay="False"/>')


@needs_binary
def test_record_limit_is_what_the_engine_writes(tmp_path):
    proj, _svg = _project(tmp_path, _satin(15))
    got = {}
    for fmt in ("pes", "dst"):
        out = str(tmp_path / f"out.{fmt}")
        _ok("export", "file", "--project", proj, "--format", fmt, "--out", out,
            "--no-engine-check")
        got[fmt] = decode_machine_file(out)
    # the control: PES holds the 15 mm stitch whole
    assert got["pes"]["longest_stitch_mm"] > 14.5
    # DST cannot: no record over the mined 12.1 mm, same thread on the fabric
    assert got["dst"]["longest_stitch_mm"] <= M.writer_limits("dst")["max_stitch_mm"]
    assert abs(got["dst"]["longest_thread_mm"] - got["pes"]["longest_thread_mm"]) < 0.3


@needs_binary
def test_lint_names_the_smallest_hoop_and_the_record_limit(tmp_path):
    proj, _svg = _project(tmp_path, _satin(15))
    _ok("document", "set-machine", "commercial-dst", "--project", proj)
    p = _ok("validate", "lint", "--project", proj)
    assert p["machine"]["smallest_hoop"]["name"] == "100x100"
    checks = {f["check"] for f in p["errors"] + p["warnings"]}
    assert "machine_stitch_record" in checks
    # control: the same design on a PES machine has no record problem
    _ok("document", "set-machine", "brother-5x7", "--project", proj)
    p = _ok("validate", "lint", "--project", proj)
    assert "machine_stitch_record" not in {f["check"] for f in p["errors"] + p["warnings"]}


@needs_binary
def test_lint_errors_when_no_hoop_holds_the_design(tmp_path):
    body = '<path id="big" d="M 5,5 H 155 V 65 H 5 Z" style="fill:#c00;stroke:none"/>'
    proj, _svg = _project(tmp_path, body)
    _ok("document", "set-machine", "brother-4x4", "--project", proj)
    p = _ok("validate", "lint", "--project", proj)
    assert "machine_hoop" in {f["check"] for f in p["errors"]}
    # control: a 5x7 machine takes it turned
    _ok("document", "set-machine", "brother-5x7", "--project", proj)
    p = _ok("validate", "lint", "--project", proj)
    assert "machine_hoop" not in {f["check"] for f in p["errors"]}
    assert p["machine"]["smallest_hoop"] == {"name": "130x180", "width_mm": 130.0,
                                             "height_mm": 180.0, "rotated": True}


@needs_binary
def test_machine_min_stitch_reaches_the_stitch_plan(tmp_path):
    # a manual run: every point is a needle drop, 0.3 mm apart
    pts = " ".join(f"{20 + 0.3 * i:.2f},20" for i in range(40)) + " 40,20 50,20"
    body = (f'<path id="run" d="M {pts}" style="fill:none;stroke:#000;stroke-width:0.3" '
            'inkstitch:stroke_method="manual_stitch"/>')
    counts = {}
    for keep in (False, True):
        proj, _svg = _project(tmp_path, body, name=f"k{keep}")
        args = ["document", "set-machine", "brother-pr", "--project", proj]
        _ok(*(args + (["--keep-min-stitch"] if keep else [])))
        out = str(tmp_path / f"k{keep}.dst")
        _ok("export", "file", "--project", proj, "--format", "dst", "--out", out,
            "--no-engine-check")
        counts[keep] = decode_machine_file(out)["stitches"]
    assert counts[True] - counts[False] >= 20, counts
