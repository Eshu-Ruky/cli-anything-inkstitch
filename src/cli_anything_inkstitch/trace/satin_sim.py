"""The engine's satin zigzag, re-done from a planned column, to count where its stitches cross.

Why: a planner change that alters how many columns a letter has (P1-26c, joining a stroke the
planner split into two) can fold the joined column at a pivot, and nothing about the plan's own
geometry (rung turn, tilt, quad convexity, fan ratio) told those letters apart: measured on the 18
letters the join changes, each of those measures got some wrong. A cruder zigzag estimate (equal
steps per pair, fixed pull) got 5 of 19 directions wrong. What the engine does is short and
deterministic for a planner column, so this follows it step by step and counts crossings in the
result. docs/evidence/P1-26c/NOTES.md has the calibration against the engine.

Engine readers followed (Ink/Stitch 3.3.0, ./inkstitch):

* ``lib/elements/satin_column.py _synthesize_rungs``: a column written as two rails with no rung
  subpaths (glyph_columns.satin_d) gets one rung per inner node pair (the first and last pairs are
  skipped), the pair's line scaled 1.1 about its midpoint.
* ``flattened_sections``: a rung that cuts the rails more than twice is ignored; each rail is cut
  where the rung comes nearest to it (``nearest_points`` + ``project``), and ``lib/utils/geometry.py
  cut_multiple`` SORTS the cut distances, so a rail that doubles back is cut out of step with the
  other.
* ``plot_points_on_rails``: per section, as many stitches as the longer side over the spacing; each
  step revised twice by ``_stitch_distance`` (the gap measured square to the previous stitch);
  every pair widened by pull compensation (``offset_points``); one last pair at the rails' ends
  unless the previous one is within 0.1 mm.
* ``do_satin`` + ``inset_short_stitches_sawtooth`` / ``_get_offset_px``: an end within
  short_stitch_distance of the last full-length end on its rail is pulled in by short_stitch_inset of
  the stitch length; stitches go a, b, a, b...
* Random width/spacing default to 0 and split stitches lie on the stitch line, so neither changes a
  crossing; both are left out.

Units are mm throughout. The engine's own small constants are in px and are converted.
"""

from __future__ import annotations

import math

from cli_anything_inkstitch.svg.units import PIXELS_PER_MM as PX_PER_MM  # noqa: E402  one scale authority
SPACING_MM = 0.4            # zigzag_spacing_mm default (lib/elements/satin_column.py zigzag_spacing)
SHORT_INSET = 0.15          # short_stitch_inset default "15" (percent)
SHORT_DIST_MM = 0.25        # short_stitch_distance_mm default
PULL_COMP_MM = 0.2          # FABRICS["standard"] pull_comp_mm, what tools text-to-satin writes
_TINY = 0.01 / PX_PER_MM    # _stitch_distance / plot_points_on_rails thresholds (px)
_SAME = 0.0001 / PX_PER_MM  # offset_points: "the same point"


def _offset(p1, p2, oa, ob):
    """lib/utils/geometry.py offset_points: widen (or, negative, narrow) p1-p2 about its ends."""
    dx, dy = p1[0] - p2[0], p1[1] - p2[1]
    d = math.hypot(dx, dy)
    if d < _SAME:
        return p1, p2
    if oa + ob < -d:
        k = -d / (oa + ob)
        oa, ob = oa * k, ob * k
    ux, uy = dx / d, dy / d
    return (p1[0] + ux * oa, p1[1] + uy * oa), (p2[0] - ux * ob, p2[1] - uy * ob)


def _cut(line, dist):
    from shapely.geometry import LineString
    if dist <= 0:
        return None, line
    if dist >= line.length:
        return line, None
    coords = list(line.coords)
    tr = 0.0
    for i in range(1, len(coords)):
        tr += math.dist(coords[i - 1], coords[i])
        if tr == dist:
            return LineString(coords[:i + 1]), LineString(coords[i:])
        if tr > dist:
            cp = line.interpolate(dist).coords[0]
            return LineString(coords[:i] + [cp]), LineString([cp] + coords[i:])
    return line, None


def _cut_multiple(line, distances):
    """lib/utils/geometry.py cut_multiple: N cuts give N+1 pieces, None for an empty one."""
    segs, so, nones = [line], 0.0, []
    for d in sorted(distances):
        before, after = _cut(segs.pop(), d - so)
        segs.append(before)
        if after is None:
            nones.append(None)
        else:
            segs.append(after)
            so = d
    return segs + nones


# A synthesized rung runs from one rail node to the other, so it meets each rail AT a node, where two
# of the rail's segments end; shapely can return that one crossing as two points a float apart. The
# engine's rung test ("ignore the rungs that are cutting a rail multiple times", flattened_sections)
# reads the path as written (glyph_columns.satin_d: px, 3 decimals, on the page), where the same tie
# falls whichever way the page position's rounding sends it; on the planner's raw floats it fell the
# other way for Caladea "X" 8 mm's malformed arm (P1-26e: satin_sim dropped the rung, sewed the
# doubled-back rail as one section, 23 crossings; the engine kept it and sewed 0, and satin_sim on
# the written path matched the engine stitch for stitch). Points closer than the writer's rounding
# are one crossing.
_SAME_CUT = 0.001 / PX_PER_MM


