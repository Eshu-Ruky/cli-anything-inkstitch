"""Repair the satin pieces the engine's auto_satin cuts wrongly (P1-26g).

auto_satin dices every satin into ~1 mm graph edges and cuts the column wherever its route enters or
leaves (`lib/stitches/auto_satin.py build_graph`, `SatinSegment.to_satin`). The cut itself,
`lib/elements/satin_column.py SatinColumn.split`, fails two ways, both silent (a valid SVG, a
plausible stitch count):

1. **A piece is dropped.** `split` sets a piece to None when either of its rails is shorter than the
   column's `zigzag_spacing` ("prevent error when split points lies at the start or end"), and
   `operations_to_elements_and_trims` skips a None. At a slanted column end the short rail of the
   last 1 mm piece is under 0.4 mm, so the tip of the column is never sewn (Lora "Y" 8 mm: the left
   arm loses 0.6 mm; Caladea "v" 15 mm).
2. **A rung is read as a rail.** A piece left with 0 or 2 rungs gets rungs added by
   `SatinColumn._add_rungs_if_necessary` / `_add_rung`, which scales a rung shorter than 5 px by 3
   so it surely crosses. That long rung can cross an original rung lying near the cut, and the
   engine's reader `SatinColumn.rail_indices` (rails are the subpaths crossing more than two others,
   else the two longest) then takes the long rung for a rail: the piece sews a zigzag between a rail
   and a line sticking out of the letter (C059 Bold "A" 8 mm: 1.1 mm below the baseline; "f" 0.8 mm
   above the hook; Inter Bold "t" 15 mm: 0.9 mm right of the foot).

3. **A short slanted piece is sewn crossed over**: see `_set_direction`.

The repair keeps the engine's route (its order, directions, travel and cut positions) and rewrites
only the pieces that came back wrong, from the source column itself: the same rails cut at the same
places, the source rungs that cross both cut rails (as `_assign_rungs_to_split_rails` keeps them),
and, where the piece needs more rungs to be read unambiguously, rungs that cross the two rails and
nothing else. A dropped piece is sewn by extending the neighbouring piece of the same column over it,
so nothing is added to the route. Each rewritten piece is checked with the engine's rail rule
(svg/units.py `satin_rail_indices`, mirroring `rail_indices`) before it is kept.
"""
from __future__ import annotations
from cli_anything_inkstitch.svg.attrs import engine_bool

import math

_SAT = "{http://inkstitch.org/namespace}satin_column"
_PATH = "{http://www.w3.org/2000/svg}path"


def _chunks(d: str) -> list[str]:
    from cli_anything_inkstitch.svg.path import split_subpaths
    return split_subpaths(d)


def _is_satin(e) -> bool:
    return e.tag == _PATH and engine_bool(e.get(_SAT)) and bool(e.get("d"))


def _line_d(coords) -> str:
    pts = list(coords)
    return "M " + " L ".join(f"{x:.4f},{y:.4f}" for x, y in pts)


class _Source:
    """A satin before routing: its two rails as LineStrings (rail B aligned with rail A's direction)
    and its rungs."""

    def __init__(self, elem):
        from shapely.geometry import LineString
        from cli_anything_inkstitch.svg.path import flatten_path
        from cli_anything_inkstitch.svg.units import satin_rail_indices
        chunks = _chunks(elem.get("d"))
        lines = [flatten_path(c) for c in chunks]
        # _chunks re-anchors relative subpaths (svg/path.py split_subpaths)
        self.ok = len(lines) >= 2 and all(len(pl) >= 2 for pl in lines)
        if not self.ok:
            return
        ri = satin_rail_indices(lines)
        a, b = (LineString(lines[i]) for i in ri)
        if _rails_opposite(elem, a, b):
            b = LineString(list(b.coords)[::-1])
        self.rails = (a, b)
        self.rungs = [LineString(lines[i]) for i in range(len(lines)) if i not in ri and len(lines[i]) >= 2]
        self.elem = elem

    def on_rail(self, line, tol):
        """Which rail (0, 1) `line` lies on, within tol, else None."""
        for k, r in enumerate(self.rails):
            if line.hausdorff_distance(r) < tol or max(r.distance(_pt(p)) for p in line.coords) < tol:
                return k
        return None


def _rails_opposite(elem, a, b) -> bool:
    """Whether the engine runs the two rails against each other, mirroring
    lib/elements/satin_column.py `SatinColumn._get_rails_to_reverse` (param reverse_rails, default
    "automatic": ten points at the same fraction of both rails, summed distance with and without
    the second rail reversed)."""
    choice = elem.get("{http://inkstitch.org/namespace}reverse_rails") or "automatic"
    if choice in ("first", "second"):
        return True
    if choice != "automatic":
        return False
    fwd = rev = 0.0
    for i in range(10):
        t = i / 10
        p0 = a.interpolate(t, normalized=True)
        fwd += p0.distance(b.interpolate(t, normalized=True))
        rev += p0.distance(b.interpolate(1 - t, normalized=True))
    return fwd > rev


