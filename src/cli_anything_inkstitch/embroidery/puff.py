"""3D puff (P8-1): satin columns sewn over foam.

Puff is dense satin stitching that traps a layer of foam under the thread.
The engine has no puff mode, so a puff column is an ordinary satin column
with puff settings, plus small "cap" satins that close its open ends, and a
machine stop before the first puff column so the operator can lay the foam.

Sources (digitizing guidance, not engine facts; the numbers are starting
points to confirm on a sew-out, see skills/3d-puff/SKILL.md):

* Wilcom, "Q&A from 3D Puff Embroidery Webinar"
  (wilcom.com/resources/blog/qa-from-3d-puff-embroidery-webinar): 3-4 mm
  dense embroidery foam, never thicker than 4 mm, never doubled; satin 3 mm
  minimum (2 mm can work but over-compresses the foam), about 10-12 mm
  maximum; no underlay, only minimal support; density 0.18 mm; no pull
  compensation; end caps extend about 0.5 mm past the end of the satin;
  stitch shortening with caution (it can open gaps).
* Hatch, "How to digitize for 3D puffy foam machine embroidery"
  (hatchembroidery.com/resources/blog/how-to-digitize-for-3d-puffy-foam-
  machine-embroidery): satin only; objects about 7 mm wide or narrower, auto
  split off; spacing 0.16 mm against a 0.36 mm default; underlay off; one
  centre run at 4 mm stitch length as tack-down; capping objects sit on the
  satin's edge, narrow further in and have a feathered edge pointing inward,
  same spacing, no underlay.
* Melco (DesignShop help 202056099, via search summary): cap the ends of
  satin columns; the puffed part must be the last section to sew.

Engine readers of what this module writes (lib/elements/satin_column.py
unless noted):

* ``zigzag_spacing_mm`` SatinColumn.zigzag_spacing: peak-to-peak, which is
  the distance between two penetrations on the same rail (measured: 0.18 mm
  between rail penetrations at 0.18). Wilcom's 0.18 against its 0.40
  default and Hatch's 0.16 against 0.36 are both 0.45 x the default, and the
  engine's default is 0.4, so 0.18 is the same density here.
* ``center_walk_underlay`` (+ ``_stitch_length_mm``, ``_repeats``): the
  tack-down run. Repeats 1 is one pass; for an odd count the engine sews the
  satin back the other way (center_walk_underlay_repeats tooltip), so the
  column ends where it began.
* ``contour_underlay`` / ``zigzag_underlay``: off.
* ``pull_compensation_mm`` / ``pull_compensation_percent``: 0.
* ``max_stitch_length_mm``: removed (no split; Hatch: auto split off).
* ``short_stitch_distance_mm``: SatinColumn._get_offset_px insets a
  penetration whenever it is closer than this to the previous one on the
  same rail. Its 0.25 default is above the 0.18 spacing, so every other
  stitch of a straight puff column would be pulled in 15 % (measured), a
  ragged edge where the foam shows. Set to 2/3 of the spacing, insets only
  happen where the inner side of a curve bunches the penetrations.
* ``random_width_decrease_percent`` (get_split_float_param, two values = one
  per rail, the second for the second subpath; measured): an optional cap
  feather, outer rail only. Off by default since Ruky's 2nd review (a clean
  cap edge; the scattered ends looked erratic). Caps are 0.28 mm, sewn
  before their column so its end covers (tucks over) the cap's inner part.
* Joins (Ruky's 2nd review): a column whose end runs across another (a bar
  into a stem) is extended 0.8 mm into it and sews first; a column that
  continues end to end into the next piece of the same stroke is left.
* Over 10 mm a column is split with the jittered split of tools wide-satins
  (``max_stitch_length_mm``, ``random_split_jitter_percent``), so the cuts
  never line up into a cut through the foam.
* ``reverse_rails``: SatinColumn._get_rails_to_reverse. Written only where the
  engine's automatic choice would cross the column's stitches (``_orient``).
* ``stop_after`` / ``trim_after``: lib/elements/element.py
  EmbroideryElement.stop_after / trim_after, applied in
  lib/stitch_plan/stitch_plan.py stitch_groups_to_stitch_plan.
"""

from __future__ import annotations

import math

FOAM_MM = 3.0                 # Wilcom: 3-4 mm dense foam
FOAM_MAX_MM = 4.0             # Wilcom: avoid thicker, never double
SPACING_MM = 0.18             # Wilcom 0.18; Hatch 0.16 (both 0.45 x default)
TACK_STITCH_MM = 4.0          # Hatch: one centre run at 4 mm
MIN_WIDTH_MM = 3.0            # Wilcom: 3 mm minimum
HARD_MIN_WIDTH_MM = 2.0       # Wilcom: 2 mm can work, over-compresses the foam
WIDTH_TOL_MM = 0.01           # measuring noise: 1.99 mm sampled along a curve is 2 mm
MAX_WIDTH_MM = 7.0            # Hatch: about 7 mm or narrower
HARD_MAX_WIDTH_MM = 20.0      # sanity limit: past this a puff column is a fill's job
SPLIT_FROM_MM = 10.0          # Wilcom: about 10-12 mm max unsplit; Ruky's 2nd review: split
                              # wider columns, with the cuts spread so no clean line cuts the foam
CAP_SPACING_MM = 0.28         # Ruky's 2nd review: a standard tight cap, 0.25-0.30 mm
CAP_SPACING_MIN_MM = 0.16     # Hatch: the tightest published puff spacing
JOIN_OVERLAP_MM = 0.8         # Ruky's 2nd review: bars run 0.5-1 mm into the stem they join
CAP_OVERHANG_MM = 0.5         # Wilcom: about 0.5 mm past the end of the satin
CAP_DEPTH_MM = 1.5            # starting point, no published number: needs a sew-out
CAP_FEATHER_PERCENT = 0       # Ruky's 2nd review: a clean, uniform cap edge (the 25 %
                              # feather of the 1st review scattered penetrations at the top)
