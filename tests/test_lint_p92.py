"""P9-2c/d/e/f: shop limits, the new lint checks, travel in sight, fixes.

Every check that measures engine output has a control with a known answer
(CLAUDE.md rule 4a); every geometric check a pair that must and must not
trigger. Binary-backed tests skip without the engine.
"""

from __future__ import annotations

import json
import math
import shlex

import pytest
from click.testing import CliRunner
from lxml import etree

from cli_anything_inkstitch import limits as LIM
from cli_anything_inkstitch import lint as L
from cli_anything_inkstitch import plan_audit as PA
from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.embroidery import overlap
from cli_anything_inkstitch.errors import UserError

needs_binary = pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
NS = ('xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace" '
      'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape"')
V4 = '<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'


def _svg(body, w=50, h=30):
    return f'<svg {NS} width="{w}mm" height="{h}mm" viewBox="0 0 {w} {h}">{V4}{body}</svg>'


def rect(i, x0, y0, x1, y1, color="#000000", extra=""):
    return (f'<path id="{i}" d="M {x0},{y0} H {x1} V {y1} H {x0} Z" '
            f'style="fill:{color};stroke:none" {extra}/>')


def satin(i, x0, x1, y0, y1, color="#000000", extra=""):
    return (f'<path id="{i}" d="M {x0},{y0} L {x0},{y1} M {x1},{y0} L {x1},{y1}" '
            f'style="fill:none;stroke:{color};stroke-width:0.3" '
            f'inkstitch:satin_column="True" {extra}/>')


def run(i, pts, color="#000000", extra=""):
    d = "M " + " L ".join(f"{x},{y}" for x, y in pts)
    return (f'<path id="{i}" d="{d}" style="fill:none;stroke:{color};stroke-width:0.3" '
            f'{extra}/>')


def _cli(*a):
    return CliRunner().invoke(root, ["--json", *a])


def _project(tmp_path, body, w=50, h=30, name="d"):
    svg = tmp_path / f"{name}.svg"
    svg.write_text(_svg(body, w, h))
    proj = str(tmp_path / f"{name}.json")
    r = _cli("document", "open", "--project", proj, "--svg", str(svg))
    assert r.exit_code == 0, r.output
    return proj


def _lint(proj, *extra):
    r = _cli("validate", "lint", "--project", proj, *extra)
    assert r.exit_code == 0, r.output
    p = json.loads(r.stdout)
    return p, p["errors"] + p["warnings"]


def _checks(findings):
    return {f["check"] for f in findings}


def _run_fix(fix: str):
    """Run a suggested fix (`a && b` chains) through the CLI."""
    for part in fix.split(" && "):
        args = shlex.split(part)
        assert args[0] == "cli-anything-inkstitch"
        r = _cli(*args[1:])
        assert r.exit_code == 0, (part, r.output)


# ---- P9-2c: the limits file reader (pure) -------------------------------------------

def _limits(**kw):
    return {"format": "stitch-limits", "version": 1, "units": "mm", **kw}


def test_limits_refuse_wrong_format_and_units():
    with pytest.raises(UserError, match="format"):
        LIM.parse({"format": "something-else"})
    with pytest.raises(UserError, match="units"):
        LIM.parse(_limits(units="in"))


def test_limits_clamp_out_of_range_and_ignore_unknown():
    p = LIM.parse(_limits(limits={"widest_satin": 40, "narrowest_gap": -1, "sparkle": 3},
                          machine={"longest_stitch": 0, "colour": "red"}, extra=1))
    assert p["limits"] == {"widest_satin": 15.0, "narrowest_gap": 0.0}
    assert p["machine"] == {"longest_stitch": 1.0}
    assert {c["key"] for c in p["clamped"]} == {"limits.widest_satin", "limits.narrowest_gap",
                                                "machine.longest_stitch"}
    assert p["ignored"] == ["extra", "limits.sparkle", "machine.colour"]


def test_missing_limits_take_the_usual_values():
    # no file at all = exactly the constants lint used before P9-2c
    eff = LIM.effective(None)
    assert eff["limits"]["smallest_letters"] == L.TEXT_MIN_MM
    assert eff["limits"]["widest_satin"] == 8.0 and eff["limits"]["narrowest_satin"] == 1.0
    assert eff["machine"]["longest_stitch"] == L.LONG_ERROR_MM
    assert eff["limits"]["hoop_room"] == 0.0
    eff = LIM.effective(LIM.parse(_limits(limits={"widest_satin": 5})))
    assert eff["limits"]["widest_satin"] == 5 and eff["limits"]["longest_jump"] == 12.1


