"""Laydown (knockdown) stitch for pile and stretch fabric (P7-5).

On towels, fleece and chunky knits the design sinks into the pile or the
ribbing. A digitizer sews a light, open fill first, a little bigger than the
design, that presses the pile flat; the design is then sewn on top of it.

What this writes, and the engine readers that make it a laydown:

* ONE filled path, the design's footprint grown by a margin, placed before the
  first art element so it sews first: stitch order is document order
  (lib/elements/utils/nodes.py iterate_nodes walks the tree in document order).
  It is a root child, so its coordinates are root user units, the space
  ``coverage.art_area`` returns (ancestor transforms applied).
* a tatami fill (lib/elements/fill_stitch.py FillStitch: fill_method default
  'tatami_fill') with open rows: ``row_spacing_mm`` (FillStitch.row_spacing),
  ``angle`` (FillStitch.angle, degrees), no ordinary underlay
  (``fill_underlay`` False, FillStitch.fill_underlay).
* "grid" style: the underlay is turned back on as the second direction of the
  grid. FillStitch.fill_underlay_angle reads absolute degrees and
  fill_underlay_row_spacing ("fill_underlay_row_spacing_mm") its row spacing,
  so the underlay at angle + 90 with the same spacing crosses the top rows.
* one path per separate piece of the footprint (``pieces``), each with
  ``trim_after`` (lib/elements/element.py trim_after), so no thread crosses
  bare fabric between pieces or from the laydown to the design's start.
  `tools sequence` never moves a laydown (sequence.runs skips it).
* thread: the fill colour (node_to_elements makes a FillStitch from fill
  paint). Default: the design's first thread, so no colour change is added;
  ``color`` can name a fabric-matching thread instead (that adds one).

Footprint: filled shapes and satins as their stitched areas
(``coverage.art_area``), running stitches as their line widened by
RUN_HALF_WIDTH_MM; grown by the margin and then closed by ``bridge_mm``
(grown and shrunk again by it), so the gaps between letters of a monogram are
pressed down too, not only the letters (a laydown behind the text alone lets
the pile stand up between them). Holes smaller than the bridge close; a
counter larger than it stays open.

Spacing starting points (not engine facts; vendor digitizing notes, none
sew-tested here): 1.0-1.5 mm open rows on towels, 2.0 mm net fills, up to
3.0 mm for a seed-like knockdown; "fairly open, just enough to hold the
pile down" (denser stiffens the area). Per fabric below.
"""

from __future__ import annotations

LAYDOWN_ID = "laydown"


def is_laydown_id(i: str | None) -> bool:
    # laydown, laydown_part1, laydown_edge, laydown_part1_edge
    return bool(i) and (i == LAYDOWN_ID or i.startswith(LAYDOWN_ID + "_part")
                        or i == LAYDOWN_ID + "_edge")
LAYDOWN_LABEL = "Laydown"
RUN_HALF_WIDTH_MM = 0.5

# fabric -> (style, row spacing mm, margin mm). Fabrics not listed get no
# laydown advice; `tools laydown` still works with DEFAULT.
PRESETS = {
    "towel": ("grid", 1.5, 1.5),
    "fleece": ("grid", 2.0, 1.5),
    "knit": ("open", 2.0, 1.0),
}
DEFAULT = ("open", 1.5, 1.5)
BRIDGE_MM = 1.0
ANGLE = 45.0

# Outline of each piece. contour (default): the grown art itself, so the
# laydown follows the design 1-1.5 mm out and leaves the negative space bare
# (Ruky's second review: a hull bridged the wave's troughs, made a hexagon round
# the flower and blocks round the text, and unless the thread matches the towel
# exactly that lattice shows). "follow" is the old name. smooth: notches
# narrower than 2 x SMOOTH_MM closed, counters filled; hull: the convex hull
# of each piece (one band per line of text, the first review's ask).
SHAPES = ("contour", "follow", "smooth", "hull")
SHAPE = "contour"
SMOOTH_MM = 4.0
# A running stitch round each piece just inside its edge tacks the open rows'
# ends down, so the laydown's edge is a line, not the staircase a 1.5 mm grid
# leaves at 45 degrees. Stroke paint makes it a running stitch
# (lib/elements/utils/nodes.py node_to_elements -> Stroke; stroke.py
# stroke_method default running_stitch, running_stitch_length_mm default 2.5).
EDGE_INSET_MM = 0.3


def preset(fabric: str | None) -> tuple[str, float, float]:
    return PRESETS.get(fabric or "", DEFAULT)


