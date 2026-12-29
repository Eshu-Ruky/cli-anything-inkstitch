"""P1-26h: a ball terminal the planner cuts as one fanned column (C059 Bold "J": every stitch radiating
from the ball's throat) is sewn as a satin dot instead: rails are the ball's two halves, stitches
parallel across it (trace/glyph_columns.py dot_ball_columns). Evidence: docs/evidence/P1-26h/NOTES.md."""
from __future__ import annotations

import json
import math

import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root

pytest.importorskip("shapely")
pytest.importorskip("scipy")

from cli_anything_inkstitch.regress.census import find_font  # noqa: E402
from cli_anything_inkstitch.trace import column_checks as cc  # noqa: E402
from cli_anything_inkstitch.trace import glyph_columns as gc  # noqa: E402

needs_binary = pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not found")
K = 96 / 25.4


def _c059():
    font = find_font("C059-Bold.otf")
    if font is None:
        pytest.skip("C059 Bold (fonts-urw-base35) not installed")
    return font


def _fan_column(r=2.0, n=16):
    """A disc cut the way the planner cut the "J" ball: one rail a short arc at the throat (on the
    rim at the right), the other sweeping round the rest of the rim, every rung radiating from it."""
    piv = [math.radians(6 - 12 * k / n) for k in range(n + 1)]
    rim = [math.radians(18 + 324 * k / n) for k in range(n + 1)]
    return gc.PlannedColumn(left=[(r * math.cos(a), r * math.sin(a)) for a in piv],
                            right=[(r * math.cos(a), r * math.sin(a)) for a in rim])


def _uncorrected(font, ch, height_mm):
    """The planner's own plan: before plan_text picks a heavy letter's better one."""
    ac, col = gc.require_planner()
    native = gc._lay_out(gc.with_cap_height(font), ch, height_mm, 0, col)[0][3]
    spacing = min(col.DEFAULT_SPACING_MM, max(ac.MIN_SPACING_MM, 0.075 * height_mm))
    lt, check = gc._plan_glyph(native, gc._ink_box(native), ch, height_mm, spacing, ac, col)
    return gc._from_letter(lt, bool(check["ok"]), check)


class TestBallDot:
    def test_fan_disc_becomes_parallel_stitches(self):
        c = _fan_column()
        assert gc._fan_share(c) >= gc.BALL_FAN_SHARE
        d = gc.ball_dot(c)
        assert d is not None and not cc.fans(list(zip(d.left, d.right)))
        angles = {round(math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 180) for a, b in zip(d.left, d.right)}
        assert max(angles) - min(angles) <= 1          # every stitch the same way across the dot

    def test_a_long_stroke_is_not_a_ball(self):
        """DejaVu Sans Bold "s" 15 mm: its spine is mostly fan too (0.76) but 0.26 as wide as long;
        dotted, it would be sewn across its length."""
        font = find_font("DejaVuSans-Bold.ttf")
        if font is None:
            pytest.skip("DejaVu Sans Bold not installed")
        lt = _uncorrected(str(font), "s", 15.0)
        spine = max(lt.columns, key=gc._fan_share)
        assert gc._fan_share(spine) >= gc.BALL_FAN_SHARE
        assert gc.ball_dot(spine) is None


