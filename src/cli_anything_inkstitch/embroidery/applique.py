"""Appliqué conversion (P8-2): placement line, tack-down, cover, cutting outline.

An appliqué replaces a filled shape with a piece of fabric. The machine sews

1. a **placement line** (running stitch on the shape's outline) and STOPS:
   the operator lays the fabric over the line;
2. a **tack-down** (a narrow zigzag on the same outline) and STOPS: the
   operator trims the fabric close to the tack-down;
3. a **cover** satin centred on the outline, hiding the raw fabric edge.

A **cutting outline** (the shape in mm, as its own SVG) lets the fabric be
pre-cut on a cutting machine instead of trimmed in the hoop.

Ink/Stitch has no appliqué mode (3.3: no element or extension for it), so the
sequence is ours; every part the engine reads is written the way it reads it:

* **Stops.** ``inkstitch:stop_after`` (``lib/elements/element.py
  EmbroideryElement.stop_after``, ``get_boolean_param('stop_after', False)``)
  makes ``lib/stitch_plan/stitch_plan.py stitch_groups_to_stitch_plan`` tie
  off and add a stop stitch (``color_block.add_stitch(stop=True)``), which
  ``lib/output.py`` writes as ``pystitch.STOP``. Only the LAST placement line
  and the LAST tack-down carry it, so several pieces cost two stops in all.
  Placement lines and tack-downs that are not last carry ``trim_after``
  instead (same reader file, ``trim_after``): no thread is dragged between
  pieces under fabric that is not there yet.
* **Placement line**: a stroked path with no fill is a ``Stroke``
  (``lib/elements/utils/nodes.py node_to_elements``), sewn as a running stitch
  at ``running_stitch_length_mm`` (``lib/elements/stroke.py
  Stroke.running_stitch_length``).
* **Tack-down**: the same stroke with ``stroke_method`` ``zigzag_stitch``
  (``Stroke.stroke_method``; ``Stroke.simple_satin`` zigzags along the path,
  closing a closed path onto its first stitch). Its width is the stroke width
  (``EmbroideryElement.stroke_width``: the style's ``stroke-width`` times the
  node's composed transform incl. the viewBox, ``lib/svg/path.py
  get_node_transform``), so it is written in the parent's user units.
  ``zigzag_spacing_mm`` is ``Stroke.zigzag_spacing`` (peak to peak).
  ``--tackdown run`` writes a plain running stitch instead.
* **Cover**: a satin column with two CLOSED rails (outline grown and shrunk
  by half the width) and rungs (``lib/elements/satin_column.py rail_indices``:
  rails are the subpaths that cross more than two others, rungs cross exactly
  two). Rails are written open-ended (first point repeated, no ``Z``):
  ``SatinColumn.validation_warnings`` raises ClosedPathWarning on ``Z``. Both
  rails start at the same seam and run the same way, and every rung crosses
  each rail once, in the same order along both (``flattened_sections`` cuts
  the rails at the rungs in rail order).
* **The fabric shape** stays in the document, hidden: ``node_to_elements``
  returns nothing for ``display:none``, so it is not sewn, and re-running the
  conversion (or ``--remove``) finds it again.

Defaults are the engine's own appliqué font, ``fonts/emilio_20_applique``
(measured over its glyphs, scale 1.0): tack-down a zigzag satin 1.48 mm wide
(median of 102, p25-p75 1.48-1.50) at ``zigzag_spacing_mm`` 1.0 centred on
the placement line; cover satins a median 3.39 mm wide (539 columns) at
``zigzag_spacing_mm`` 0.3, ``pull_compensation_mm`` 0.3 and zigzag underlay,
also centred on the line; placement runs at 2.5 mm. That font uses a thread
colour change in place of each stop; we use ``stop_after`` so the three steps
can share one thread.
"""

from __future__ import annotations

import math

from lxml import etree

from cli_anything_inkstitch.svg.attrs import SVG_NS  # noqa: E402,F401  one namespace constant
from cli_anything_inkstitch.svg.attrs import INKSTITCH_NS as INK_NS  # noqa: E402,F401  one namespace constant
from cli_anything_inkstitch.svg.attrs import INKSCAPE_NS  # noqa: E402,F401  one namespace constant

GROUP_PREFIX = "applique_"
MARK = "data-applique-fabric"       # on the group: ids of the hidden fabric shapes
HIDDEN_MARK = "data-applique-hidden"  # on a fabric shape: its style before hiding