def _pt(p):
    from shapely.geometry import Point
    return Point(p)


class _Piece:
    def __init__(self, elem, src, sub, oriented, order):
        self.elem, self.src = elem, src
        self.iv = []        # per rail: [lo, hi] along the (aligned) source rail
        self.forward = []   # per rail: the piece runs along the rail's direction
        for k in (0, 1):
            line = sub[k]
            r = src.rails[k]
            s0, s1 = r.project(_pt(line.coords[0])), r.project(_pt(line.coords[-1]))
            self.iv.append([min(s0, s1), max(s0, s1)])
            self.forward.append(s1 >= s0)
        self.order = order          # which rail (0/1) the piece writes first
        self.broken = not oriented  # the engine reads a non-rail as a rail
        self.changed = self.broken


def _rail_lines(elem):
    """The piece's subpaths as LineStrings and the indices the engine reads as rails."""
    from shapely.geometry import LineString
    from cli_anything_inkstitch.svg.path import flatten_path
    from cli_anything_inkstitch.svg.units import satin_rail_indices
    chunks = _chunks(elem.get("d"))
    if any(c.lstrip()[0] == "m" for c in chunks):
        return None, None
    lines = [flatten_path(c) for c in chunks]
    if len(lines) < 2 or any(len(pl) < 2 for pl in lines):
        return None, None
    return [LineString(pl) for pl in lines], satin_rail_indices(lines)


def _match(elem, sources, tol):
    """(source, {rail: LineString}, engine_reads_right, order) for an output satin, or None."""
    lines, ri = _rail_lines(elem)
    if lines is None:
        return None
    best = None
    for src in sources:
        hits = {}
        for i, ln in enumerate(lines):
            k = src.on_rail(ln, tol)
            if k is not None and (k not in hits or ln.length > lines[hits[k]].length):
                hits[k] = i
        if len(hits) == 2:
            tot = lines[hits[0]].length + lines[hits[1]].length
            if best is None or tot > best[0]:
                best = (tot, src, hits)
    if best is None:
        return None
    _, src, hits = best
    right = sorted(ri) == sorted(hits.values())
    order = 0 if hits[0] < hits[1] else 1
    return src, {k: lines[i] for k, i in hits.items()}, right, order


def _substring(line, lo, hi, forward):
    from shapely.ops import substring
    s = substring(line, lo, hi)
    coords = list(s.coords) if s.geom_type == "LineString" else [s.coords[0], s.coords[0]]
    if len(coords) < 2:
        coords = [coords[0], coords[0]]
    return coords if forward else coords[::-1]


def _extended(p, q, by):
    """Segment p-q lengthened by `by` past each end."""
    L = math.dist(p, q) or 1e-9
    ux, uy = (q[0] - p[0]) / L, (q[1] - p[1]) / L
    return [(p[0] - ux * by, p[1] - uy * by), (q[0] + ux * by, q[1] + uy * by)]


def _build(piece, tol, dedupe=False):
    """New d for a piece from its source: rails cut at its intervals, the source rungs crossing both,
    and own rungs where the engine would otherwise guess. None if the engine would misread it."""
    from shapely.geometry import LineString
    src = piece.src
    rails = [_substring(src.rails[k], *piece.iv[k], piece.forward[k]) for k in (0, 1)]
    ra, rb = LineString(rails[0]), LineString(rails[1])
    if ra.length < 1e-6 or rb.length < 1e-6:
        return None
    # SatinColumn._assign_rungs_to_split_rails: a rung goes with the piece whose two rails it crosses.
    # Each is lengthened by tol past both ends: a rung that only just reaches a curved rail in our
    # flattening can miss it in the engine's (C059 Bold "r" 8 mm, by 0.0002 mm), and a rung that
    # misses a rail is read as a rail
    rungs = [_extended(r.coords[0], r.coords[-1], tol) for r in src.rungs
             if LineString(_extended(r.coords[0], r.coords[-1], tol)).intersects(ra)
             and LineString(_extended(r.coords[0], r.coords[-1], tol)).intersects(rb)]
    if not dedupe:
        d = _assemble(piece, rails, ra, rb, rungs, tol)
        if d is not None:
            return d
    # rungs that cross each other (a fan's rungs meeting at a rail) count as more than two
    # crossings each, so the engine's rule can take them for rails: keep one of each crossing set
    kept = []
    for r in rungs:
        if not any(LineString(r).intersects(LineString(k)) for k in kept):
            kept.append(r)
    return _assemble(piece, rails, ra, rb, kept, tol)


