"""The thin parts of small lettering set from a font (SL-1a): serif feet, hairline joins and tails.

plan_text ends every column where the letter gets narrower than art_columns.MIN_TIP_MM (0.4 mm). In a
light serif at 4-8 mm the feet, the tops of the arches and the tails are 0.2-0.35 mm all along, so
they were cut off whole: Liberation Serif 6 mm sewed 51 of 63 letters with a bare piece 0.6 mm or
longer, Lora 5 mm a "w" without its last stroke. flat_check can't see it: it leaves out of the bare
area whatever is narrower than MIN_TIP_MM.

Only a letter that has lost such a piece (lost_mm) is touched, in two steps, each kept only if the
letter comes out better (_better): it is planned again by the rules for traced artwork (SL-1), ending
its columns at THIN_TIP_MM; then a foot the planner still drew no stroke for gets its own bar
(add_feet). The engine widens a thin column by its pull compensation, so a 0.25 mm bar sews about
0.65 mm wide at text-to-satin's default 0.2 mm a side.
"""

from __future__ import annotations

import math
import statistics

from cli_anything_inkstitch.trace.glyph_columns import (
    MICRO_MM, PlannedColumn, PlannedLetter, column_shape, glyph_polygon, plan_quality, seam_report,
)

LOST_MM = 0.6            # a bare piece this long is a lost foot, join or tail, not a corner
LOST_SHARE = 0.1         # ...and at least this share of the letter's longer side (0.6 mm of a 15 mm letter is a corner)
LOST_OPEN_MM = 0.12      # ...once slivers narrower than this along the edges are taken away
THIN_MM = 0.55           # only a piece that is this thin somewhere: a wedge left at a bold letter's junction is not
THIN_LONG_MM = 0.3       # ...for at least this far
THIN_TIP_MM = 0.2        # where a re-planned column ends (art_columns.MIN_TIP_MM elsewhere)
OVERLAP_SQ = 1.5         # columns may lie on each other this much (a bar across a stem: 1 square)
HOOK_DEG = 55.0          # a stem's end bent into its serif (hooked_ends)
HOOK_WIDTHS = 1.3
DOUBLED_SHARE = 0.5      # ...or more, if that is at most this share of the newly sewn area
FOOT_MM = 0.35           # the shortest bare piece beside a stem that is a foot
FOOT_SHARE = 0.06        # ...as a share of the letter's longer side
FOOT_MAX_MM = 0.6        # ...and the thickest
FOOT_BAR_MM = 0.2        # a bar thinner than this is a sliver between two columns, not a foot
FOOT_NEW_SHARE = 0.35    # at least this much of a bar lies where nothing is sewn yet
FOOT_MIN_MM = 0.12       # a bar's ends stop where it gets thinner than this
FOOT_SLOPE_DEG = 25.0    # a foot runs along the line of text
FOOT_STEP_MM = 0.2
FOOT_KEEP_MM = 0.15      # how far a stem reaches into the bar across its foot
PATCH_TUCK_MM = 0.25     # how far a lost piece sewn on its own reaches under its neighbours
FOOT_TUCK_MM = 0.4       # how far a one-sided foot reaches into its stem


def _cover(cols):
    from shapely.ops import unary_union
    return unary_union([column_shape(c) for c in cols])


def _parts(shape) -> list:
    return [g for g in getattr(shape, "geoms", [shape]) if g.area > 0]


def _long(p) -> float:
    q = list(p.minimum_rotated_rectangle.exterior.coords)
    return max(math.dist(q[0], q[1]), math.dist(q[1], q[2]))


def _pieces(planned: PlannedLetter):
    """The bare pieces that are thin: [(piece, its longest side, its short side, its angle off level in degrees)]"""
    glyph = glyph_polygon(planned.contours)
    if glyph is None:
        return []
    glyph = glyph.buffer(0)
    r = LOST_OPEN_MM / 2
    bare = glyph.difference(_cover(planned.columns)).buffer(-r).buffer(r)
    thin = glyph.difference(glyph.buffer(-THIN_MM / 2).buffer(THIN_MM / 2)).buffer(-r).buffer(r)
    out = []
    for p in getattr(bare, "geoms", [bare]):
        if p.is_empty or not any(_long(t) >= THIN_LONG_MM for t in _parts(thin.intersection(p))):
            continue
        q = list(p.minimum_rotated_rectangle.exterior.coords)
        (a, b), (c, d) = sorted([(math.dist(q[0], q[1]), (q[0], q[1])), (math.dist(q[1], q[2]), (q[1], q[2]))],
                                reverse=True)
        dx, dy = b[1][0] - b[0][0], b[1][1] - b[0][1]
        out.append((p, a, c, math.degrees(math.atan2(abs(dy), abs(dx)))))
    return out


def _size(planned: PlannedLetter) -> float:
    xs, ys = zip(*(p for c in planned.contours for p in c))
    return max(max(xs) - min(xs), max(ys) - min(ys))


