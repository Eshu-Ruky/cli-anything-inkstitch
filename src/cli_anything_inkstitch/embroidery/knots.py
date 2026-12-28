"""French knots (G-4): small raised rosettes, one by one, along a line or
scattered in a shape. Pure geometry, no Click, no engine.

A machine cannot wrap thread round the needle, so a knot is imitated by
piling thread up in a ring: long stitches from edge to edge of a small circle,
each passing a little beside the centre, so the thread crosses itself in a
ring round a dimple and stands up. A second, smaller round turned by half a
step sits on top of the first and gives it height.

The points are sewn as they are: the caller writes them as a manual stitch
path (``lib/elements/stroke.py Stroke._get_paths``: every node one needle
drop), like the motif stitches (embroidery/motif.py).

The numbers are starting points for a sew-out, not measurements: 11 points on
a 2.5 mm circle put the needle holes 0.7 mm apart, and a chord over 4 of them
leaves a dimple of about 0.4 of the size.
"""

from __future__ import annotations

import math
import random

SIZE_MM = 2.5
SIZE_RANGE_MM = (1.5, 6.0)
POINTS = 11                 # needle holes on the ring; prime, so every step closes
CHORD = 4                   # points each stitch jumps over
UPPER = 0.72                # the top round's size, of the bottom one
MAX_HOLE_GAP_MM = 0.9       # bigger knots get more points


def _primes_from(n: int) -> int:
    while any(n % k == 0 for k in range(2, int(n ** 0.5) + 1)):
        n += 1
    return n


def _round(cx, cy, r, n, step, turn):
    return [(cx + r * math.cos(turn + 2 * math.pi * ((i * step) % n) / n),
             cy + r * math.sin(turn + 2 * math.pi * ((i * step) % n) / n)) for i in range(n + 1)]


def knot_points(cx: float, cy: float, size: float, *, layers: int = 2, turn: float = 0.0,
                mm: float = 1.0) -> list[tuple[float, float]]:
    """Needle points of one knot of diameter `size` (own units; `mm` = mm per
    unit). It starts and ends in the dimple, where the ties are hidden."""
    r = size / 2
    n = _primes_from(max(POINTS, math.ceil(math.pi * size * mm / MAX_HOLE_GAP_MM)))
    step = max(2, round(n * CHORD / POINTS))
    out = [(cx, cy)]
    for k in range(layers):
        out += _round(cx, cy, r * UPPER ** k, n, step, turn + k * math.pi / n)
    out.append((cx, cy))
    return out


def along(line: list[tuple[float, float]], spacing: float, closed: bool = False) -> list:
    """Points `spacing` apart (stretched so whole gaps fit) along a polyline,
    both ends included; a closed line does not repeat its first point."""
    from shapely.geometry import LineString
    ls = LineString(line)
    if ls.length <= 0:
        return [tuple(line[0])]
    gaps = max(1, round(ls.length / spacing))
    if closed:
        gaps = max(3, gaps)
    pts = [ls.interpolate(i / gaps, normalized=True) for i in range(gaps + (0 if closed else 1))]
    return [(p.x, p.y) for p in pts]


def scatter(polys, size: float, spacing: float, seed: str) -> list:
    """Random centres at least `spacing` apart whose knots stay inside the
    shape, in a short sewing order. The same seed gives the same scatter."""
    from shapely.geometry import Point
    from shapely.prepared import prep
    rng = random.Random(seed)
    centres: list[tuple[float, float]] = []
    grid: dict[tuple[int, int], list] = {}

    def clear(x, y):
        gx, gy = int(x // spacing), int(y // spacing)
        return all(math.dist((x, y), q) >= spacing for i in range(gx - 1, gx + 2)
                   for j in range(gy - 1, gy + 2) for q in grid.get((i, j), ()))
    for poly in polys:
        room = poly.buffer(-size / 2)
        if room.is_empty:
            continue
        x0, y0, x1, y1 = room.bounds
        inside = prep(room)
        # darts until the shape is full: about 40 misses per place there is
        tries = int(60 * room.area / spacing ** 2) + 200
        for _ in range(tries):
            x, y = rng.uniform(x0, x1), rng.uniform(y0, y1)
            if inside.contains(Point(x, y)) and clear(x, y):
                centres.append((x, y))
                grid.setdefault((int(x // spacing), int(y // spacing)), []).append((x, y))
    return order(centres)


def order(centres: list) -> list:
    """Nearest-next from the leftmost, then 2-opt: a short way round."""
    left = sorted(centres)
    if len(left) < 3:
        return left
    path = [left.pop(0)]
    while left:
        i = min(range(len(left)), key=lambda k: math.dist(path[-1], left[k]))
        path.append(left.pop(i))
    improved, rounds = len(path) <= 400, 0
    while improved and rounds < 8:
        improved, rounds = False, rounds + 1
        for i in range(len(path) - 2):
            for j in range(i + 2, len(path) - 1):
                old = math.dist(path[i], path[i + 1]) + math.dist(path[j], path[j + 1])
                new = math.dist(path[i], path[j]) + math.dist(path[i + 1], path[j + 1])
                if new < old - 1e-9:
                    path[i + 1:j + 1] = path[i + 1:j + 1][::-1]
                    improved = True
    return path