def _assemble(piece, rails, ra, rb, rungs, tol):
    from shapely.geometry import LineString
    from cli_anything_inkstitch.svg.units import satin_rail_indices
    rungs = list(rungs)
    need = {0: 3, 2: 1}.get(len(rungs), 0)   # _add_rungs_if_necessary: 2 or 4 paths are ambiguous
    if need:
        # align the two cut rails by direction for pairing
        pa = list(ra.coords) if piece.forward[0] else list(ra.coords)[::-1]
        pb = list(rb.coords) if piece.forward[1] else list(rb.coords)[::-1]
        la, lb = LineString(pa), LineString(pb)
        cands = [0.5, 0.25, 0.75, 0.375, 0.625, 0.15, 0.85, 0.1, 0.9]
        added = []
        for t in cands:
            if len(added) == need:
                break
            p, q = la.interpolate(t, normalized=True), lb.interpolate(t, normalized=True)
            seg = LineString(_extended((p.x, p.y), (q.x, q.y), tol))
            if any(seg.intersects(LineString(r)) for r in rungs + added):
                continue
            if not (seg.intersects(ra) and seg.intersects(rb)):
                continue
            added.append(list(seg.coords))
        if len(added) < need:
            return None
        rungs += added
    paths = [rails[piece.order], rails[1 - piece.order]] + rungs
    ri = satin_rail_indices(paths)
    if sorted(ri) != [0, 1]:
        return None
    return " ".join(_line_d(p) for p in paths)


def repair_routed_satins(before_tree, after_tree, tol_uu: float) -> dict:
    """Rewrite auto_satin's broken pieces in `after_tree` in place (see module doc).

    `before_tree` is the document the engine was given; both trees must have transforms baked
    (svg/units.py bake_transforms). `tol_uu` is how far a piece's rail may sit from its source rail
    (user units). Returns {"rebuilt": [ids], "extended": [ids], "unrepaired": [ids]}."""
    try:
        import shapely  # noqa: F401
    except ImportError:
        return {"skipped": "shapely not installed (the satin extra)"}
    before_ids = {e.get("id") for e in before_tree.getroot().iter() if isinstance(e.tag, str)}
    sources = [s for s in (_Source(e) for e in before_tree.getroot().iter()
                           if isinstance(e.tag, str) and _is_satin(e)) if s.ok]
    outs = [e for e in after_tree.getroot().iter()
            if isinstance(e.tag, str) and _is_satin(e) and e.get("id") not in before_ids]
    pieces = []
    for order, e in enumerate(outs):
        m = _match(e, sources, tol_uu)
        if m is None:
            continue
        src, sub, right, first = m
        pieces.append(_Piece(e, src, sub, right, first))
    # a dropped piece: part of a source's rails no output piece covers. Close every gap by stretching
    # the piece before it (or, at the column's start, the first piece) over it.
    for src in sources:
        mine = [p for p in pieces if p.src is src]
        if not mine:
            continue
        for k in (0, 1):
            L = src.rails[k].length
            mine.sort(key=lambda p: p.iv[k][0])
            if mine[0].iv[k][0] > tol_uu:
                mine[0].iv[k][0] = 0.0; mine[0].changed = True
            for p, nxt in zip(mine, mine[1:]):
                if nxt.iv[k][0] - p.iv[k][1] > tol_uu:
                    p.iv[k][1] = nxt.iv[k][0]; p.changed = True
            if L - mine[-1].iv[k][1] > tol_uu:
                mine[-1].iv[k][1] = L; mine[-1].changed = True
    out = {"rebuilt": [], "extended": [], "unrepaired": []}
    for p in pieces:
        if not p.changed:
            continue
        d = _build(p, tol_uu)
        if d is None:
            out["unrepaired"].append(p.elem.get("id"))
            continue
        p.elem.set("d", d)
        out["rebuilt" if p.broken else "extended"].append(p.elem.get("id"))
    for p in pieces:
        if p.elem.get("id") not in out["unrepaired"] and _set_direction(p):
            out.setdefault("turned", []).append(p.elem.get("id"))
    return out


def _set_direction(piece) -> bool:
    """Say which way the piece's rails run where the engine would guess wrong.

    Fault 3: a cut can leave a slanted piece wider than it is long (the foot of a V, 9 x 3 mm). The
    engine's "automatic" test (`_get_rails_to_reverse`) is a near tie there, and samples the rails'
    first points but not their last, so it can turn one rail round: every stitch of the piece then
    crosses in the middle and its outer edge stays bare. The source column says which way is right."""
    lines, ri = _rail_lines(piece.elem)
    if lines is None or len(ri) != 2:
        return False
    a, b = (lines[i] for i in ri)
    opposite = piece.forward[0] != piece.forward[1]
    if _rails_opposite(piece.elem, a, b) == opposite:
        return False
    piece.elem.set("{http://inkstitch.org/namespace}reverse_rails", "second" if opposite else "none")
    return True
