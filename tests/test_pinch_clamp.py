"""P1-26a: pinch clusters and the pinch clamp.

A column that wraps round and comes back past its own start (a "6" bowl closing onto its stem, a
"9" bowl onto its tail) had its inner rail follow the outline into the counter corner there, so the
later zigzag fanned 1.2-1.6 mm deep over the column's own first stitches (C059 Bold at 15 mm: "6"
83 top-layer crossings in one patch, "9" 57). glyph_columns.clamp_pinch pulls that rung end back
to a joint overlap (joins.KEEP_MM); satin_sim.crossing_clusters tells such a pinch (deep) from a
seam touch (a joint overlap deep).

Pinned here:
* the depth measure on known-answer bands (a 0.3 mm overlap and a 1.5 mm one);
* C059 Bold "6" and "9" at 15 mm: no pinch cluster left, raw crossings down by over a third, the
  same stitch count (within 2 %) and bounding box (within 0.05 mm), the letter still passes and no
  more bare fabric;
* the census reports pinch_clusters next to folds;
* engine-backed: the engine sews the clamped plan with the crossings satin_sim predicts, and the
  pinch gone (docs/evidence/P1-26a/NOTES.md).
"""

from __future__ import annotations

import pytest

from cli_anything_inkstitch.binary import discover

try:
    import fontTools  # noqa: F401
    import scipy  # noqa: F401
    import svgelements  # noqa: F401
    from cli_anything_inkstitch.regress.census import find_font
    C059 = find_font("C059-Bold.otf")
    HAVE = C059 is not None
except ImportError:
    HAVE = False
needs_c059 = pytest.mark.skipif(not HAVE, reason="planner deps or C059 Bold (fonts-urw-base35) missing")


def _band(x0, x1, y0, y1, step, across):
    """A zigzag filling a box: stitches across x (across='x') or across y, every step."""
    pts = []
    if across == "x":
        y, k = y0, 0
        while y <= y1 + 1e-9:
            pts.append((x0, y) if k % 2 == 0 else (x1, y + step / 2))
            pts.append((x1, y + step / 2) if k % 2 == 0 else (x0, y + step))
            y += step
            k += 1
    else:
        x, k = x0, 0
        while x <= x1 + 1e-9:
            pts.append((x, y0) if k % 2 == 0 else (x + step / 2, y1))
            pts.append((x + step / 2, y1) if k % 2 == 0 else (x + step, y0))
            x += step
            k += 1
    return pts


class TestPinchDepth:
    def _depth(self, overlap):
        from cli_anything_inkstitch.trace import satin_sim as ss
        early = _band(0.0, 2.0, 0.0, 4.0, 0.4, "x")              # stitches across x, y 0..4
        late = _band(0.0, 2.0, 4.0 - overlap, 8.0, 0.4, "y")      # stitches across y, from 4 - overlap
        cl = ss.crossing_clusters(early + late)
        assert cl, "the two bands must cross"
        return max(c["depth_mm"] for c in cl)

    def test_a_joint_overlap_is_not_a_pinch(self):
        from cli_anything_inkstitch.trace.satin_sim import PINCH_DEPTH_MM
        d = self._depth(0.3)
        assert d == pytest.approx(0.3, abs=0.1)
        assert d <= PINCH_DEPTH_MM

    def test_a_deep_overlap_is_a_pinch(self):
        from cli_anything_inkstitch.trace.satin_sim import PINCH_DEPTH_MM
        d = self._depth(1.5)
        assert d == pytest.approx(1.5, abs=0.2)
        assert d > PINCH_DEPTH_MM

    def test_no_crossings_no_clusters(self):
        from cli_anything_inkstitch.trace import satin_sim as ss
        assert ss.crossing_clusters(_band(0.0, 2.0, 0.0, 4.0, 0.4, "x")) == []


