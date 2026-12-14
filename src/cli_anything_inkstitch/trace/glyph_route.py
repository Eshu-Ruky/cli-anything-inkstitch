"""Lettering routing: column ends, route walk, one-pass plans, route order, exposed travel.

Import these names through `cli_anything_inkstitch.trace.glyph_columns` (it re-exports them); this module
is loaded by it, at its end."""
from __future__ import annotations
import math
from cli_anything_inkstitch.trace.glyph_columns import (  # noqa: E402  staying names (loaded before this module)
    PlannedColumn,
    PlannedLetter,
    glyph_polygon,
)


# ---------------------------------------------------------------- routing

EXPOSED_TRAVEL_MM = 0.5   # travel this long over bare fabric shows as a stray thread


def exposed_travel_mm(letter: PlannedLetter) -> float:
    """How much straight travel between this letter's columns, sewn in
    planned order, would lie on bare fabric (mm).

    The engine starts each satin at the end nearest where the last one
    stopped (satin param start_at_nearest_point, on by default) and sews
    it to the other end, so the walk is simulated: each column starts at
    its end nearer the current position and leaves the needle at its far
    end. The part of each straight travel outside the letter is what
    shows. An E's top arm to
    its middle arm crosses the counter (exposed); a 2's diagonal into its
    base stays inside the letter (not exposed). Callers route only the
    letters where this is above EXPOSED_TRAVEL_MM, because the engine's
    auto_satin cuts columns at every crossing, and on a 2 whose diagonal
    tucks into the base it split the base and added three trims (measured
    on Lato Black 16.4 mm, 2026-11-08).
    """
    return sum(mm for _, mm in exposed_hops(letter))


def column_ends(left, right):
    """A column's two ends: the midpoints of its first and last rail pair,
    (end_a, end_b). The engine's start_at_nearest_point enters the column at one
    of these and leaves at the other."""
    mid = lambda i: ((left[i][0] + right[i][0]) / 2.0, (left[i][1] + right[i][1]) / 2.0)
    return mid(0), mid(-1)