TRIM_GAP_MM = 1.0             # a longer move between puff columns is trimmed
POINTED_END_MM = 0.8          # an end narrower than this is a point, no cap (1.0 until a B's
                              # bowl showed a 0.98 mm end the foam hung on to)
EXPOSED_MIN_MM = 1.0          # a joined end with this much of it outside the other column is
                              # an open end there (puff-check: an error from 1 mm uncut)


def satin_settings(spacing_mm: float = SPACING_MM) -> dict[str, str]:
    """inkstitch:* values for a puff column ("" = remove the attribute)."""
    return {
        "zigzag_spacing_mm": f"{spacing_mm:g}",
        "center_walk_underlay": "True",
        "center_walk_underlay_stitch_length_mm": f"{TACK_STITCH_MM:g}",
        "center_walk_underlay_repeats": "1",
        "contour_underlay": "False",
        "zigzag_underlay": "False",
        "pull_compensation_mm": "0",
        "pull_compensation_percent": "0",
        "max_stitch_length_mm": "",
        "short_stitch_distance_mm": f"{round(spacing_mm * 2 / 3, 3):g}",
    }


def cap_settings(spacing_mm: float = CAP_SPACING_MM,
                 feather_percent: float = CAP_FEATHER_PERCENT) -> dict[str, str]:
    """inkstitch:* values for an end cap: no underlay at all, no stitch
    shortening, 0.28 mm spacing (Ruky's 2nd review: a standard tight cap,
    not the column's 0.18, which over-perforated the foam at the end), and
    no feather unless asked (a feather goes on the outer, second rail)."""
    return {
        "satin_column": "True",
        # cap_d draws both rails the same way; on a slanted end the engine's
        # own test can turn one round and cross every stitch (see _orient)
        "reverse_rails": "none",
        "zigzag_spacing_mm": f"{spacing_mm:g}",
        "center_walk_underlay": "False",
        "contour_underlay": "False",
        "zigzag_underlay": "False",
        "pull_compensation_mm": "0",
        "short_stitch_distance_mm": "0",
        "random_width_decrease_percent": (f"0 {feather_percent:g}" if feather_percent
                                          else ""),
    }


def width_findings(narrowest_mm: float, widest_mm: float) -> list[dict]:
    """Warnings and errors for a column's width as a puff column."""
    out = []
    if narrowest_mm < HARD_MIN_WIDTH_MM - WIDTH_TOL_MM:
        out.append({"severity": "error", "check": "too_narrow",
                    "message": f"{narrowest_mm:.1f} mm at its narrowest: under "
                               f"{HARD_MIN_WIDTH_MM:g} mm the satin crushes the foam flat; "
                               "sew this part flat or widen it"})
    elif narrowest_mm < MIN_WIDTH_MM:
        out.append({"severity": "warning", "check": "narrow",
                    "message": f"{narrowest_mm:.1f} mm at its narrowest: under "
                               f"{MIN_WIDTH_MM:g} mm puff over-compresses (Wilcom)"})
    if widest_mm > HARD_MAX_WIDTH_MM:
        out.append({"severity": "error", "check": "too_wide",
                    "message": f"{widest_mm:.1f} mm at its widest: over "
                               f"{HARD_MAX_WIDTH_MM:g} mm puff is the wrong technique; sew it "
                               "flat or split the shape into columns"})
    elif widest_mm > SPLIT_FROM_MM:
        out.append({"severity": "warning", "check": "split",
                    "message": f"{widest_mm:.1f} mm at its widest: over {SPLIT_FROM_MM:g} mm "
                               "the column is split so the machine doesn't snag or trim; the "
                               "cuts move every row (40 % jitter) so no clean line cuts the foam"})
    elif widest_mm > MAX_WIDTH_MM:
        out.append({"severity": "warning", "check": "wide",
                    "message": f"{widest_mm:.1f} mm at its widest: over {MAX_WIDTH_MM:g} mm "
                               "long puff stitches can snag and the foam can bulge (Hatch); "
                               "the column is not split, which would cut the foam"})
    return out


SUSTAINED_MM = 1.0            # a width counts when it holds for this long