def _lost(planned: PlannedLetter) -> list:
    least = max(LOST_MM, LOST_SHARE * _size(planned))
    return [(n, p) for p, n, _w, _a in _pieces(planned) if n >= least]


def lost_mm(planned: PlannedLetter) -> float:
    """Total length of the letter's lost pieces: bare, and LOST_MM and LOST_SHARE long or more."""
    return sum(n for n, _p in _lost(planned))


def hooked_ends(c: PlannedColumn) -> int:
    """Ends of an open column with a corner of HOOK_DEG or more within HOOK_WIDTHS of its width: a serif
    sewn as the bent end of its stem. The engine spreads the turn down the stem, which sews slanted
    (Liberation Serif "u" 6 mm)."""
    if c.closed or len(c.left) < 3:
        return 0
    mid = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in zip(c.left, c.right)]
    reach = HOOK_WIDTHS * statistics.median(c.widths())
    n = 0
    for pts in (mid, mid[::-1]):
        along = 0.0
        for a, b, d in zip(pts, pts[1:], pts[2:]):
            along += math.dist(a, b)
            if along > reach:
                break
            turn = abs(math.atan2(b[1] - a[1], b[0] - a[0]) - math.atan2(d[1] - b[1], d[0] - b[0]))
            if math.degrees(min(turn, 2 * math.pi - turn)) >= HOOK_DEG:
                n += 1
                break
    return n


def _faults(p: PlannedLetter) -> tuple:
    from cli_anything_inkstitch.trace import satin_sim
    q, s = plan_quality(p), seam_report(p)
    return (sum(satin_sim.column_crossings(c) for c in p.columns if not c.closed), s["fans"],
            max(q["overlap_squares"], OVERLAP_SQ), max(q["self_overlap_squares"], 0.1))


def _sewn(p: PlannedLetter) -> float:
    glyph = glyph_polygon(p.contours)
    return _cover(p.columns).intersection(glyph.buffer(0)).area


def _doubled(p: PlannedLetter) -> float:
    return sum(column_shape(c).area for c in p.columns) - _cover(p.columns).area


def _better(new: PlannedLetter | None, old: PlannedLetter) -> bool:
    """Less of the letter is lost, and it sews no worse: no more crossings, fans or stacking."""
    if new is None or not new.ok or not new.columns:
        return False
    if not old.ok or not old.columns:
        return _faults(new)[0] == 0 and plan_quality(new)["overlap_squares"] <= OVERLAP_SQ
    if plan_quality(new)["bare_pct"] >= plan_quality(old)["bare_pct"]:
        return False
    (*a, piled, own), (*b, was, own_was) = _faults(new), _faults(old)
    if any(x > y for x, y in zip(a, b)) or own > own_was + 1e-9:
        return False
    # a thin arm that shares its foot with another stroke lies on it by several squares of its own
    # small width: still better than no arm (Liberation Serif "y" 5 mm)
    return piled <= was + 1e-9 or _doubled(new) - _doubled(old) <= DOUBLED_SHARE * (_sewn(new) - _sewn(old))


def _bar(glyph, x0: float, x1: float, y0: float, y1: float) -> PlannedColumn | None:
    """A level column over the part of the glyph between y0 and y1, from x0 to x1."""
    from shapely.geometry import LineString
    n = max(2, round((x1 - x0) / FOOT_STEP_MM) + 1)
    up, low = [], []
    for k in range(n):
        x = x0 + (x1 - x0) * k / (n - 1)
        cut = glyph.intersection(LineString([(x, y0), (x, y1)]))
        cut = max(getattr(cut, "geoms", [cut]), key=lambda g: g.length)
        if cut.length < FOOT_MIN_MM:
            if up and x < x1 - FOOT_STEP_MM:
                return None             # not one bar
            continue
        ys = [p[1] for p in cut.coords]
        up.append((x, max(ys)))
        low.append((x, min(ys)))
    if len(up) < 2 or up[-1][0] - up[0][0] < MICRO_MM:
        return None
    thick = statistics.median(a[1] - b[1] for a, b in zip(up, low))
    return PlannedColumn(up, low, False) if FOOT_BAR_MM <= thick <= FOOT_MAX_MM else None


def _shorten(c: PlannedColumn, bar) -> PlannedColumn:
    """The column with an end that runs through the bar cut back to FOOT_KEEP_MM inside it."""
    from shapely.geometry import Point
    if c.closed:
        return c
    core = bar.buffer(-FOOT_KEEP_MM, join_style=2) if min(bar.bounds[3] - bar.bounds[1], 9) > 2.2 * FOOT_KEEP_MM else bar
    pairs = list(zip(c.left, c.right))

    def mid(p):
        return (p[0][0] + p[1][0]) / 2, (p[0][1] + p[1][1]) / 2

    def front(pairs):
        if not bar.buffer(0.05).contains(Point(mid(pairs[0]))):
            return pairs
        k = 0
        while k + 1 < len(pairs) and core.contains(Point(mid(pairs[k + 1]))):
            k += 1
        if k + 1 >= len(pairs):
            return pairs
        a, b = pairs[k], pairs[k + 1]
        lo, hi = 0.0, 1.0

        def at(t):
            return tuple(tuple(p[i] + (q[i] - p[i]) * t for i in (0, 1)) for p, q in zip(a, b))
        for _ in range(20):
            m = (lo + hi) / 2
            lo, hi = (m, hi) if core.buffer(0.05).contains(Point(mid(at(m)))) else (lo, m)
        return [at(lo)] + pairs[k + 1:]
    pairs = front(front(pairs)[::-1])[::-1]
    if len(pairs) < 2 or math.dist(mid(pairs[0]), mid(pairs[-1])) < MICRO_MM:
        return c
    return PlannedColumn([p[0] for p in pairs], [p[1] for p in pairs], False)