def footprint(root, mm_per_uu: float, *, margin_mm: float, bridge_mm: float = BRIDGE_MM,
              skip_ids=()):
    """The area the laydown covers, in root user units (shapely geometry)."""
    from lxml import etree
    from shapely.geometry import LineString
    from shapely.ops import unary_union

    from cli_anything_inkstitch.artifact.design_model import split_subpaths
    from cli_anything_inkstitch.artifact.gate import flatten_path
    from cli_anything_inkstitch.embroidery.coverage import art_area
    from cli_anything_inkstitch.svg.elements import classify
    from cli_anything_inkstitch.svg.geometry import ctm_for, transform_d

    skip = set(skip_ids)
    keep = None
    if skip:
        keep = [e.get("id") for e in root.iter()
                if isinstance(e.tag, str) and e.get("id") and e.get("id") not in skip]
    parts = []
    a = art_area(root, keep)
    if a is not None and not a.is_empty:
        parts.append(a)
    for el in root.iter():
        if not isinstance(el.tag, str) or etree.QName(el.tag).localname != "path":
            continue
        if el.get("id") in skip or not el.get("d"):
            continue
        if any(isinstance(x.tag, str) and etree.QName(x.tag).localname in ("defs", "metadata")
               for x in el.iterancestors()):
            continue
        if classify(el) not in ("running_stitch", "bean_stitch", "manual_stitch",
                                "ripple_stitch", "zigzag_stitch"):
            continue
        d = transform_d(el.get("d"), ctm_for(el))
        for sub in split_subpaths(d):
            pts = flatten_path(sub, 24)
            if len(pts) >= 2:
                parts.append(LineString(pts).buffer(RUN_HALF_WIDTH_MM / mm_per_uu))
    if not parts:
        return None
    g = unary_union(parts).buffer(margin_mm / mm_per_uu, join_style=1)
    if bridge_mm > 0:
        b = bridge_mm / mm_per_uu
        g = g.buffer(b, join_style=1).buffer(-b, join_style=1)
    return g.simplify(0.05 / mm_per_uu)


def silhouette(geom, shape: str, mm_per_uu: float, *, smooth_mm: float = SMOOTH_MM):
    """The footprint's pieces reshaped to a smooth outline (see SHAPES).
    Pieces whose new outlines overlap are merged into one."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    if shape in ("contour", "follow"):
        return geom
    out = []
    for p in pieces(geom):
        if shape == "hull":
            q = p.convex_hull
        elif shape == "smooth":
            r = smooth_mm / mm_per_uu
            q = p.buffer(r, join_style=1).buffer(-r, join_style=1)
            q = unary_union([Polygon(x.exterior) for x in getattr(q, "geoms", [q])])
        else:
            raise ValueError(f"unknown laydown shape {shape!r}")
        out.append(q.union(p))
    return unary_union(out).simplify(0.05 / mm_per_uu)


def edge_d(piece, mm_per_uu: float, inset_mm: float = EDGE_INSET_MM) -> str | None:
    """A closed running line just inside the piece's outer edge."""
    q = piece.buffer(-inset_mm / mm_per_uu, join_style=1)
    polys = [g for g in getattr(q, "geoms", [q]) if not g.is_empty]
    if not polys:
        return None
    ring = max(polys, key=lambda g: g.area).exterior
    c = list(ring.coords)
    return "M " + " L ".join(f"{x:.4f},{y:.4f}" for x, y in c)


def pieces(geom) -> list:
    """The footprint's separate polygons, largest first. Each is written as
    its own path with a trim after it: one FillStitch holding several
    polygons sews them one after another and jumps between them without a
    trim, which left a 25 mm thread across bare fabric on tight_curves (P7-9
    gate). The engine reads one shell per fill (fill_stitch.py
    original_shape: the largest subpath is the shell, the rest holes)."""
    polys = [g for g in getattr(geom, "geoms", [geom]) if not g.is_empty]
    return sorted(polys, key=lambda g: -g.area)


def to_d(geom) -> str:
    """Path data for a (multi)polygon, every ring closed; holes as subpaths
    (the engine fills even-odd/nonzero alike for non-overlapping rings)."""
    polys = getattr(geom, "geoms", [geom])
    out = []
    for p in polys:
        for ring in [p.exterior, *p.interiors]:
            c = list(ring.coords)[:-1]
            out.append("M " + " L ".join(f"{x:.4f},{y:.4f}" for x, y in c) + " Z")
    return " ".join(out)


def params(style: str, spacing_mm: float, angle: float = ANGLE) -> dict:
    p = {"row_spacing_mm": f"{spacing_mm:g}",
         "angle": f"{angle:g}", "fill_underlay": "false"}
    # a trim after each piece: the next piece or the design starts elsewhere
    # (lib/elements/element.py trim_after)
    p["trim_after"] = "true"
    if style == "grid":
        p.update({"fill_underlay": "true", "fill_underlay_angle": f"{angle + 90:g}",
                  "fill_underlay_row_spacing_mm": f"{spacing_mm:g}"})
    return p