def _distinct(points) -> int:
    """How many of these points are apart by more than the writer's rounding (_SAME_CUT)."""
    kept: list = []
    for p in points:
        if all(math.dist((p.x, p.y), q) > _SAME_CUT for q in kept):
            kept.append((p.x, p.y))
    return len(kept)


def sections(left, right):
    """The engine's flattened_sections for a two-rail column with synthesized rungs."""
    from shapely.affinity import scale
    from shapely.geometry import LineString, MultiLineString, MultiPoint
    from shapely.ops import nearest_points

    rails = [LineString(left), LineString(right)]
    if len(left) > 2:
        ends = [left[1:-1], right[1:-1]]
    else:
        ends = [[rails[0].interpolate(0.2).coords[0]], [rails[1].interpolate(0.2).coords[0]]]
    both = MultiLineString([list(r.coords) for r in rails])
    cuts: list[list[float]] = [[], []]
    for a, b in zip(*ends):
        if tuple(a) == tuple(b):
            continue
        rung = scale(LineString([a, b]), 1.1, 1.1)
        x = rung.intersection(both)
        if isinstance(x, MultiPoint) and _distinct(x.geoms) > 2:
            continue
        for i, r in enumerate(rails):
            _, on = nearest_points(rung, r)
            cuts[i].append(r.project(on))
    pieces = [_cut_multiple(r, c) for r, c in zip(rails, cuts)]
    return [(list(s0.coords), list(s1.coords)) for s0, s1 in zip(*pieces)
            if s0 is not None and s1 is not None]


def _stitch_distance(p0, p1, q0, q1):
    from shapely.geometry import LineString, Point
    px, py = q1[0] - q0[0], q1[1] - q0[1]
    pl = math.hypot(px, py)
    if pl < _TINY:
        return LineString([p0, p1]).distance(Point(q0))
    nx, ny = -py / pl, px / pl
    return max(abs((p0[0] - q0[0]) * nx + (p0[1] - q0[1]) * ny),
               abs((p1[0] - q1[0]) * nx + (p1[1] - q1[1]) * ny))


def _plot(secs, spacing, pc):
    from shapely.geometry import LineString
    pairs = []
    o0 = o1 = None
    for i, (s0, s1) in enumerate(secs):
        if i == 0:
            o0, o1 = s0[0], s1[0]
            pairs.append(_offset(o0, o1, pc, pc))
        p0 = LineString(s0) if len(s0) > 1 else None
        p1 = LineString(s1) if len(s1) > 1 else None
        num = max(p0.length if p0 else 0.0, p1.length if p1 else 0.0, 0.01) / spacing
        step = 1.0 / num
        d = _stitch_distance(s0[0], s1[0], o0, o1)
        tt = (1 - min(d / spacing, 1.0)) * step
        cursor, it = 0.0, 0

        def at(line, start, f):
            return line.interpolate(f, normalized=True).coords[0] if line is not None else start
        while cursor + tt <= 1:
            it += 1
            q0, q1 = at(p0, s0[0], cursor + tt), at(p1, s1[0], cursor + tt)
            if it <= 2:
                d = _stitch_distance(q0, q1, o0, o1)
                if d > _TINY and abs((spacing - d) / spacing) > 0.05:
                    tt = (spacing / d) * tt
                    if it == 1:
                        tt = min(tt, 1 - cursor)
                    continue
            cursor += tt
            tt = step
            o0, o1 = q0, q1
            pairs.append(_offset(q0, q1, pc, pc))
            it = 0
    # "one last stitch at the end unless our previous stitch is already really close" (0.1 mm)
    if pairs and secs:
        s0, s1 = secs[-1]
        if _stitch_distance(s0[-1], s1[-1], o0, o1) > 0.1:
            pairs.append(_offset(s0[-1], s1[-1], pc, pc))
    return pairs


def _short(pairs, inset, sdist):
    out, la, lb = [], None, None
    for a, b in pairs:
        L = math.dist(a, b)
        oa = ob = 0.0
        if la is None or math.dist(a, la) >= sdist:
            la = a
        else:
            oa = -inset * L
        if lb is None or math.dist(b, lb) >= sdist:
            lb = b
        else:
            ob = -inset * L
        out.append(_offset(a, b, oa, ob))
    return out


def stitches(left, right, spacing: float = SPACING_MM, pull_comp: float = PULL_COMP_MM,
             short_inset: float = SHORT_INSET, short_dist: float = SHORT_DIST_MM) -> list:
    """The top-layer needle points the engine sews for a column with these rails (mm)."""
    pairs = _plot(sections([tuple(p) for p in left], [tuple(p) for p in right]), spacing, pull_comp)
    if short_inset and short_dist:
        pairs = _short(pairs, short_inset, short_dist)
    return [p for ab in pairs for p in ab]


