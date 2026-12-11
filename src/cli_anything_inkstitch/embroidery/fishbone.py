"""Fishbone satin (P8-7): a column filled with stitches that run from each
edge across the centre line and a little past it, angled towards the end of
the column, alternating sides. The two sets cross in a narrow braid down the
middle (the leaf's vein), and no stitch is longer than a little over half the
width, so a fishbone covers columns about twice as wide as a satin can.

Ink/Stitch 3.3 has no fishbone: SatinColumn's methods are satin_column,
e_stitch, s_stitch and zigzag (lib/elements/satin_column.py _satin_methods).
The issue that asked for it (inkstitch#2946) was closed pointing at satin
guided ripples, which scale the pattern with the column width
(lib/stitches/ripple_stitch.py
_generate_satin_guide_helper_lines_with_constant_pattern_distance: one
`scaling` for x and y), so the stitch spacing would grow with the width.
Here the needle points are placed directly and written as a manual stitch
path, which the engine sews node for node (lib/elements/stroke.py
Stroke._get_paths / to_stitch_groups, manual_stitch).

Geometry (one thread, every move is a stitch). Stitch k leaves the edge on
side sigma_k = (-1)^k at E_k (arc position s_k = k * spacing along the
centre) and ends at P_k, `overlap` past the centre on the far side, further
along by delta. The next move P_k -> E_{k+1} would be a visible stitch of its
own; it is hidden by making it lie exactly on stitch k+1: P_k is put on the
line E_{k+1} -> P_{k+1}. Collinearity fixes the angle from spacing and
overlap alone, whatever the width:  tan(angle) = spacing / (2 * overlap)
(along over across), so the caller gives two of the three. Every side then
gets parallel stitches every 2 * spacing, each laid twice from its edge to
the centre: the classic fishbone look, with an exact centre braid.
"""

from __future__ import annotations

import bisect
import math

Pt = tuple[float, float]

# Longest stitch before the fishbone warns; Wilcom's split length, the same
# limit `tools wide-satins` uses (embroidery/wide_shapes.py AUTO_SPLIT_MAX_MM).
MAX_STITCH_MM = 7.0


def _cum(pts: list[Pt]) -> list[float]:
    c = [0.0]
    for a, b in zip(pts, pts[1:]):
        c.append(c[-1] + math.dist(a, b))
    return c


def _at(pts: list[Pt], cum: list[float], s: float) -> Pt:
    s = min(max(s, 0.0), cum[-1])
    i = max(1, min(bisect.bisect_left(cum, s), len(pts) - 1))
    seg = cum[i] - cum[i - 1]
    t = 0.0 if seg <= 0 else (s - cum[i - 1]) / seg
    a, b = pts[i - 1], pts[i]
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def _project(pts: list[Pt], cum: list[float], q: Pt) -> float:
    """Arc position of the point of the polyline closest to q."""
    best, best_s = math.inf, 0.0
    for i, (a, b) in enumerate(zip(pts, pts[1:])):
        dx, dy = b[0] - a[0], b[1] - a[1]
        L2 = dx * dx + dy * dy
        t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((q[0] - a[0]) * dx + (q[1] - a[1]) * dy) / L2))
        p = (a[0] + dx * t, a[1] + dy * t)
        d = math.dist(p, q)
        if d < best:
            best, best_s = d, cum[i] + math.sqrt(L2) * t
    return best_s


class Column:
    """Two rails paired the way the engine pairs them: by proportional arc
    length within each section between rungs (lib/elements/satin_column.py
    plot_points_on_rails: equal point counts per section, normalized
    interpolation on each rail). Rails running opposite ways are turned
    round first (the engine's reverse_rails "automatic")."""

    def __init__(self, rail_a: list[Pt], rail_b: list[Pt], rungs: list[list[Pt]] | None = None):
        if _reversed_pair(rail_a, rail_b):
            rail_b = rail_b[::-1]
        self.a, self.b = rail_a, rail_b
        self.ca, self.cb = _cum(rail_a), _cum(rail_b)
        anchors = [(0.0, 0.0)]
        for r in rungs or []:
            if len(r) < 2:
                continue
            # where the rung crosses each rail (the engine cuts the rails at
            # the rung's intersections, satin_column.py flattened_sections);
            # a rung that stops short is extended to the nearest point
            anchors.append((self._cross(self.a, self.ca, r), self._cross(self.b, self.cb, r)))
        anchors.append((self.ca[-1], self.cb[-1]))
        anchors.sort()
        # keep anchors monotone on both rails (a rung drawn backwards is ignored)
        mono = [anchors[0]]
        for sa, sb in anchors[1:]:
            if sa > mono[-1][0] + 1e-9 and sb > mono[-1][1] + 1e-9:
                mono.append((sa, sb))
        if mono[-1] != (self.ca[-1], self.cb[-1]):
            mono[-1] = (self.ca[-1], self.cb[-1])
        self.anchors = mono

    @staticmethod
    def _cross(rail, cum, rung) -> float:
        from shapely.geometry import LineString, Point
        line = LineString(rail)
        hit = line.intersection(LineString(rung))
        if not hit.is_empty:
            pts = [g for g in getattr(hit, "geoms", [hit]) if g.geom_type == "Point"]
            if pts:
                return line.project(pts[0])
        ends = [rung[0], rung[-1]]
        near = min(ends, key=lambda e: line.distance(Point(e)))
        return _project(rail, cum, near)

    def pair(self, t: float) -> tuple[Pt, Pt]:
        """Rail points for t in [0, len(sections)]: section i is t in [i, i+1]."""
        n = len(self.anchors) - 1
        t = min(max(t, 0.0), float(n))
        i = min(int(t), n - 1)
        f = t - i
        (a0, b0), (a1, b1) = self.anchors[i], self.anchors[i + 1]
        return (_at(self.a, self.ca, a0 + (a1 - a0) * f), _at(self.b, self.cb, b0 + (b1 - b0) * f))

    def sample(self, per_section: int = 200) -> list[tuple[Pt, Pt]]:
        n = len(self.anchors) - 1
        return [self.pair(i / per_section) for i in range(n * per_section + 1)]


