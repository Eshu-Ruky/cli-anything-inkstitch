"""P1-26e: the pinch threshold calibrated, micro columns left out, satin_sim's rung test.

Pinned here:
* the depth measure on the planner's own joint geometry (docs/evidence/P1-26e/controls.py): a
  column end butting its own earlier part measures overlap + 0.18 mm (the earlier band's pull
  compensation), so the designed joint (joins.KEEP_MM 0.4) is no pinch and the same joint with a
  0.2 mm rail spike is one; PINCH_DEPTH_MM sits between them;
* satin_sim keeps a synthesized rung that meets a rail at a node (the engine did; Caladea "X" 8 mm's
  malformed arm before P1-26d: satin_sim 24 stitches and 23 crossings, the engine 18 and 0) -
  against the engine's recorded output, and engine-backed on the path as written;
* Lora "g" 8 mm (a repo fixture font): the pinch the 0.8 mm threshold hid is clamped (engine 26 ->
  3 crossings, docs/evidence/P1-26e/engine_e.json);
* drop_micro_columns: Lora "m" 8 mm loses its three serif pieces under MICRO_MM, the census counts
  no micro column there, and the engine sews three knots fewer and nothing else differently.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest

from cli_anything_inkstitch.binary import discover

try:
    import fontTools  # noqa: F401
    import scipy  # noqa: F401
    import shapely  # noqa: F401
    import svgelements  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False
needs_planner = pytest.mark.skipif(not HAVE, reason="planner deps missing")
needs_engine = pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")

EVIDENCE = Path(__file__).resolve().parents[1] / "docs" / "evidence" / "P1-26e"
FONTS = Path(__file__).resolve().parent / "fixtures" / "fonts"
LORA = FONTS / "Lora[wght].ttf"
K = 96 / 25.4


def _controls():
    import importlib.util
    spec = importlib.util.spec_from_file_location("p126e_controls", EVIDENCE / "controls.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@needs_planner
class TestThreshold:
    def test_butt_depth_is_overlap_plus_pull(self):
        m = _controls()
        for d in (0.2, 0.4, 0.6, 0.8):
            depth, _ = m.deepest(*m.tbutt(d))
            assert depth == pytest.approx(d + 0.18, abs=0.03)

    def test_designed_joint_is_no_pinch_a_spike_is(self):
        from cli_anything_inkstitch.trace.joins import KEEP_MM
        from cli_anything_inkstitch.trace.satin_sim import PINCH_DEPTH_MM
        m = _controls()
        joint, _ = m.deepest(*m.tbutt(KEEP_MM))
        spiked, _ = m.deepest(*m.tbutt(KEEP_MM, spike=0.2))
        assert joint < PINCH_DEPTH_MM < spiked

    def test_column_pinches_reads_the_threshold_when_called(self):
        """A default bound at import would ignore a changed PINCH_DEPTH_MM (it did)."""
        from cli_anything_inkstitch.trace import satin_sim as ss
        m = _controls()
        L, R = m.tbutt(0.6)          # 0.78 mm deep
        col = type("Col", (), {"left": L, "right": R})()
        old = ss.PINCH_DEPTH_MM
        try:
            ss.PINCH_DEPTH_MM = 0.9
            assert not ss.column_pinches(col)
            ss.PINCH_DEPTH_MM = 0.65
            assert ss.column_pinches(col)
        finally:
            ss.PINCH_DEPTH_MM = old


def _x_column():
    return json.loads((EVIDENCE / "xcol_old.json").read_text())


@needs_planner
class TestRungAtANode:
    def test_matches_the_recorded_engine(self):
        from cli_anything_inkstitch.trace import satin_sim as ss
        o = _x_column()
        pts = ss.stitches(o["left"], o["right"])
        assert len(pts) == len(o["engine"]) == 18
        assert ss.self_crossings(pts) == 0
        # same shape as the engine's (the engine's are in the page frame, y down: compare the steps)
        step = lambda p, sy: [(round(b[0] - a[0], 2), round(sy * (b[1] - a[1]), 2)) for a, b in zip(p, p[1:])]
        assert step(pts, 1) == step(o["engine"], -1)

    def test_one_crossing_split_in_two_counts_once(self):
        from shapely.geometry import Point
        from cli_anything_inkstitch.trace.satin_sim import _distinct
        assert _distinct([Point(0, 0), Point(1e-12, 0), Point(1, 1), Point(1, 1 + 1e-9)]) == 2
        assert _distinct([Point(0, 0), Point(0.01, 0), Point(1, 1)]) == 3

    @needs_engine
    def test_engine_on_the_written_path(self, tmp_path):
        from click.testing import CliRunner
        from cli_anything_inkstitch.artifact.design_model import extract_stitch_blocks
        from cli_anything_inkstitch.cli import root
        from cli_anything_inkstitch.trace import satin_sim as ss
        o = _x_column()
        svg = tmp_path / "x.svg"
        svg.write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace" '
            f'width="40mm" height="40mm" viewBox="0 0 {40 * K:.4f} {40 * K:.4f}">'
            f'<path id="x" d="{o["d"]}" style="fill:none;stroke:#000;stroke-width:0.26" '
            'inkstitch:satin_column="True" inkstitch:contour_underlay="False" '
            'inkstitch:center_walk_underlay="False" inkstitch:zigzag_underlay="False" '
            'inkstitch:ties="3"/></svg>')
        proj = str(tmp_path / "x.json")
        run = CliRunner().invoke
        assert run(root, ["document", "open", "--project", proj, "--svg", str(svg)]).exit_code == 0
        out = tmp_path / "plan.svg"
        r = run(root, ["--json", "preview", "generate", "--project", proj, "--out", str(out), "--id", "x"])
        assert r.exit_code == 0, r.output
        plan = extract_stitch_blocks(out.read_bytes())
        eng = [(x / K, y / K) for b in plan["blocks"] for p in b["paths"] for x, y in p]
        sim = ss.stitches(o["left"], o["right"])
        assert len(eng) == len(sim) and ss.self_crossings(eng) == ss.self_crossings(sim) == 0


@needs_planner
class TestLoraG:
    def test_pinch_clamped(self):
        from cli_anything_inkstitch.trace import glyph_columns as gc, satin_sim as ss
        (lt,) = gc.plan_text(str(LORA), "g", 8.0)
        assert lt.ok
        assert lt.check.get("pinch_clamped") and lt.check["pinch_clamped"][0][:2] == [0, 26]
        assert not any(ss.column_pinches(c) for c in lt.columns if not c.closed)
        assert ss.column_crossings(lt.columns[0]) <= 5


def _engine_counts(font, ch, h, d):
    """Engine stitches per satin element, text-to-satin defaults (underlay and ties as written)."""
    from click.testing import CliRunner
    from lxml import etree
    from cli_anything_inkstitch.artifact.design_model import extract_stitch_blocks
    from cli_anything_inkstitch.cli import root
    ns = "{http://inkstitch.org/namespace}"
    d.mkdir(parents=True, exist_ok=True)
    w = 3 * h + 10
    svg = d / "t.svg"
    svg.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}mm" height="{w}mm" '
                   f'viewBox="0 0 {w * K:.4f} {w * K:.4f}"></svg>')
    proj = str(d / "t.json")
    run = CliRunner().invoke
    assert run(root, ["document", "open", "--project", proj, "--svg", str(svg)]).exit_code == 0
    r = run(root, ["--json", "tools", "text-to-satin", "--project", proj, "--font", font, "--text", ch,
                   "--height-mm", str(h), "--fallback", "satin"])
    assert r.exit_code == 0, r.output
    tree = etree.parse(json.loads(Path(proj).read_text())["svg_path"])
    ids = [e.get("id") for e in tree.getroot().iter() if (e.get(ns + "satin_column") or "").lower() == "true"]
    out = []
    for cid in ids:
        with tempfile.NamedTemporaryFile(suffix=".svg") as f:
            run(root, ["--json", "preview", "generate", "--project", proj, "--out", f.name, "--id", cid])
            plan = extract_stitch_blocks(Path(f.name).read_bytes())
        pts = [(x / K, y / K) for b in plan["blocks"] for p in b["paths"] for x, y in p]
        box = (max(p[0] for p in pts) - min(p[0] for p in pts), max(p[1] for p in pts) - min(p[1] for p in pts))
        out.append((len(pts), (round(box[0], 2), round(box[1], 2))))
    return out


@needs_planner
class TestMicro:
    def test_serif_pieces_dropped(self):
        from cli_anything_inkstitch.trace import glyph_columns as gc
        from cli_anything_inkstitch.trace.joins import BARE_TOL_MM2, _bare, _outline
        # thin_parts (SL-1a) sews two of the three feet again as whole bars: off, to test this rule alone
        (keep,) = gc.plan_text(str(LORA), "m", 8.0, drop_micro=False, thin_parts=False)
        (lt,) = gc.plan_text(str(LORA), "m", 8.0, thin_parts=False)
        short = [c for c in keep.columns if not c.closed and gc._centre_length(c) < gc.MICRO_MM]
        assert len(short) == 3 and lt.ok
        assert len(lt.columns) == len(keep.columns) - 3
        assert not [c for c in lt.columns if not c.closed and gc._centre_length(c) < gc.MICRO_MM]
        assert len(lt.check["micro_dropped"]) == 3
        ol = _outline(lt.contours)
        assert _bare(ol, lt.columns) <= _bare(ol, keep.columns) + 3 * BARE_TOL_MM2

    def test_kept_when_it_would_leave_bare_fabric(self):
        """A short column that is most of the letter stays (a dot of a letter, not a serif)."""
        from cli_anything_inkstitch.trace import glyph_columns as gc
        sq = [(0.0, 0.0), (0.45, 0.0), (0.45, 3.0), (0.0, 3.0)]
        tall = [(1.0, 0.0), (2.0, 0.0), (2.0, 5.0), (1.0, 5.0)]
        short = gc.PlannedColumn(left=[(0.0, 3.0), (0.45, 3.0)], right=[(0.0, 0.0), (0.45, 0.0)], closed=False)
        long_ = gc.PlannedColumn(left=[(1.0, 0.0), (1.0, 5.0)], right=[(2.0, 0.0), (2.0, 5.0)], closed=False)
        assert gc._centre_length(short) < gc.MICRO_MM
        lt = gc.PlannedLetter("x", [short, long_], [sq, tall], True, {})
        assert gc.drop_micro_columns(lt) is lt

    def test_census_counts_none(self):
        from cli_anything_inkstitch.regress import census as C
        r = C.run_census(fonts=(str(LORA),), sizes=(8.0,), chars="m")
        (per_size,) = r["fonts"].values()
        (row,) = per_size.values()
        assert row["m"]["micro"] == 0

    @needs_engine
    def test_engine_sews_three_knots_fewer(self, tmp_path, monkeypatch):
        """Each serif piece was 15 stitches inside about 1 x 0.6 mm (a knot); the rest is unchanged."""
        from cli_anything_inkstitch.trace import glyph_columns as gc
        from cli_anything_inkstitch.trace import thin_parts
        monkeypatch.setattr(thin_parts, "complete", lambda planned, *_a: planned)    # as in the test above
        real = gc.drop_micro_columns
        gc.drop_micro_columns = lambda p: p
        try:
            before = _engine_counts(str(LORA), "m", 8.0, tmp_path / "before")
        finally:
            gc.drop_micro_columns = real
        after = _engine_counts(str(LORA), "m", 8.0, tmp_path / "after")
        assert len(after) == len(before) - 3
        gone = list(before)
        for x in after:                 # every element left sews exactly as before
            assert x in gone
            gone.remove(x)
        assert all(n >= 10 and max(box) < 1.2 for n, box in gone), gone   # each a knot: 15 drops in ~1 x 0.6 mm