def test_zigzag_example_file_reads():
    # the example in zigzag docs/stitch-limits.md, verbatim values
    p = LIM.parse(_limits(name="Northside Embroidery", limits={
        "narrowest_satin": 1.2, "widest_satin": 7, "smallest_fill": 1.5,
        "narrowest_fill": 2.5, "smallest_letters": 4, "narrowest_gap": 1,
        "longest_jump": 12.1, "shortest_piece": 2, "thickest_thread": 20, "hoop_room": 5},
        machine={"name": "Brother PE800", "format": "pes", "longest_stitch": 12,
                 "shortest_stitch": 0.3, "hoops": [[100, 100], [130, 180]]}))
    assert not p["clamped"] and not p["ignored"]
    assert p["machine"]["hoops"] == [[100.0, 100.0], [130.0, 180.0]]
    assert {n["key"] for n in LIM.not_checked(p)} == {
        "limits.thickest_thread", "machine.shortest_stitch", "machine.format"}


# ---- P9-2d: geometric checks (pure) ----------------------------------------------------

def _items(body):
    r = etree.fromstring(_svg(body).encode())
    return overlap.collect(r), overlap.uu_per_mm(r)


LIMS = LIM.effective(None)["limits"]


def test_fill_small_and_narrow():
    items, uu = _items(rect("dot", 5, 5, 6, 6) + rect("strip", 10, 5, 12, 25)
                       + rect("stub", 15, 5, 17, 8) + rect("block", 20, 5, 30, 25))
    got = {(f["object"], f["check"]) for f in L._fill_findings(items, uu, LIMS)}
    assert got == {("dot", "fill_small"), ("strip", "fill_narrow")}
    widths = {f["object"]: f["width_mm"] for f in L._fill_findings(items, uu, LIMS)}
    assert widths["dot"] == pytest.approx(1.0, abs=0.05)
    assert widths["strip"] == pytest.approx(2.0, abs=0.05)


def test_gap_narrow_finds_slots_and_holes_not_corners():
    slot = ('<path id="slot" style="fill:#000" d="M 5,5 H 25 V 25 H 15.3 V 12 H 14.7 V 25 '
            'H 5 Z"/>')                                     # 0.6 mm slot, 13 mm deep
    hole = ('<path id="hole" style="fill:#000" fill-rule="evenodd" '
            'd="M 30,5 H 45 V 20 H 30 Z M 37,8 H 37.6 V 16 H 37 Z"/>')   # 0.6 mm hole
    wide = ('<path id="wide" style="fill:#000" fill-rule="evenodd" '
            'd="M 5,26 H 45 V 29.9 H 5 Z M 20,26.5 H 23 V 29.5 H 20 Z"/>')  # 3 mm hole
    ell = '<path id="ell" style="fill:#000" d="M 1,1 H 4 V 2 H 2 V 4 H 1 Z"/>'  # concave corner
    items, uu = _items(slot + hole + wide + ell)
    got = {f["object"] for f in L._fill_findings(items, uu, LIMS) if f["check"] == "gap_narrow"}
    assert got == {"slot", "hole"}


def test_covered_only_when_wholly_hidden():
    items, uu = _items(rect("under", 10, 10, 20, 20) + rect("partly", 30, 10, 45, 20)
                       + rect("laydown", 10, 10, 20, 20)
                       + rect("top", 8, 8, 40, 22, color="#ff0000"))
    got = {f["object"] for f in L._covered_findings(items, uu)}
    assert got == {"under"}                     # partly shows; the laydown is on purpose


# ---- P9-2d: command stream (pure) --------------------------------------------------------

def test_piece_span_ignores_lock_out_and_back():
    # a 1 mm piece with half-stitch locks either end: span 1 mm, not the thread length
    lock = [("STITCH", 0.0, 0), ("STITCH", 0.25, 0), ("STITCH", 0.5, 0), ("STITCH", 0.25, 0),
            ("STITCH", 0.0, 0)]
    body = [("STITCH", 0.5, 0), ("STITCH", 1.0, 0)]
    end = [("STITCH", 0.75, 0), ("STITCH", 0.5, 0), ("STITCH", 0.75, 0), ("STITCH", 1.0, 0)]
    stream = [("JUMP", 0, 0)] + lock + body + end + [("TRIM", 1, 0), ("JUMP", 20, 0),
                                                    ("STITCH", 20, 0), ("STITCH", 30, 0)]
    pieces = PA.stream_pieces(stream)
    assert [p["span_mm"] for p in pieces] == [1.0, 10.0]


def test_stream_moves_skip_the_entry_and_mark_cuts():
    s = [("JUMP", 0, 0), ("STITCH", 0, 0), ("STITCH", 5, 0), ("JUMP", 10, 0), ("JUMP", 25, 0),
         ("STITCH", 25, 0), ("TRIM", 25, 0), ("JUMP", 25, 4), ("STITCH", 25, 4)]
    assert PA.stream_moves(s) == [{"cut": False, "mm": 20.0}, {"cut": True, "mm": 4.0}]