def fishbone(column: Column, *, spacing: float, angle_deg: float | None = None,
             overlap: float | None = None, underlay_inset: float | None = None,
             reverse: bool = False, min_stitch: float = 0.0,
             underlay_stitch: float = 2.0) -> tuple[list[Pt], dict]:
    """Needle points for a fishbone fill of the column (units: the rails').

    spacing: distance along the centre line between consecutive stitches
    (they alternate sides). Give angle_deg (stitch tilt from square across)
    or overlap (how far past the centre each stitch reaches); the other
    follows from tan(angle) = spacing / (2 * overlap). Near a pointed end
    the overlap is held to 40 % of the half width, so the stitches there
    stay on the column, and within two tilts of a square end the tilt ramps
    down to square across.

    underlay_inset: when given, an edge-walk underlay runs up rail A and back
    down rail B (inset that far), and the fishbone is sewn over it.
    """
    if (angle_deg is None) == (overlap is None):
        raise ValueError("give exactly one of angle and overlap")
    if overlap is None:
        if not 0 < angle_deg < 85:
            raise ValueError("angle must be between 0 and 85 degrees")
        overlap = spacing / (2 * math.tan(math.radians(angle_deg)))
    else:
        if overlap <= 0:
            raise ValueError("overlap must be positive")
        angle_deg = math.degrees(math.atan(spacing / (2 * overlap)))
    pairs = column.sample()
    if reverse:
        pairs = pairs[::-1]
    centre = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in pairs]
    cum = _cum(centre)
    L = cum[-1]
    if L <= 0:
        return [], {"stitches": 0}

    def frame(s: float):
        s = min(max(s, 0.0), L)
        i = max(1, min(bisect.bisect_left(cum, s), len(pairs) - 1))
        seg = cum[i] - cum[i - 1]
        f = 0.0 if seg <= 0 else (s - cum[i - 1]) / seg
        (a0, b0), (a1, b1) = pairs[i - 1], pairs[i]
        a = (a0[0] + (a1[0] - a0[0]) * f, a0[1] + (a1[1] - a0[1]) * f)
        b = (b0[0] + (b1[0] - b0[0]) * f, b0[1] + (b1[1] - b0[1]) * f)
        return a, b

    def lateral(s: float, side: int, off: float) -> Pt:
        """Point at arc s, `off` from the centre towards rail A (side -1) or
        B (side +1); off = None means on the rail itself."""
        a, b = frame(s)
        w = math.dist(a, b)
        if off is None:
            lam = 0.0 if side < 0 else 1.0
        else:
            lam = 0.5 + side * (min(off, 0.4 * w / 2) / w if w > 1e-9 else 0.0)
        return (a[0] + (b[0] - a[0]) * lam, a[1] + (b[1] - a[1]) * lam)

    pts: list[Pt] = []
    stats = {"angle_deg": round(angle_deg, 2), "overlap": overlap, "spacing": spacing}
    if underlay_inset is not None:
        def inset(s, side):
            a, b = frame(s)
            w = math.dist(a, b)
            lam = min(underlay_inset / w, 0.5) if w > 1e-9 else 0.5
            lam = lam if side < 0 else 1 - lam
            return (a[0] + (b[0] - a[0]) * lam, a[1] + (b[1] - a[1]) * lam)
        n = max(2, int(L / underlay_stitch) + 1)
        steps = [L * i / (n - 1) for i in range(n)]
        pts += [inset(s, -1) for s in steps] + [inset(s, 1) for s in reversed(steps)]
    widest = max(math.dist(a, b) for a, b in pairs)
    # an end is square when it is still a quarter of the widest width; a
    # pointed end needs no ramp (the tilt shrinks with the width there)
    square_start = math.dist(*pairs[0]) > 0.25 * widest
    square_end = math.dist(*pairs[-1]) > 0.25 * widest
    longest = 0.0
    k = 0
    s = 0.0
    edge_pts = []
    while s <= L + 1e-9:
        side = -1 if k % 2 == 0 else 1
        e = lateral(s, side, None)
        a, b = frame(s)
        w = math.dist(a, b)
        o = min(overlap, 0.4 * w / 2)
        delta = spacing * (w / 2 + o) / (2 * o) if o > 1e-9 else 0.0
        # Square ends: within two tilts of a square end the tilt ramps down
        # to square across, so no stitch fans into the end and the triangle
        # near the centre at the start is covered (on a pointed leaf the
        # width, and so delta, is already ~0 there).
        if delta > 0:
            ramp = 1.0
            if square_start:
                ramp = min(ramp, s / (2 * delta))
            if square_end:
                ramp = min(ramp, (L - s) / (2 * delta))
            delta *= ramp
        delta = min(delta, L - s)
        p = lateral(s + delta, -side, overlap)
        pts += [e, p]
        edge_pts.append(e)
        longest = max(longest, math.dist(e, p))
        k += 1
        s = k * spacing
    # close at the end of the column: finish on the last edge reached
    end_a, end_b = frame(L)
    pts.append(end_a if k % 2 == 0 else end_b)
    if min_stitch > 0:
        out = [pts[0]]
        for q in pts[1:]:
            if math.dist(q, out[-1]) >= min_stitch:
                out.append(q)
        pts = out
    stats.update({"stitches": len(pts) - 1, "longest": longest, "length": L,
                  "widest": widest,
                  "square_ends": [square_start, square_end]})
    return pts, stats


