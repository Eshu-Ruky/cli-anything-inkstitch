"""P1-26d: the pinches the P1-26a clamp did not reach, and what was found on the way.

Pinned here:
* _tuck_butting_ends with both ends tucked: the centreline runs on past its end, it does not double
  back (the end's index went stale once the start was tucked; Caladea "X" 8 mm's arms);
* joins._outline is the glyph whichever ring the font lists first (Lato Black "Q" lists its counter
  first: the outline had zero area, so every bare-fabric gate on it passed whatever it lost) and
  keeps a two-piece letter's pieces;
* recut_pinched_end on Lato Black "Q" (a repo fixture font, so this runs in CI): no pinch cluster
  left at 8 or 15 mm, crossings well down, bare fabric within joins.BARE_TOL_MM2;
* engine-backed: the engine sews the re-cut Q with exactly the crossings satin_sim predicts and the
  pinch gone (docs/evidence/P1-26d/engine_q.py, engine_q.json: 82 -> 15 and 199 -> 66).
"""

from __future__ import annotations

import numpy as np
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


@needs_planner
class TestDoubleTuck:
    def test_both_ends_tucked_runs_on(self):
        """A straight bar between two slanted cuts well inside the letter: both ends are tucked, and
        each runs on past its own end, start before the old start, end after the old end."""
        from shapely.geometry import MultiLineString

        from cli_anything_inkstitch.planner import columns as col
        # a 2 mm wide bar (its outline runs on far past both ends: they butt other strokes there),
        # centreline sampled every 1 mm: the tuck (half width x tan 30 deg = 0.58 mm) is shorter than
        # a sample step, which is when the stale index made the end run back
        box = np.array([(-1, -10), (1, -10), (1, 20), (-1, 20)], float)
        boundary = MultiLineString([np.vstack([box, box[:1]])])
        line = np.column_stack([np.zeros(7), np.linspace(2, 8, 7)])
        stroke = col.Stroke([(0.5, 0.2), (0.5, 0.8)], start_cut="angle:150.0", end_cut="angle:30.0")
        new, st, tucked = col._tuck_butting_ends(line, stroke, boundary)
        assert tucked == {"start", "end"}
        y = new[:, 1]
        assert np.all(np.diff(y) > 0), "the centreline doubles back"
        assert y[0] < 2 and y[-1] > 8
        assert st.start_cut == st.end_cut == "perpendicular"


@needs_planner
class TestOutline:
    def test_counter_listed_first(self):
        from cli_anything_inkstitch.trace.joins import _outline
        outer = [(0, 0), (10, 0), (10, 10), (0, 10)]
        inner = [(3, 3), (7, 3), (7, 7), (3, 7)]
        assert _outline([inner, outer]).area == pytest.approx(84)
        assert _outline([outer, inner]).area == pytest.approx(84)

    def test_two_pieces_both_kept(self):
        from cli_anything_inkstitch.trace.joins import _outline
        stem = [(0, 0), (1, 0), (1, 5), (0, 5)]
        dot = [(0, 6), (1, 6), (1, 7), (0, 7)]
        assert _outline([stem, dot]).area == pytest.approx(6)


def _q(h, clamp=True):
    from cli_anything_inkstitch.regress import census as C
    from cli_anything_inkstitch.trace import glyph_columns as gc
    (lt,) = gc.plan_text(str(C.find_font("Lato-Black.ttf")), "Q", h, clamp_pinches=clamp)
    return lt


@needs_planner
@pytest.mark.parametrize("h", [8.0, 15.0])
def test_lato_black_q_pinch_goes(h):
    from cli_anything_inkstitch.trace import satin_sim as ss
    from cli_anything_inkstitch.trace.joins import BARE_TOL_MM2, _bare, _outline
    off, on = _q(h, False), _q(h, True)
    assert ss.column_pinches(off.columns[0])                  # measured 1.16 / 1.30 mm deep
    assert not any(ss.column_pinches(c) for c in on.columns if not c.closed)
    assert ss.column_crossings(on.columns[0]) < ss.column_crossings(off.columns[0]) / 2   # 82 -> 15, 199 -> 66
    o = _outline(on.contours)
    assert o.area > 0
    assert _bare(o, on.columns) <= _bare(o, off.columns) + BARE_TOL_MM2
    assert on.ok


@pytest.mark.skipif(not HAVE or discover() is None, reason="needs the Ink/Stitch binary")
class TestEngineAgrees:
    def test_engine_sews_the_recut(self, tmp_path):
        import importlib.util
        from pathlib import Path

        from cli_anything_inkstitch.regress import census as C
        from cli_anything_inkstitch.trace.satin_sim import PINCH_DEPTH_MM
        spec = importlib.util.spec_from_file_location(
            "engine69", Path(__file__).resolve().parents[1] / "docs" / "evidence" / "P1-26a" / "engine69.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        font = str(C.find_font("Lato-Black.ttf"))
        off = m.sew(font, "Q", 15.0, False, tmp_path / "off")
        on = m.sew(font, "Q", 15.0, True, tmp_path / "on")
        e_off = [c["crossings"] for c in off["engine"]]
        e_on = [c["crossings"] for c in on["engine"]]
        assert e_off == off["sim"] and e_on == on["sim"]       # measured [199, 0] and [66, 0]
        deep = lambda r: [x for c in r["engine"] for x in c["clusters"] if x["depth_mm"] > PINCH_DEPTH_MM]
        assert deep(off) and not deep(on)
