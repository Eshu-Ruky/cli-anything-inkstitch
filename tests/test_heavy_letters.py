"""Heavy letters (columns 3 mm wide and up): bowls read off the outline, joins without bare wedges or
ink sewn twice. Evidence: docs/evidence/puff-letters/NOTES.md."""
from __future__ import annotations

import copy
import math

import pytest

shapely = pytest.importorskip("shapely")
np = pytest.importorskip("numpy")

from cli_anything_inkstitch.embroidery import puff as pf  # noqa: E402
from cli_anything_inkstitch.trace import glyph_columns as gc  # noqa: E402
from test_ball_dots import _uncorrected  # noqa: E402
from test_glyph_columns import FONT  # noqa: E402

needs_dejavu = pytest.mark.skipif(FONT is None or "DejaVuSans-Bold" not in FONT,
                                  reason="DejaVu Sans Bold not installed")


def _arc(cx, cy, r, a0, a1, n=24):
    return [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * k / n)),
             cy + r * math.sin(math.radians(a0 + (a1 - a0) * k / n))) for k in range(n + 1)]


def _heavy_p():
    """A 25 mm "P" with an 8 mm stem and a 7 mm wide bowl round a small counter (Archivo Black's)."""
    outer = [(0, 0), (8, 0), (8, 7)] + _arc(12, 16, 9, -90, 90) + [(0, 25)]
    counter = ([(8, 14)] + _arc(12, 16, 2, -90, 90) + [(8, 18)])[::-1]
    return [np.array(outer, float), np.array(counter, float)]


def _plan(contours, best):
    ac, col = gc.require_planner()
    lt, check = gc._plan_glyph(contours, gc._ink_box(contours), "P", 25.0, 1.875, ac, col)
    own = gc._from_letter(lt, bool(check["ok"]), check)
    return gc._heavy_plan(own, contours, "P", 25.0, 1.875, ac, col) if best else own


def test_a_heavy_p_has_one_bowl():
    """Its centreline bends as sharply round the counter as a corner does, so the bowl was cut in pieces."""
    new = _plan(_heavy_p(), True)
    assert new.ok and len(new.columns) == 2
    assert gc._heavy_cost(new) < gc.HEAVY_GAIN_MM2


def test_a_bend_is_read_off_the_outline():
    from shapely.geometry import Polygon

    from cli_anything_inkstitch.planner.autostrokes import _bend_kind
    ring = Polygon(_arc(0, 0, 9, 0, 360, 72), [_arc(0, 0, 2, 0, 360, 72)]).boundary
    line = np.array(_arc(0, 0, 5.5, 90, -90, 60))
    assert _bend_kind(line, 30, 3.5, False, 0.29, ring) == "round"
    ell = Polygon([(0, 0), (20, 0), (20, 7), (7, 7), (7, 25), (0, 25)]).boundary
    line = np.array([(3.5, 25 - 0.25 * k) for k in range(86)] + [(3.5 + 0.25 * k, 3.5) for k in range(1, 60)])
    assert _bend_kind(line, 86, 3.5, False, 0.25, ell) == "square"
    assert _bend_kind(line, 86, 3.5, False, 0.25, None) == ""


@needs_dejavu
@pytest.mark.parametrize("ch,columns", [("S", 1), ("B", 4), ("W", 4)])
def test_a_heavy_letter_leaves_less_bare_and_sews_less_twice(ch, columns):
    old, new = _uncorrected(FONT, ch, 25), gc.plan_text(FONT, ch, 25)[0]
    assert new.ok and len(new.columns) == columns
    assert gc._heavy_cost(new) <= gc.HEAVY_GAIN * gc._heavy_cost(old)


@needs_dejavu
@pytest.mark.parametrize("ch", ["H", "O", "V", "X"])
def test_a_good_heavy_letter_keeps_its_plan(ch):
    assert "outline_bends" not in gc.plan_text(FONT, ch, 25)[0].check


@needs_dejavu
def test_a_letter_under_the_width_is_never_re_planned(monkeypatch):
    monkeypatch.setattr(gc, "_heavy_plan", lambda *a: pytest.fail("re-planned"))
    assert gc.plan_text(FONT, "BS", 8)


def test_easing_an_end_leaves_a_round_bend_alone(monkeypatch):
    """An Anton "C" 25 mm: easing its cut 15 mm in cast rungs past the round foot, sewn as a point."""
    lower = [((6.2, -1.8), (1.1, -1.8)), ((6.2, -3.7), (1.1, -3.7)), ((6.2, -5.6), (1.1, -5.5)),
             ((6.0, -8.1), (1.1, -6.8)), ((4.8, -10.9), (0.9, -7.6)), ((2.0, -12.5), (0.4, -8.0)),
             ((-1.1, -12.7), (-0.2, -8.1)), ((-4.0, -11.5), (-0.8, -7.8)), ((-5.8, -8.9), (-1.1, -7.1)),
             ((-6.2, -6.3), (-1.2, -6.0)), ((-6.2, -4.2), (-1.2, -4.2)), ((-6.2, -2.3), (-1.2, -2.3))]
    pairs = lower + [((a, -b), (c, -d)) for (a, b), (c, d) in lower[::-1]]
    col = gc.PlannedColumn([p[0] for p in pairs], [p[1] for p in pairs])

    def moved():
        letter = gc.PlannedLetter("C", [copy.deepcopy(col)], [col.left + col.right[::-1]], True)
        gc.ease_letter_ends(letter, end_style="path", tucked=False)
        return gc.column_shape(letter.columns[0]).symmetric_difference(gc.column_shape(col)).area
    assert moved() <= gc.EASE_RESHAPED_MM2
    monkeypatch.setattr(gc, "EASE_RESHAPED_MM2", 1e9)            # the control: without the guard
    assert moved() > 10


def test_width_round_a_small_counter():
    """A 7 mm bowl round a 1 mm counter: rail A turns on the spot while rail B goes the long way."""
    inner, outer = _arc(0, 0, 1, 90, -170), _arc(0, 0, 8, 90, -170, 90)
    for a, b in ((inner, outer), (outer, inner)):
        widths = [w for _s, w, _p in pf.width_profile(a, b)]
        assert 6.9 < min(widths) and max(widths) < 7.2