def crossing_list(points) -> list[tuple[int, int, tuple[float, float]]]:
    """Every pair of stitches of one path that cross, other than neighbours: (i, j, where), i < j
    the stitch indexes (stitch i runs points[i] -> points[i + 1])."""
    from shapely.geometry import LineString
    from shapely.strtree import STRtree
    idx = [i for i in range(len(points) - 1) if points[i] != points[i + 1]]
    segs = [LineString([points[i], points[i + 1]]) for i in idx]
    if len(segs) < 3:
        return []
    tree = STRtree(segs)
    out = []
    for a, s in enumerate(segs):
        for b in tree.query(s):
            b = int(b)
            if b > a + 1 and s.crosses(segs[b]):
                x = s.intersection(segs[b])
                c = x.centroid
                out.append((idx[a], idx[b], (float(c.x), float(c.y))))
    return out


def self_crossings(points) -> int:
    """Stitches of one path that cross a stitch other than their neighbours."""
    return len(crossing_list(points))


# Pinch clusters (P1-26a). Crossings within one column are of two kinds. A benign seam touch: the
# column comes back past its own end (a "6" bowl closing onto its stem), and its later stitches
# lie over the earlier ones by a joint overlap at most (keep_mm 0.4 plus pull compensation on
# each side). A pinch: a rail spikes into a corner of the counter, so the later stitches fan
# across the earlier ones deep into the pocket (C059 Bold "6"/"9" at 15 mm: 1.62 / 1.16 mm).
# Crossings are grouped by place (within CLUSTER_MM of each other); a group is a pinch when the
# two stitch bands that cross in it overlap deeper than PINCH_DEPTH_MM (the narrow side of their
# overlap, the hulls of the crossing stitches on each side).
# Calibrated in P1-26e (docs/evidence/P1-26e/NOTES.md; P1-26a's 0.8 was provisional): on a column end
# butting its own earlier part the measure reads the overlap + 0.18 mm (the earlier band's pull
# compensation), so the planner's designed joint (joins.KEEP_MM 0.4) reads 0.58 and the same joint
# with a 0.2 mm rail spike 0.79. Census clusters judged at full size: the deepest seam touch reads
# 0.61 (Liberation Serif "D" 15 mm), the shallowest spike 0.70-0.72 (Lato Black "Q" 15 mm, Caladea
# "9" 15 mm unclamped), and 0.8 let two real ones through (Lora "g" 8 mm 0.77: engine 26 -> 3
# crossings once the clamp saw it). 0.65 sits in that gap.
CLUSTER_MM = 1.0
PINCH_DEPTH_MM = 0.65


def crossing_clusters(points, cluster_mm: float = CLUSTER_MM) -> list[dict]:
    """The crossings of one path grouped by place: per group, its crossings (n), the stitch
    ranges on each side (early, late), where it is (at, mean) and how deep the two crossing stitch
    bands overlap (depth_mm, see PINCH_DEPTH_MM)."""
    from shapely.geometry import MultiPoint
    xs = crossing_list(points)
    if not xs:
        return []
    parent = list(range(len(xs)))

    def find(k):
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k
    for a in range(len(xs)):
        for b in range(a + 1, len(xs)):
            if math.dist(xs[a][2], xs[b][2]) <= cluster_mm:
                parent[find(a)] = find(b)
    groups: dict[int, list] = {}
    for k, x in enumerate(xs):
        groups.setdefault(find(k), []).append(x)
    out = []
    for g in groups.values():
        early = sorted({x[0] for x in g})
        late = sorted({x[1] for x in g})
        hull = lambda ids: MultiPoint([points[i] for i in ids] + [points[i + 1] for i in ids]).convex_hull
        ov = hull(early).intersection(hull(late))
        depth = 0.0
        if not ov.is_empty and ov.area > 0:
            r = list(ov.minimum_rotated_rectangle.exterior.coords)
            depth = min(math.dist(r[0], r[1]), math.dist(r[1], r[2]))
        out.append({"n": len(g), "early": [early[0], early[-1]], "late": [late[0], late[-1]],
                    "at": [round(sum(x[2][0] for x in g) / len(g), 3),
                           round(sum(x[2][1] for x in g) / len(g), 3)],
                    "depth_mm": round(depth, 3)})
    return sorted(out, key=lambda c: -c["n"])


def column_pinches(column, depth_mm: float | None = None, **kw) -> list[dict]:
    """The pinch clusters of one planned column (crossing_clusters deeper than depth_mm, by default
    PINCH_DEPTH_MM as it is when called)."""
    if depth_mm is None:
        depth_mm = PINCH_DEPTH_MM
    pts = stitches(column.left, column.right, **kw)
    return [c for c in crossing_clusters(pts) if c["depth_mm"] > depth_mm]


def column_crossings(column, **kw) -> int:
    """Top-layer self-crossings of one planned column (glyph_columns.PlannedColumn) as the engine
    would sew it from satin_d (a closed column's rails are written open, so they are here too)."""
    return self_crossings(stitches(column.left, column.right, **kw))