PLACEMENT_RUN_MM = 2.5     # emilio_20_applique Trace-* running_stitch_length_mm
TACKDOWN_WIDTH_MM = 1.5    # emilio Zigzag-*: median 1.48 mm, p25-p75 1.48-1.50
TACKDOWN_SPACING_MM = 1.0  # emilio Zigzag-* zigzag_spacing_mm
TACKDOWN_RUN_MM = 2.0      # --tackdown run: a shorter stitch than the placement holds better
COVER_WIDTH_MM = 3.4       # emilio Colonne-*: median 3.39 mm over 539 columns
COVER_SPACING_MM = 0.3     # emilio Colonne-* zigzag_spacing_mm
COVER_PULL_MM = 0.3        # emilio Colonne-* pull_compensation_mm
RUNG_STEP_MM = 3.0         # a rung every 3 mm along the outline
RUNG_SEAM_CLEAR_MM = 1.0   # no rung this close to where the rails start
CORNER_DEG = 20.0          # the loop turning more than this at a node is a corner (gets a rung)
SIMPLIFY_MM = 0.02
MIN_LOOP_MM = 3.0          # outlines shorter than this are dropped (trace specks)


# --- geometry ----------------------------------------------------------------------------------

def shape_of(elem):
    """The fabric shape in root user units: the fill the engine would sew
    (``FillStitch.original_shape``: flattened subpaths, even-odd here via
    coverage._fill_area), ancestor transforms applied."""
    from cli_anything_inkstitch.embroidery.coverage import _fill_area
    from cli_anything_inkstitch.svg.geometry import ctm_for, transform_d
    d = elem.get("d")
    if not d:
        return None
    return _fill_area(transform_d(d, ctm_for(elem)))


def polygons(geom) -> list:
    from shapely.geometry import MultiPolygon, Polygon
    if geom is None or geom.is_empty:
        return []
    if isinstance(geom, Polygon):
        return [geom]
    if isinstance(geom, MultiPolygon):
        return sorted(geom.geoms, key=lambda p: -p.area)
    return [g for g in getattr(geom, "geoms", []) if isinstance(g, Polygon)]


def loops(poly, uu_per_mm: float) -> list[list[tuple[float, float]]]:
    """Every outline of a fabric piece (outer edge, then the edge of each hole),
    counter-clockwise in SVG coordinates, simplified, starting at its seam."""
    from shapely.geometry import LinearRing, Polygon
    from shapely.geometry.polygon import orient
    out = []
    for ring in [poly.exterior, *poly.interiors]:
        p = orient(Polygon(ring), 1.0).simplify(SIMPLIFY_MM * uu_per_mm, preserve_topology=True)
        r = LinearRing(p.exterior.coords)
        if r.length < MIN_LOOP_MM * uu_per_mm:
            continue
        out.append(roll_to_seam(list(r.coords)[:-1]))
    return out


def roll_to_seam(pts):
    """Start the loop at the middle of its longest segment: a straight stretch,
    away from corners (the engine's stroke_to_satin picks its first node for
    the same reason, lib/elements/utils/stroke_to_satin.py set_first_node)."""
    n = len(pts)
    i = max(range(n), key=lambda k: math.dist(pts[k], pts[(k + 1) % n]))
    a, b = pts[i], pts[(i + 1) % n]
    mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    return [mid] + pts[i + 1:] + pts[:i + 1]


def _roll_ring_at(coords, pt):
    """A closed ring's points re-started at its point nearest pt (inserted)."""
    from shapely.geometry import LineString, Point
    from shapely.ops import substring
    line = LineString(list(coords) + [coords[0]])
    d = line.project(Point(pt))
    if d <= 0 or d >= line.length:
        return list(coords)
    a = list(substring(line, d, line.length).coords)
    b = list(substring(line, 0, d).coords)
    return a[:-1] + b[:-1]


def _ccw(coords):
    from shapely.geometry import LinearRing
    r = LinearRing(coords)
    return list(coords) if r.is_ccw else list(coords)[::-1]