def _intersects(a: list[Pt], b: list[Pt]) -> bool:
    from shapely.geometry import LineString
    return LineString(a).intersects(LineString(b))


def rails_and_rungs(subs: list[dict]) -> tuple[list[Pt], list[Pt], list[list[Pt]]]:
    """Split a satin path's subpaths ({"nodes", "pts"}) into rails and rungs
    the engine's way (lib/elements/satin_column.py SatinColumn.rail_indices:
    with three subpaths the rails cross exactly one other, otherwise more
    than two; ambiguous -> the two longest). With only two subpaths the
    engine makes rungs from the rails' nodes (_synthesize_rungs: inner node
    pairs, or one at 20 % when both rails are single segments), so a node
    pairing drawn on purpose is honoured here too."""
    paths = [s for s in subs if len(s["pts"]) > 1]
    if len(paths) < 2:
        raise ValueError("a satin needs two rails")
    lengths = [sum(math.dist(a, b) for a, b in zip(p["pts"], p["pts"][1:])) for p in paths]
    n = len(paths)
    if n == 2:
        a, b = paths[0], paths[1]
        na, nb = list(a["nodes"]), list(b["nodes"])
        rev = _reversed_pair(a["pts"], b["pts"])
        if rev:
            nb = nb[::-1]
        if len(na) > 2 or len(na) != len(nb):
            rungs = [[p, q] for p, q in zip(na[1:-1], nb[1:-1])]
        else:
            rungs = []
        return a["pts"], (b["pts"][::-1] if rev else b["pts"]), rungs
    counts = [sum(_intersects(paths[i]["pts"], paths[j]["pts"]) for j in range(n) if j != i)
              for i in range(n)]
    if n == 3:
        rails = [i for i in range(n) if counts[i] == 1 and lengths[i] > 0.1]
    else:
        rails = [i for i in range(n) if counts[i] > 2 and lengths[i] > 0.1]
    if len(rails) != 2:
        rails = sorted(range(n), key=lambda i: lengths[i], reverse=True)[:2]
    rails = sorted(rails)
    ra, rb = paths[rails[0]]["pts"], paths[rails[1]]["pts"]
    rungs = [paths[i]["pts"] for i in range(n) if i not in rails]
    return ra, rb, rungs


def _reversed_pair(a: list[Pt], b: list[Pt]) -> bool:
    """The engine's reverse_rails "automatic" test
    (SatinColumn._get_rails_to_reverse): sample ten proportional points on
    both rails; reversed if they sit closer with the second rail turned."""
    ca, cb = _cum(a), _cum(b)
    fwd = back = 0.0
    for i in range(10):
        t = i / 10
        pa = _at(a, ca, t * ca[-1])
        fwd += math.dist(pa, _at(b, cb, t * cb[-1]))
        back += math.dist(pa, _at(b, cb, (1 - t) * cb[-1]))
    return back < fwd