def width_profile(rail_a: list, rail_b: list, mm: float = 1.0, step_mm: float = 0.25) -> list:
    """[(mm along rail A, width in mm, middle point)] every ``step_mm``: each
    point of rail A to the nearest point of the part of rail B opposite it.
    The two are matched end to end, both running forward, by the pairing with
    the least width summed over the column (dynamic time warping).
    The nearest point of the whole rail is the wrong one on a column that
    comes back to touch itself: a 9's bowl measured 0.7 mm where it is 6 mm
    wide, because the bowl's end lies on the stem's rail. Looking only near
    the last one is wrong too: where rail A turns on the spot round a small
    counter, rail B goes the long way round and is lost (a heavy "S" of
    9 mm read 21)."""
    import numpy as np
    from shapely.geometry import LineString
    from shapely.ops import substring
    la, lb = LineString(rail_a), LineString(_orient(rail_a, rail_b))
    n = max(int(la.length * mm / step_mm), 24)
    pts = [la.interpolate(la.length * k / n) for k in range(n + 1)]
    if _closed(rail_b, 0.05 / mm):        # its first point is no guide to rail A's
        at = [lb.project(p) for p in pts]
    else:
        m = max(int(lb.length * mm / step_mm), 24)
        pa = np.array([(p.x, p.y) for p in pts])
        pb = np.array([lb.interpolate(lb.length * k / m).coords[0] for k in range(m + 1)])
        d = np.hypot(pa[:, None, 0] - pb[None, :, 0], pa[:, None, 1] - pb[None, :, 1])
        back = np.zeros(d.shape, int)     # where on B each row was entered, to reach j from there
        cost = np.cumsum(d[0])
        for k in range(1, n + 1):
            enter = np.minimum(cost, np.concatenate([[np.inf], cost[:-1]]))
            run = np.cumsum(d[k])
            gain = enter - run + d[k]     # entered at i, then along B to j: enter[i] + d[k][i..j]
            low = np.minimum.accumulate(gain)
            back[k] = np.maximum.accumulate(np.where(gain <= low, np.arange(m + 1), 0))
            last, cost = cost, low + run
            stay = back[k]
            back[k] = np.where((stay > 0) & (last[np.maximum(stay - 1, 0)] <= last[stay]), -stay, stay)
        j, at = m, []
        for k in range(n, -1, -1):
            i = abs(int(back[k][j])) if k else 0
            # the nearest point about there: end to end, a slanted end would read too wide
            reach = 1.5 * d[k][i:j + 1].min()
            lo, hi = max(lb.length * i / m - reach, 0.0), min(lb.length * j / m + reach, lb.length)
            at.append(lo + substring(lb, lo, hi).project(pts[k]) if hi - lo > 1e-9 else lo)
            j = i - 1 if back[k][j] < 0 else i
        at.reverse()
    out = []
    for k, (p, t) in enumerate(zip(pts, at)):
        q = lb.interpolate(t)
        out.append((la.length * k / n * mm, p.distance(q) * mm, ((p.x + q.x) / 2, (p.y + q.y) / 2)))
    return out


