"""Multi-hoop splitting with alignment marks (P7-8).

A design larger than the machine's sewing field is sewn in several hoopings.
This module plans the hoop positions ("frames") over the design, cuts the
objects that no single frame can hold, writes one SVG per hooping and adds
registration marks the operator uses to line each new hooping up with the
stitching of the one before.

Ink/Stitch has no multi-hoop feature of its own, so the plan is ours; every
part of it that the engine reads is written the way the engine reads it:

* **Machine-file origin.** ``lib/output.py get_origin``: a single global
  ``origin`` command wins, else the centre of the stitch plan's bounding
  box. Each hooping's SVG carries exactly one origin command at its frame's
  centre (``global_command`` exits with an error on two), so the needle's
  home position in every file is the hoop centre, and moving the fabric by
  the frame-centre offsets lines the files up. The command is a standalone
  ``<use xlink:href="#inkstitch_origin">`` (``lib/commands.py
  _standalone_commands`` / ``StandaloneCommand.point``: the use's x/y through
  its transforms, viewBox included), written at the root so its x/y are root
  user units.
* **Cutting.** Fills and running stitch are cut with ``svg/knife.py`` (exact
  bezier subdivision, pieces written the way ``FillStitch.original_shape``
  reads a fill); satins with the engine's own ``cut_satin`` extension via
  ``artifact/design_model.py _knife_satins`` (CLAUDE.md: prefer the engine's
  tool). ``cut_satin`` only cuts where a line meets a rail in exactly one
  point (``lib/extensions/cut_satin.py _get_cut_points``), so a seam that
  crosses a satin twice (a ring) is handed over as one segment per crossing.
* **Alignment marks** are plain running-stitch strokes: a stroked path with
  no fill is a ``Stroke`` (``lib/elements/utils/nodes.py node_to_elements``)
  and ``running_stitch_length_mm`` is read by ``lib/elements/stroke.py
  Stroke.running_stitch_length``. Each mark is its own thread colour, so the
  machine stops for a colour change before and after it.

Pieces of a cut object overlap by ``seam_overlap_mm`` across the seam (each
side is cut on a line shifted that far into the other frame), so a small
rehooping error shows as a slightly thicker seam, not as bare fabric.

Tatami fills get more (P7-9c). Their rows end on the seam, and rows that
end on one straight line show any rehooping shift as a straight gap or
ridge. So a fill whose rows cross the seam is cut on a *staggered* line
(``staggered_seam``: bands along the seam, each offset across it by a
golden-ratio sequence, joined by steps that run along the rows so no row is
cut into slivers) and its pieces overlap by ``fill_seam_overlap_mm``
(default 2): tatami rows also pull in at their ends, so a 1 mm overlap is
mostly used up before the fabric moves. A fill whose rows run along the
seam (crossing it at under 30 degrees) is staggered too, but in long bands
(``parallel_band_mm``, 10) with steps straight across: every step cuts the
rows near the seam, and each tab it makes is a section the engine reaches
by travel, so short bands there (2 mm) buried 50% more travel in a hooping
while 10 mm bands cost +0.6% stitches.
"""

from __future__ import annotations

import copy
import itertools
import math
from dataclasses import dataclass, field
from types import SimpleNamespace

from lxml import etree

from cli_anything_inkstitch.svg.attrs import SVG_NS, XLINK_NS

from cli_anything_inkstitch.svg.attrs import INKSTITCH_NS  # noqa: E402,F401  one namespace constant
INKSCAPE_LABEL = "{http://www.inkscape.org/namespaces/inkscape}label"
XLINK_HREF = f"{{{XLINK_NS}}}href"

MARK_ID_PREFIX = "hoop_align_"
ORIGIN_ID_PREFIX = "hoop_origin_"
FIT_TOL_MM = 0.5        # see split(): bezier refit of engine-cut satin pieces
# rows that cross a seam at less than this run along it: no stagger
STAGGER_MIN_CROSS_DEG = 30.0
_GOLDEN = (math.sqrt(5) - 1) / 2