# ---- P9-2e: travel in sight (binary) ---------------------------------------------------------

# A (fill), then B (fill) 2.9 mm to its right: under collapse_len, so the
# engine stitches A→B straight through. S is a 2.6 mm satin in the gap,
# taller than A and B so the connector crosses its middle.
S = satin("S", 19.15, 21.75, 1, 29)
A = rect("A", 5, 5, 19, 25)
B = rect("B", 21.9, 5, 35, 25)
T = satin("T", 18.8, 22.1, 0, 30)      # sewn last, over S and the connector


@needs_binary
def test_segmented_render_has_the_real_stitches(tmp_path):
    """The premise of plan_audit: the segmented render's sections, in order,
    are a subsequence of the real plan (only lock stitches are missing)."""
    from cli_anything_inkstitch.artifact.design_model import extract_stitch_blocks
    proj = _project(tmp_path, S + A + B + T)
    plan, _csv, seg = L._engine_plans(proj)
    real = [tuple(p) for b in extract_stitch_blocks(plan)["blocks"] for q in b["paths"] for p in q]
    secs = [[tuple(p) for p in q] for b in extract_stitch_blocks(seg)["blocks"] for q in b["paths"]]
    assert len(secs) == 4                           # one per element
    i = 0
    for p in (p for s in secs for p in s):
        while i < len(real) and math.dist(real[i], p) > 0.01:
            i += 1
        assert i < len(real), "segmented stitch missing from the real plan"
        i += 1
    extra = len(real) - sum(len(s) for s in secs)
    assert 0 < extra < 40                           # the start/end locks only


@needs_binary
@pytest.mark.parametrize("order,exposed", [
    ([S, A, B], 1.8),        # the connector crosses S, sewn earlier: 2.6 - 2 x 0.4 inset
    ([S, A, B, T], None),    # T covers it later
    ([A, B, S], None),       # nothing sewn under it yet
])
def test_travel_in_sight_control(tmp_path, order, exposed):
    proj = _project(tmp_path, "".join(order))
    p, f = _lint(proj)
    hits = [x for x in f if x["check"] == "travel_in_sight"]
    assert p["travel"]["unattributed"] == 0 and p["travel"]["connectors"] >= 2
    if exposed is None:
        assert hits == []
    else:
        (h,) = hits
        assert (h["after"], h["object"], h["over"]) == ("A", "B", ["S"])
        assert h["exposed_mm"] == pytest.approx(exposed, abs=0.05)
        assert h["travel_mm"] == pytest.approx(2.9, abs=0.05)
        # the fix: trim after A, so the engine jumps instead (no thread laid)
        assert h["fix"].endswith("--id A --trim_after True")
        _run_fix(h["fix"])
        _p2, f2 = _lint(proj)
        assert "travel_in_sight" not in _checks(f2)


@needs_binary
def test_travel_run_in_sight(tmp_path):
    """A branch travel (tools sequence --branch marks it) laid across a satin
    sewn before it, with nothing after: in sight. The same run with a satin
    sewn over it afterwards: hidden."""
    trav = run("tv", [(10, 15), (30, 15)], extra='data-branch-travel="none"')
    base = satin("S2", 19, 22, 5, 25) + rect("L", 2, 12, 10, 18) + trav + rect("R", 30, 12, 38, 18)
    _p, f = _lint(_project(tmp_path, base, name="seen"))
    (h,) = [x for x in f if x["check"] == "travel_in_sight"]
    assert h["object"] == "tv" and h["over"] == ["S2"]
    assert h["exposed_mm"] == pytest.approx(3 - 0.8, abs=0.1)
    _p, f = _lint(_project(tmp_path, base + satin("top", 18.5, 22.5, 4, 26), name="hid"))
    assert "travel_in_sight" not in _checks(f)


# ---- P9-2d: engine-stream checks (binary) ----------------------------------------------------

@needs_binary
def test_jump_untrimmed_names_the_element_and_its_fix_works(tmp_path):
    body = run("left", [(2, 15), (8, 15)]) + run("right", [(30, 15), (40, 15)])
    proj = _project(tmp_path, body)
    _p, f = _lint(proj)
    (j,) = [x for x in f if x["check"] == "jump_untrimmed"]
    assert j["object"] == "left" and j["after"] == "left"
    assert j["mm"] == pytest.approx(22.0, abs=0.3)          # 8 → 30 mm, known answer
    _run_fix(j["fix"])
    _p, f = _lint(proj)
    assert "jump_untrimmed" not in _checks(f)
    # under the limit (a shop that allows 25 mm): not reported
    lim = tmp_path / "shop_limits.json"
    lim.write_text(json.dumps(_limits(limits={"longest_jump": 25})))
    proj2 = _project(tmp_path, body, name="loose")
    _p, f = _lint(proj2, "--limits", str(lim))
    assert "jump_untrimmed" not in _checks(f)