def _rung_stations(loop, uu_per_mm: float, step_mm: float):
    """Where rungs go along a closed loop: (arc position, unit normal).

    One at every corner (the loop turns by more than CORNER_DEG there), along
    the corner's bisector: at a convex corner the grown rail rounds it and the
    shrunk rail has a point, at a concave one the other way round, and a rung
    from point to apex is what makes the zigzag fan round the corner. Without
    it the engine pairs the rails in proportion between the rungs either side
    and the stitches cut across the corner (seen: long diagonals across a
    star's inner notches). Between corners, one every step_mm, square to the
    loop. The engine's own stroke_to_satin puts its rungs at the nodes for the
    same reason (lib/elements/utils/stroke_to_satin.py convert_path_to_satin,
    rungs_at_nodes)."""
    n = len(loop)
    pos = [0.0]
    for i in range(1, n + 1):
        pos.append(pos[-1] + math.dist(loop[i - 1], loop[i % n]))
    total = pos[-1]

    def unit(a, b):
        dx, dy = b[0] - a[0], b[1] - a[1]
        ln = math.hypot(dx, dy) or 1.0
        return dx / ln, dy / ln
    corners = []
    for i in range(n):
        t0 = unit(loop[i - 1], loop[i])
        t1 = unit(loop[i], loop[(i + 1) % n])
        turn = math.degrees(math.acos(max(-1.0, min(1.0, t0[0] * t1[0] + t0[1] * t1[1]))))
        if turn > CORNER_DEG:
            bx, by = t0[0] + t1[0], t0[1] + t1[1]
            bl = math.hypot(bx, by)
            if bl < 1e-6:
                continue
            corners.append((pos[i], (-by / bl, bx / bl), turn))
    out = [(s, nrm) for s, nrm, _t in corners]
    clear = 0.75 * step_mm * uu_per_mm
    k = max(int(total // (step_mm * uu_per_mm)), 3)
    for j in range(k):
        s = (j + 0.5) * total / k
        if any(min(abs(s - c), total - abs(s - c)) < clear for c, _n, _t in corners):
            continue
        out.append((s, None))
    return sorted(out, key=lambda t: t[0]), total


def ring_satin(loop, width_uu: float, uu_per_mm: float,
               step_mm: float = RUNG_STEP_MM) -> tuple[list, list, list] | None:
    """Rails and rungs of a satin centred on a closed loop.

    Returns (outer_rail, inner_rail, rungs) in the loop's units, each rail a
    closed point list (first point repeated), or None when the loop is too
    narrow for the width somewhere (shrinking it by half the width splits it
    or empties it)."""
    from shapely.geometry import LineString, Point, Polygon
    half = width_uu / 2.0
    poly = Polygon(loop)
    grown = poly.buffer(half, join_style="round", quad_segs=8)
    # round: a mitre at a sharp inward notch (the cleft of a heart) shoots a
    # spike up to mitre_limit x half the width into the fabric (seen: 6 mm)
    shrunk = poly.buffer(-half, join_style="round", quad_segs=8)
    if grown.geom_type != "Polygon" or shrunk.is_empty or shrunk.geom_type != "Polygon":
        return None
    # The rails start at a seam where the column is its plain width: both
    # rails half the width from the loop along its normal. The middle of the
    # longest edge is tried first; on a star that is next to a tip, where the
    # shrunk rail has already turned, and the tip's own rung fell inside the
    # seam clearance.
    G0 = LineString(list(grown.exterior.coords))
    S0 = LineString(list(shrunk.exterior.coords))
    n = len(loop)
    seam_at = None
    for k in sorted(range(n), key=lambda k: -math.dist(loop[k], loop[(k + 1) % n])):
        (sx, sy), (ex, ey) = loop[k], loop[(k + 1) % n]
        tl = math.hypot(ex - sx, ey - sy)
        if tl == 0:
            continue
        c0 = Point((sx + ex) / 2, (sy + ey) / 2)
        nx, ny = -(ey - sy) / tl, (ex - sx) / tl
        side = 1.0 if poly.contains(Point(c0.x + nx * 0.05 * uu_per_mm,
                                          c0.y + ny * 0.05 * uu_per_mm)) else -1.0
        go = _ray_hit(c0, (-side * nx, -side * ny), 4 * width_uu, G0, uu_per_mm)
        gi = _ray_hit(c0, (side * nx, side * ny), 4 * width_uu, S0, uu_per_mm)
        if go is None or gi is None:
            continue
        if abs(go.distance(c0) - half) < 0.1 * half and abs(gi.distance(c0) - half) < 0.1 * half:
            seam_at = (k, c0, go, gi)
            break
    if seam_at is None:
        return None
    k, c0, go, gi = seam_at
    loop = [(c0.x, c0.y)] + list(loop[k + 1:]) + list(loop[:k + 1])
    outer = _roll_ring_at(_ccw(list(grown.exterior.coords)[:-1]), go.coords[0])
    inner = _roll_ring_at(_ccw(list(shrunk.exterior.coords)[:-1]), gi.coords[0])
    O = LineString(outer + [outer[0]])
    I = LineString(inner + [inner[0]])
    C = LineString(list(loop) + [loop[0]])
    over = 0.3 * uu_per_mm
    clear = RUNG_SEAM_CLEAR_MM * uu_per_mm
    stations, total = _rung_stations(loop, uu_per_mm, step_mm)
    cands = []        # (corner?, s, do, di, rung LineString)
    for s, nrm in stations:
        if s < clear or s > total - clear:
            continue
        corner = nrm is not None
        c = C.interpolate(s)
        if nrm is None:
            p0 = C.interpolate(max(s - 0.5 * uu_per_mm, 0))
            p1 = C.interpolate(min(s + 0.5 * uu_per_mm, C.length))
            tx, ty = p1.x - p0.x, p1.y - p0.y
            tl = math.hypot(tx, ty)
            if tl == 0:
                continue
            nrm = (-ty / tl, tx / tl)
        nx, ny = nrm
        # which way is the fabric: the shrunk rail lies that way, the grown one
        # the other. Each rail is looked for on its own side only, nearest the
        # loop first: a corner's bisector meets a rail's sharp point exactly,
        # where an intersection can come back empty and the "nearest" crossing
        # would be one on the far side of the shape (seen on a star's tips).
        side = 1.0 if poly.contains(Point(c.x + nx * 0.05 * uu_per_mm,
                                          c.y + ny * 0.05 * uu_per_mm)) else -1.0
        # a sharp corner's point lies half / sin(angle / 2) away: reach far
        # enough for a 15 degree point
        reach = 8.0 * width_uu
        po = _ray_hit(c, (-side * nx, -side * ny), reach, O, uu_per_mm)
        pi = _ray_hit(c, (side * nx, side * ny), reach, I, uu_per_mm)
        if po is None or pi is None:
            continue
        do, di = O.project(po), I.project(pi)
        if not (clear < do < O.length - clear and clear < di < I.length - clear):
            continue
        ux, uy = pi.x - po.x, pi.y - po.y
        ul = math.hypot(ux, uy)
        if ul == 0:
            continue
        ux, uy = ux / ul, uy / ul
        rung = LineString([(po.x - ux * over, po.y - uy * over), (pi.x + ux * over, pi.y + uy * over)])
        if not (_crosses_once(rung, O) and _crosses_once(rung, I)):
            continue
        cands.append((corner, s, do, di, rung))
    # corners first: they decide how the zigzag turns; a square rung near a
    # corner may only fill in where it agrees with them. A rung is kept when
    # it cuts both rails in the same order as the rungs kept so far (the order
    # flattened_sections walks them) and crosses none of them.
    kept = []
    for cand in sorted(cands, key=lambda t: (not t[0], t[1])):
        _c, s, do, di, rung = cand
        before = [k for k in kept if k[1] < s]
        after = [k for k in kept if k[1] > s]
        if before and not (max(k[2] for k in before) < do and max(k[3] for k in before) < di):
            continue
        if after and not (do < min(k[2] for k in after) and di < min(k[3] for k in after)):
            continue
        if any(rung.intersects(k[4]) for k in kept):
            continue
        kept.append(cand)
    rungs = [list(k[4].coords) for k in sorted(kept, key=lambda t: t[1])]
    if len(rungs) < 3:
        return None
    return outer + [outer[0]], inner + [inner[0]], rungs


def _ray_hit(c, direction, reach, rail, uu_per_mm):
    """Where a ray from c meets a rail first; a rail point the ray only grazes
    (a sharp point exactly on it) counts when within 0.01 mm."""
    from shapely.geometry import LineString
    from shapely.ops import nearest_points
    ray = LineString([(c.x, c.y), (c.x + direction[0] * reach, c.y + direction[1] * reach)])
    x = ray.intersection(rail)
    pts = [g for g in getattr(x, "geoms", [x]) if g.geom_type == "Point" and not g.is_empty]
    if pts:
        return min(pts, key=lambda g: g.distance(c))
    a, b = nearest_points(ray, rail)
    return b if a.distance(b) < 0.01 * uu_per_mm else None


def _crosses_once(line, rail) -> bool:
    x = line.intersection(rail)
    return x.geom_type == "Point"


# --- SVG writing --------------------------------------------------------------------------------

def _fmt_pts(pts) -> str:
    return " L ".join(f"{x:.4f},{y:.4f}" for x, y in pts)


def loop_d(loop, matrix=None) -> str:
    pts = _map(loop, matrix)
    return "M " + _fmt_pts(pts) + " Z"


def satin_d(outer, inner, rungs, matrix=None) -> str:
    parts = ["M " + _fmt_pts(_map(outer, matrix)), "M " + _fmt_pts(_map(inner, matrix))]
    parts += ["M " + _fmt_pts(_map(r, matrix)) for r in rungs]
    return " ".join(parts)


def _map(pts, matrix):
    if matrix is None:
        return list(pts)
    from cli_anything_inkstitch.svg.geometry import apply_matrix
    return [apply_matrix(matrix, x, y) for x, y in pts]


def invert(m):
    from cli_anything_inkstitch.svg.geometry import invert_matrix
    return invert_matrix(m)


def scale_of(m) -> float:
    """Mean linear scale of a matrix (what lib/elements/element.py stroke_scale
    approximates for a stroke width)."""
    a, b, c, d, _e, _f = m
    return math.sqrt(abs(a * d - b * c)) or 1.0


def placement_params(stop: bool, trim: bool) -> dict:
    p = {"running_stitch_length_mm": str(PLACEMENT_RUN_MM)}
    if stop:
        p["stop_after"] = "true"
    elif trim:
        p["trim_after"] = "true"
    return p


def tackdown_params(style: str, spacing_mm: float, stop: bool, trim: bool) -> tuple[str, dict]:
    """(stitch type, params)."""
    if style == "run":
        p = {"running_stitch_length_mm": str(TACKDOWN_RUN_MM)}
        kind = "running_stitch"
    else:
        p = {"zigzag_spacing_mm": f"{spacing_mm:g}"}
        kind = "zigzag_stitch"
    if stop:
        p["stop_after"] = "true"
    elif trim:
        p["trim_after"] = "true"
    return kind, p


def cover_params(spacing_mm: float, pull_mm: float) -> dict:
    return {"zigzag_spacing_mm": f"{spacing_mm:g}", "pull_compensation_mm": f"{pull_mm:g}",
            "zigzag_underlay": "true"}


def cut_svg(pieces_mm: list, *, mirror: bool = False, labels=None, colors=None) -> bytes:
    """An mm-unit SVG of the fabric pieces' outlines, for a cutting machine.

    pieces_mm: shapely polygons already in mm (design orientation). Each piece
    is one path, outer edge then holes. mirror flips left-right (fabric cut
    face down, e.g. with fusible web on the back)."""
    from shapely.affinity import scale as _scale
    from shapely.ops import unary_union
    allg = unary_union(pieces_mm)
    if mirror:
        cx = (allg.bounds[0] + allg.bounds[2]) / 2
        pieces_mm = [_scale(p, xfact=-1, yfact=1, origin=(cx, 0)) for p in pieces_mm]
        allg = unary_union(pieces_mm)
    pad = 2.0
    x0, y0, x1, y1 = allg.bounds
    x0, y0, x1, y1 = x0 - pad, y0 - pad, x1 + pad, y1 + pad
    w, h = x1 - x0, y1 - y0
    root = etree.Element(f"{{{SVG_NS}}}svg", nsmap={None: SVG_NS, "inkscape": INKSCAPE_NS})
    root.set("width", f"{w:.3f}mm")
    root.set("height", f"{h:.3f}mm")
    root.set("viewBox", f"{x0:.3f} {y0:.3f} {w:.3f} {h:.3f}")
    for n, p in enumerate(pieces_mm):
        el = etree.SubElement(root, f"{{{SVG_NS}}}path")
        el.set("id", f"cut_{n + 1}")
        if labels:
            el.set(f"{{{INKSCAPE_NS}}}label", labels[n])
        rings = [p.exterior, *p.interiors]
        el.set("d", " ".join("M " + _fmt_pts(list(r.coords)[:-1]) + " Z" for r in rings))
        col = (colors[n] if colors else None) or "#000000"
        el.set("style", f"fill:none;stroke:{col};stroke-width:0.1")
    return etree.tostring(root, xml_declaration=True, encoding="utf-8", pretty_print=True)


def is_applique_group(e) -> bool:
    return isinstance(e.tag, str) and (e.get("id") or "").startswith(GROUP_PREFIX) \
        and e.get(MARK) is not None


def unhide(elem) -> None:
    """Undo the hiding of a fabric shape."""
    old = elem.get(HIDDEN_MARK)
    if old is None:
        return
    if old == "":
        elem.attrib.pop("style", None)
    else:
        elem.set("style", old)
    elem.attrib.pop(HIDDEN_MARK, None)


def hide(elem) -> None:
    style = elem.get("style") or ""
    elem.set(HIDDEN_MARK, style)
    kept = [s for s in style.split(";") if s.strip() and not s.strip().startswith("display")]
    elem.set("style", ";".join(kept + ["display:none"]))