@dataclass
class Frame:
    index: int           # 1-based, sewing order
    row: int
    col: int
    x0: float            # root user units
    y0: float
    x1: float
    y1: float
    ids: list[str] = field(default_factory=list)

    @property
    def center(self) -> tuple[float, float]:
        return ((self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2)

    def contains(self, bb, tol: float = 1e-6) -> bool:
        return (bb[0] >= self.x0 - tol and bb[1] >= self.y0 - tol
                and bb[2] <= self.x1 + tol and bb[3] <= self.y1 + tol)


# -- frame layout ----------------------------------------------------------------

def axis_tiles(lo: float, hi: float, size: float, min_overlap: float) -> list[tuple[float, float]]:
    """Fewest intervals of length ``size`` covering [lo, hi], neighbours
    overlapping by at least ``min_overlap``, spread evenly (so every overlap
    is the same, and larger than asked when there is room)."""
    length = hi - lo
    # a design exactly as wide as the field fits it (flattening noise would
    # otherwise ask for two near-identical hoopings)
    if length <= size * (1 + 1e-6):
        c = (lo + hi) / 2
        return [(c - size / 2, c + size / 2)]
    if size <= min_overlap:
        raise ValueError("the hoop overlap must be smaller than the sewing field")
    n = math.ceil((length - min_overlap) / (size - min_overlap) - 1e-9)
    n = max(n, 2)
    step = (length - size) / (n - 1)
    return [(lo + k * step, lo + k * step + size) for k in range(n)]


def layout_frames(bbox, field_w: float, field_h: float, min_overlap: float) -> list[Frame]:
    """Frames in sewing order: rows top to bottom, each row left to right."""
    return frames_from_tiles(axis_tiles(bbox[0], bbox[2], field_w, min_overlap),
                             axis_tiles(bbox[1], bbox[3], field_h, min_overlap))


def frames_from_tiles(cols, rows) -> list[Frame]:
    frames = []
    for r, (y0, y1) in enumerate(rows):
        for c, (x0, x1) in enumerate(cols):
            frames.append(Frame(len(frames) + 1, r, c, x0, y0, x1, y1))
    return frames


def even_offsets(total: float, size: float, count: int) -> list[float]:
    """Centres of ``count`` positions of a field ``size`` long in a hoop
    ``total`` long, from the hoop's centre: the first and last reach its two
    ends, the others are spread evenly between them."""
    if count < 2 or total <= size:
        return [0.0]
    half = (total - size) / 2
    return [-half + 2 * half * k / (count - 1) for k in range(count)]


def pick_positions(offsets, size: float, length: float, min_overlap: float) -> list[int]:
    """The fewest positions (indexes into the rising ``offsets``) that reach
    all of a design ``length`` long, centred in the hoop, with neighbours
    overlapping by ``min_overlap``. Empty when even all of them do not."""
    tol = 1e-6 * max(size, 1.0)
    for n in range(1, len(offsets) + 1):
        good = [c for c in itertools.combinations(range(len(offsets)), n)
                if offsets[c[0]] - size / 2 <= -length / 2 + tol
                and offsets[c[-1]] + size / 2 >= length / 2 - tol
                and all(size - (offsets[b] - offsets[a]) >= min_overlap - tol
                        for a, b in itertools.pairwise(c))]
        if good:
            # the most overlap leaves the seam the most room to dodge objects
            return list(min(good, key=lambda c: (offsets[c[-1]] - offsets[c[0]],
                                                 abs(offsets[c[-1]] + offsets[c[0]]))))
    return []


def choose_seams(tiles, extents, keep_clear: float, samples: int = 81) -> list[float]:
    """One seam per pair of neighbouring tiles, inside their overlap.

    ``extents`` are the objects' (lo, hi) along this axis. The seam goes
    where it crosses the fewest objects (every crossing is a cut), keeping
    ``keep_clear`` from the overlap's edges so overlapping seam pieces stay
    inside both frames; ties go to the middle of the overlap.
    """
    seams = []
    for (_a0, a1), (b0, _b1) in itertools.pairwise(tiles):
        lo, hi = b0 + keep_clear, a1 - keep_clear
        if hi < lo:
            lo = hi = (b0 + a1) / 2
        mid = (lo + hi) / 2
        best = None
        for k in range(samples):
            s = lo + (hi - lo) * k / (samples - 1) if samples > 1 else mid
            crossed = sum(1 for e0, e1 in extents if e0 < s < e1)
            key = (crossed, abs(s - mid))
            if best is None or key < best[0]:
                best = (key, s)
        seams.append(best[1])
    return seams


# -- geometry of design elements ---------------------------------------------------

def _flat_root_points(elem, per_curve: int = 16) -> list[list[tuple[float, float]]]:
    """Each subpath of a <path>, flattened ON the curve, in root user units
    (bezier control points overstate a curve's extent)."""
    from cli_anything_inkstitch.svg.path import split_subpaths
    from cli_anything_inkstitch.svg.path import flatten_path
    from cli_anything_inkstitch.svg.geometry import (
        IDENTITY,
        apply_matrix,
        ctm_for,
        transform_d,
    )
    m = ctm_for(elem)
    out = []
    # absolute M/L/C/Z first: flatten_path takes an arc to its endpoint only,
    # which made a circle drawn with two arcs a flat line
    for sub in split_subpaths(transform_d(elem.get("d") or "", IDENTITY)):
        pts = flatten_path(sub, per_curve)
        if pts:
            out.append([apply_matrix(m, x, y) for x, y in pts])
    return out


def root_bbox(elem):
    if etree.QName(elem.tag).localname == "path":
        subs = _flat_root_points(elem)
        pts = [p for s in subs for p in s]
        if pts:
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            return (min(xs), min(ys), max(xs), max(ys))
    from cli_anything_inkstitch.svg.geometry import element_bbox_in_root
    bb, _meta = element_bbox_in_root(elem)
    return bb


def element_kind(elem) -> str:
    from cli_anything_inkstitch.svg.elements import engine_kind as _kind_of
    from cli_anything_inkstitch.svg.elements import classify
    return _kind_of(elem, classify(elem))


def design_elements(tree) -> list:
    from cli_anything_inkstitch.svg.elements import design_elements as _design_elements
    return [e for e in _design_elements(tree)
            if not (e.get("id") or "").startswith((MARK_ID_PREFIX, ORIGIN_ID_PREFIX))]


def coverage_shape(elem, mm_per_uu: float):
    """Where an element puts thread, roughly, as a shapely geometry in root
    units: used only to keep alignment marks off the stitching."""
    from shapely.geometry import LineString, Polygon
    from shapely.ops import unary_union
    subs = [s for s in _flat_root_points(elem, 8) if len(s) >= 2]
    if not subs:
        return None
    kind = element_kind(elem)
    pad = 0.5 / mm_per_uu
    if kind == "fill":
        polys = [Polygon(s).buffer(0) for s in subs if len(s) >= 3]
        return unary_union(polys).buffer(pad) if polys else None
    if kind == "satin" and len(subs) >= 2:
        from cli_anything_inkstitch.svg.units import satin_rail_indices
        a, b = (subs[i] for i in satin_rail_indices(subs))
        band = Polygon(a + list(reversed(b))).buffer(0)
        return unary_union([band] + [LineString(s) for s in subs]).buffer(pad)
    return unary_union([LineString(s) for s in subs]).buffer(pad)


# -- staggered fill seams (P7-9c) ---------------------------------------------------

def tatami_row_angle(elem) -> float | None:
    """Direction of a tatami fill's rows in root user units, degrees in
    [0, 180); None for any other fill method (no straight rows to stagger).

    The engine reads ``inkstitch:angle`` in degrees (``lib/elements/
    fill_stitch.py FillStitch.angle``) and lays rows along
    ``InkstitchPoint(-1, 0).rotate(-angle)`` (``lib/stitches/fill.py
    intersect_region_with_grating``) over the element's shape, which is
    already transformed into document space (the element's own rotation does
    not turn its rows): direction (cos a, -sin a). Root user units differ
    from the engine's px by the viewBox scale only, which keeps angles
    (a non-uniform viewBox scale would not; px-unit documents have none).
    The fill method is ``inkstitch:fill_method``; the default and its
    pre-rename alias are mined (``schema/probe.py fill_method_aliases``).
    """
    from cli_anything_inkstitch.schema.probe import fill_method_aliases
    method = elem.get(f"{{{INKSTITCH_NS}}}fill_method")
    if method and method not in fill_method_aliases():
        return None
    try:
        a = math.radians(float(elem.get(f"{{{INKSTITCH_NS}}}angle") or 0))
    except ValueError:
        a = 0.0
    dx, dy = math.cos(a), -math.sin(a)
    return math.degrees(math.atan2(dy, dx)) % 180.0


def crossing_angle(row_deg: float, axis: int) -> float:
    """Angle (0..90) between rows and a seam line: axis 0 = a vertical seam
    (x = const), axis 1 = a horizontal one."""
    seam_deg = 90.0 if axis == 0 else 0.0
    d = abs(row_deg - seam_deg) % 180.0
    return min(d, 180.0 - d)


def staggered_seam(axis: int, at: float, lo: float, hi: float, row_deg: float,
                   amplitude: float, band: float, steps_across: bool = False):
    """The seam ``coord[axis] == at`` from ``lo`` to ``hi`` along it, as a
    polyline that moves across the seam by up to ``amplitude``/2 either way.

    It runs in bands ``band`` long; band k sits ``amplitude * (frac(k*g) -
    1/2)`` across the seam (g the golden ratio: neighbouring bands always
    differ by at least ~0.24 amplitude, and no pattern repeats to read as a
    texture). Bands are joined by steps along the row direction, so a row
    meets the seam once, as with a straight cut, instead of being cut into
    slivers. Returns None when the polyline would not be simple (a step so
    long along the rows that it runs back over an earlier band): the caller
    then cuts straight.

    ``steps_across``: rows that run along the seam cannot be stepped along
    (a step along them never leaves the band). Steps go straight across the
    seam instead, which cuts the rows near the seam at each step; the bands
    are then long (see split(): ``parallel_band_mm``) so there are few such
    tabs to sew.
    """
    from shapely.geometry import LineString
    t = math.radians(row_deg)
    # row direction in (across, along) components
    rx, ry = math.cos(t), math.sin(t)
    r_across, r_along = (rx, ry) if axis == 0 else (ry, rx)
    if steps_across:
        r_across, r_along = 1.0, 0.0
    if abs(r_across) < 1e-6:
        return None
    n = max(1, math.ceil((hi - lo) / band))
    offs = [amplitude * (((k * _GOLDEN) % 1.0) - 0.5) for k in range(n)]
    pts = []          # (across, along)
    a = lo
    for k in range(n):
        c = at + offs[k]
        if k == 0:
            pts.append((c, a))
        a_end = lo + (k + 1) * band if k < n - 1 else hi
        a = max(a_end, a + band * 0.25)
        pts.append((c, a))
        if k < n - 1:
            dc = offs[k + 1] - offs[k]
            a += dc * r_along / r_across
            pts.append((at + offs[k + 1], a))
    if pts[-1][1] < hi:
        pts.append((pts[-1][0], hi))
    if not LineString(pts).is_simple:
        return None
    return [(c, al) if axis == 0 else (al, c) for c, al in pts]


def _side_polygon(line, axis: int, side: int, far: float):
    """The half-plane on ``side`` (-1: lower coord) of a seam polyline that
    runs end to end along the seam axis, as a polygon reaching ``far``."""
    from shapely.geometry import Polygon
    first, last = line[0], line[-1]
    if axis == 0:
        x = -far if side < 0 else far
        ring = list(line) + [(x, last[1]), (x, first[1])]
    else:
        y = -far if side < 0 else far
        ring = list(line) + [(last[0], y), (first[0], y)]
    return Polygon(ring).buffer(0)


def _piece_side(points, line, axis: int, at: float, far: float) -> int:
    """Which side of the seam polyline a cut piece lies on, by a point
    inside it (a staggered cut leaves pieces whose far vertex is on the
    wrong side of the straight line)."""
    from shapely.geometry import Polygon
    if len(line) == 2 or len(points) < 3:
        return _side_of(points, axis, at)
    piece = Polygon(points).buffer(0)
    if piece.is_empty:
        return _side_of(points, axis, at)
    probe = piece.representative_point()
    return -1 if _side_polygon(line, axis, -1, far).contains(probe) else 1


# -- cutting -----------------------------------------------------------------------

def _side_of(points, axis: int, at: float) -> int:
    """-1 / +1: which side of the line ``coord[axis] == at`` a piece lies on
    (the vertex farthest from the line decides; pieces never straddle it)."""
    far = max((p[axis] - at for p in points), key=abs, default=0.0)
    return -1 if far < 0 else 1


def _seam_line(axis: int, at: float, bb, pad: float):
    if axis == 0:
        return [(at, bb[1] - pad), (at, bb[3] + pad)]
    return [(bb[0] - pad, at), (bb[2] + pad, at)]


def _satin_cut_polyline(elem, line, axis: int):
    """The seam as a polyline whose segments each cross each rail at most
    once: cut_satin skips a line that meets a rail twice
    (lib/extensions/cut_satin.py _get_cut_points: geom_type == "Point")."""
    from shapely.geometry import LineString
    subs = _flat_root_points(elem, 32)[:2]
    seam = LineString(line)
    hits = []          # positions along the seam, per rail
    for rail_no, rail in enumerate(subs):
        if len(rail) < 2:
            continue
        inter = LineString(rail).intersection(seam)
        geoms = getattr(inter, "geoms", [inter])
        for g in geoms:
            if g.geom_type == "Point":
                hits.append((seam.project(g), rail_no))
    hits.sort()
    if len(hits) <= 2:
        return line
    cuts = []
    for k in range(2, len(hits), 2):
        cuts.append((hits[k - 1][0] + hits[k][0]) / 2)
    pts = [line[0]] + [tuple(seam.interpolate(c).coords[0]) for c in cuts] + [line[1]]
    return pts


def _cut_once(tree, elem, axis: int, at: float, session, bb, stagger=None):
    """Pieces of ``elem`` (detached nodes) cut on the line coord[axis]==at,
    each with its side. None when the element cannot be cut.

    ``stagger`` = (amplitude, band, row_deg, steps_across): a fill is cut on
    ``staggered_seam`` instead of the straight line."""
    from cli_anything_inkstitch.artifact.design_model import _invert, _knife_satins
    from cli_anything_inkstitch.svg.geometry import apply_matrix, ctm_for
    from cli_anything_inkstitch.svg.knife import knife_fill, knife_run
    if etree.QName(elem.tag).localname != "path":
        return None
    kind = element_kind(elem)
    pad = max(bb[2] - bb[0], bb[3] - bb[1]) * 0.05 + 1.0
    line = _seam_line(axis, at, bb, pad=pad)
    if kind == "fill" and stagger is not None:
        lo, hi = (bb[1] - pad, bb[3] + pad) if axis == 0 else (bb[0] - pad, bb[2] + pad)
        line = staggered_seam(axis, at, lo, hi, stagger[2], stagger[0], stagger[1],
                              steps_across=stagger[3]) or line
    far = 10 * (max(abs(v) for v in bb) + pad)
    if kind in ("fill", "run"):
        m = ctm_for(elem)
        local = [apply_matrix(_invert(m), x, y) for x, y in line]
        pieces = (knife_fill if kind == "fill" else knife_run)(elem.get("d") or "", local)
        if not pieces:
            return []
        out = []
        for d in pieces:
            node = copy.deepcopy(elem)
            node.tail = None
            node.set("d", d)
            elem.addprevious(node)           # in place, so ctm_for sees the parent
            subs = _flat_root_points(node)
            side = (_piece_side(subs[0], line, axis, at, far) if subs and kind == "fill"
                    else _side_of([p for s in subs for p in s], axis, at))
            node.getparent().remove(node)
            out.append((node, side))
        return out
    if kind == "satin":
        poly = _satin_cut_polyline(elem, line, axis)
        plans = _knife_satins(SimpleNamespace(session=session), tree, [elem], poly)
        if not plans:
            return []
        out = []
        for node in plans[0][1]:
            elem.addprevious(node)
            side = _side_of([p for s in _flat_root_points(node)[:2] for p in s], axis, at)
            node.getparent().remove(node)
            out.append((node, side))
        return out
    return None


def cut_across_seam(tree, elem, axis: int, seam: float, overlap: float, session,
                    stagger=None):
    """Replace ``elem`` in the tree by its pieces on each side of the seam.

    Side -1 keeps what lies before ``seam + overlap/2``, side +1 what lies
    after ``seam - overlap/2``: the two sides overlap by ``overlap`` across
    the seam. Returns the new nodes (inserted where elem was, ids fresh,
    labels suffixed) or None when the element cannot be cut. ``stagger``
    as ``_cut_once``.
    """
    from cli_anything_inkstitch.svg import commands as vc
    bb = root_bbox(elem)
    kept = []
    for side, at in ((-1, seam + overlap / 2), (1, seam - overlap / 2)):
        pieces = _cut_once(tree, elem, axis, at, session, bb, stagger)
        if pieces is None:
            return None
        if not pieces:
            # the shifted line misses the element: it lies wholly on one side
            hi = bb[2] if axis == 0 else bb[3]
            whole = -1 if hi <= at else 1
            if whole == side:
                node = copy.deepcopy(elem)
                node.tail = None
                kept.append(node)
            continue
        kept.extend(n for n, s in pieces if s == side)
    if not kept:
        return None
    for cmd in vc.find_commands(tree, elem):
        vc.detach_command(tree, cmd["use_id"])
    label = elem.get(INKSCAPE_LABEL) or elem.get("id")
    base = elem.get("id")
    parent = elem.getparent()
    index = list(parent).index(elem)
    tail = elem.tail
    parent.remove(elem)
    taken = {e.get("id") for e in tree.getroot().iter() if isinstance(e.tag, str) and e.get("id")}
    for k, node in enumerate(kept):
        n = k + 1
        while f"{base}_s{n}" in taken:
            n += 1
        node.set("id", f"{base}_s{n}")
        taken.add(node.get("id"))
        node.set(INKSCAPE_LABEL, f"{label} (hoop piece {k + 1})")
        node.tail = tail
        parent.insert(index + k, node)
    return kept


# -- alignment marks and origin ----------------------------------------------------

def mark_path_d(x: float, y: float, half: float) -> str:
    """A cross traced in one pass (no jump inside the mark): left arm to the
    right end, back to the centre, then top to bottom. The centre is a
    vertex, so a needle drop lands exactly there."""
    return (f"M {x - half:.4f},{y:.4f} L {x + half:.4f},{y:.4f} L {x:.4f},{y:.4f} "
            f"L {x:.4f},{y - half:.4f} L {x:.4f},{y + half:.4f}")


def mark_node(mark: dict, color: str, mm_per_uu: float):
    node = etree.Element(f"{{{SVG_NS}}}path")
    node.set("id", mark["id"])
    node.set(INKSCAPE_LABEL, f"alignment mark {mark['pair'][0]}-{mark['pair'][1]}")
    node.set("d", mark_path_d(mark["x"], mark["y"], mark["half"]))
    node.set("style", f"fill:none;stroke:{color};stroke-width:{0.3 / mm_per_uu:.4f}")
    # Stroke.running_stitch_length (lib/elements/stroke.py): mm, default 2.5;
    # 1.5 puts at least two stitches on each arm of a 6 mm cross
    node.set(f"{{{INKSTITCH_NS}}}running_stitch_length_mm", "1.5")
    return node


def place_marks(frames: list[Frame], obstacles, *, mark_mm: float, mm_per_uu: float,
                inset_mm: float = 1.0) -> list[dict]:
    """Two marks in the overlap of every pair of neighbouring frames.

    The marks spread along the seam (two marks show a rotation of the new
    hooping as well as a shift), as far apart as the overlap allows, on
    fabric the design leaves bare when there is any: each mark takes the
    clear spot nearest its end of the overlap, nearest the seam's centre
    line on a tie. Without a clear spot it goes to the end of the overlap
    and says so (``clear_of_stitching`` false).
    """
    from shapely.geometry import box
    half = mark_mm / 2 / mm_per_uu
    inset = inset_mm / mm_per_uu
    step = 1.0 / mm_per_uu
    marks = []
    by_rc = {(f.row, f.col): f for f in frames}
    for f in frames:
        for g in (by_rc.get((f.row, f.col + 1)), by_rc.get((f.row + 1, f.col))):
            if g is None:
                continue
            ox0, oy0 = max(f.x0, g.x0) + inset + half, max(f.y0, g.y0) + inset + half
            ox1, oy1 = min(f.x1, g.x1) - inset - half, min(f.y1, g.y1) - inset - half
            if ox1 < ox0 or oy1 < oy0:
                continue
            # side-by-side frames share a vertical seam: marks spread along y
            along = 1 if g.row == f.row else 0
            lo, hi = (oy0, oy1) if along == 1 else (ox0, ox1)
            across_lo, across_hi = (ox0, ox1) if along == 1 else (oy0, oy1)
            mid = (across_lo + across_hi) / 2
            n_a = max(1, int((hi - lo) / step))
            n_c = max(1, int((across_hi - across_lo) / step))
            clear = []
            for i in range(n_a + 1):
                a = lo + (hi - lo) * i / n_a
                for j in range(n_c + 1):
                    c = across_lo + (across_hi - across_lo) * j / n_c
                    x, y = (c, a) if along == 1 else (a, c)
                    if obstacles is None or not obstacles.intersects(
                            box(x - half, y - half, x + half, y + half)):
                        clear.append((a, c))
            picks = []
            if clear:
                first = min(clear, key=lambda p: (round(p[0] - lo, 6), abs(p[1] - mid)))
                last = min(clear, key=lambda p: (round(hi - p[0], 6), abs(p[1] - mid)))
                # two marks need some distance between them to show a rotation
                if abs(last[0] - first[0]) >= (hi - lo) / 3:
                    picks = [(first, True), (last, True)]
            if not picks:
                picks = [((lo, mid), False), ((hi, mid), False)]
            for k, ((a, c), ok) in enumerate(picks):
                x, y = (c, a) if along == 1 else (a, c)
                marks.append({"id": f"{MARK_ID_PREFIX}{f.index}_{g.index}_{k + 1}",
                              "pair": (f.index, g.index), "x": x, "y": y, "half": half,
                              "clear_of_stitching": ok})
    return marks


def set_origin(tree, frame: Frame) -> None:
    """Exactly one global origin command, at the frame centre
    (lib/output.py get_origin -> lib/commands.py global_command)."""
    from cli_anything_inkstitch.svg.commands import ensure_symbol
    root = tree.getroot()
    for use in list(root.iter(f"{{{SVG_NS}}}use")):
        href = use.get(XLINK_HREF) or use.get("href") or ""
        if href.startswith("#inkstitch_origin"):
            use.getparent().remove(use)
    ensure_symbol(tree, "origin")
    x, y = frame.center
    use = etree.SubElement(root, f"{{{SVG_NS}}}use")
    use.set("id", f"{ORIGIN_ID_PREFIX}{frame.index}")
    use.set(XLINK_HREF, "#inkstitch_origin")
    use.set("x", f"{x:.4f}")
    use.set("y", f"{y:.4f}")
    use.set(INKSCAPE_LABEL, f"hoop {frame.index} centre")


def _drop_dangling_commands(tree) -> None:
    """Remove command connectors (and their groups) whose element is gone:
    lib/commands.py find_commands looks commands up by the element's id."""
    from cli_anything_inkstitch.svg.commands import CONNECTION_END, CONNECTION_START
    root = tree.getroot()
    ids = {e.get("id") for e in root.iter() if isinstance(e.tag, str) and e.get("id")}
    for conn in list(root.iter()):
        if not isinstance(conn.tag, str):
            continue
        ends = [conn.get(CONNECTION_START), conn.get(CONNECTION_END)]
        if not any(ends):
            continue
        if all(e and e.lstrip("#") in ids for e in ends):
            continue
        group = conn.getparent()
        if group is not None and (group.get("id") or "").startswith("command_group"):
            if group.getparent() is not None:
                group.getparent().remove(group)
        else:
            for e in ends:
                n = root.find(f".//*[@id='{(e or '').lstrip('#')}']")
                if n is not None and etree.QName(n.tag).localname == "use":
                    n.getparent().remove(n)
            if conn.getparent() is not None:
                conn.getparent().remove(conn)


def hoop_tree(work, frame: Frame, marks: list[dict], *, mark_color: str, mm_per_uu: float):
    """One hooping's SVG: the frame's elements only, the marks it shares with
    earlier frames first, those it shares with later frames last, and the
    origin at the frame centre."""
    root = etree.fromstring(etree.tostring(work.getroot()))
    tree = etree.ElementTree(root)
    keep = set(frame.ids)
    for e in design_elements(tree):
        if e.get("id") not in keep and e.getparent() is not None:
            e.getparent().remove(e)
    _drop_dangling_commands(tree)
    before = [m for m in marks if m["pair"][1] == frame.index]
    after = [m for m in marks if m["pair"][0] == frame.index]
    defs = root.find(f"{{{SVG_NS}}}defs")
    at = (list(root).index(defs) + 1) if defs is not None else 0
    # also skip past <metadata>/<sodipodi:namedview> so marks are first to sew
    while at < len(root) and isinstance(root[at].tag, str) and \
            etree.QName(root[at].tag).localname in ("metadata", "namedview", "defs"):
        at += 1
    for k, m in enumerate(before):
        root.insert(at + k, mark_node(m, mark_color, mm_per_uu))
    for m in after:
        root.append(mark_node(m, mark_color, mm_per_uu))
    set_origin(tree, frame)
    return tree


def design_box(tree) -> tuple[float, tuple]:
    """(mm per root user unit, the design's box in root user units)."""
    from cli_anything_inkstitch.svg.units import mm_per_user_unit
    box = ids_box(tree)
    if box is None:
        raise ValueError("the design has no stitchable elements")
    return mm_per_user_unit(tree.getroot()), box


def ids_box(tree, ids=None):
    """The box round these elements (None: all) in root user units, or None."""
    boxes = [b for b in (root_bbox(e) for e in design_elements(tree)
                         if ids is None or e.get("id") in ids) if b is not None]
    if not boxes:
        return None
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))


