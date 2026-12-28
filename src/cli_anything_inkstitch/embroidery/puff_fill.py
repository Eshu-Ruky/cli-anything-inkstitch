"""3D puff for a solid filled shape (a sun, a badge): fill over foam, cut by satin.

A satin can only be about 12 mm wide, so a big solid shape needs a fill, and a
fill leaves no line of needle holes along its edge for the foam to tear on.
Sources:

* Wilcom, "Q&A from 3D Puff Embroidery Webinar" (address in puff.py): "Tatami
  fills can be used for 3D puff, but you will want to use a satin stitch
  around the edge to cut the foam."
* Marina Belova, "Tatami fill on 3D Puff" (forum.embroideres.com/articles.html/
  articles/tatami-fill-on-3d-puff-r91), a sewn sample with photos: denser rows
  and no underlay but an edge run; the fill stood "nearly as high" as satin.
* Against: Hatch (address in puff.py) says satin only, because needle holes
  inside a shape push the foam down. So this is asked for (``--fills``), never
  done unasked, and the result says to sew a test.

The shape is split in up to three kinds of part:

* the **border**, one closed satin BORDER_MM wide along every edge of the wide
  part: it is an ordinary puff column, so it cuts the foam;
* the **fill** inside it, running FILL_UNDER_MM under the border;
* **rays**: whatever is too thin or too pointed for a border on both sides (a
  sun's rays, a star's points) becomes a satin column of its own that runs into
  the border.

Engine readers (lib/elements/fill_stitch.py): ``fill_underlay`` (on by
default), ``row_spacing_mm`` (0.25), ``max_stitch_length_mm`` (4),
``staggers`` (4), ``expand_mm`` (0). The shape comes from the path's subpaths
(FillStitch.original_shape), the holes after the outline.
"""

from __future__ import annotations

import math

from cli_anything_inkstitch.embroidery import puff as pf

BORDER_SUFFIX = "_puff_border"
RAY_SUFFIX = "_puff_ray"
BORDER_MM = 3.0               # Wilcom's minimum for a puff satin: the narrowest leaves most of
                              # the shape to the fill
CORE_RADIUS_MM = 4.0          # the wide part is where a circle this big fits: border, fill, border.
                              # Narrower than twice this is satin width
RAY_MIN_MM = 2.5              # a point reaching out less than this is a corner (75 degrees or
                              # more) the border can turn round; more is a ray
ROW_SPACING_MM = 0.2          # starting point: Belova only says "increase the density" (0.25)
STITCH_MM = 5.0               # starting point: longer stitches, fewer holes through the foam
FILL_UNDER_MM = 0.5           # how far the fill runs under the border: its row ends make holes next
                              # to the border's own inner line of holes, not through its middle
BLUNT_MM = 1.0                # a ray too long and thin to stand up at its point ends this wide
FAN_STEP_MM = 0.15            # rungs round a notch land this far apart on the notch's corner
MIN_FILL_MM2 = 4.0            # less fill than this inside the border isn't worth sewing
CORNER_TURN_DEG = 40.0        # a flat ray end has two corners at least this sharp


def fill_settings() -> dict[str, str]:
    """inkstitch:* values for the fill over the foam ("" = remove)."""
    return {
        "fill_underlay": "False",
        "row_spacing_mm": f"{ROW_SPACING_MM:g}",
        "end_row_spacing_mm": "",
        "max_stitch_length_mm": f"{STITCH_MM:g}",
        "staggers": "3",                       # Belova: holes offset by thirds
        "expand_mm": "",
        "pull_compensation_mm": "",
        "pull_compensation_percent": "",
    }


class CannotPuff(ValueError):
    """The shape can't be puffed; the text says why."""


def _polys(geom) -> list:
    return [g for g in getattr(geom, "geoms", [geom]) if g.geom_type == "Polygon" and g.area > 0]


def split_shape(shape, mm: float) -> dict:
    """{"fill": [polygon], "borders": [(rail, rail, rungs)], "rays": [(rail, rail)]}
    for a shapely shape whose units are ``mm`` millimetres long."""
    r = CORE_RADIUS_MM / mm
    fill, borders, rays = [], [], []
    for poly in _polys(shape):
        core = poly.buffer(-r).buffer(r).intersection(poly)
        if core.is_empty:
            rays += _thin(poly, mm)              # a ray that floats clear of the sun
            continue
        for piece in _polys(poly.difference(core)):
            near = core.buffer(0.02 / mm)
            if piece.difference(core.buffer(RAY_MIN_MM / mm)).is_empty:
                core = core.union(piece.buffer(0.01 / mm))
            else:
                rays.append(_ray(piece, near, mm))
        core = core.intersection(poly).buffer(0)
        parts = [p for p in _polys(core) if p.area * mm * mm > 1.0]
        for part in parts:
            inner = part.buffer(-BORDER_MM / mm)
            if len(_polys(inner)) != 1 or len(_polys(inner)[0].interiors) != len(part.interiors):
                raise CannotPuff(f"it has a neck or a hole edge too close for a {BORDER_MM:g} mm "
                                 "border on both sides: cut it into simpler shapes")
            inner = _polys(inner)[0]
            borders.append(_border(part.exterior, inner.exterior, mm))
            for hole in part.interiors:
                at = min(inner.interiors, key=lambda g: g.distance(hole))
                borders.append(_border(hole, at, mm))
            fill += [p for p in _polys(part.buffer(-(BORDER_MM - FILL_UNDER_MM) / mm))
                     if p.area * mm * mm >= MIN_FILL_MM2]
    if not fill:
        raise CannotPuff(f"it is satin width, with no room for a fill inside a {BORDER_MM:g} mm "
                         "border: make it a satin column and puff that")
    return {"fill": fill, "borders": borders, "rays": [_blunt(*r, mm) for r in rays]}