def _plans(ch):
    from cli_anything_inkstitch.trace import glyph_columns as gc
    (off,) = gc.plan_text(str(C059), ch, 15.0, clamp_pinches=False)
    (on,) = gc.plan_text(str(C059), ch, 15.0)
    return off, on


@needs_c059
class TestClampSixAndNine:
    @pytest.mark.parametrize("ch", ["6", "9"])
    def test_pinch_goes_raw_crossings_drop(self, ch):
        from cli_anything_inkstitch.trace import satin_sim as ss
        off, on = _plans(ch)
        assert off.ok and on.ok
        assert len(on.columns) == len(off.columns)
        pin_off = sum(len(ss.column_pinches(c)) for c in off.columns if not c.closed)
        pin_on = sum(len(ss.column_pinches(c)) for c in on.columns if not c.closed)
        x_off = sum(ss.column_crossings(c) for c in off.columns if not c.closed)
        x_on = sum(ss.column_crossings(c) for c in on.columns if not c.closed)
        assert pin_off >= 1 and pin_on == 0                   # measured 1 -> 0 for both
        assert x_on <= 0.65 * x_off                           # measured 83 -> 46, 57 -> 37
        assert on.check.get("pinch_clamped")

    @pytest.mark.parametrize("ch", ["6", "9"])
    def test_stitches_and_box_hold(self, ch):
        from shapely.ops import unary_union

        from cli_anything_inkstitch.trace import glyph_columns as gc
        from cli_anything_inkstitch.trace import satin_sim as ss
        from cli_anything_inkstitch.trace.joins import BARE_TOL_MM2, _bare, _outline
        off, on = _plans(ch)
        n_off = sum(len(ss.stitches(c.left, c.right)) for c in off.columns)
        n_on = sum(len(ss.stitches(c.left, c.right)) for c in on.columns)
        assert abs(n_on - n_off) <= 0.02 * n_off
        b_off = unary_union([gc.column_shape(c) for c in off.columns]).bounds
        b_on = unary_union([gc.column_shape(c) for c in on.columns]).bounds
        assert all(abs(a - b) <= 0.05 for a, b in zip(b_off, b_on))
        ol = _outline(on.contours)
        assert _bare(ol, on.columns) <= _bare(ol, off.columns) + BARE_TOL_MM2

    def test_untouched_column_is_unchanged(self):
        off, on = _plans("6")
        # the "6" bowl column is clamped, its top terminal (col 1) is not
        assert on.columns[1].left == off.columns[1].left and on.columns[1].right == off.columns[1].right

    def test_census_reports_pinch_clusters(self):
        from cli_anything_inkstitch.regress.census import letter_faults
        off, on = _plans("6")
        f_off, f_on = letter_faults(off), letter_faults(on)
        assert f_off["pinch_clusters"] == 1 and f_on["pinch_clusters"] == 0
        assert f_off["folds"] == 83 and f_on["folds"] < f_off["folds"]


@needs_c059
@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
class TestEngineAgrees:
    def test_engine_sews_the_clamp(self, tmp_path):
        import importlib.util
        from pathlib import Path
        spec = importlib.util.spec_from_file_location(
            "engine69", Path(__file__).resolve().parents[1] / "docs" / "evidence" / "P1-26a" / "engine69.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        from cli_anything_inkstitch.trace.satin_sim import PINCH_DEPTH_MM
        off = m.sew(str(C059), "6", 15.0, False, tmp_path / "off")
        on = m.sew(str(C059), "6", 15.0, True, tmp_path / "on")
        e_off = [c["crossings"] for c in off["engine"]]
        e_on = [c["crossings"] for c in on["engine"]]
        assert e_off == off["sim"] and e_on == on["sim"]       # measured [83, 0] and [46, 0]
        deep = lambda r: [x for c in r["engine"] for x in c["clusters"] if x["depth_mm"] > PINCH_DEPTH_MM]
        assert deep(off) and not deep(on)
        assert [c["stitches"] for c in on["engine"]] == [c["stitches"] for c in off["engine"]]
