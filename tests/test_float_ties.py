"""P1-27a: the planner must not decide on float ties.

A 1e-12 relative nudge of a glyph outline (what another CPU's arithmetic does to the same input)
used to move 467 of the 1,612 census letters, 152 of them to another column count. Three sources,
each pinned here on a control whose answer is known, then end to end on letters that flipped:

* medial_axis numbered its vertices in Qhull's order, which the nudge reshuffles; junctions were
  resolved in that order (C059 Bold "K" 15 mm: 9 strokes or 10);
* _edge_dir_at took the nearest outline segment, a tie at a corner (Lora "W" 15 mm: start cut
  horizontal or perpendicular);
* _simplify kept the worst-off pair of a straight run, a tie among rounding-level errors (Lato
  Regular "X" 15 mm: 14, 13 or 12 rungs).

Evidence: docs/evidence/P1-27a/NOTES.md.
"""

from __future__ import annotations

import numpy as np
import pytest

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
class TestTieControls:
    def test_axis_numbering_is_geometric(self):
        """The same outline, its points started at another index (Qhull then sees them in another
        order), gives the same numbered axis."""
        from shapely.geometry import Polygon

        from cli_anything_inkstitch.planner import autostrokes as A
        ring = np.array([(0, 0), (10, 0), (10, 2), (6, 2), (6, 8), (4, 8), (4, 2), (0, 2)], float)
        out = []
        for shift in (0, 3):
            c = np.roll(ring, shift, axis=0)
            v, r, e = A.medial_axis([c], Polygon(c))
            out.append((v, sorted(e)))
        assert out[0][1] == out[1][1]
        assert np.allclose(out[0][0], out[1][0])

    def test_corner_direction_is_across_the_stroke(self):
        """At a corner shared by a level edge and an upright one, the edge most square to the stroke
        is the end's edge, whichever segment the nudge makes nearest."""
        from cli_anything_inkstitch.planner.autostrokes import _edge_dir_at
        c = np.array([(0, 0), (4, 0), (4, 4), (0, 4)], float)
        for q in ((4.0, 0.0), (4.0 + 1e-13, 0.0), (4.0, 1e-13)):
            d = _edge_dir_at([c], np.array(q), across=np.array([0.0, -1.0]))   # stroke running down
            assert abs(d[1]) < 1e-9, q                                          # the level edge
            d = _edge_dir_at([c], np.array(q), across=np.array([1.0, 0.0]))    # stroke running right
            assert abs(d[0]) < 1e-9, q                                          # the upright edge

    def test_simplify_breaks_ties_by_place(self):
        """A column with a flat bulge: every inner pair is equally far off the end-to-end line, so
        which one is kept first is a tie. Rounding noise (1e-13 mm, different per seed) must not
        decide it."""
        from cli_anything_inkstitch.planner.columns import _simplify
        kept = set()
        for seed in range(6):
            rng = np.random.default_rng(seed)
            pairs = []
            for k, y in enumerate(np.linspace(0, 10, 11)):
                off = 0.0 if k in (0, 10) else -1.0 + float(rng.normal(0, 1e-13))
                pairs.append(((off, float(y)), (2.0 - off, float(y))))
            kept.add(tuple(p[0][1] for p in _simplify(pairs, 0.05)))
        assert len(kept) == 1, kept


def _plan(font, ch, h, eps):
    from cli_anything_inkstitch.regress import census as C
    from cli_anything_inkstitch.trace import glyph_columns as gc
    f = gc.static_font(str(C.find_font(font)), None)
    with C._nudged(eps):
        (lt,) = gc.plan_text(f, ch, h)
    return lt


def _same(a, b):
    if a.ok != b.ok or len(a.columns) != len(b.columns):
        return False
    return all(np.allclose(np.array([*x.left, *x.right]), np.array([*y.left, *y.right]), rtol=1e-6, atol=1e-6)
               for x, y in zip(a.columns, b.columns))


@needs_planner
@pytest.mark.parametrize("font,ch,h", [("Lato-Regular.ttf", "X", 15.0), ("Lora[wght].ttf", "W", 15.0),
                                       ("Lora[wght].ttf", "T", 15.0), ("Inter-Bold.otf", "o", 15.0)])
def test_letter_plans_the_same_under_a_nudge(font, ch, h):
    """Letters that flipped on a 1e-12..1e-9 nudge before P1-27a plan identically now (the repo's
    fixture fonts run in CI; Inter where installed)."""
    from cli_anything_inkstitch.regress import census as C
    if C.find_font(font) is None:
        pytest.skip(f"{font} not installed")
    base = _plan(font, ch, h, 0.0)
    for eps in (1e-12, -1e-12, 1e-9):
        assert _same(base, _plan(font, ch, h, eps)), eps