def _blunt(a: list, b: list, mm: float) -> tuple[list, list]:
    """The rails with a long thin point cut off where it is BLUNT_MM wide.
    Foam can't stand up under the last millimetres of a needle-thin ray, and
    puff refuses a column that stays under 2 mm for longer than it is wide;
    a blunt end takes a cap and lifts to its tip. Other rays keep their
    point."""
    from shapely.geometry import LineString
    from shapely.ops import substring
    b = pf._orient(a, b)
    body, _tips = pf.split_tips(pf.width_profile(a, b, mm))
    if pf.sustained_widths(body)[0] >= pf.HARD_MIN_WIDTH_MM:
        return a, b
    la, lb = LineString(a), LineString(b)
    n = 400
    wide = [k for k in range(n + 1) if la.interpolate(k / n, normalized=True).distance(
        lb.interpolate(k / n, normalized=True)) * mm >= BLUNT_MM]
    if not wide or wide[-1] == wide[0]:
        return a, b
    return tuple(list(substring(x, wide[0] / n, wide[-1] / n, normalized=True).coords)
                 for x in (la, lb))


def _thin(poly, mm: float) -> list[tuple[list, list]]:
    """Rails for a part that is satin width everywhere: the lettering
    planner's columns for it (trace/glyph_columns.py plan_shapes)."""
    from cli_anything_inkstitch.trace.glyph_columns import plan_shapes
    rings = [[(x * mm, -y * mm) for x, y in list(r.coords)[:-1]]
             for r in (poly.exterior, *poly.interiors)]           # the planner's y points up
    plan = plan_shapes([("part", rings)])[0]
    if not plan.ok or any(c.closed for c in plan.columns):
        raise CannotPuff(f"a part of it under {2 * CORE_RADIUS_MM:g} mm wide can't be drawn as "
                         "satin: make it a satin column by hand and puff it")
    return [tuple([(x / mm, -y / mm) for x, y in r] for r in (c.left, c.right))
            for c in plan.columns]


def _point(p):
    from shapely.geometry import Point
    return Point(p)


def _ray(piece, core, mm: float) -> tuple[list, list]:
    """The two rails of a part that sticks out of the wide part, from the
    border outwards: its own two sides."""
    from shapely.geometry import LineString
    from shapely.ops import linemerge
    free = piece.exterior.difference(core)
    free = linemerge(free) if free.geom_type == "MultiLineString" else free
    lines = [g for g in getattr(free, "geoms", [free])
             if g.geom_type == "LineString" and g.length * mm > 0.5]
    if piece.interiors or len(lines) not in (1, 2):
        raise CannotPuff("a thin part of it has a shape one satin column can't cover: cut it "
                         "into simpler shapes")
    if len(lines) == 2:                               # a bridge between two wide parts
        a, b = (list(g.coords) for g in lines)
        return a, pf._orient(a, b)
    line = lines[0].simplify(0.02 / mm)
    pts = list(line.coords)
    base = LineString([pts[0], pts[-1]])
    corners = []
    for k in range(1, len(pts) - 1):
        u, v = pf._unit((pts[k][0] - pts[k - 1][0], pts[k][1] - pts[k - 1][1])), \
            pf._unit((pts[k + 1][0] - pts[k][0], pts[k + 1][1] - pts[k][1]))
        if u[0] * v[0] + u[1] * v[1] < math.cos(math.radians(CORNER_TURN_DEG)):
            corners.append(k)
    far = max(range(1, len(pts) - 1), key=lambda k: base.distance(_point(pts[k])), default=None)
    if far is None:
        raise CannotPuff("a thin part of it is too small to sew")
    if len(corners) == 2 and math.dist(pts[corners[0]], pts[corners[1]]) * mm >= pf.POINTED_END_MM:
        i, j = corners                                # a flat end: its corners end the rails
    else:
        i = j = far                                   # a point, or a round end
    return pts[:i + 1], pts[j:][::-1]


