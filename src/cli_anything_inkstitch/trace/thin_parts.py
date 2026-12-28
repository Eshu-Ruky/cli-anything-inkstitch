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

Then the letters with strokes this thin are tidied (SL-1b): a foot bent off its stem becomes a bar of
its own (unhook), a stem that stops short of its foot runs on into it (close_foot_gaps), a bare round
end gets a small satin (add_ends). A letter refused for a stroke planned twice loses the copy first
(drop_doubled).
"""

from __future__ import annotations

import math
import statistics

from cli_anything_inkstitch.trace.glyph_columns import (
    MICRO_MM, PlannedColumn, PlannedLetter, column_shape, flag_stacked, glyph_polygon, plan_quality, seam_report,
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
FILL_DOUBLED_SHARE = 0.15  # a letter that would be a fill may lie double on this share of itself (Lora 6 mm "E")
DOUBLED_SHARE = 0.5      # ...or more, if that is at most this share of the newly sewn area
FOOT_MM = 0.35           # the shortest bare piece beside a stem that is a foot
FOOT_SHARE = 0.06        # ...as a share of the letter's longer side
FOOT_MAX_MM = 0.6        # ...and the thickest
FOOT_BAR_MM = 0.2        # a bar thinner than this is a sliver between two columns, not a foot
FOOT_NEW_SHARE = 0.35    # at least this much of a bar lies where nothing is sewn yet
FOOT_MIN_MM = 0.12       # a bar's ends stop where it gets thinner than this
FOOT_REST_SHARE = 0.15   # a planned column with less than this left outside a new bar is part of that foot
FOOT_GAP_MM = 0.7        # a stem stopping this short of its foot runs on into it
UNHOOK_BARE_PCT = 1.5    # a foot unbent from its stem may leave this much more of the letter bare
FOOT_SLOPE_DEG = 25.0    # a foot runs along the line of text
FOOT_STEP_MM = 0.2
FOOT_KEEP_MM = 0.15      # how far a stem reaches into the bar across its foot
END_WIDE_MM = 0.3        # a bare patch at least this wide on average is a stroke's end, not a sliver
END_MAX_MM = 2.0         # ...and no thicker than this
END_OUTSIDE_MM2 = 0.05   # how much more of a letter with such an end may lie past its outline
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


def has_thin_strokes(planned: PlannedLetter) -> bool:
    """Whether some stroke of the letter is thinner than THIN_MM for LOST_MM or more: a light serif at
    a small size. Bold and plain letters keep their plan."""
    glyph = glyph_polygon(planned.contours)
    if glyph is None:
        return False
    glyph = glyph.buffer(0)
    return any(_long(p) >= LOST_MM for p in
               _parts(glyph.difference(glyph.buffer(-THIN_MM / 2).buffer(THIN_MM / 2 + 0.02))))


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
        return _faults(new)[0] == 0 and (plan_quality(new)["overlap_squares"] <= OVERLAP_SQ
                                         or _doubled(new) <= FILL_DOUBLED_SHARE * _sewn(new))
    if plan_quality(new)["bare_pct"] >= plan_quality(old)["bare_pct"]:
        return False
    (*a, piled, own), (*b, was, own_was) = _faults(new), _faults(old)
    if any(x > y for x, y in zip(a, b)) or own > own_was + 1e-9:
        return False
    # a thin arm that shares its foot with another stroke lies on it by several squares of its own
    # small width: still better than no arm (Liberation Serif "y" 5 mm)
    return piled <= was + 1e-9 or _doubled(new) - _doubled(old) <= DOUBLED_SHARE * (_sewn(new) - _sewn(old))


def _bar(glyph, x0: float, x1: float, y0: float, y1: float, need: float,
         max_mm: float = FOOT_MAX_MM) -> PlannedColumn | None:
    """A level column over the part of the glyph between y0 and y1, from x0 to x1. It may stop where the
    glyph does, past `need`."""
    from shapely.geometry import LineString
    n = max(2, round((x1 - x0) / FOOT_STEP_MM) + 1)
    up, low = [], []
    for k in range(n):
        x = x0 + (x1 - x0) * k / (n - 1)
        cut = glyph.intersection(LineString([(x, y0), (x, y1)]))
        cut = max(getattr(cut, "geoms", [cut]), key=lambda g: g.length)
        if cut.length < FOOT_MIN_MM:
            if up and x < min(need, x1) - FOOT_STEP_MM:
                return None             # not one bar
            if up:
                break
            continue
        ys = [p[1] for p in cut.coords]
        up.append((x, max(ys)))
        low.append((x, min(ys)))
    if len(up) < 2 or up[-1][0] - up[0][0] < MICRO_MM:
        return None
    thick = statistics.median(a[1] - b[1] for a, b in zip(up, low))
    return PlannedColumn(up, low, False) if FOOT_BAR_MM <= thick <= max_mm else None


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


def _turned(p: PlannedLetter) -> PlannedLetter:
    """The letter mirrored in the diagonal (x and y swapped), rails swapped back to their own sides."""
    return PlannedLetter(p.char, [PlannedColumn(_flip(c.right), _flip(c.left), c.closed) for c in p.columns],
                         [_flip(c) for c in p.contours], p.ok, p.check, p.error)


def add_feet(planned: PlannedLetter) -> PlannedLetter:
    """A bar for each serif no column sews: level ones (the feet of a stem), then upright ones (the
    ends of a "C" or of the arms of an "E")."""
    planned = _add_level(planned)
    turned = _turned(planned)
    new = _add_level(turned, least_mm=LOST_MM)
    return planned if new is turned else _turned(new)


def _add_level(planned: PlannedLetter, least_mm: float = FOOT_MM) -> PlannedLetter:
    """A level bar for each serif foot no column sews: over the bare pieces either side of a stem and
    the stem between them, the stem ending in the bar, as the planner cuts the feet it does see. One
    bar at a time, each kept only if the letter is better for it."""
    glyph = glyph_polygon(planned.contours)
    least = max(least_mm, FOOT_SHARE * _size(planned))
    done: list = []
    while glyph is not None:
        feet = [(p.bounds, n) for p, n, w, a in _pieces(planned)
                if n >= least and w <= FOOT_MAX_MM and a <= FOOT_SLOPE_DEG and p.bounds not in done]
        if not feet:
            break
        (x0, y0, x1, y1), long = min(feet)
        need = x1
        b = min(feet)[0]
        done.append(b)
        for q, _n in feet:                      # the other side of the same stem
            if q is not b and min(y1, q[3]) - max(y0, q[1]) > 0.5 * min(y1 - y0, q[3] - q[1]):
                from shapely.geometry import box
                between = glyph.intersection(box(x1 - .01, max(y0, q[1]), q[0] + .01, min(y1, q[3])))
                if between.area > 0.8 * (q[0] - x1) * (min(y1, q[3]) - max(y0, q[1])):
                    y0, y1, x1 = min(y0, q[1]), max(y1, q[3]), q[2]
                    need = x1
                    done.append(q)
                    break
        else:                                   # one side only: tuck it into whatever it stands against
            x0, x1 = x0 - FOOT_TUCK_MM, x1 + FOOT_TUCK_MM
        trial = _with_bar(planned, _bar(glyph, x0 + .02, x1 - .02, y0, y1, need))
        if trial is None or not _better(trial, planned):
            continue
        # one butt seam more is better than a whole bar of the letter left bare (Lora 6 mm "B")
        if seam_report(trial)["hard_seams"] <= seam_report(planned)["hard_seams"] + (long >= LOST_MM):
            planned = trial
    return planned


def _with_bar(planned: PlannedLetter, bar: PlannedColumn | None) -> PlannedLetter | None:
    """The letter with a bar added, its other columns ending in it. A piece of a foot the planner did
    sew that lies all but FOOT_REST_SHARE under the bar goes."""
    if bar is None:
        return None
    area = column_shape(bar)
    if area.difference(_cover(planned.columns)).area < FOOT_NEW_SHARE * area.area:
        return None
    host = max(planned.columns, key=lambda c: column_shape(c).intersection(area).area)
    cols = []
    for c in planned.columns:
        shape = column_shape(c)
        if c.closed or shape.difference(area.buffer(0.02)).area > FOOT_REST_SHARE * shape.area:
            cols.append(_shorten(c, area))
        if c is host:
            cols.append(bar)
    return _counted(planned, cols, "feet_added")


def _counted(planned: PlannedLetter, cols, what: str) -> PlannedLetter:
    return PlannedLetter(planned.char, cols, planned.contours, True,
                         {**planned.check, what: planned.check.get(what, 0) + 1}, planned.error)


def _reversed(c: PlannedColumn) -> PlannedColumn:
    return PlannedColumn(c.right[::-1], c.left[::-1], c.closed)


def _run_on(c: PlannedColumn, mm: float, from_mm: float = 0.0) -> PlannedColumn | None:
    """The column with its first from_mm cut off and that end run straight on by mm."""
    pairs = list(zip(c.left, c.right))
    mid = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in pairs]
    along, k = 0.0, 0
    while k + 1 < len(mid) and along < from_mm:
        along += math.dist(mid[k], mid[k + 1])
        k += 1
    if k + 1 >= len(pairs):
        return None
    j = k + 1
    while j + 1 < len(mid) and math.dist(mid[k], mid[j]) < 0.3:
        j += 1
    n = math.dist(mid[k], mid[j])
    if n < 1e-6:
        return None
    ux, uy = (mid[k][0] - mid[j][0]) / n, (mid[k][1] - mid[j][1]) / n
    a, b = pairs[k]
    # square to the column, so a slanted end does not run on slanted
    off = ((a[0] - b[0]) * ux + (a[1] - b[1]) * uy) / 2
    new = tuple((p[0] + ux * (mm - s * off), p[1] + uy * (mm - s * off)) for p, s in ((a, 1), (b, -1)))
    rest = [q for q in pairs[k:] if all((e[0] - p[0]) * ux + (e[1] - p[1]) * uy > 0.05 for e, p in zip(new, q))]
    return PlannedColumn([new[0]] + [q[0] for q in rest], [new[1]] + [q[1] for q in rest], False) if rest else None


def close_foot_gaps(planned: PlannedLetter) -> PlannedLetter:
    """Stems that stop short of the bar across their foot run on into it (Liberation Serif 6 mm left a
    0.15 mm strip open across the stem of "H", "K", "h", "n")."""
    from shapely.geometry import LineString
    for k in range(len(planned.columns)):
        for flip in (False, True):
            c = planned.columns[k]
            if c.closed:
                continue
            c = _reversed(c) if flip else c
            end = LineString([c.left[0], c.right[0]])
            bars = [column_shape(o) for i, o in enumerate(planned.columns)
                    if i != k and statistics.median(o.widths()) <= FOOT_MAX_MM]
            gap = min((end.interpolate(0.5, normalized=True).distance(b) for b in bars), default=0)
            if not 0.02 < gap <= FOOT_GAP_MM:
                continue
            was, best = _outside(planned) + 0.02, planned
            for cut in (0.0, 0.3, 0.6):         # a slanted end points the wrong way: go on from further back
                new = _run_on(c, gap + FOOT_KEEP_MM + cut, cut)
                if new is None:
                    continue
                cols = list(planned.columns)
                cols[k] = _reversed(new) if flip else new
                trial = _counted(planned, cols, "foot_gaps_closed")
                if _better(trial, best) and _outside(trial) <= was:
                    best = trial
            planned = best
    return planned


def _outside(p: PlannedLetter) -> float:
    return _cover(p.columns).difference(glyph_polygon(p.contours).buffer(0)).area


def unhook(planned: PlannedLetter) -> PlannedLetter:
    """A serif sewn as the bent end of its stem becomes a bar of its own, and the stem runs straight
    (Liberation Serif "j" 4-5 mm)."""
    from shapely.geometry import LineString, Point
    glyph = glyph_polygon(planned.contours).buffer(0)
    for k in range(len(planned.columns)):
        for flip in (False, True):
            c = planned.columns[k]
            c = _reversed(c) if flip else c
            if not hooked_ends(c):
                continue
            before, best = _hooks(planned), None
            width = statistics.median(c.widths())
            for cut in (0.6, 1.0, HOOK_WIDTHS, 1.6):
                stem = _run_on(c, 0.0, cut * width)
                if stem is None:
                    continue
                far = _run_on(stem, 4 * width)
                if far is None:
                    continue
                (a, b), (e, f) = (stem.left[0], stem.right[0]), (far.left[0], far.right[0])
                m = LineString([((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), ((e[0] + f[0]) / 2, (e[1] + f[1]) / 2)])
                hit = m.intersection(glyph.exterior if glyph.geom_type == "Polygon" else glyph.boundary)
                if hit.is_empty:
                    continue
                new = _run_on(stem, Point(m.coords[0]).distance(hit) - 0.02)
                if new is None:
                    continue
                cols = list(planned.columns)
                cols[k] = _reversed(new) if flip else new
                trial = close_foot_gaps(add_feet(_counted(planned, cols, "unhooked")))
                bare = plan_quality(trial)["bare_pct"]
                spare = UNHOOK_BARE_PCT if trial.check.get("feet_added", 0) > planned.check.get("feet_added", 0) else 0
                if (_hooks(trial) < before and lost_mm(trial) <= lost_mm(planned)
                        and bare <= plan_quality(planned)["bare_pct"] + spare
                        and all(x <= y + 1e-9 for x, y in zip(_faults(trial), _faults(planned)))
                        and seam_report(trial)["hard_seams"] <= seam_report(planned)["hard_seams"]
                        and _outside(trial) <= _outside(planned) + 0.02
                        and (best is None or bare < best[0])):
                    best = (bare, trial)
            if best:
                return unhook(best[1])
    return planned


def _hooks(p: PlannedLetter) -> int:
    return sum(hooked_ends(c) for c in p.columns)


def drop_doubled(planned: PlannedLetter) -> PlannedLetter:
    """A letter refused because one column lies on top of others (flag_stacked), without that column:
    it stays refused if that leaves it bare (Caladea "y" 5 mm: the thin arm was planned twice)."""
    if planned.ok or not planned.check.get("ok") or "stacked_share" not in planned.check:
        return planned
    for k, c in enumerate(planned.columns):
        rest = planned.columns[:k] + planned.columns[k + 1:]
        if len(planned.columns) < 3 or c.closed:
            continue
        shape = column_shape(c)
        if shape.difference(_cover(rest)).area > FOOT_REST_SHARE * shape.area:
            continue
        check = {n: v for n, v in planned.check.items() if n not in ("stacked", "stacked_share")}
        trial = flag_stacked(PlannedLetter(planned.char, rest, planned.contours, True,
                                           {**check, "doubled_dropped": 1}))
        if trial.ok and _faults(trial)[0] == 0:
            return trial
    return planned


def add_lost(planned: PlannedLetter, plan) -> PlannedLetter:
    """Each piece still lost, planned as a shape of its own (plan(contours) -> its columns): the
    middle arm of an "E" that the junction beside it took, the thin arm of a "y"."""
    glyph = glyph_polygon(planned.contours).buffer(0)
    for _n, piece in sorted(_lost(planned), key=lambda t: -t[0]):
        cols = [c for c in plan(_rings(_piece_at(glyph, piece))) or [] if max(c.rail_lengths()) >= MICRO_MM]
        if cols:
            trial = _inserted(planned, planned.columns, cols, piece, "parts_added")
            if _better(trial, planned):
                planned = trial
    return planned


def add_ends(planned: PlannedLetter, plan) -> PlannedLetter:
    """The same for a bare patch too thick to count as a lost thin part: the round end of a small "a",
    "f" or "r" that its stroke stopped short of (Caladea 5-6 mm)."""
    glyph = glyph_polygon(planned.contours).buffer(0)
    bare = glyph.difference(_cover(planned.columns)).buffer(-LOST_OPEN_MM / 2).buffer(LOST_OPEN_MM / 2)
    least = max(LOST_MM, LOST_SHARE * _size(planned))
    ends = [p for p in _parts(bare) if _long(p) >= least and p.area >= END_WIDE_MM * _long(p)]
    for piece in sorted(ends, key=lambda p: -p.area):
        part = _piece_at(glyph, piece)
        (x0, y0, x1, y1), turned = part.bounds, _swapped(part)
        level = _bar(part, x0 + .05, x1 - .05, y0, y1, x1, END_MAX_MM)
        upright = _bar(turned, y0 + .05, y1 - .05, x0, x1, y1, END_MAX_MM)
        tries = [plan(_rings(part)), [level] if level else None,
                 [PlannedColumn(_flip(upright.right), _flip(upright.left), False)] if upright else None]
        best = planned
        for cols in tries:
            if not cols:
                continue
            old = [_shorten(c, _cover(cols)) for c in planned.columns]
            trial = _inserted(planned, old, cols, piece, "ends_added")
            if _better(trial, best) and _outside(trial) <= _outside(planned) + END_OUTSIDE_MM2:
                best = trial
        planned = best
    return planned


def _flip(pts):
    return [(y, x) for x, y in pts]


def _swapped(poly):
    from shapely.geometry import Polygon
    return Polygon(_flip(poly.exterior.coords), [_flip(h.coords) for h in poly.interiors])


def _piece_at(glyph, piece):
    """The piece with PATCH_TUCK_MM of the letter around it, so it reaches under its neighbours."""
    part = glyph.intersection(piece.buffer(PATCH_TUCK_MM))
    return max(getattr(part, "geoms", [part]), key=lambda g: g.area)


def _rings(poly) -> list:
    return [list(poly.exterior.coords[:-1])] + [list(h.coords[:-1]) for h in poly.interiors]


def _inserted(planned: PlannedLetter, old, cols, piece, what: str) -> PlannedLetter:
    """cols sewn right after the column nearest the piece."""
    host = max(range(len(old)), key=lambda k: -column_shape(planned.columns[k]).distance(piece))
    return _counted(planned, old[:host + 1] + cols + old[host + 1:], what)


def complete(planned: PlannedLetter, replan, plan) -> PlannedLetter:
    """The letter with its thin parts sewn, or as it was. replan() plans it by the thin rules,
    plan(contours) the columns of one piece of it."""
    def patched(p):
        p = add_feet(p)
        return add_lost(p, plan) if lost_mm(p) else p

    def finished(p):
        return add_ends(close_foot_gaps(unhook(p)), plan) if p.ok and light else p
    light = has_thin_strokes(planned)
    refused = not planned.ok
    if light:
        planned = drop_doubled(planned)
    if planned.ok and not refused and not lost_mm(planned):
        return finished(add_feet(planned))
    new = replan()
    old = patched(planned) if planned.ok else None
    if not _better(new, planned):
        return finished(old or planned)
    new.check["thin_parts"] = True
    new = patched(new)
    if old and _better(old, planned) and _hooks(old) < _hooks(new) and lost_mm(old) <= lost_mm(new) + FOOT_MM \
            and plan_quality(old)["bare_pct"] <= plan_quality(new)["bare_pct"] + UNHOOK_BARE_PCT:
        return finished(old)
    return finished(new)
