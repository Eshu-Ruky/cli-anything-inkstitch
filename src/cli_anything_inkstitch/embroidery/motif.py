"""Motif runs and motif fills (P8-6): a small figure repeated along a line,
or in rows across a shape, sewn as needle points the engine stitches exactly.

Ink/Stitch 3.3 has no motif stitch type. Its nearest tool, the guided ripple
(lib/stitches/ripple_stitch.py _generate_guided_helper_lines), copies a
pattern stroke along a guide line rigidly, turning copy k by the chord from
copy k-1 to copy k: on a 20 mm circle a 6 mm motif comes out tilted by a
whole motif's worth of curve, with a step at every join (measured,
docs/evidence/P8-6). Satin-guided ripples scale the pattern uniformly with
the column width, so density changes along the column. So the motif is
placed here, bent along the line point by point, and written as a manual
stitch path: the engine sews every node of a manual-stitch path as one
needle drop and adds nothing (lib/elements/stroke.py Stroke._get_paths,
`stroke_method == "manual_stitch"`: the nodes of each subpath, control
points stripped; to_stitch_groups: one StitchGroup per subpath, no running
stitch resampling). Ties need force_lock_stitches (to_stitch_groups:
"manual stitch disables lock stitches unless they force them").

Everything here works in the element's own user units; callers pass the
conversion (units per mm).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

Pt = tuple[float, float]

# The shortest stitch a motif keeps. The engine's own floor is
# min_stitch_len 0.1 mm (lib/stitch_plan/stitch_plan.py
# filter_duplicate_stitches); a needle drop closer than ~0.5 mm to the last one
# goes into the same hole and only weakens the fabric.
MIN_STITCH_MM = 0.5
# The longest stitch a motif sews before it is split: longer floats snag on a
# worn garment (the same reason satins split, embroidery/wide_shapes.py).
DEFAULT_MAX_STITCH_MM = 3.0
# Travel between rows of a motif fill runs along the shape's edge, at the
# engine's default running stitch length (lib/elements/stroke.py
# running_stitch_length_mm default 2.5).
TRAVEL_STITCH_MM = 2.5


@dataclass
class Motif:
    """One repeat of a motif, in a unit cell: u runs 0..1 along the line, v
    across it. Width scales v so that max(v) - min(v) == 1 across all passes.
    `forward` is sewn copy after copy along the line; `back`, when given, is
    sewn on the way back (copies in reverse order, each reversed), so the run
    ends where it started: two-pass motifs like a chain of diamonds need no
    stitch along the middle. `alternate` mirrors every other copy across the
    line (a vine with leaves on both sides)."""
    name: str
    description: str
    forward: list[Pt]
    back: list[Pt] | None = None
    alternate: bool = False
    extra: dict = field(default_factory=dict)

    def v_extent(self) -> tuple[float, float]:
        vs = [v for _, v in self.forward] + [v for _, v in (self.back or [])]
        if self.alternate:
            vs += [-v for v in vs]
        return min(vs), max(vs)


def _arc(cx, cy, r, a0, a1, n) -> list[Pt]:
    return [(cx + r * math.cos(a0 + (a1 - a0) * i / n), cy + r * math.sin(a0 + (a1 - a0) * i / n))
            for i in range(n + 1)]


def _heart() -> list[Pt]:
    # the classic heart curve, tip at its bottom, set on the line (v = 0) at u = 0.5
    pts = []
    n = 16
    for i in range(n + 1):
        t = math.pi * 2 * i / n
        x = 16 * math.sin(t) ** 3
        y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        pts.append((x, y))
    # tip is at t = pi (y = -17); top dip at t = 0 (y = 5); lobes reach y ~ 12
    ys = [y for _, y in pts]
    lo, hi = min(ys), max(ys)
    k = 1.0 / (hi - lo)
    # start the curve at the tip: rotate the list to begin at t = pi
    tip = n // 2
    loop = pts[tip:] + pts[1:tip + 1]
    return [(0.5 + x * k * 0.8, (y - lo) * k) for x, y in loop]


def _loop() -> list[Pt]:
    # a prolate cycloid: one curl per repeat, crossing itself above the line
    pts = []
    n = 16
    k = 2.2                     # k > 1: the curve loops back over itself
    for i in range(n + 1):
        t = 2 * math.pi * i / n
        pts.append(((t - k * math.sin(t)) / (2 * math.pi), (1 - math.cos(t)) / 2))
    return pts


def _builtin() -> dict[str, Motif]:
    lens_top = [(u, 0.5 * math.sin(math.pi * u)) for u in [i / 6 for i in range(7)]]
    lens_bot = [(u, -v) for u, v in lens_top]
    # stem along the line, one leaf out and back on its other edge, on along the line
    leaf = [(0.0, 0.0), (0.2, 0.0), (0.18, 0.3), (0.3, 0.65), (0.6, 1.0), (0.55, 0.6),
            (0.42, 0.28), (0.2, 0.0), (0.6, 0.0), (1.0, 0.0)]
    scallop = [(0.5 - 0.5 * math.cos(math.pi * i / 8), 0.5 * math.sin(math.pi * i / 8) * 2)
               for i in range(9)]
    motifs = [
        Motif("wave", "a sine wave, one period per repeat",
              [(i / 10, 0.5 * math.sin(2 * math.pi * i / 10)) for i in range(11)]),
        Motif("zigzag", "sharp triangle wave",
              [(0.0, 0.0), (0.25, 0.5), (0.75, -0.5), (1.0, 0.0)]),
        Motif("square", "square wave (crenellation)",
              [(0.0, 0.0), (0.0, 0.5), (0.5, 0.5), (0.5, -0.5), (1.0, -0.5), (1.0, 0.0)]),
        Motif("scallop", "half circles on one side of the line, end to end", scallop),
        Motif("diamond", "a chain of diamonds touching tip to tip; top halves out, bottom "
              "halves back (two passes, ends where it starts)",
              [(0.0, 0.0), (0.5, 0.5), (1.0, 0.0)], back=[(0.0, 0.0), (0.5, -0.5), (1.0, 0.0)]),
        Motif("lens", "a chain of pointed ovals; upper arcs out, lower arcs back (two passes)",
              lens_top, back=lens_bot),
        Motif("vine", "a running vine with a leaf every repeat, alternating sides", leaf,
              alternate=True),
        Motif("heart", "a heart standing on the line every repeat",
              [(0.0, 0.0)] + _heart() + [(1.0, 0.0)]),
        Motif("loop", "cursive loops (one curl per repeat)", _loop()),
    ]
    return {m.name: m for m in motifs}


MOTIFS = _builtin()


def motif_from_points(pts: list[Pt], name: str = "custom") -> tuple[Motif, float, float]:
    """A motif from a drawn polyline: its first-to-last chord is the line
    direction and length. Returns (motif, length, width) in the drawing's own
    units, so the motif keeps its drawn size unless the caller rescales it."""
    if len(pts) < 2:
        raise ValueError("a motif needs at least two points")
    (x0, y0), (x1, y1) = pts[0], pts[-1]
    length = math.hypot(x1 - x0, y1 - y0)
    if length < 1e-9:
        raise ValueError("a motif's first and last points must differ (they set the "
                         "direction it repeats in)")
    c, s = (x1 - x0) / length, (y1 - y0) / length
    uv = [(((x - x0) * c + (y - y0) * s) / length, (-(x - x0) * s + (y - y0) * c))
          for x, y in pts]
    vs = [v for _, v in uv]
    width = max(vs) - min(vs)
    if width < 1e-9:
        width = 1.0           # a straight motif: width does not matter
        cells = [(u, 0.0) for u, _ in uv]
    else:
        cells = [(u, v / width) for u, v in uv]
    return Motif(name, "drawn motif", cells), length, width


# ----------------------------------------------------------------------- lines

class Line:
    """A polyline with arc-length lookup and a smoothed normal."""

    def __init__(self, pts: list[Pt], closed: bool = False):
        pts = [p for i, p in enumerate(pts) if i == 0 or math.dist(p, pts[i - 1]) > 1e-9]
        if closed and math.dist(pts[0], pts[-1]) > 1e-9:
            pts = pts + [pts[0]]
        self.pts = pts
        self.closed = closed
        self.cum = [0.0]
        for a, b in zip(pts, pts[1:]):
            self.cum.append(self.cum[-1] + math.dist(a, b))
        self.length = self.cum[-1]

    def at(self, s: float) -> Pt:
        L = self.length
        if self.closed:
            s = s % L if L else 0.0
        else:
            s = min(max(s, 0.0), L)
        import bisect
        i = max(1, min(bisect.bisect_left(self.cum, s), len(self.pts) - 1))
        a, b = self.pts[i - 1], self.pts[i]
        seg = self.cum[i] - self.cum[i - 1]
        t = 0.0 if seg <= 0 else (s - self.cum[i - 1]) / seg
        return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)

    def tangent(self, s: float, h: float) -> Pt:
        """Unit tangent from a central difference over +-h: a polyline's own
        tangent jumps at every node, which would tear the motif apart at
        flattened curve points."""
        if self.closed:
            a, b = self.at(s - h), self.at(s + h)
        else:
            a, b = self.at(max(0.0, s - h)), self.at(min(self.length, s + h))
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = math.hypot(dx, dy)
        if n < 1e-12:
            return (1.0, 0.0)
        return (dx / n, dy / n)

    def place(self, s: float, v: float, h: float) -> Pt:
        x, y = self.at(s)
        tx, ty = self.tangent(s, h)
        # normal = tangent turned 90 degrees (towards +y for a line running +x)
        return (x - ty * v, y + tx * v)


def _split_long(pts: list[Pt], max_len: float) -> list[Pt]:
    out = [pts[0]]
    for a, b in zip(pts, pts[1:]):
        d = math.dist(a, b)
        n = max(1, math.ceil(d / max_len - 1e-9)) if max_len > 0 else 1
        for k in range(1, n + 1):
            out.append((a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n))
    return out


def drop_short(pts: list[Pt], min_len: float, keep=None) -> list[Pt]:
    """Remove needle drops closer than min_len to the previous one (the
    first and last points always stay). `keep(p)` marks points that shape
    the motif: when one comes too close after a point that does not (a cut
    at the shape's edge, a travel stitch), the other point goes instead, so
    a motif corner near the edge is never cut off."""
    if len(pts) < 2:
        return list(pts)
    out = [pts[0]]
    for p in pts[1:-1]:
        if math.dist(p, out[-1]) >= min_len:
            out.append(p)
        elif keep is not None and keep(p) and not keep(out[-1]) and len(out) > 1:
            out[-1] = p
    if math.dist(pts[-1], out[-1]) < min_len and len(out) > 1:
        out[-1] = pts[-1]
    else:
        out.append(pts[-1])
    return out


def _cells(motif: Motif, copies: int, flip: bool) -> list[tuple[int, list[Pt]]]:
    """(copy index, unit-cell points) in sewing order, v scaled so the whole
    band (all passes, both sides for alternating motifs) is 1 wide. One-sided
    motifs (scallop, heart) stay on their side of the line."""
    lo, hi = motif.v_extent()
    sign = (-1.0 if flip else 1.0) / max(hi - lo, 1e-9)
    seq = []
    for k in range(copies):
        m = -1.0 if (motif.alternate and k % 2) else 1.0
        seq.append((k, [(u, v * m * sign) for u, v in motif.forward]))
    if motif.back:
        for k in reversed(range(copies)):
            m = -1.0 if (motif.alternate and k % 2) else 1.0
            seq.append((k, [(u, v * m * sign) for u, v in reversed(motif.back)]))
    return seq


def motif_along(line: Line, motif: Motif, length: float, width: float, *,
                max_stitch: float, min_stitch: float, flip: bool = False,
                fit: bool = True) -> tuple[list[Pt], dict]:
    """Needle points for `motif` repeated along `line`, bent with it.

    length/width are in the line's units. With `fit`, the repeat length is
    stretched so a whole number of copies ends exactly on the line's end.
    Each copy point (u, v) lands at arc length (k + u) * repeat, offset v *
    width along the local normal. Long stitches are split before bending, so
    a straight motif stroke follows the curve instead of cutting its chord."""
    L = line.length
    if L <= 0:
        return [], {"copies": 0}
    copies = max(1, round(L / length)) if fit else max(1, int(L // length))
    rep = L / copies if fit else length
    h = max(rep / 4.0, 1e-6)
    out: list[Pt] = []
    for k, cell in _cells(motif, copies, flip):
        cell_pts = [(u * rep, v * width) for u, v in cell]
        cell_pts = _split_long(cell_pts, max_stitch)
        placed = [line.place(k * rep + u, v, h) for u, v in cell_pts]
        if out and math.dist(out[-1], placed[0]) < 1e-6:
            placed = placed[1:]
        out.extend(placed)
    out = drop_short(out, min_stitch)
    tight = _tightest_radius(line, h)
    return out, {"copies": copies, "repeat": rep, "tightest_radius": tight}


def _tightest_radius(line: Line, h: float) -> float | None:
    """Smallest radius of curvature along the line (None if straight), from
    tangent turn over arc length: a band wider than twice this folds over
    itself on the inside of the bend."""
    if line.length < 3 * h:
        return None
    best = None
    n = max(8, int(line.length / h))
    for i in range(1, n):
        s = line.length * i / n
        t0, t1 = line.tangent(s - h, h), line.tangent(s + h, h)
        turn = abs(math.atan2(t0[0] * t1[1] - t0[1] * t1[0], t0[0] * t1[0] + t0[1] * t1[1]))
        if turn > 1e-6:
            r = 2 * h / turn
            best = r if best is None or r < best else best
    return best


# ------------------------------------------------------------------------ fills

def _rot(p: Pt, c: float, s: float) -> Pt:
    return (p[0] * c - p[1] * s, p[0] * s + p[1] * c)


def _clip_polyline(pts: list[Pt], poly, boundary) -> list[list[Pt]]:
    """Cut a polyline at the polygon's boundary, in order, keeping the inside
    pieces. Done segment by segment so a self-overlapping row (a two-pass
    motif runs over its own tips) keeps its sewing order: shapely's
    intersection of a whole line re-nodes it and loses the order."""
    from shapely.geometry import LineString, Point
    from shapely.prepared import prep
    pp = prep(poly)
    pieces: list[list[Pt]] = []
    cur: list[Pt] = []
    for a, b in zip(pts, pts[1:]):
        seg = LineString([a, b])
        if not pp.intersects(seg):
            if cur:
                pieces.append(cur)
                cur = []
            continue
        cuts = [0.0, 1.0]
        hit = seg.intersection(boundary)
        if not hit.is_empty:
            geoms = getattr(hit, "geoms", [hit])
            L = seg.length
            for g in geoms:
                for c in (g.coords if g.geom_type != "Point" else [g.coords[0]]):
                    t = Point(c).distance(Point(a)) / L if L else 0.0
                    cuts.append(min(max(t, 0.0), 1.0))
        cuts = sorted({round(t, 12) for t in cuts})
        for t0, t1 in zip(cuts, cuts[1:]):
            if t1 - t0 < 1e-12:
                continue
            p0 = (a[0] + (b[0] - a[0]) * t0, a[1] + (b[1] - a[1]) * t0)
            p1 = (a[0] + (b[0] - a[0]) * t1, a[1] + (b[1] - a[1]) * t1)
            mid = ((p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2)
            if pp.contains(Point(mid)):
                if cur and math.dist(cur[-1], p0) < 1e-9:
                    cur.append(p1)
                else:
                    if cur:
                        pieces.append(cur)
                    cur = [p0, p1]
            elif cur:
                pieces.append(cur)
                cur = []
    if cur:
        pieces.append(cur)
    return pieces


@dataclass
class _Ring:
    line: object      # shapely LinearRing / LineString
    length: float


def _rings(poly) -> list[_Ring]:
    rings = [poly.exterior] + list(poly.interiors)
    from shapely.geometry import LineString
    return [_Ring(LineString(r.coords), r.length) for r in rings]


def _on_ring(p: Pt, rings: list[_Ring], eps: float) -> tuple[int, float] | None:
    from shapely.geometry import Point
    q = Point(p)
    best = None
    for i, r in enumerate(rings):
        d = r.line.distance(q)
        if d <= eps and (best is None or d < best[2]):
            best = (i, r.line.project(q), d)
    return None if best is None else (best[0], best[1])


def _ring_path(ring: _Ring, s0: float, s1: float) -> tuple[list[Pt], float]:
    """Shorter way round a closed ring from arc position s0 to s1."""
    from shapely.ops import substring
    L = ring.length
    fwd = (s1 - s0) % L
    back = (s0 - s1) % L
    if fwd <= back:
        if s0 <= s1:
            pts = list(substring(ring.line, s0, s1).coords)
        else:
            pts = list(substring(ring.line, s0, L).coords) + list(substring(ring.line, 0, s1).coords)[1:]
        return [tuple(p) for p in pts], fwd
    if s1 <= s0:
        pts = list(substring(ring.line, s1, s0).coords)[::-1]
    else:
        pts = (list(substring(ring.line, 0, s0).coords)[::-1]
               + list(substring(ring.line, s1, L).coords)[::-1][1:])
    return [tuple(p) for p in pts], back


def motif_fill(poly, motif: Motif, length: float, width: float, *, row_spacing: float,
               angle_deg: float, stagger: float, max_stitch: float, min_stitch: float,
               travel_stitch: float, max_travel: float, edge: bool) -> tuple[list[list[Pt]], dict]:
    """Rows of `motif` across a shapely polygon (units: the polygon's).

    Rows run at angle_deg, row_spacing apart, phase-locked to a common origin
    so motifs line up row to row (stagger: fraction of a repeat every other
    row is shifted by, 0.5 = brick). Each row is clipped to the shape; the
    pieces are sewn nearest-first, travelling along the shape's edge between
    them when that is shorter than max_travel, otherwise starting a new chain
    (the caller trims between chains); nothing ever travels across the open
    fill. With `edge`, each ring of the outline is sewn all the way round the
    first time the needle reaches it, so the travel on it reads as a
    deliberate edge run.
    Returns (chains of needle points, stats)."""
    from shapely.affinity import rotate
    if poly.is_empty or poly.area <= 0:
        return [], {"rows": 0, "pieces": 0, "chains": 0}
    a = math.radians(angle_deg)
    c, s = math.cos(a), math.sin(a)
    # rotate the shape so rows are horizontal, build rows, rotate back
    flat = rotate(poly, -angle_deg, origin=(0, 0), use_radians=False)
    minx, miny, maxx, maxy = flat.bounds
    vmin, vmax = motif.v_extent()
    pieces: list[list[Pt]] = []
    row = 0
    y = math.floor(miny / row_spacing) * row_spacing - row_spacing
    boundary = poly.boundary
    while y <= maxy + row_spacing:
        # skip rows whose band cannot reach the shape
        if y + vmax * width >= miny and y + vmin * width <= maxy:
            phase = (stagger * length) if (row % 2) else 0.0
            x0 = math.floor((minx - phase) / length) * length + phase - length
            copies = math.ceil((maxx + length - x0) / length)
            pts: list[Pt] = []
            for _k, cell in _cells(motif, copies, False):
                cp = _split_long([(u * length, v * width) for u, v in cell], max_stitch)
                placed = [(x0 + _k * length + u, y + v) for u, v in cp]
                if pts and math.dist(pts[-1], placed[0]) < 1e-9:
                    placed = placed[1:]
                pts.extend(placed)
            pts = [_rot(p, c, s) for p in pts]
            for piece in _clip_polyline(pts, poly, boundary):
                if _plen(piece) >= max(min_stitch * 2, 1e-9):
                    pieces.append(piece)
        y += row_spacing
        row += 1

    rings = _rings(poly)
    eps = max(1e-6, min_stitch * 0.05)
    chains: list[list[Pt]] = []
    travel_total = 0.0
    edged: set[int] = set()

    def edge_here(cur: list[Pt]) -> None:
        """With `edge`, the first time the needle reaches a ring, sew all
        the way round it and carry on from the same point: every edge the
        rows touch is outlined without a trim or a stitch across the fill."""
        if not edge:
            return
        hit = _on_ring(cur[-1], rings, eps)
        if hit is None or hit[0] in edged:
            return
        edged.add(hit[0])
        r = rings[hit[0]]
        s0 = hit[1]
        half = (s0 + r.length / 2) % r.length
        loop = _ring_path(r, s0, half)[0] + _ring_path(r, half, s0)[0][1:]
        cur.extend(_split_long([cur[-1]] + loop[1:], travel_stitch)[1:])

    if pieces:
        todo = list(range(1, len(pieces)))
        cur = list(pieces[0])
        while todo:
            edge_here(cur)
            end = cur[-1]
            end_r = _on_ring(end, rings, eps)
            best = None
            for idx in todo:
                pc = pieces[idx]
                for rev in (False, True):
                    st = pc[-1] if rev else pc[0]
                    cost, path = _travel(end, st, end_r, rings, eps, poly)
                    if best is None or cost < best[0]:
                        best = (cost, idx, rev, path)
            cost, idx, rev, path = best
            todo.remove(idx)
            nxt = pieces[idx][::-1] if rev else pieces[idx]
            if path is not None and cost <= max_travel:
                travel_total += cost
                cur.extend(_split_long(path, travel_stitch)[1:])
                cur.extend(nxt[1:] if math.dist(cur[-1], nxt[0]) < 1e-9 else nxt)
            else:
                chains.append(cur)
                cur = list(nxt)
        edge_here(cur)
        chains.append(cur)
    if edge:
        # rings no row reached (a hole between rows): their own chain each
        for i, r in enumerate(rings):
            if i not in edged:
                chains.append(_split_long(list(r.line.coords), travel_stitch))
    from shapely.geometry import Point as _P
    edge_line = poly.boundary

    def shaped(p: Pt) -> bool:          # a motif point, not a cut or travel on the edge
        return edge_line.distance(_P(p)) > eps

    chains = [drop_short(ch, min_stitch, keep=shaped) for ch in chains]
    chains = [ch for ch in chains if len(ch) >= 2]
    return chains, {"rows": row, "pieces": len(pieces), "chains": len(chains),
                    "travel": travel_total}


def _plen(pts: list[Pt]) -> float:
    return sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))


def _travel(a: Pt, b: Pt, a_ring, rings, eps, poly):
    """Cost and path to get from a to b without crossing open fabric: along
    the edge both lie on, or straight if they are (nearly) the same point.
    (inf, None) when neither works."""
    d = math.dist(a, b)
    if d < 1e-9:
        return 0.0, [a, b]
    if a_ring is not None:
        b_ring = _on_ring(b, rings, eps)
        if b_ring is not None and b_ring[0] == a_ring[0]:
            path, L = _ring_path(rings[a_ring[0]], a_ring[1], b_ring[1])
            return L, [a] + path[1:-1] + [b]
    return math.inf, None