@needs_binary
def test_piece_short_control(tmp_path):
    trim = 'inkstitch:trim_after="True"'

    def body(end):
        return (run("a", [(2, 5), (20, 5)], extra=trim)
                + run("tiny", [(25, 15), (end, 15)], extra=trim)
                + run("b", [(2, 25), (20, 25)]))
    _p, f = _lint(_project(tmp_path, body(26)))
    (pc,) = [x for x in f if x["check"] == "piece_short"]
    assert pc["span_mm"] == pytest.approx(1.0, abs=0.1)
    _p, f = _lint(_project(tmp_path, body(35), name="long"))
    assert "piece_short" not in _checks(f)


# ---- P9-2c: the same design under loose and tight limits (binary) --------------------------

@needs_binary
def test_loose_limits_pass_tight_limits_fail(tmp_path):
    body = satin("col", 10, 16, 5, 25)                     # a 6 mm satin
    proj = _project(tmp_path, body)
    loose = tmp_path / "loose.json"
    loose.write_text(json.dumps(_limits(limits={"widest_satin": 9})))
    tight = tmp_path / "tight.json"
    tight.write_text(json.dumps(_limits(limits={"widest_satin": 5, "hoop_room": 3},
                                        machine={"hoops": [[20, 20], [50, 50]]})))
    r = _cli("validate", "lint", "--project", proj, "--limits", str(loose), "--strict")
    assert r.exit_code == 0, r.output
    r = _cli("validate", "lint", "--project", proj, "--limits", str(tight), "--strict")
    assert r.exit_code != 0
    p, f = _lint(proj, "--limits", str(tight))
    assert "width_wide" in _checks(f)
    assert p["limits"]["limits"]["widest_satin"] == 5
    # the design is ~6 x 20 mm: with 3 mm room it does not fit the 20 x 20 hoop
    # but the 50 x 50 one, and the project hoop (100 x 100) is fine
    assert "hoop_machine" not in _checks(f) and "hoop" not in _checks(f)
    # stored with the project, then cleared
    r = _cli("document", "set-limits", "--project", proj, "--file", str(tight))
    assert r.exit_code == 0, r.output
    _p, f = _lint(proj)
    assert "width_wide" in _checks(f)
    r = _cli("session", "undo", "--project", proj)
    assert r.exit_code == 0, r.output
    _p, f = _lint(proj)
    assert "width_wide" not in _checks(f)


@needs_binary
def test_hoop_room_and_machine_hoops(tmp_path):
    proj = _project(tmp_path, rect("big", 2, 2, 48, 28), w=50, h=30)   # 46 x 26 mm
    room = tmp_path / "room.json"
    room.write_text(json.dumps(_limits(limits={"hoop_room": 3},
                                       machine={"hoops": [[40, 40], [55, 35]]})))
    r = _cli("document", "set-hoop", "--project", proj, "--width-mm", "50", "--height-mm", "30")
    assert r.exit_code == 0
    _p, f = _lint(proj)
    assert "hoop" not in _checks(f)                          # fits without room
    _p, f = _lint(proj, "--limits", str(room))
    (h,) = [x for x in f if x["check"] == "hoop"]            # ~52 x 32 with room
    assert h["smallest_machine_hoop_mm"] == [55.0, 35.0]
    assert "hoop_machine" not in _checks(f)
    _run_fix(h["fix"])
    _p, f = _lint(proj, "--limits", str(room))
    assert "hoop" not in _checks(f)


# ---- P9-2f: every finding a fix (binary) ----------------------------------------------------

@needs_binary
def test_every_lint_finding_has_a_fix(tmp_path):
    body = (S + A + B + rect("dot", 40, 2, 41, 3) + rect("strip", 44, 5, 46, 25)
            + run("far", [(2, 28), (4, 28)]))
    _p, f = _lint(_project(tmp_path, body))
    assert f
    for x in f:
        assert "fix" in x and "by_hand" in x and x["fix_note"]
        assert (x["fix"] is None) == x["by_hand"]


@needs_binary
def test_fill_narrow_fix_makes_a_satin(tmp_path):
    proj = _project(tmp_path, rect("strip", 10, 5, 12, 25))
    _p, f = _lint(proj)
    (x,) = [y for y in f if y["check"] == "fill_narrow"]
    _run_fix(x["fix"])
    _p, f = _lint(proj)
    assert "fill_narrow" not in _checks(f)
