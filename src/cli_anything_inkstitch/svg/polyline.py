"""Polyline geometry on lists of (x, y) points: length, resampling, nearest
point, segment intersection. Pure Python, no shapely: the gate runs it after
every editor edit. (Moved here from artifact/gate.py, its importers were all
over svg/, trace/ and embroidery/.)"""

from __future__ import annotations

import math


def poly_length(pts: list[tuple[float, float]]) -> float:
    return sum(math.dist(pts[i - 1], pts[i]) for i in range(1, len(pts)))


def sample_poly(pts: list[tuple[float, float]], n: int) -> list[tuple[float, float]]:
    """n points at equal arc-length spacing along the polyline."""
    total = poly_length(pts)
    if total <= 0 or len(pts) < 2 or n < 2:
        return list(pts)
    out = [pts[0]]
    want = total / (n - 1)
    acc, nxt = 0.0, want
    for i in range(1, len(pts)):
        (px_, py_), (qx, qy) = pts[i - 1], pts[i]
        seg = math.dist((px_, py_), (qx, qy))
        while seg > 0 and acc + seg >= nxt - 1e-9 and len(out) < n - 1:
            t = (nxt - acc) / seg
            out.append((px_ + (qx - px_) * t, py_ + (qy - py_) * t))
            nxt += want
        acc += seg
    out.append(pts[-1])
    return out


def _arc_position(pt, pts) -> tuple[float, float]:
    """(distance from pt to the polyline, arc length of the nearest point)."""
    x, y = pt
    best, at, acc = math.inf, 0.0, 0.0
    for i in range(1, len(pts)):
        (ax, ay), (bx, by) = pts[i - 1], pts[i]
        vx, vy = bx - ax, by - ay
        l2 = vx * vx + vy * vy
        t = 0.0 if l2 == 0 else max(0.0, min(1.0, ((x - ax) * vx + (y - ay) * vy) / l2))
        d = math.dist((x, y), (ax + vx * t, ay + vy * t))
        if d < best:
            best, at = d, acc + math.sqrt(l2) * t
        acc += math.sqrt(l2)
    return best, at


def _sub_poly(pts, a: float, b: float) -> list[tuple[float, float]]:
    """The part of the polyline between arc lengths a < b."""
    out, acc = [], 0.0
    for i in range(1, len(pts)):
        p, q = pts[i - 1], pts[i]
        seg = math.dist(p, q)
        lo, hi = acc, acc + seg
        if hi >= a and lo <= b and seg > 0:
            t0, t1 = max(0.0, (a - lo) / seg), min(1.0, (b - lo) / seg)
            p0 = (p[0] + (q[0] - p[0]) * t0, p[1] + (q[1] - p[1]) * t0)
            p1 = (p[0] + (q[0] - p[0]) * t1, p[1] + (q[1] - p[1]) * t1)
            if not out or out[-1] != p0:
                out.append(p0)
            out.append(p1)
        acc = hi
    return out


def point_to_poly_dist(pt: tuple[float, float], pts: list[tuple[float, float]]) -> float:
    x, y = pt
    best = math.inf
    for i in range(1, len(pts)):
        (ax, ay), (bx, by) = pts[i - 1], pts[i]
        vx, vy = bx - ax, by - ay
        l2 = vx * vx + vy * vy
        t = 0.0 if l2 == 0 else max(0.0, min(1.0, ((x - ax) * vx + (y - ay) * vy) / l2))
        best = min(best, math.dist((x, y), (ax + vx * t, ay + vy * t)))
    return best


def _orient(a, b, c) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def segments_intersect(p1, p2, p3, p4) -> bool:
    d1, d2 = _orient(p3, p4, p1), _orient(p3, p4, p2)
    d3, d4 = _orient(p1, p2, p3), _orient(p1, p2, p4)
    if ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0)):
        return True
    return False


def poly_self_intersects(pts: list[tuple[float, float]]) -> bool:
    """True if any two non-adjacent segments of the polyline cross.

    On a CLOSED polyline (first point repeated at the end — e.g. ring-satin
    rails from a letter outline) the closing segment is adjacent to the
    first segment: they legitimately share an endpoint and must not count
    as a crossing.  Index distance alone can't see that adjacency.

    Consecutive duplicate points are dropped first: the engine's
    fill_to_satin emits rails whose closure point repeats 2-3 times, which
    shifts the true closing segment away from the last index and defeats
    the adjacency exemption (a celtic border ring false-positived exactly
    this way).
    """
    deduped = [pts[0]] if pts else []
    for p in pts[1:]:
        if abs(p[0] - deduped[-1][0]) > 1e-6 or abs(p[1] - deduped[-1][1]) > 1e-6:
            deduped.append(p)
    pts = deduped
    n = len(pts) - 1
    closed = (n >= 2 and abs(pts[0][0] - pts[n][0]) < 1e-6
              and abs(pts[0][1] - pts[n][1]) < 1e-6)
    for i in range(n):
        for j in range(i + 2, n):
            if closed and i == 0 and j == n - 1:
                continue
            if segments_intersect(pts[i], pts[i + 1], pts[j], pts[j + 1]):
                return True
    return False


def _point_to_segment_dist(p, a, b) -> float:
    vx, vy = b[0] - a[0], b[1] - a[1]
    l2 = vx * vx + vy * vy
    t = 0.0 if l2 == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * vx + (p[1] - a[1]) * vy) / l2))
    return math.dist(p, (a[0] + vx * t, a[1] + vy * t))


def seg_to_poly_distance(a, b, pts: list[tuple[float, float]]) -> float:
    """Minimum distance between segment a-b and a polyline (0 if they cross).

    Proper crossings, T-touches, and endpoint touches all yield ~0 — this is
    the pairing test for rungs: a rung counts as meeting a rail if it crosses
    it OR ends on/near it.
    """
    best = math.inf
    for i in range(1, len(pts)):
        c, d = pts[i - 1], pts[i]
        if segments_intersect(a, b, c, d):
            return 0.0
        best = min(best,
                   _point_to_segment_dist(a, c, d), _point_to_segment_dist(b, c, d),
                   _point_to_segment_dist(c, a, b), _point_to_segment_dist(d, a, b))
    return best


def point_in_rings(pt, rings) -> bool:
    """Even-odd: whether pt is inside the closed rings, holes counted out."""
    x, y = pt
    inside = False
    for ring in rings:
        for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
            if (y1 > y) != (y2 > y):
                if x1 + (y - y1) / (y2 - y1) * (x2 - x1) > x:
                    inside = not inside
    return inside