def centre_line(left, right, samples: int = 40):
    """A column's centre line from its two rails: the midpoints of its rail pairs when the rails
    pair node for node (the planner's columns, the engine's rung-less pairing), else both rails
    resampled at `samples` even steps. The engine walks a satin's offset_center_line
    (lib/elements/satin_column.py) for start_at_nearest_point's hidden entry run."""
    if len(left) == len(right):
        return [((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0) for a, b in zip(left, right)]
    from shapely.geometry import LineString

    ls, rs = LineString(left), LineString(right)
    out = []
    for i in range(samples + 1):
        a, b = ls.interpolate(i / samples, normalized=True), rs.interpolate(i / samples, normalized=True)
        out.append(((a.x + b.x) / 2.0, (a.y + b.y) / 2.0))
    return out


def _flags(v, n):
    if v is None or isinstance(v, bool):
        return [bool(v)] * n
    if isinstance(v, (set, frozenset)):
        return [k in v for k in range(n)]
    return [bool(x) for x in v]


def route_walk(ends, covered=None, *, as_drawn=None, centre_lines=None, exact=None, start=None):
    """Simulate the engine's sew-walk over a sequence of columns, given each column's two ends
    (column_ends) in SEWING ORDER.

    Returns one record per column, in order:
      {"order": k, "entry": (x, y), "exit": (x, y), "exposed": float,
       "is_jump_before": bool, "arrive": (x, y), "travel": float, "hidden_run": float}

    Default model (end_at_nearest_point on, the engine default): the first column is taken to sew
    end_a -> end_b (entry=end_a, exit=end_b); each later column starts at whichever of its ends is
    nearer where the previous column left the needle and leaves it at the far end -- exactly as
    exposed_hops measures travel, so the entry/exit decision lives in one place.

    as_drawn (one bool for all, or per column: a list of bools or a set of indexes): the column has
    end_at_nearest_point off, so it sews end_a -> end_b as drawn: the engine neither picks the end
    nor splits the top layer to finish near the next element (lib/elements/satin_column.py
    end_point / _split_top_layer). Its exit is end_b. With start_at_nearest_point on
    (start_point) the needle lands on the point of its centre line (centre_lines[k], when given)
    nearest the previous exit and runs back along it, under the column, to end_a: that hidden
    run's length is `hidden_run`. exact (same forms): start_at_nearest_point off, so the needle
    lands on end_a itself.

    `arrive` is where the travel into the column lands, `travel` its straight length. `exposed` is
    the part of that travel outside `covered` (a shapely geometry, same units as the ends): 0 for
    the first column (unless `start`, the needle's position before column 0, is given) and
    whenever `covered` is None. is_jump_before is True when that travel crosses bare fabric at
    all; callers that only care about visible jumps apply their own length threshold to
    `exposed`."""
    out = []
    if not ends:
        return out
    n = len(ends)
    drawn, ex = _flags(as_drawn, n), _flags(exact, n)
    if covered is not None or centre_lines is not None:
        from shapely.geometry import LineString, Point
    cur = start
    for k in range(n):
        a, b = ends[k]
        hidden = 0.0
        if drawn[k] or cur is None:
            entry, far = a, b
            arrive = a
            if drawn[k] and not ex[k] and cur is not None and centre_lines is not None \
                    and len(centre_lines[k]) >= 2:
                cl = LineString(centre_lines[k])
                t = cl.project(Point(cur))
                q = cl.interpolate(t)
                arrive, hidden = (q.x, q.y), t
        else:
            entry, far = (a, b) if math.dist(cur, a) <= math.dist(cur, b) else (b, a)
            arrive = entry
        travel = math.dist(cur, arrive) if cur is not None else 0.0
        exposed = 0.0
        if covered is not None and travel > 1e-6:
            exposed = LineString([cur, arrive]).difference(covered).length
        out.append({"order": k, "entry": entry, "exit": far, "exposed": exposed,
                    "is_jump_before": exposed > 0.0, "arrive": arrive, "travel": travel,
                    "hidden_run": hidden})
        cur = far
    return out


# The engine's collapse_len default (metadata collapse_len_mm, 3 mm: read in lib/elements/satin_column.py
# min_jump_stitch_len and stitch_groups_to_stitch_plan): travel longer than
# this becomes a jump the machine sews as a long loose stitch unless it is trimmed.
ONE_PASS_TRIM_MM = 3.0


# ...measured from the planned rails, which the needle overshoots: pull compensation widens a satin
# (0.2-0.3 mm a side) and the last stitch lands past the rail, so a 2.99 mm planned handoff sewed as
# a 3.2 mm jump. Handoffs within this margin of trim_mm are trimmed too.
ONE_PASS_TRIM_MARGIN_MM = 0.5


def _reverse_column(c: PlannedColumn) -> None:
    c.left, c.right = list(c.left)[::-1], list(c.right)[::-1]


def plan_one_pass(letter: PlannedLetter, arrival=None, trim_handoffs: bool = True,
                  outward_from=None,
                  trim_mm: float = ONE_PASS_TRIM_MM, exposed_mm: float = EXPOSED_TRAVEL_MM,
                  margin_mm: float = ONE_PASS_TRIM_MARGIN_MM) -> dict:
    """Orient a shape's columns so each sews in ONE pass, and say where to trim.

    The engine's satin default end_at_nearest_point splits a column's top layer into two passes
    that meet mid-column, so it can finish near the next element (lib/elements/satin_column.py
    end_point / _split_top_layer): a visible seam. With it off a column sews end_a -> end_b as
    drawn, so the planner picks the direction instead, in sewing order (columns are reversed in
    place; their rail pairing is kept):

      1. each column but the last finishes at the end nearest the next column;
      2. trim after a column whose farther end rail point is more than trim_mm less margin_mm from
         the next column's outline (the engine would jump it: within collapse_len of the outline it
         stitches through; the margin is for the needle overshooting the planned rail by the pull
         compensation) or lies on bare fabric for more than exposed_mm (route_walk, as drawn);
         the shape's last column always trims (shapes-to-satin trims between shapes);
      3. a column that trims afterwards instead starts at the end nearest where the needle
         arrives (a shorter hidden entry run, or a shorter jump), and a column the needle reaches
         after a trim starts exactly at its start (start_at_nearest_point off: `start_exact`).

    arrival: where the needle is before this shape (the previous shape's exit), or None.
    outward_from: a point (stretch fabric's sewing origin); a column that trims afterwards then
    starts at its end nearer that point instead of nearest the arrival, so it sews outward.
    trim_handoffs False: no trims inside the shape (only the orientation).

    Returns {"trim_after": [k...] (inside the shape, not the last column), "start_exact": [k...],
    "reversed": [k...], "exit": (x, y), "hidden_runs": [mm per column]}."""
    cols = letter.columns
    n = len(cols)
    if n == 0:
        return {"trim_after": [], "start_exact": [], "reversed": [], "exit": arrival, "hidden_runs": []}
    from shapely.geometry import Point, Polygon

    def band(c):
        p = Polygon(list(c.left) + list(c.right)[::-1])
        return p if p.is_valid else p.buffer(0)

    flipped: set[int] = set()

    def flip(k):
        _reverse_column(cols[k])
        flipped.symmetric_difference_update({k})

    for k in range(n - 1):                       # 1. finish nearest the next column
        if cols[k].closed:
            continue
        a, b = column_ends(cols[k].left, cols[k].right)
        nxt = band(cols[k + 1])
        if nxt.distance(Point(a)) < nxt.distance(Point(b)):
            flip(k)
    covered = glyph_polygon(letter.contours)
    covered = covered.buffer(0.05) if covered is not None else None
    trims = {n - 1}
    if trim_handoffs:                            # 2. trims where the handoff is a jump or bare
        recs = route_walk([column_ends(c.left, c.right) for c in cols], covered, as_drawn=True,
                          centre_lines=[centre_line(c.left, c.right) for c in cols])
        bands = [band(c) for c in cols]

        def jump_mm(k):
            # The engine jumps into column k only when its outline is at least collapse_len from the
            # needle; nearer, it starts from the outline and stitches through
            # (lib/elements/satin_column.py start_point). The needle is wherever the top layer's
            # last stitch landed: on a RAIL at the column's end, up to half its width from the
            # centre-line end the walk uses, so measure from the farther end rail point.
            prev = cols[k - 1]
            return max(bands[k].distance(Point(prev.left[-1])), bands[k].distance(Point(prev.right[-1])))

        trims |= {k - 1 for k in range(1, n)
                  if jump_mm(k) > trim_mm - margin_mm or recs[k]["exposed"] > exposed_mm}
    cur = arrival                                # 3. a trimmed column starts nearest its arrival
    for k in range(n):                           #    (or, outward, nearest the origin)
        a, b = column_ends(cols[k].left, cols[k].right)
        ref = outward_from if outward_from is not None else cur
        if k in trims and ref is not None and not cols[k].closed and math.dist(ref, b) < math.dist(ref, a):
            flip(k)
            a, b = b, a
        cur = b
    exact = {0} | {k + 1 for k in trims if k + 1 < n}
    recs = route_walk([column_ends(c.left, c.right) for c in cols], None, as_drawn=True,
                      centre_lines=[centre_line(c.left, c.right) for c in cols], exact=exact,
                      start=arrival)
    return {"trim_after": sorted(trims - {n - 1}), "start_exact": sorted(exact),
            "reversed": sorted(flipped), "exit": recs[-1]["exit"],
            "hidden_runs": [r["hidden_run"] for r in recs]}


ROUTE_EXACT_MAX = 7       # route_order tries every column order up to this many columns


OUTWARD_TOL_MM = 3.0      # route_order's guard: sewing a column this much farther from the origin before a


def route_order(letter: PlannedLetter, outward_from=None, tol_mm: float = OUTWARD_TOL_MM) -> list[int]:
    """A sewing order for a shape's columns that lays less travel on bare fabric than the planned
    (drawing) order, or the planned order unchanged when nothing strictly beats it.

    The planner cuts a shape into strokes at its junctions in drawing order, which can sew one part,
    jump across bare fabric, and fill the rest from the other way (a bracket sewing its top arm, then
    jumping its open mouth); --travel trim drops a trim on each such jump. Only whole columns are
    reordered: no column's geometry, rails or ring changes. An order is costed with route_walk, the
    same walk exposed_hops and the trims use (start_at_nearest_point entry).

    Guard (Bob 11/16: "prioritize our preferred stitch-out order when it matters"): with
    `outward_from` (the fabric's sew origin for centre_out / bottom_out), an order may not sew farther
    columns before nearer ones (by more than tol_mm) any more than the planned order already does,
    so cutting trims never undoes the outward push. Without it (thread order) any order may win.
    A tucked joint end always keeps sewing before the column it runs under (tuck_precedence)."""
    import itertools

    import numpy as np

    n = len(letter.columns)
    identity = list(range(n))
    if n < 2 or any(c.closed for c in letter.columns):
        return identity
    glyph = glyph_polygon(letter.contours)
    if glyph is None:
        return identity
    glyph = glyph.buffer(0.05)
    ends = [column_ends(c.left, c.right) for c in letter.columns]

    def cost(order):
        big = [r["exposed"] for r in route_walk([ends[i] for i in order], glyph)[1:]
               if r["exposed"] > EXPOSED_TRAVEL_MM]
        return (len(big), round(sum(big), 3))

    inward = None
    if outward_from is not None:
        ox, oy = outward_from
        cen = [np.mean([((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in zip(c.left, c.right)], axis=0)
               for c in letter.columns]
        dist = [math.hypot(float(x) - ox, float(y) - oy) for x, y in cen]

        def inward(order):     # how much farther-before-nearer sewing the order does, past tol_mm
            return sum(max(0.0, dist[order[i]] - dist[order[j]] - tol_mm)
                       for i in range(n) for j in range(i + 1, n))
        limit = inward(identity) + 1e-9
    from cli_anything_inkstitch.trace.joins import tuck_precedence
    tucks = tuck_precedence(letter.columns)      # a tucked end sews before the column it runs under (#60)
    base = cost(identity)
    if base == (0, 0.0):
        return identity
    best_order, best_cost = identity, base
    candidates = (itertools.permutations(identity) if n <= ROUTE_EXACT_MAX
                  else _route_heuristic(ends, glyph))
    for order in candidates:
        order = list(order)
        if inward is not None and inward(order) > limit:
            continue
        if tucks:
            pos = {c: i for i, c in enumerate(order)}
            if any(pos[k] > pos[j] for k, j in tucks):
                continue
        c = cost(order)
        if c < best_cost:
            best_cost, best_order = c, order
    return best_order if best_cost < base else identity


def _route_heuristic(ends, glyph):
    """Nearest-neighbour orders, one per first column, for shapes with too many columns to permute;
    route_order keeps one only when it strictly beats the planned order, so a weak seed never
    regresses."""
    from shapely.geometry import LineString
    n = len(ends)

    def hop(a_far, b):
        e0, e1 = ends[b]
        start, far = (e0, e1) if math.dist(a_far, e0) <= math.dist(a_far, e1) else (e1, e0)
        mm = LineString([a_far, start]).difference(glyph).length if math.dist(a_far, start) > 1e-6 else 0.0
        return mm, far

    seeds = []
    for first in range(n):
        order, used, cur = [first], {first}, ends[first][1]
        while len(order) < n:
            nxt = min((j for j in range(n) if j not in used), key=lambda j: hop(cur, j)[0])
            _, cur = hop(cur, nxt)
            order.append(nxt)
            used.add(nxt)
        seeds.append(order)
    return seeds


def exposed_hops(letter: PlannedLetter) -> list[tuple[int, float]]:
    """(k, mm) for each travel from column k to column k+1, sewn in planned order, that would lie
    on bare fabric for more than a hair (exposed_travel_mm sums these)."""
    if len(letter.columns) < 2:
        return []
    glyph = glyph_polygon(letter.contours)
    if glyph is None:
        return []
    glyph = glyph.buffer(0.05)
    ends = [column_ends(c.left, c.right) for c in letter.columns]
    return [(r["order"] - 1, r["exposed"])
            for r in route_walk(ends, glyph)[1:] if r["exposed"] > 0.0]