def _border(outer, inner, mm: float) -> tuple[list, list, list]:
    """Rails and rungs of a closed satin between two rings about BORDER_MM
    apart. Both start at the same place; a rung every 2 mm, and one at each
    corner, square to the edge."""
    from shapely.geometry import LineString
    a = list(inner.simplify(0.01 / mm).coords)[:-1]
    b = list(outer.simplify(0.01 / mm).coords)[:-1]
    if inner.is_ccw != outer.is_ccw:
        b = b[::-1]
    # start on the longest straight stretch, away from the corners
    k = max(range(len(a)), key=lambda i: math.dist(a[i], a[(i + 1) % len(a)]))
    mid = tuple((p + q) / 2 for p, q in zip(a[k], a[(k + 1) % len(a)]))
    a = [mid, *a[k + 1:], *a[:k + 1], mid]
    ring = LineString([*b, b[0]])
    s = ring.project(_point(mid))
    at = ring.interpolate(s)
    start = (at.x, at.y)
    walk, d = [], 0.0
    for p, q in zip([*b], [*b[1:], b[0]]):
        d += math.dist(p, q)
        walk.append((d, q))
    b = [start, *(q for t, q in walk if t > s + 1e-9), *(q for t, q in walk if t < s - 1e-9), start]
    la, lb = LineString(a), LineString(b)
    rungs, kept, last = [], [], 0.0
    stations = {la.project(_point(p)) for p in a[1:-1]
                if lb.distance(_point(p)) * mm > BORDER_MM + 0.05}    # an inner corner: mitred
    n = max(4, round(la.length * mm / 2.0))
    stations |= {la.length * (i + 0.5) / n for i in range(n)}
    for t in sorted(stations):
        p = la.interpolate(t)
        q = lb.interpolate(lb.project(p))
        if t in stations and lb.distance(p) * mm > BORDER_MM + 0.05:
            q = min((_point(c) for c in b), key=p.distance)
        s = lb.project(q)
        if 0 < last and last - 1e-6 <= s < last + FAN_STEP_MM / mm:
            # a notch: a whole arc of the inner edge faces one corner. Each
            # rung there lands a little further on, so the stitches fan round
            # it instead of one long section slanting across.
            s = last + FAN_STEP_MM / mm
            q = lb.interpolate(s)
        v = pf._unit((q.x - p.x, q.y - p.y))
        e = 0.1 / mm
        rung = [(p.x - v[0] * e, p.y - v[1] * e), (q.x + v[0] * e, q.y + v[1] * e)]
        line = LineString(rung)
        if s <= last or any(line.intersects(x) for x in kept[-3:] + kept[:1]):
            continue
        last = s
        rungs.append(rung)
        kept.append(line)
    return a, b, rungs


def _line_d(pts) -> str:
    return "M " + " L ".join(f"{x:.4f},{y:.4f}" for x, y in pts)


def convert(elem, colour: str, mm: float) -> list[str]:
    """Turn a filled element into fill, rays and border, in place and in
    sewing order. Returns the ids of the new satin columns. Raises CannotPuff
    before anything is changed."""
    from lxml import etree

    from cli_anything_inkstitch.embroidery.coverage import _fill_area
    from cli_anything_inkstitch.embroidery.overlap import polygon_d
    from cli_anything_inkstitch.svg.attrs import qname
    from cli_anything_inkstitch.svg.cascade import specified
    from cli_anything_inkstitch.svg.path import element_d
    if specified(elem, "stroke", "none") not in ("none", "", "transparent"):
        raise CannotPuff("it also has an outline, which would sew under the satin border: remove "
                         "the outline, or draw it as its own shape")
    shape = _fill_area(element_d(elem))
    if shape is None or shape.is_empty:
        raise CannotPuff("its outline can't be read as a closed shape")
    parts = split_shape(shape, mm)
    sid = elem.get("id")
    ns = "{http://www.w3.org/2000/svg}"
    if etree.QName(elem.tag).localname != "path":
        elem.tag = f"{ns}path"
        for k in ("cx", "cy", "r", "rx", "ry", "x", "y", "width", "height", "points"):
            elem.attrib.pop(k, None)
    elem.set("d", " ".join(polygon_d(p) for p in parts["fill"]))
    for k, v in fill_settings().items():
        if v:
            elem.set(qname(k), v)
        else:
            elem.attrib.pop(qname(k), None)
    made = []
    at = elem
    todo = [(f"{sid}{RAY_SUFFIX}{n}", " ".join(map(_line_d, r)))
            for n, r in enumerate(parts["rays"], 1)]
    todo += [(f"{sid}{BORDER_SUFFIX}{'' if n == 1 else n}", " ".join(map(_line_d, [a, b, *rungs])))
             for n, (a, b, rungs) in enumerate(parts["borders"], 1)]
    for new_id, d in todo:
        e = etree.Element(f"{ns}path")
        e.set("id", new_id)
        e.set("d", d)
        if elem.get("transform"):
            e.set("transform", elem.get("transform"))
        e.set("style", f"fill:none;stroke:{colour};stroke-width:0.3")
        e.set(qname("satin_column"), "True")
        at.addnext(e)
        at = e
        made.append(new_id)
    return made


def fill_of(column_id: str) -> str | None:
    """The puffed fill a border or ray belongs to."""
    for s in (BORDER_SUFFIX, RAY_SUFFIX):
        head, found, _n = column_id.rpartition(s)
        if found:
            return head
    return None