class TestJBall:
    @pytest.mark.parametrize("h", [8.0, 15.0])
    def test_j_ball_is_a_dot(self, h):
        font = _c059()
        (off,) = gc.plan_text(str(font), "J", h, ball_dots=False)
        (on,) = gc.plan_text(str(font), "J", h)
        assert "ball_dots" not in off.check and len(on.check["ball_dots"]) == 1
        assert max(gc._fan_share(c) for c in off.columns) > 0.8
        assert max(gc._fan_share(c) for c in on.columns) == 0
        from cli_anything_inkstitch.trace.joins import BARE_TOL_MM2, _bare, _outline
        o = _outline(on.contours)
        assert _bare(o, on.columns) <= _bare(o, off.columns) + BARE_TOL_MM2

    def test_gap_under_the_ball_is_covered(self, monkeypatch):
        """The planner left 1.3 mm2 bare between the ball and the hook's end at 15 mm (with the fan
        too); the dot is built over the ball's area grown by the bare pieces touching it.
        (Closing a heavy letter's wedges, off here, now fills most of that gap first.)"""
        from cli_anything_inkstitch.trace.joins import _bare, _outline
        monkeypatch.setattr(gc, "close_heavy_wedges", lambda p: p)
        monkeypatch.setattr(gc, "_heavy_plan", lambda p, *a: p)
        font = _c059()
        (off,) = gc.plan_text(str(font), "J", 15.0, ball_dots=False)
        (on,) = gc.plan_text(str(font), "J", 15.0)
        o = _outline(on.contours)
        assert _bare(o, off.columns) > 1.0 and _bare(o, on.columns) < 0.05


def _densest(h, monkeypatch, tmp_path, on):
    """The most needle drops inside any 0.5 mm disc of the whole letter's engine plan. Control: with the
    fan it is the ball's throat (C059 "J" 15 mm: 16 drops at the pivot, docs/evidence/P1-26h)."""
    from scipy.spatial import cKDTree

    from cli_anything_inkstitch.artifact.design_model import extract_stitch_blocks
    if not on:
        monkeypatch.setattr(gc, "dot_ball_columns", lambda p: p)
    # the dot alone: closing a heavy letter's wedges thins the pile as well (16 drops to 13)
    monkeypatch.setattr(gc, "close_heavy_wedges", lambda p: p)
    monkeypatch.setattr(gc, "_heavy_plan", lambda p, *a: p)
    sub = tmp_path / ("on" if on else "off")
    sub.mkdir()
    w = 3 * h + 10
    svg = sub / "t.svg"
    svg.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}mm" height="{w}mm" '
                   f'viewBox="0 0 {w * K:.4f} {w * K:.4f}"></svg>')
    proj = sub / "t.json"
    run = CliRunner().invoke
    assert run(root, ["document", "open", "--project", str(proj), "--svg", str(svg)]).exit_code == 0
    r = run(root, ["--json", "tools", "text-to-satin", "--project", str(proj), "--font", str(_c059()),
                   "--text", "J", "--height-mm", str(h), "--fallback", "satin"])
    assert r.exit_code == 0, r.output
    assert bool(json.loads(r.output).get("routed_letters", 1))
    out = sub / "plan.svg"
    r = run(root, ["--json", "preview", "generate", "--project", str(proj), "--out", str(out)])
    assert r.exit_code == 0, r.output
    monkeypatch.undo()
    pts = [(x / K, y / K) for b in extract_stitch_blocks(out.read_bytes())["blocks"]
           for path in b["paths"] for x, y in path]
    tree = cKDTree(pts)
    return max(len(tree.query_ball_point(p, 0.5)) for p in pts), len(pts)


@needs_binary
class TestEngineDifferential:
    def test_dot_ends_the_drop_pile_at_the_throat(self, monkeypatch, tmp_path):
        pile_off, n_off = _densest(15.0, monkeypatch, tmp_path, False)
        pile_on, n_on = _densest(15.0, monkeypatch, tmp_path, True)
        assert pile_off >= 15 and pile_on <= pile_off - 3
        assert n_on < n_off                             # 278 -> 254: no spokes packed at the pivot


def test_shapes_to_satin_dots_a_ball_too():
    """The same ball drawn as artwork (shapes-to-satin's plan_shapes) at 15 mm: 0.63 fan before."""
    font = _c059()
    (lt,) = gc.plan_text(str(font), "J", 15.0, ball_dots=False)
    (sh,) = gc.plan_shapes([("J", lt.contours)])
    assert sh.ok and sh.check.get("ball_dots")
    assert max(gc._fan_share(c) for c in sh.columns) == 0
