"""P1-26c: a stroke the planner split into two columns (a hard seam) is joined in every letter, not
only in letters the junction search re-cut, unless the joined column would sew more top-layer
self-crossings (trace/satin_sim.py, the engine's satin zigzag re-done from the plan).

Pinned here:
* satin_sim on known-answer controls: a straight bar sews no crossing, with the engine's stitch count
  and pull compensation; a column whose rail doubles back sews crossings;
* DejaVu Serif "i" at 4 mm: the join folds the stem into the serif (3 crossings where there were 0),
  so the gate keeps the split plan; with the gate off it is joined;
* DejaVu Sans Bold "3" at 4 mm, a letter that passes as planned, is joined;
* engine-backed: satin_sim's count equals the engine's for both "i" plans, and the joined "3" sews
  fewer whole-letter crossings than the split one (docs/evidence/P1-26c/NOTES.md).
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root

SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
SERIF = "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"

try:
    import fontTools  # noqa: F401
    import scipy  # noqa: F401
    import svgelements  # noqa: F401
    HAVE = Path(SANS).exists() and Path(SERIF).exists()
except ImportError:
    HAVE = False
needs_planner = pytest.mark.skipif(not HAVE, reason="planner deps or DejaVu fonts missing")


class _Col:
    def __init__(self, left, right):
        self.left, self.right = left, right


class TestSatinSimControls:
    def test_straight_bar(self):
        from cli_anything_inkstitch.trace import satin_sim as ss
        n = 11
        left = [(0.0, y) for y in range(n)]        # 10 mm long, 2 mm wide, one pair per mm
        right = [(2.0, y) for y in range(n)]
        pts = ss.stitches(left, right, short_inset=0)
        assert ss.self_crossings(pts) == 0
        # spacing 0.4 mm over 10 mm: 25 steps plus the first pair (plot_points_on_rails)
        assert len(pts) // 2 == pytest.approx(26, abs=1)
        # pull compensation 0.2 mm a side (offset_points)
        assert math.dist(pts[0], pts[1]) == pytest.approx(2.4)

    def test_a_rail_that_doubles_back_crosses(self):
        from cli_anything_inkstitch.trace import satin_sim as ss
        left = [(0.0, 0.0), (0.0, 2.0), (0.0, 4.0), (0.0, 6.0)]
        right = [(2.0, 0.0), (2.0, 4.0), (2.0, 2.0), (2.0, 6.0)]    # right rail runs back 2 mm
        assert ss.column_crossings(_Col(left, right)) > 0
        right_ok = [(2.0, 0.0), (2.0, 2.0), (2.0, 4.0), (2.0, 6.0)]
        assert ss.column_crossings(_Col(left, right_ok)) == 0


@needs_planner
class TestJoinPassing:
    def test_a_join_that_folds_is_kept_split(self):
        from cli_anything_inkstitch.trace import glyph_columns as gc
        # drop_micro off: the joined stroke's micro serif piece is dropped from the split plan too
        # (P1-26e), which would hide the column the join removes
        (split,) = gc.plan_text(SERIF, "i", 4.0, join_seams=False, drop_micro=False)
        (kept,) = gc.plan_text(SERIF, "i", 4.0, drop_micro=False)
        gc.JOIN_SEWN_GATE = False
        try:
            (folded,) = gc.plan_text(SERIF, "i", 4.0, drop_micro=False)
        finally:
            gc.JOIN_SEWN_GATE = True
        assert [c.left for c in kept.columns] == [c.left for c in split.columns]
        assert "joined_strokes" not in kept.check
        assert "joined_strokes" in folded.check and len(folded.columns) < len(split.columns)

    def test_a_passing_letter_is_joined(self):
        from cli_anything_inkstitch.trace.glyph_columns import plan_text, seam_report
        # DejaVu Serif "f" 15 mm (was DejaVu Sans Bold "3" 4 mm, whose joined column sews one fold:
        # since P1-26d the join gate refuses a joined column that folds at all, as the census does)
        (split,) = plan_text(SERIF, "f", 15.0, join_seams=False)
        (joined,) = plan_text(SERIF, "f", 15.0)
        assert split.ok and joined.ok and "junction_choices" not in joined.check
        assert seam_report(joined)["hard_seams"] < seam_report(split)["hard_seams"]
        before, after = joined.check["join_sewn_crossings"]
        assert after <= before


def _sew(tmp_path, tag, font, ch, h, join=True, gate=True):
    """Each satin of one letter sewn by the engine with underlay and lock stitches off, the plan
    written as planned (no curve refit, no end easing, no one-pass split), as
    docs/evidence/P1-26c/xin.py. Returns (within-column crossings, between-column crossings, plan)."""
    import tempfile

    from lxml import etree
    from shapely.geometry import LineString
    from shapely.strtree import STRtree

    from cli_anything_inkstitch.artifact.design_model import extract_stitch_blocks
    from cli_anything_inkstitch.trace import glyph_columns as gc

    d = tmp_path / tag
    d.mkdir()
    k = 96 / 25.4
    w = 3 * h + 10
    svg = d / "t.svg"
    svg.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}mm" height="{w}mm" '
                   f'viewBox="0 0 {w * k:.4f} {w * k:.4f}"></svg>')
    proj = str(d / "t.json")
    run = CliRunner().invoke
    assert run(root, ["document", "open", "--project", proj, "--svg", str(svg)]).exit_code == 0
    real = gc._join_text_seams
    gc.JOIN_SEWN_GATE = gate
    if not join:
        gc._join_text_seams = lambda *a, **kw: None
    try:
        r = run(root, ["--json", "tools", "text-to-satin", "--project", proj, "--font", font, "--text", ch,
                       "--height-mm", str(h), "--fallback", "satin", "--no-keep-curves", "--end-style", "engine",
                       "--no-one-pass", "--no-route"], catch_exceptions=False)
    finally:
        gc._join_text_seams = real
        gc.JOIN_SEWN_GATE = True
    assert r.exit_code == 0, r.output
    NS = "{http://inkstitch.org/namespace}"
    tree = etree.parse(json.loads(Path(proj).read_text())["svg_path"])
    ids = []
    for e in tree.getroot().iter():
        if (e.get(NS + "satin_column") or "").lower() == "true":
            for a in ("contour_underlay", "center_walk_underlay", "zigzag_underlay"):
                e.set(NS + a, "False")
            e.set(NS + "ties", "3")      # lib/elements/element.py ties: 3 = neither
            ids.append(e.get("id"))
    m = d / "m.svg"
    tree.write(str(m))
    mproj = str(d / "m.json")
    assert run(root, ["document", "open", "--project", mproj, "--svg", str(m)]).exit_code == 0
    within, allsegs = 0, []
    for cid in ids:
        with tempfile.NamedTemporaryFile(suffix=".svg") as f:
            r = run(root, ["--json", "preview", "generate", "--project", mproj, "--out", f.name, "--id", cid],
                    catch_exceptions=False)
            assert r.exit_code == 0, r.output
            plan = extract_stitch_blocks(Path(f.name).read_bytes())
        for b in plan["blocks"]:
            for path in b["paths"]:
                segs = [LineString([path[i], path[i + 1]]) for i in range(len(path) - 1) if path[i] != path[i + 1]]
                allsegs.append(segs)
                t = STRtree(segs)
                within += sum(1 for i, s in enumerate(segs) for j in t.query(s)
                              if int(j) > i + 1 and s.crosses(segs[int(j)]))
    between = 0
    for a in range(len(allsegs)):
        for b in range(a + 1, len(allsegs)):
            t = STRtree(allsegs[b])
            between += sum(1 for s in allsegs[a] for j in t.query(s) if s.crosses(allsegs[b][int(j)]))
    return within, between, allsegs


@needs_planner
@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
class TestEngineAgrees:
    def test_the_gate_keeps_the_fold_off_the_fabric(self, tmp_path):
        from cli_anything_inkstitch.trace import glyph_columns as gc
        from cli_anything_inkstitch.trace.satin_sim import column_crossings
        kept_w, _, kept_plan = _sew(tmp_path, "kept", SERIF, "i", 4.0)
        fold_w, _, fold_plan = _sew(tmp_path, "fold", SERIF, "i", 4.0, gate=False)
        assert kept_plan != fold_plan
        assert kept_w == 0 and fold_w > 0           # measured 0 and 3
        # satin_sim predicts the engine's counts for both plans
        (kept,) = gc.plan_text(SERIF, "i", 4.0)
        gc.JOIN_SEWN_GATE = False
        try:
            (fold,) = gc.plan_text(SERIF, "i", 4.0)
        finally:
            gc.JOIN_SEWN_GATE = True
        assert sum(column_crossings(c) for c in kept.columns) == kept_w
        assert sum(column_crossings(c) for c in fold.columns) == fold_w

    def test_a_joined_letter_sews_fewer_crossings(self, tmp_path):
        sw, sb, split_plan = _sew(tmp_path, "split", SERIF, "f", 15.0, join=False)
        jw, jb, joined_plan = _sew(tmp_path, "joined", SERIF, "f", 15.0)
        assert split_plan != joined_plan
        assert jw <= sw
        assert jw + jb < sw + sb                    # measured 0 + 74 -> 0 + 66 (within + between columns)