def split_tips(profile: list, closed: bool = False,
               under_mm: float = HARD_MIN_WIDTH_MM) -> tuple[list, list]:
    """(the column's body, its thin tips). A slanted or pointed end (an arm of
    a K, the terminal of an S) runs down to nothing over a short stretch while
    the column behind it is full width. Judging a column by its narrowest
    point refused all of it for that tip, and the letter sewed half flat.
    A tip is a stretch under ``under_mm`` that reaches an end and is no
    longer than the column is wide."""
    if closed or not profile:
        return list(profile), []
    ws = sorted(p[1] for p in profile)
    typical = ws[len(ws) // 2]
    thin = [p[1] < under_mm - 0.005 for p in profile]
    n = len(profile)
    i = 0
    while i < n and thin[i]:
        i += 1
    j = n
    while j > i and thin[j - 1]:
        j -= 1
    total = profile[-1][0]
    if i and profile[min(i, n - 1)][0] > typical:
        i = 0
    if j < n and total - profile[j - 1][0] > typical:
        j = n
    return profile[i:j], profile[:i] + profile[j:]


def sustained_widths(body: list) -> tuple[float, float]:
    """(narrowest, widest) that hold for SUSTAINED_MM of the column: one odd
    sample at a corner or a cut doesn't decide."""
    if not body:
        return 0.0, 0.0
    step = (body[-1][0] - body[0][0]) / max(len(body) - 1, 1)
    k = min(len(body), max(1, math.ceil(SUSTAINED_MM / step) + 1 if step > 0 else 1))
    win = [[p[1] for p in body[i:i + k]] for i in range(len(body) - k + 1)]
    return min(max(w) for w in win), max(min(w) for w in win)


# ---- end caps ------------------------------------------------------------------

def _orient(rail_a: list, rail_b: list) -> list:
    """rail_b running the way rail_a does, by the engine's own test: ten
    points along both rails, whichever direction keeps them closer
    (lib/elements/satin_column.py _get_rails_to_reverse). Comparing only the
    ends can't tell on a loop that comes back to its start (the lower half
    of an 8), and rungs built the wrong way round miss it.

    The engine's test is a near tie on a slanted piece wider than it is long
    (the foot of a V, 9 x 3 mm) and can choose the pairing whose stitches all
    cross in the middle. In a near tie where the two end edges cross that way
    and don't the other way, the other way is right; ``rails_param`` then
    tells the engine. (Only in a near tie: the ends of a ring that runs on
    over its own start, a Q, cross too.)"""
    b, tie = _orient_engine(rail_a, rail_b)
    if tie and _ends_cross(rail_a, b) and not _ends_cross(rail_a, b[::-1]):
        return b[::-1]
    return b


def _ends_cross(rail_a: list, rail_b: list) -> bool:
    from shapely.geometry import LineString
    return LineString([rail_a[0], rail_b[0]]).crosses(LineString([rail_a[-1], rail_b[-1]]))


def rails_param(rail_a: list, rail_b: list) -> str:
    """``reverse_rails`` for a column with these rails as drawn: "" (the
    engine's default, automatic) where its own test pairs them right, else
    "none" or "second" (lib/elements/satin_column.py _get_rails_to_reverse)."""
    want = _orient(rail_a, rail_b)
    if want == _orient_engine(rail_a, rail_b)[0]:
        return ""
    return "none" if want == list(rail_b) else "second"


RAIL_TIE = 1.25               # the engine's two sums this close: no telling which way is right


def _orient_engine(rail_a: list, rail_b: list) -> tuple[list, bool]:
    """(rail_b as the engine turns it, whether its test was a near tie)."""
    from shapely.geometry import LineString
    la, lb = LineString(rail_a), LineString(rail_b)
    at = [k / 10 for k in range(10)]
    p = [la.interpolate(t, normalized=True) for t in at]
    same = sum(a.distance(lb.interpolate(t, normalized=True)) for a, t in zip(p, at))
    flip = sum(a.distance(lb.interpolate(1 - t, normalized=True)) for a, t in zip(p, at))
    tie = max(same, flip) <= RAIL_TIE * min(same, flip)
    return (list(reversed(rail_b)) if same > flip else list(rail_b)), tie


def _closed(rail: list, tol: float) -> bool:
    return math.dist(rail[0], rail[-1]) <= tol


def _unit(v):
    n = math.hypot(*v)
    return (v[0] / n, v[1] / n) if n > 1e-12 else (0.0, 0.0)


def column_centre(rail_a: list, rail_b: list, rungs=None, n: int = 96):
    """The column's centre line (LineString), the rails paired the way the
    engine pairs them: at the rungs, evenly in between (satin_column.py cuts
    both rails at every rung). Pairing by length alone (all this did before)
    skews the line as soon as one rail is longer than the other: a D's stem
    with flared corners came out 24 degrees off at its ends, no cap could be
    built square to it, and both ends stayed open."""
    from shapely.geometry import LineString
    la, lb = LineString(rail_a), LineString(_orient(rail_a, rail_b))
    pts = []
    for s, t in _paired(la, lb, rungs, n):
        p, q = la.interpolate(s), lb.interpolate(t)
        pts.append(((p.x + q.x) / 2, (p.y + q.y) / 2))
    return LineString(pts)


def _paired(la, lb, rungs, n: int) -> list[tuple[float, float]]:
    """About ``n`` (arc length on rail A, arc length on rail B) positions the
    engine joins with a stitch: tied at the rungs, evenly in between."""
    from shapely.geometry import LineString, Point
    ties = [(0.0, 0.0), (la.length, lb.length)]
    for rung in rungs or []:
        if len(rung) < 2:
            continue
        line = LineString(rung)
        pa, pb = line.intersection(la), line.intersection(lb)
        if isinstance(pa, Point) and isinstance(pb, Point) and not pa.is_empty \
                and not pb.is_empty:
            ties.append((la.project(pa), lb.project(pb)))
    ties.sort()
    kept = [ties[0]]
    for t in ties[1:]:                  # both rails must run forward
        if t[0] > kept[-1][0] and t[1] > kept[-1][1] and t[1] <= lb.length:
            kept.append(t)
    if kept[-1] != ties[-1]:
        kept[-1] = ties[-1]
    total = la.length + lb.length or 1.0
    pts = []
    for (a0, b0), (a1, b1) in zip(kept, kept[1:]):
        m = max(1, round(n * (a1 - a0 + b1 - b0) / total))
        pts += [(a0 + (a1 - a0) * k / m, b0 + (b1 - b0) * k / m) for k in range(m)]
    return [*pts, (la.length, lb.length)]


TRIM_TAIL_MM = 0.4            # a shorter covered tail isn't worth cutting


def trim_covered_ends(rail_a: list, rail_b: list, others, uu_per_mm: float, rungs=None):
    """(rail A, rail B, [mm cut at the start, at the end]) with every end that
    runs further into the other puff columns than a join needs cut back to
    JOIN_OVERLAP_MM inside them; None when nothing is cut.

    Lettering overlaps its strokes freely, and flat satin hides it. Over foam
    the second pass flattens the raise and its end cuts the foam in the
    middle of the other column (a B's bowl ran 17 mm on across the stem).
    Only a stretch the others cover over the column's whole width goes, so
    the letter keeps its shape."""
    from shapely.geometry import LineString, MultiPoint
    from shapely.ops import substring
    b = _orient(rail_a, rail_b)
    if others.is_empty or (_closed(rail_a, 0.05 * uu_per_mm) and _closed(b, 0.05 * uu_per_mm)):
        return None
    la, lb = LineString(rail_a), LineString(b)
    at = _paired(la, lb, rungs, max(48, int((la.length + lb.length) / (0.2 * uu_per_mm))))
    pts = [(la.interpolate(s), lb.interpolate(t)) for s, t in at]
    area = others.buffer(0.05 * uu_per_mm)
    keep, cut = [0, len(at) - 1], [0.0, 0.0]
    for side, walk in enumerate((range(1, len(at)), range(len(at) - 2, -1, -1))):
        last = keep[side]
        run = [(last, 0.0)]
        for k in walk:
            if not area.covers(MultiPoint([*pts[last], *pts[k]]).convex_hull):
                break
            run.append((k, run[-1][1] + (pts[last][0].distance(pts[k][0])
                                         + pts[last][1].distance(pts[k][1])) / 2))
            last = k
        if len(run) == len(at):
            return None                          # all of it lies on the others
        spare = run[-1][1] - JOIN_OVERLAP_MM * uu_per_mm
        if spare > TRIM_TAIL_MM * uu_per_mm:
            keep[side], length = max((r for r in run if r[1] <= spare), key=lambda r: r[1])
            cut[side] = round(length / uu_per_mm, 2)
    if not any(cut) or keep[0] >= keep[1]:
        return None
    (a0, b0), (a1, b1) = at[keep[0]], at[keep[1]]
    out = [substring(la, a0, a1), substring(lb, b0, b1)]
    if any(r.geom_type != "LineString" for r in out):
        return None
    return list(out[0].coords), list(out[1].coords), cut


def _frame(centre, s: float):
    """Point, unit tangent (along the centre line) and unit normal at arc
    length s of the centre line (a LineString)."""
    from shapely.geometry import Point
    L = centre.length
    s = min(max(s, 0.0), L)
    h = min(0.05 * L, 0.25) or 1e-6
    p = centre.interpolate(s)
    a = centre.interpolate(max(s - h, 0.0))
    b = centre.interpolate(min(s + h, L))
    t = _unit((b.x - a.x, b.y - a.y))
    return Point(p.x, p.y), t, (-t[1], t[0])


def _cross(rail, p, n, reach: float):
    """Where the normal line through p meets a rail: the hit nearest p."""
    from shapely.geometry import LineString, Point
    line = LineString([(p.x - n[0] * reach, p.y - n[1] * reach),
                       (p.x + n[0] * reach, p.y + n[1] * reach)])
    hit = LineString(rail).intersection(line)
    pts = [g for g in getattr(hit, "geoms", [hit]) if isinstance(g, Point)]
    if not pts:
        return None
    q = min(pts, key=lambda g: g.distance(p))
    return (q.x, q.y)


SLANT_TURN_DEG = 35.0         # a rail that turns this much near its tip runs along the end edge


def _slanted_edge(rail: list, end: str, reach: float):
    """(corner, distance from the tip to it) when a rail's last stretch runs
    along the column's slanted end, else None. Lettering draws a V's or W's
    arm this way: one rail turns the corner and follows the top edge to a
    point on the other. That edge is the open end: 2-4 mm of it had no close
    needle holes, and as a "pointed end" it got no cap."""
    pts = rail if end == "start" else rail[::-1]
    gone = 0.0
    for p, q, r in zip(pts, pts[1:], pts[2:]):
        gone += math.dist(p, q)
        if gone > reach:
            return None
        u, v = _unit((q[0] - p[0], q[1] - p[1])), _unit((r[0] - q[0], r[1] - q[1]))
        if u[0] * v[0] + u[1] * v[1] < math.cos(math.radians(SLANT_TURN_DEG)):
            return q, gone
    return None


def _slanted_cap(rail_a: list, b: list, end: str, uu_per_mm: float, depth: float, o: float):
    """Cap rails (inner, outer) and edge length for a slanted end, or None."""
    from shapely.geometry import LineString
    la, lb = LineString(rail_a), LineString(b)
    ws = sorted(p[1] for p in width_profile(rail_a, b, 1.0, 0.5 * uu_per_mm))
    reach = 2.5 * ws[len(ws) // 2]
    best = None
    for own, other in ((rail_a, b), (b, rail_a)):
        hit = _slanted_edge(own, end, reach)
        if hit and hit[1] >= HARD_MIN_WIDTH_MM * uu_per_mm and (best is None or hit[1] > best[1]):
            best = (hit[0], hit[1], own is rail_a, other[0] if end == "start" else other[-1])
    if best is None:
        return None
    corner, length, on_a, tip = best
    along = _unit((tip[0] - corner[0], tip[1] - corner[1]))
    n = (-along[1], along[0])
    mid = ((corner[0] + tip[0]) / 2, (corner[1] + tip[1]) / 2)
    c = la.interpolate(0.5, normalized=True)
    if (mid[0] - c.x) * n[0] + (mid[1] - c.y) * n[1] < 0:
        n = (-n[0], -n[1])                      # out of the column

    def inside(line, start):
        """The point of a rail that lies ``depth`` in from the end edge."""
        steps = 60
        for k in range(steps + 1):
            s = start + (reach * k / steps)
            if s > line.length / 2:
                break
            p = line.interpolate(s if end == "start" else line.length - s)
            if (corner[0] - p.x) * n[0] + (corner[1] - p.y) * n[1] >= depth:
                return p.x, p.y
        return None
    qa, qb = inside(la, length if on_a else 0.0), inside(lb, 0.0 if on_a else length)
    if qa is None or qb is None:
        return None
    ea, eb = (corner, tip) if on_a else (tip, corner)
    outer = [(p[0] + n[0] * o, p[1] + n[1] * o) for p in (ea, eb)]
    return ([qa, qb], outer), math.dist(corner, tip), n, mid


def end_caps(rail_a: list, rail_b: list, uu_per_mm: float, *,
             depth_mm: float = CAP_DEPTH_MM, overhang_mm: float = CAP_OVERHANG_MM,
             taper: float = 0.0, rungs=None) -> list[dict]:
    """The two ends of a satin and the cap satin for each.

    Each entry: ``end`` ("start" or "end", along rail A), ``width_mm``,
    ``outward`` (unit vector pointing out of the column), ``probe`` (a point
    just outside the end, to see whether another column continues there),
    ``feather_percent``, and ``rails`` (inner, outer) for the cap, or
    ``None`` with ``reason`` when the end needs no cap (closed rails, a
    pointed end).

    Everything is measured in the column's own frame (Ruky's review of PR
    44): the tangent T and normal N of its centre line, never global x/y. The
    cap runs along T from ``depth_mm`` inside the end to ``overhang_mm``
    past it. Its inner rail is the column's own full width at that depth
    (where the normal through the centre line meets both rails), so the cap
    never narrows the column; its outer rail is the end edge moved
    ``overhang_mm`` out along T. The feather (random shortening on the outer
    rail only) is sized so the stitch ends scatter between the end edge and
    the overhang, never inside the column. The first version tapered the
    inner rail 20 % and took both inner points at the same arc length along
    each rail; on the curved legs of a U that pinched the column just below
    the cap. ``taper`` stays for the old behaviour (0 = none).
    """
    from shapely.geometry import LineString

    b = _orient(rail_a, rail_b)
    if _closed(rail_a, 0.05 * uu_per_mm) and _closed(b, 0.05 * uu_per_mm):
        return [{"end": e, "rails": None, "reason": "closed column, no ends"}
                for e in ("start", "end")]
    centre = column_centre(rail_a, b, rungs)
    L = centre.length
    depth = min(depth_mm * uu_per_mm, L / 3)
    o = overhang_mm * uu_per_mm
    out = []
    for end in ("start", "end"):
        pa, pb = (rail_a[0], b[0]) if end == "start" else (rail_a[-1], b[-1])
        s = depth if end == "start" else L - depth
        p, t, n = _frame(centre, s)
        inward = t if end == "start" else (-t[0], -t[1])
        reach = 2 * math.dist(pa, pb) + o
        qa, qb = _cross(rail_a, p, n, reach), _cross(b, p, n, reach)
        width_mm = math.dist(pa, pb) / uu_per_mm
        mid = ((pa[0] + pb[0]) / 2, (pa[1] + pb[1]) / 2)
        entry = {"end": end, "width_mm": round(width_mm, 2),
                 "outward": (-inward[0], -inward[1]),
                 "probe": (mid[0] - inward[0] * 0.3 * uu_per_mm,
                           mid[1] - inward[1] * 0.3 * uu_per_mm)}
        slant = (_slanted_cap(rail_a, b, end, uu_per_mm, depth, o)
                 if width_mm < POINTED_END_MM else None)
        if slant:
            rails, edge, out_n, mid = slant
            entry.update(width_mm=round(edge / uu_per_mm, 2), outward=out_n, rails=rails,
                         slanted=True, feather_percent=0.0,
                         probe=(mid[0] + out_n[0] * 0.3 * uu_per_mm,
                                mid[1] + out_n[1] * 0.3 * uu_per_mm))
            out.append(entry)
            continue
        if width_mm < POINTED_END_MM:
            entry.update(rails=None, reason=f"pointed end ({width_mm:.1f} mm)")
            out.append(entry)
            continue
        if qa is None or qb is None:
            # a flared or slanted end: the square line there misses a rail.
            # Take the rails themselves at the cap depth; an end left open
            # is worse than a cap a little out of square
            la, lb = LineString(rail_a), LineString(b)
            da, db = min(depth, la.length / 3), min(depth, lb.length / 3)
            if end == "end":
                da, db = la.length - da, lb.length - db
            ga, gb = la.interpolate(da), lb.interpolate(db)
            qa, qb = (ga.x, ga.y), (gb.x, gb.y)
        outer = [(pa[0] - inward[0] * o, pa[1] - inward[1] * o),
                 (pb[0] - inward[0] * o, pb[1] - inward[1] * o)]
        inner = [qa, qb]
        if taper:
            inner = [(qa[0] + (qb[0] - qa[0]) * taper, qa[1] + (qb[1] - qa[1]) * taper),
                     (qb[0] + (qa[0] - qb[0]) * taper, qb[1] + (qa[1] - qb[1]) * taper)]
        span = (depth + o) / uu_per_mm
        entry["rails"] = (inner, outer)
        entry["feather_percent"] = round(100 * overhang_mm / span, 1) if span > 0 else 0.0
        out.append(entry)
    return out


def exposed_cap(rails, others, uu_per_mm: float):
    """The part of an end cap (inner, outer rail) along the stretch of the end
    that no other column covers, or None under EXPOSED_MIN_MM. ``others``:
    the other puff columns' area. An end can run into a column with its
    middle and stick out of the letter with its corner (the foot of a 4's
    slanted stroke on the bar): the join hid that corner from the caps."""
    from shapely.geometry import Point
    inner, outer = rails
    n = 40

    def at(seg, t):
        return (seg[0][0] + (seg[1][0] - seg[0][0]) * t, seg[0][1] + (seg[1][1] - seg[0][1]) * t)
    # just past the end: the outer rail lies CAP_OVERHANG_MM out, look 0.3 mm out
    near = []
    for k in range(n + 1):
        p, q = at(outer, k / n), at(inner, k / n)
        d = math.dist(p, q) or 1.0
        s = (CAP_OVERHANG_MM - 0.3) * uu_per_mm / d
        near.append((p[0] + (q[0] - p[0]) * s, p[1] + (q[1] - p[1]) * s))
    free = [not others.covers(Point(p)) for p in near]
    best, run = [], []
    for k, f in enumerate(free):
        run = [*run, k] if f else []
        best = max(best, run, key=len)
    if not best or math.dist(at(outer, best[0] / n), at(outer, best[-1] / n)) \
            < EXPOSED_MIN_MM * uu_per_mm:
        return None
    m = 0.3 * uu_per_mm / (math.dist(*outer) or 1.0)      # reach a little into the join
    t0, t1 = max(best[0] / n - m, 0.0), min(best[-1] / n + m, 1.0)
    return [at(inner, t0), at(inner, t1)], [at(outer, t0), at(outer, t1)]


def even_rungs(rail_a: list, rail_b: list, uu_per_mm: float, step_mm: float = 1.0,
               rungs=None) -> list:
    """Rungs square to the column's centre line every ``step_mm`` (Ruky's
    review of PR 44: a curved puff column's stitch angle must turn smoothly,
    C1, with no seam at the crown of an arch where foam can show).

    The engine pairs the rails by rungs and interpolates between them
    (lib/elements/satin_column.py rail_indices: a rung is a subpath that
    meets exactly two others, the rails). Rungs square to one smooth centre
    line give a stitch direction that turns continuously. A rung that would
    cross one already kept (the inside of a corner tighter than the column)
    is dropped, so at a sharp corner the engine turns the stitches itself
    over the gap: that is the hard angle change a corner needs.

    ``rungs``: the column's own rungs. They pair the rails for the centre
    line, and where new rungs had to be dropped (a gap over two steps) they
    are kept, or the engine cuts straight across a drawn corner (the top left
    corner of a B came out bevelled)."""
    from shapely.geometry import LineString

    b = _orient(rail_a, rail_b)
    centre = column_centre(rail_a, b, rungs, n=max(32, int(LineString(rail_a).length
                                                           / (0.25 * uu_per_mm))))
    L = centre.length
    step = step_mm * uu_per_mm
    ext = 0.1 * uu_per_mm
    la, lb = LineString(rail_a), LineString(b)
    kept, kept_lines = [], []
    inside = outline_polygon(rail_a, b).buffer(ext)
    s = 0.5 * step
    while s < L - 0.25 * step:
        p, _t, n = _frame(centre, s)
        reach = 3 * max(la.distance(lb), 1e-6) + 4 * step
        qa, qb = _cross(rail_a, p, n, reach), _cross(b, p, n, reach)
        s += step
        if qa is None or qb is None:
            continue
        if inside.intersection(LineString([qa, qb])).length < 0.9 * math.dist(qa, qb):
            continue        # it found the far side of a loop (an 8: 13.6 mm across the hole)
        v = _unit((qb[0] - qa[0], qb[1] - qa[1]))
        r = [(qa[0] - v[0] * ext, qa[1] - v[1] * ext), (qb[0] + v[0] * ext, qb[1] + v[1] * ext)]
        line = LineString(r)
        if line.intersection(la).geom_type != "Point" or \
                line.intersection(lb).geom_type != "Point":
            continue
        if any(line.intersects(k) for k in kept_lines):
            continue
        kept.append(r)
        kept_lines.append(line)
    own = [LineString(r) for r in rungs or [] if len(r) >= 2]
    news = list(kept_lines)
    for r, line in zip([r for r in rungs or [] if len(r) >= 2], own):
        if all(_one_point(line.intersection(x)) for x in (la, lb)) and \
                all(line.distance(k) > 2 * step for k in news) and \
                not any(line.intersects(k) for k in kept_lines):
            kept.append(list(r))
            kept_lines.append(line)
    return kept


def _one_point(g) -> bool:
    return g.geom_type == "Point" and not g.is_empty


def cap_spacing(rails, spacing_mm: float = CAP_SPACING_MM) -> float:
    """The spacing that puts a cap's outer needle holes ``spacing_mm`` apart.

    The engine measures spacing square to the stitch (satin_column.py
    _stitch_distance), so on a slanted end, where the cap's stitches meet the
    end edge at an angle, holes along that edge lie further apart: 0.28 mm
    became 0.40 at 45 degrees, too open to tear the foam along. Never under
    CAP_SPACING_MIN_MM: past that a cap would cut the foam to pieces."""
    inner, outer = rails
    edge = _unit((outer[1][0] - outer[0][0], outer[1][1] - outer[0][1]))
    sines = []
    for p, q in zip(inner, outer):
        v = _unit((q[0] - p[0], q[1] - p[1]))
        sines.append(abs(edge[0] * v[1] - edge[1] * v[0]))
    return round(max(spacing_mm * min(sines), min(CAP_SPACING_MIN_MM, spacing_mm)), 3)


def cap_d(rails) -> str:
    """Path data for a cap satin: the inner rail (the column's width at the
    cap depth), then the outer, feathered rail past the end, both running
    the same way, and one rung."""
    inner, outer = rails
    f = lambda p: f"{p[0]:.4f},{p[1]:.4f}"  # noqa: E731
    # one rung across the middle, a little past both rails, so the engine
    # pairs the rails without guessing ("Satin has no rungs" otherwise)
    mo = ((outer[0][0] + outer[1][0]) / 2, (outer[0][1] + outer[1][1]) / 2)
    mi = ((inner[0][0] + inner[1][0]) / 2, (inner[0][1] + inner[1][1]) / 2)
    v = (mi[0] - mo[0], mi[1] - mo[1])
    r0 = (mo[0] - 0.15 * v[0], mo[1] - 0.15 * v[1])
    r1 = (mi[0] + 0.15 * v[0], mi[1] + 0.15 * v[1])
    return (f"M {f(inner[0])} L {f(inner[1])} M {f(outer[0])} L {f(outer[1])} "
            f"M {f(r0)} L {f(r1)}")


def split_settings(widest_mm: float, typical_mm: float | None = None) -> dict[str, str]:
    """Split for a puff column over SPLIT_FROM_MM (Ruky's 2nd review): the
    jittered equal split of tools wide-satins (embroidery/wide_shapes.py
    split_settings; readers there), so every row is cut at a different place
    and the needle never perforates one straight line through the foam."""
    from cli_anything_inkstitch.embroidery.wide_shapes import split_settings as ws
    out = ws(widest_mm, MAX_WIDTH_MM, zigzag_underlay=False)
    if typical_mm is not None and typical_mm <= SPLIT_FROM_MM:
        # wide in one spot only (a letter's corner): split just the rows over
        # 10 mm. A length cut to fit the widest row (4 mm on a G) split every
        # normal row too and riddled the whole column with holes.
        out["max_stitch_length_mm"] = f"{SPLIT_FROM_MM:g}"
    return out


def extend_end(sub_d: str, at, vec) -> str:
    """A rail subpath with the end nearest ``at`` (a point) moved out along
    ``vec`` by a straight segment: the rail's own curve is kept."""
    import re
    from cli_anything_inkstitch.svg.geometry import transform_d
    d = transform_d(sub_d, (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)).strip()
    nums = re.findall(r"-?\d*\.?\d+(?:[eE][-+]?\d+)?", d)
    first = (float(nums[0]), float(nums[1]))
    last = (float(nums[-2]), float(nums[-1]))
    f = lambda p: f"{p[0]:.4f},{p[1]:.4f}"  # noqa: E731
    if math.dist(first, at) <= math.dist(last, at):
        new = (first[0] + vec[0], first[1] + vec[1])
        rest = re.sub(r"^M\s*[^A-Za-z]*", "", d)
        return f"M {f(new)} L {f(first)} {rest}"
    new = (last[0] + vec[0], last[1] + vec[1])
    return f"{d} L {f(new)}"


def depth_inside(end_mid, outward, poly, reach: float) -> float:
    """How far a column's end already runs inside another column: the length
    of the line from the end back along the column that lies in ``poly``."""
    from shapely.geometry import LineString, Point
    back = LineString([end_mid, (end_mid[0] - outward[0] * reach, end_mid[1] - outward[1] * reach)])
    got = back.intersection(poly)
    parts = [g for g in getattr(got, "geoms", [got]) if g.geom_type == "LineString"]
    start = Point(end_mid)
    return next((g.length for g in parts if g.distance(start) < 1e-6 * max(reach, 1.0)), 0.0)


def end_edges(rail_a: list, rail_b: list) -> list:
    """The two end edges of a column (rail A's end to rail B's matching end)."""
    b = _orient(rail_a, rail_b)
    return [(rail_a[0], b[0]), (rail_a[-1], b[-1])]


CONTINUE_COS = math.cos(math.radians(35))


def continues(probe, outward, ends: list, tol: float) -> bool:
    """True when the stroke goes on into another column: the point just past
    this end sits on one of that column's end edges AND the two columns run
    the same way there (within 35 degrees), as where the satin router cut
    one stem into pieces. A bar meeting a stem, at its side or at a router
    cut, runs across it: that is a junction (overlap and order apply).
    ``ends``: [(edge, outward)] of the other column."""
    from shapely.geometry import LineString, Point
    p = Point(probe)
    for edge, out in ends:
        if LineString(edge).distance(p) <= tol:
            # the other column leaves this edge going -out; the stroke
            # continues if this end's outward points the same way
            if outward[0] * -out[0] + outward[1] * -out[1] >= CONTINUE_COS:
                return True
    return False


def joined_to(probe, outlines: dict):
    """The id of the puff column the point just past an end lies on, or None."""
    from shapely.geometry import Point
    p = Point(probe)
    for i, poly in outlines.items():
        if poly.buffer(1e-9).contains(p):
            return i
    return None


def sew_order(ids: list, before: dict) -> list:
    """``ids`` in their order, moved as little as possible so that each id in
    ``before[x]`` sews before x (a bar before the stem it runs into, Ruky's
    2nd review: the stem covers the bar's end). A cycle is broken at the
    first column met."""
    pos = {x: k for k, x in enumerate(ids)}
    deps = {x: {y for y in before.get(x, ()) if y in pos and y != x} for x in ids}
    out, done = [], set()

    def visit(x, stack):
        if x in done or x in stack:
            return
        stack.add(x)
        for y in sorted(deps[x], key=pos.get):
            visit(y, stack)
        stack.discard(x)
        done.add(x)
        out.append(x)
    for x in ids:
        visit(x, set())
    return out


def joined(probe, outlines) -> bool:
    """True when the point just past an end lies on another puff column, so
    the end continues into it and needs no cap."""
    from shapely.geometry import Point
    p = Point(probe)
    return any(poly.buffer(1e-9).contains(p) for poly in outlines)


def outline_polygon(rail_a: list, rail_b: list):
    from shapely.geometry import Polygon
    from cli_anything_inkstitch.embroidery.wide_shapes import satin_outline
    if _closed(rail_a, 1e-3) and _closed(rail_b, 1e-3):
        # a ring: one rail inside the other. Joined end to end the two rings
        # make a shape whose slit can cover the hole
        a, b = Polygon(rail_a).buffer(0), Polygon(rail_b).buffer(0)
        return a.symmetric_difference(b)
    poly = Polygon(satin_outline(rail_a, _orient(rail_a, rail_b)))
    if poly.is_valid:
        return poly
    # the outline crosses itself (a C whose ends touch): buffer(0) then fills
    # its hole. Build the area from slices across the column instead.
    from shapely.geometry import LineString, MultiPoint
    from shapely.ops import unary_union
    la, lb = LineString(rail_a), LineString(_orient(rail_a, rail_b))
    n = max(48, min(400, int(max(la.length, lb.length) / (0.01 * (la.length + lb.length)) * 4)))
    pa = [la.interpolate(k / n, normalized=True) for k in range(n + 1)]
    pb = [lb.interpolate(k / n, normalized=True) for k in range(n + 1)]
    return unary_union([MultiPoint([pa[k], pa[k + 1], pb[k], pb[k + 1]]).convex_hull
                        .buffer(1e-6 * la.length) for k in range(n)])


# ---- reading elements ----------------------------------------------------------

SHAPE_TAGS = ("path", "rect", "circle", "ellipse", "line", "polygon", "polyline")


def stitchables(root) -> list:
    """Shape elements the engine sews, in document (= sewing) order."""
    from lxml import etree

    from cli_anything_inkstitch.svg.elements import (
        is_command_plumbing as _is_command_plumbing,
        is_command_use as _is_command_use,
    )
    from cli_anything_inkstitch.svg.attrs import in_nonrendered_container
    from cli_anything_inkstitch.svg.elements import classify
    out = []
    for e in root.iter():
        if not isinstance(e.tag, str) or etree.QName(e.tag).localname not in SHAPE_TAGS:
            continue
        if not e.get("id") or _is_command_use(e) or _is_command_plumbing(e):
            continue
        if in_nonrendered_container(e) or classify(e) == "unassigned":
            continue
        out.append(e)
    return out


def satin_rails(elem):
    """A satin column's two rails as points in its own units, or None."""
    from cli_anything_inkstitch.svg.path import flatten_path
    from cli_anything_inkstitch.svg.units import satin_parts
    rails = [flatten_path(s, per_curve=48) for s in satin_parts(elem.get("d") or "")[0]]
    if len(rails) != 2 or any(len(r) < 2 for r in rails):
        return None
    return rails
