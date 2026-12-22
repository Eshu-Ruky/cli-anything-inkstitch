"""Lettering SVG output: transforms, satin d strings (straight and curve-fitted), fill d strings.

Import these names through `cli_anything_inkstitch.trace.glyph_columns` (it re-exports them); this module
is loaded by it, at its end."""
from __future__ import annotations
import math
from cli_anything_inkstitch.trace.glyph_columns import (  # noqa: E402  staying names (loaded before this module)
    PlannedColumn,
)


# ---------------------------------------------------------------- SVG output

def make_transform(uu_per_mm: float, cx: float, cy: float, rotate_deg: float = 0.0):
    """mm (y up, centred on 0, 0) → document user units (y down) at (cx, cy).
    rotate_deg is counter-clockwise as seen (a slight upward tilt is +5)."""
    a = math.radians(rotate_deg)
    ca, sa = math.cos(a), math.sin(a)

    def tx(p):
        x, y = p
        xr, yr = x * ca - y * sa, x * sa + y * ca
        return (cx + xr * uu_per_mm, cy - yr * uu_per_mm)
    return tx


def _fmt(pts) -> str:
    return " L ".join(f"{x:.3f},{y:.3f}" for x, y in pts)


def satin_d(column: PlannedColumn, tx) -> str:
    """Two rails, one node per planned pair, no rung subpaths. The engine
    pairs the nodes in order (lib/elements/satin_column.py
    `_synthesize_rungs`, which needs equal node counts)."""
    left = [tx(p) for p in column.left]
    right = [tx(p) for p in column.right]
    assert len(left) == len(right) >= 2
    return f"M {_fmt(left)} M {_fmt(right)}"


