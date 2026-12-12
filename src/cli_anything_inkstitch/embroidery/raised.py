"""Raised satin (P8-4): lettering that stands up without foam.

A raised satin is a satin column sewn over padding layers of satin, so the
top layer sits on a cushion of thread. Commercial software builds it the
same way ("Raised Satin" in Wilcom EmbroideryStudio: several satin layers;
Bernina: a lower-density base satin, then intermediate layers).

Sources (digitizing guidance, starting points; confirm on a sew-out):

* Wilcom EmbroideryStudio help, "Raised satin"
  (docs.wilcom.com/embroiderystudio/27/en/OnlineHelp/Digitizing/stitches/
  stitches-12.htm): best on objects 7 mm wide or less; 3 or 4 layers for
  the best loft; manual spacing about 0.30 mm; automatic underlay may need
  to be turned off. Suits lettering and narrow columns of even width.
* Bernina "Challenge 2" (bernina.com, Learn and Create): a lower-density
  base satin, then one or more satin layers on top.

No source gives the padding layers' width. Each padding layer here is
narrower than the one above it by ``PAD_STEP_PERCENT`` of the width on each
side, so the stack is domed and the padding's needle holes stay inside the
top satin's edge instead of stacking on the rail (four layers of
penetrations on one line cut the fabric). The step is a starting point.

Engine readers (lib/elements/satin_column.py):

* ``pull_compensation_percent`` (get_split_float_param, no clamp): a
  negative value narrows the column, measured: -20 on a 4 mm column sews
  10.8-13.2 instead of 10-14. It moves both penetrations of every pair, so
  the padding follows the column's own shape.
* ``zigzag_spacing_mm``, the underlay toggles, ``max_stitch_length_mm`` as
  in embroidery/puff.py.
"""

from __future__ import annotations

LAYERS = 3                  # Wilcom: 3 or 4 layers
MAX_LAYERS = 4
TOP_SPACING_MM = 0.3        # Wilcom: about 0.30 mm for the best loft
PAD_SPACING_MM = 0.4        # Bernina: a lower-density base (engine default spacing)
PAD_STEP_PERCENT = 10       # each padding layer 10 % narrower a side than the next
MAX_WIDTH_MM = 7.0          # Wilcom: 7 mm or less
MIN_WIDTH_MM = 1.5          # below this a 20 % narrower pad is under 1 mm: no loft


def pad_settings(k: int, layers: int) -> dict[str, str]:
    """Padding layer k (1 = the base, sewn first) of a stack of ``layers``.
    The base keeps a centre walk to anchor the stack; the others sew no
    underlay."""
    inset = (layers - k) * PAD_STEP_PERCENT
    return {
        "zigzag_spacing_mm": f"{PAD_SPACING_MM:g}",
        "center_walk_underlay": "True" if k == 1 else "False",
        "contour_underlay": "False",
        "zigzag_underlay": "False",
        "pull_compensation_mm": "0",
        "pull_compensation_percent": f"{-inset:g}",
        "max_stitch_length_mm": "",
        "trim_after": "",
        "stop_after": "",
    }


def top_settings() -> dict[str, str]:
    """The top satin: Wilcom's spacing, no underlay (the padding is its
    underlay)."""
    return {
        "zigzag_spacing_mm": f"{TOP_SPACING_MM:g}",
        "center_walk_underlay": "False",
        "contour_underlay": "False",
        "zigzag_underlay": "False",
    }


def width_reason(narrowest_mm: float, widest_mm: float, split: bool) -> str | None:
    """Why a column is left flat, or None when it can be raised."""
    if split:
        return "a split satin: padding under a split column shows through the cuts"
    if widest_mm > MAX_WIDTH_MM:
        return (f"{widest_mm:.1f} mm wide: raised satin is for columns {MAX_WIDTH_MM:g} mm "
                "or narrower (Wilcom)")
    if narrowest_mm < MIN_WIDTH_MM:
        return f"{narrowest_mm:.1f} mm at its narrowest: too narrow to pad"
    return None


# ---- junctions --------------------------------------------------------------
#
# Where one column of a letter runs onto another (an F's bars onto its stem)
# both columns' padding would stack there: measured on DejaVu Sans Bold "PUFF"
# at 25 mm, 3 layers took the densest 0.5 mm cell from 28 to 36 /mm² (over
# tools density-map's 35 error line), 4 layers to 44, all at the F junctions.
# So a column's padding stops where it meets a column earlier in the same
# letter (which already padded that spot), JUNCTION_GAP_MM short of it.

JUNCTION_GAP_MM = 0.5


def clip_pad(rails: list, rungs: list, earlier: list, uu_per_mm: float, steps: int = 200):
    """The padding's rails and rungs with the parts on earlier columns cut
    away: (rails, rungs, clipped?) or None when nothing worth padding is left
    (under 1 mm of column).

    The column is cut across, never along: a station (both rails at the same
    fraction of their length) is blocked when the middle of the stitch there
    lies on an earlier column (grown by JUNCTION_GAP_MM), and the padding
    keeps the longest run of free stations. Cutting each rail on its own
    skews the padding where a neighbour only overlaps one edge (an F's bar
    0.2 mm onto its stem): the pad's stitches then run diagonally.
    """
    from shapely.geometry import LineString, Point
    from shapely.ops import substring, unary_union
    from cli_anything_inkstitch.embroidery.wide_shapes import _orient
    if not earlier:
        return rails, rungs, False
    block = unary_union(earlier).buffer(JUNCTION_GAP_MM * uu_per_mm)
    a, b = LineString(rails[0]), LineString(_orient(rails[0], rails[1]))
    free = []
    for i in range(steps + 1):
        t = i / steps
        p, q = a.interpolate(t, normalized=True), b.interpolate(t, normalized=True)
        free.append(not block.contains(Point((p.x + q.x) / 2, (p.y + q.y) / 2)))
    if all(free):
        return rails, rungs, False
    best, cur = (0, -1), None
    for i, f in enumerate(free + [False]):
        if f and cur is None:
            cur = i
        elif not f and cur is not None:
            if i - 1 - cur > best[1] - best[0]:
                best = (cur, i - 1)
            cur = None
    t0, t1 = best[0] / steps, best[1] / steps
    if best[1] < best[0] or min(a.length, b.length) * (t1 - t0) < 1.0 * uu_per_mm:
        return None
    out = [[tuple(c) for c in substring(line, t0, t1, normalized=True).coords]
           for line in (a, b)]
    na, nb = LineString(out[0]), LineString(out[1])
    kept = [g for g in rungs if LineString(g).intersects(na) and LineString(g).intersects(nb)]
    return out, kept, True


def rails_d(rails: list, rungs: list) -> str:
    f = lambda p: f"{p[0]:.4f},{p[1]:.4f}"  # noqa: E731
    return " ".join("M " + " L ".join(f(p) for p in line) for line in [*rails, *rungs])