# -- the whole split ---------------------------------------------------------------

def split(tree, *, field_w_mm: float, field_h_mm: float, min_overlap_mm: float = 20.0,
          seam_overlap_mm: float = 1.0, mark_mm: float = 6.0, session: dict | None = None,
          cut: bool = True, fill_seam_overlap_mm: float | None = 2.0,
          seam_stagger_mm: float = 3.0, stagger_band_mm: float = 2.0,
          parallel_band_mm: float = 10.0, tiles=None) -> dict:
    """Plan the hoopings and cut the work tree in place.

    ``tiles`` = (cols, rows), each a list of (lo, hi) in root user units:
    frames at these places instead of the fewest that cover the design (a
    hoop with fixed positions, G-5). ``mark_mm`` 0: no alignment marks.

    Returns {"frames", "seams", "marks", "cut", "unplaced", "mm_per_uu",
    "fill_seams"}. ``cut=False`` plans only (nothing is cut; elements
    needing a cut are listed under "needs_cut").

    Tatami fills are cut with ``fill_seam_overlap_mm`` of overlap (None:
    ``seam_overlap_mm``), on a staggered line ``seam_stagger_mm`` wide (0:
    straight). Where the rows cross the seam it steps every
    ``stagger_band_mm``, along the rows; where they run along it, every
    ``parallel_band_mm``, straight across (0: cut those straight).
    "fill_seams" records, per cut, which it got.
    """
    from cli_anything_inkstitch.svg.units import mm_per_user_unit
    root = tree.getroot()
    uu = mm_per_user_unit(root)
    elems = design_elements(tree)
    boxes = {e.get("id"): root_bbox(e) for e in elems}
    boxes = {k: v for k, v in boxes.items() if v is not None}
    if not boxes:
        raise ValueError("the design has no stitchable elements")
    dbb = (min(b[0] for b in boxes.values()), min(b[1] for b in boxes.values()),
           max(b[2] for b in boxes.values()), max(b[3] for b in boxes.values()))
    fw, fh = field_w_mm / uu, field_h_mm / uu
    ov, sov = min_overlap_mm / uu, seam_overlap_mm / uu
    fov = (seam_overlap_mm if fill_seam_overlap_mm is None else fill_seam_overlap_mm) / uu
    amp, band = max(seam_stagger_mm, 0.0) / uu, max(stagger_band_mm, 0.1) / uu
    pband = max(parallel_band_mm, 0.0) / uu
    if seam_overlap_mm < 0 or fov < 0:
        raise ValueError("seam overlaps cannot be negative")
    # how far a cut piece reaches past its seam: half the overlap, plus half
    # the stagger for a fill
    reach_max = max(sov, fov) / 2 + amp / 2
    if mark_mm > 0 and ov < mark_mm / uu + 2 / uu:
        raise ValueError(f"hoop overlap {min_overlap_mm:g} mm leaves no room for "
                         f"{mark_mm:g} mm alignment marks; use at least {mark_mm + 2:g} mm")
    cols, rows = tiles or (axis_tiles(dbb[0], dbb[2], fw, ov), axis_tiles(dbb[1], dbb[3], fh, ov))
    frames = frames_from_tiles(cols, rows)
    xseams = choose_seams(cols, [(b[0], b[2]) for b in boxes.values()], reach_max + 1e-6)
    yseams = choose_seams(rows, [(b[1], b[3]) for b in boxes.values()], reach_max + 1e-6)

    def cell_of(x, y):
        c = sum(1 for s in xseams if x > s)
        r = sum(1 for s in yseams if y > s)
        return r, c

    by_rc = {(f.row, f.col): f for f in frames}
    queue = list(elems)
    cut_report: dict[str, list[str]] = {}
    needs_cut, unplaced = [], []
    origin_of: dict[str, str] = {}
    fill_seams: list[dict] = []
    while queue:
        e = queue.pop(0)
        eid = e.get("id")
        bb = root_bbox(e)
        if bb is None:
            continue
        # FIT_TOL_MM: satin pieces come back from cut_satin as polylines
        # refit as beziers (artifact/design_model.py _knife_satins), which
        # overshoot the original rail by up to ~0.2 mm
        fits = [f for f in frames if f.contains(bb, tol=FIT_TOL_MM / uu)]
        if fits:
            home = by_rc[cell_of((bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2)]
            (home if home in fits else fits[0]).ids.append(eid)
            continue
        # a piece already cut on a seam reaches past it by half the overlap
        # (and half the stagger): that is the seam band, not a crossing
        # (else it would be cut again forever)
        is_fill = element_kind(e) == "fill"
        row_deg = tatami_row_angle(e) if is_fill else None
        reach = (fov / 2 + (amp / 2 if row_deg is not None else 0.0) if is_fill
                 else sov / 2) + 1e-3 / uu
        seam = next(((0, s) for s in xseams if bb[0] < s - reach and bb[2] > s + reach), None) or \
            next(((1, s) for s in yseams if bb[1] < s - reach and bb[3] > s + reach), None)
        if seam is None or not cut:
            (needs_cut if seam is not None else unplaced).append(eid)
            continue
        stagger = None
        if row_deg is not None and amp > 0:
            if crossing_angle(row_deg, seam[0]) >= STAGGER_MIN_CROSS_DEG:
                stagger = (amp, band, row_deg, False)
            elif pband > 0:
                stagger = (amp, pband, row_deg, True)
        if stagger is not None:
            pad = max(bb[2] - bb[0], bb[3] - bb[1]) * 0.05 + 1.0   # as _cut_once
            lo, hi = (bb[1] - pad, bb[3] + pad) if seam[0] == 0 else (bb[0] - pad, bb[2] + pad)
            if staggered_seam(seam[0], seam[1], lo, hi, row_deg, *stagger[:2],
                              steps_across=stagger[3]) is None:
                stagger = None      # not simple: cut straight, and say so
        pieces = cut_across_seam(tree, e, seam[0], seam[1], fov if is_fill else sov,
                                 session or {}, stagger=stagger)
        if pieces and is_fill:
            fill_seams.append({"id": origin_of.get(eid, eid), "axis": "xy"[seam[0]],
                               "seam_mm": round(seam[1] * uu, 2),
                               "rows_cross_deg": (round(crossing_angle(row_deg, seam[0]), 1)
                                                  if row_deg is not None else None),
                               "staggered": stagger is not None,
                               "stagger_band_mm": (round(stagger[1] * uu, 2)
                                                   if stagger is not None else None),
                               "overlap_mm": round(fov * uu, 2)})
        if not pieces:
            unplaced.append(eid)
            continue
        src = origin_of.get(eid, eid)
        for p in pieces:
            origin_of[p.get("id")] = src
        cut_report.setdefault(src, [])
        cut_report[src] = [i for i in cut_report[src] if i != eid] + [p.get("id") for p in pieces]
        queue[0:0] = pieces
    # keep each frame's ids in document (= stitch) order
    order = {e.get("id"): k for k, e in enumerate(design_elements(tree))}
    for f in frames:
        f.ids.sort(key=lambda i: order.get(i, 0))

    obstacles = None
    try:
        from shapely.ops import unary_union
        shapes = [coverage_shape(e, uu) for e in design_elements(tree)]
        shapes = [s for s in shapes if s is not None and not s.is_empty]
        obstacles = unary_union(shapes) if shapes else None
    except Exception:  # noqa: BLE001 -- avoidance is a nicety, never a blocker
        obstacles = None
    marks = (place_marks(frames, obstacles, mark_mm=mark_mm, mm_per_uu=uu)
             if len(frames) > 1 and mark_mm > 0 else [])
    return {"frames": frames, "seams": {"x": xseams, "y": yseams}, "marks": marks,
            "cut": cut_report, "needs_cut": needs_cut, "unplaced": unplaced,
            "mm_per_uu": uu, "design_bbox": dbb, "fill_seams": fill_seams}