def satin_d_curves(column: PlannedColumn, tx, tol: float, skew_tol: float | None = None,
                   max_gap: int = 60) -> str:
    """Like satin_d, but with a few explicit rungs and bezier-refit rails, so
    the column arrives in the editor with a handful of handles instead of one
    node per stitch pair (Bob 11/15: the keep-curves fix, 40b5136, skips
    rung-less satins, so every planner column stayed a node forest).

    Engine contract: lib/elements/satin_column.py ``rungs`` treats every
    subpath that is not a rail as a rung (rails by intersection,
    ``rail_indices``), and between two rungs the satin walks both rail
    sections in proportion. ``_synthesize_rungs`` (what satin_d's two-subpath
    layout gets) makes one rung per node pair, the pair's line scaled 1.1
    about its midpoint. We write a SUBSET of those same lines as explicit
    rungs, chosen greedily: a planner pair is dropped only when walking the
    rails in proportion between the kept rungs on either side puts it within
    ``skew_tol`` (document units, default tol / 2: measured, 0.1 mm let a
    25-degree twisted test column drift 8 degrees) of where the planner put
    it, so the stitch angle the planner chose survives everywhere.
    trace/satinize.py ``simplify_satin_d`` then refits the rails within
    ``tol`` while proving every rung still crosses both rails. Columns too
    short to need it fall back to satin_d unchanged."""
    import math as _m
    from cli_anything_inkstitch.trace.satinize import simplify_satin_d
    left = [tx(p) for p in column.left]
    right = [tx(p) for p in column.right]
    assert len(left) == len(right) >= 2
    n = len(left)
    if n < 5:
        return satin_d(column, tx)
    skew_tol = tol / 2 if skew_tol is None else skew_tol

    def arclen(pts):
        out = [0.0]
        for p, q in zip(pts, pts[1:]):
            out.append(out[-1] + _m.dist(p, q))
        return out
    s0, s1 = arclen(left), arclen(right)

    def fits(i, j):
        """Every pair strictly between i and j reproduced by proportional walking."""
        d0, d1 = s0[j] - s0[i], s1[j] - s1[i]
        if d0 <= 0 or d1 <= 0:
            return False
        for k in range(i + 1, j):
            t0 = (s0[k] - s0[i]) / d0
            t1 = (s1[k] - s1[i]) / d1
            if abs(t0 - t1) * max(d0, d1) > skew_tol:
                return False
        return True

    keep, i = [], 0
    while i < n - 1:
        j = i + 1
        while j + 1 <= n - 1 and j + 1 - i <= max_gap and fits(i, j + 1):
            j += 1
        if j < n - 1:
            keep.append(j)
        i = j

    def rung(k):
        (ax, ay), (bx, by) = left[k], right[k]
        cx, cy = (ax + bx) / 2, (ay + by) / 2
        return [(cx + (ax - cx) * 1.1, cy + (ay - cy) * 1.1),
                (cx + (bx - cx) * 1.1, cy + (by - cy) * 1.1)]

    if not keep:                       # the engine needs a rung; one mid-column pair is exact
        keep = [n // 2]
    d = " ".join([f"M {_fmt(left)}", f"M {_fmt(right)}"] + [f"M {_fmt(rung(k))}" for k in keep])
    new_d, _, _ = simplify_satin_d(d, tolerance=tol, rails_first=True)
    return _rails_read_first(new_d, tol) or satin_d(column, tx)


def _rails_read_first(d: str, margin: float) -> str | None:
    """`d` (two rails, then rungs) made so the engine reads its first two subpaths as the rails, or
    None if it can't be. The engine's reader lib/elements/satin_column.py `rail_indices` counts
    crossings (shapely `intersects`): a rung that misses a rail crosses only one other path, and
    rungs that cross each other (a fan meeting at a rail) cross more than two, and either way it
    falls back to the two longest subpaths, which in a short wide piece are rungs. Measured
    (docs/evidence/P1-26g rung_check.py): 7 of 4,757 census columns were read with a rung for a rail,
    and 105 rungs missed a rail. A rung's end within `margin` of the rail it crosses (it can miss
    the rail as the engine flattens the curve: C059 Bold "r" 8 mm, by 0.0002 mm) is lengthened by
    `margin`; a rung crossing a rung kept before it is dropped."""
    import math as _m
    from shapely.geometry import LineString
    from cli_anything_inkstitch.svg.path import flatten_path
    from cli_anything_inkstitch.svg.units import satin_rail_indices
    from cli_anything_inkstitch.svg.path import split_subpaths
    chunks = split_subpaths(d)
    if len(chunks) < 3:
        return d
    lines = [flatten_path(c) for c in chunks]
    if any(len(pl) < 2 for pl in lines):
        return None
    ra, rb = LineString(lines[0]), LineString(lines[1])

    def reach(p, q):
        """p-q with each end that sits within margin of a rail moved margin further out."""
        L = _m.dist(p, q) or 1e-12
        ux, uy = (q[0] - p[0]) / L, (q[1] - p[1]) / L
        seg = LineString([p, q])
        a = (p[0] + ux * margin, p[1] + uy * margin)
        b = (q[0] - ux * margin, q[1] - uy * margin)
        inner = LineString([a, b])
        if inner.intersects(ra) and inner.intersects(rb):
            return [p, q], False
        if not (seg.buffer(margin).intersects(ra) and seg.buffer(margin).intersects(rb)):
            return [p, q], False
        return [(p[0] - ux * margin, p[1] - uy * margin), (q[0] + ux * margin, q[1] + uy * margin)], True

    rungs, changed = [], False
    for c, pl in zip(chunks[2:], lines[2:]):
        if len(pl) == 2:
            pl, moved = reach(pl[0], pl[-1])
            changed |= moved
        rungs.append((pl, c))

    def read_first(rs):
        return bool(rs) and sorted(satin_rail_indices([lines[0], lines[1]] + [pl for pl, _ in rs])) == [0, 1]
    kept = rungs
    if not read_first(kept):
        # drop the rungs that miss a rail or cross a rung kept before them
        kept = []
        for pl, c in rungs:
            r = LineString(pl)
            if r.intersects(ra) and r.intersects(rb) and \
                    not any(r.intersects(LineString(k)) for k, _ in kept):
                kept.append((pl, c))
        changed = True
        if not read_first(kept):
            return None
    if not changed:
        return d
    return " ".join(chunks[:2] + [f"M {_fmt(pl)}" if len(pl) == 2 else c for pl, c in kept])


def fill_ds(contours, tx) -> list[str]:
    """The letter's outline as fill paths, one per separate piece (an i's
    dot is its own path). The engine's FillStitch.original_shape
    (lib/elements/fill_stitch.py) treats a path's biggest subpath as the
    outer edge and every other subpath as a hole. A dot written in the
    same path as its stem would be cut out as a hole, so each piece gets
    its own path."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union

    polys = [Polygon(c) for c in contours if len(c) >= 3]
    polys = [p if p.is_valid else p.buffer(0) for p in polys]
    polys.sort(key=lambda p: -p.area)
    shape = None
    for p in polys:                      # outer contours add, counters subtract
        if shape is None:
            shape = p
        elif shape.contains(p.representative_point()):
            shape = shape.difference(p)
        else:
            shape = unary_union([shape, p])
    out = []
    for piece in getattr(shape, "geoms", [shape]) if shape is not None else []:
        if piece.is_empty or piece.geom_type != "Polygon":
            continue
        rings = [list(piece.exterior.coords)[:-1]] + [list(r.coords)[:-1] for r in piece.interiors]
        out.append(" ".join(f"M {_fmt([tx(p) for p in r])} Z" for r in rings))
    return out