def add_feet(planned: PlannedLetter) -> PlannedLetter:
    """A level bar for each serif foot no column sews: over the bare pieces either side of a stem and
    the stem between them, the stem ending in the bar, as the planner cuts the feet it does see. One
    bar at a time, each kept only if the letter is better for it."""
    glyph = glyph_polygon(planned.contours)
    least = max(FOOT_MM, FOOT_SHARE * _size(planned))
    done: list = []
    while glyph is not None:
        feet = [p.bounds for p, n, w, a in _pieces(planned)
                if n >= least and w <= FOOT_MAX_MM and a <= FOOT_SLOPE_DEG and p.bounds not in done]
        if not feet:
            break
        x0, y0, x1, y1 = b = min(feet)
        done.append(b)
        for q in feet:                          # the other side of the same stem
            if q is not b and min(y1, q[3]) - max(y0, q[1]) > 0.5 * min(y1 - y0, q[3] - q[1]):
                from shapely.geometry import box
                between = glyph.intersection(box(x1 - .01, max(y0, q[1]), q[0] + .01, min(y1, q[3])))
                if between.area > 0.8 * (q[0] - x1) * (min(y1, q[3]) - max(y0, q[1])):
                    y0, y1, x1 = min(y0, q[1]), max(y1, q[3]), q[2]
                    done.append(q)
                    break
        else:                                   # one side only: tuck it into whatever it stands against
            x0, x1 = x0 - FOOT_TUCK_MM, x1 + FOOT_TUCK_MM
        bar = _bar(glyph, x0 + .02, x1 - .02, y0, y1)
        if bar is None:
            continue
        area = column_shape(bar)
        if area.difference(_cover(planned.columns)).area < FOOT_NEW_SHARE * area.area:
            continue
        cols = [_shorten(c, area) for c in planned.columns]
        host = max(range(len(cols)), key=lambda k: column_shape(planned.columns[k]).intersection(area).area)
        trial = PlannedLetter(planned.char, cols[:host + 1] + [bar] + cols[host + 1:], planned.contours, True,
                              {**planned.check, "feet_added": planned.check.get("feet_added", 0) + 1}, planned.error)
        if _better(trial, planned) and seam_report(trial)["hard_seams"] <= seam_report(planned)["hard_seams"]:
            planned = trial
    return planned


def add_lost(planned: PlannedLetter, plan) -> PlannedLetter:
    """Each piece still lost, planned as a shape of its own (plan(contours) -> its columns): the
    middle arm of an "E" that the junction beside it took, the thin arm of a "y"."""
    glyph = glyph_polygon(planned.contours).buffer(0)
    for _n, piece in sorted(_lost(planned), key=lambda t: -t[0]):
        part = glyph.intersection(piece.buffer(PATCH_TUCK_MM))
        part = max(getattr(part, "geoms", [part]), key=lambda g: g.area)
        cols = plan([list(part.exterior.coords[:-1])] + [list(h.coords[:-1]) for h in part.interiors])
        cols = [c for c in cols or [] if max(c.rail_lengths()) >= MICRO_MM]
        if not cols:
            continue
        host = max(range(len(planned.columns)), key=lambda k: -column_shape(planned.columns[k]).distance(piece))
        trial = PlannedLetter(planned.char, planned.columns[:host + 1] + cols + planned.columns[host + 1:],
                              planned.contours, True,
                              {**planned.check, "parts_added": planned.check.get("parts_added", 0) + 1}, planned.error)
        if _better(trial, planned):
            planned = trial
    return planned


def complete(planned: PlannedLetter, replan, plan) -> PlannedLetter:
    """The letter with its thin parts sewn, or as it was. replan() plans it by the thin rules,
    plan(contours) the columns of one piece of it."""
    def patched(p):
        p = add_feet(p)
        return add_lost(p, plan) if lost_mm(p) else p

    def hooks(p):
        return sum(hooked_ends(c) for c in p.columns)
    if planned.ok and not lost_mm(planned):
        return add_feet(planned)
    new = replan()
    old = patched(planned) if planned.ok else None
    if not _better(new, planned):
        return old or planned
    new.check["thin_parts"] = True
    new = patched(new)
    if old and _better(old, planned) and hooks(old) < hooks(new) and lost_mm(old) <= lost_mm(new) + FOOT_MM:
        return old
    return new
