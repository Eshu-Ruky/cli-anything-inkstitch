"""Document units + engine correction-transform handling.

How the engine writes geometry (readers: ``lib/svg/path.py
get_correction_transform``, ``lib/svg/units.py get_viewbox_transform``):
extension tools compute paths in absolute **px space** and attach the inverse
of the ancestors' + viewBox transform so the result lands correctly.  Some
tools bake that correction into the coordinates (``auto_run``'s
``create_element`` calls ``node.apply_transform()``); others carry it as a
``transform`` attribute (``fill_to_stroke``'s ``_insert_elements`` writes
``transform=str(transform)``).  Measured on v3.3.0 in a 1-unit=1-mm document:
``fill_to_stroke`` output ``d`` values are ×3.7795 with a compensating
``transform="scale(0.264583)"`` on each path.

That document *renders* correctly — but any code that reads ``d`` without
applying ``transform`` (stitch math, coverage checks, naive exporters) sees
geometry at the wrong scale.  That failure cost a full design rebuild in the
rose-bag digitization (2026-08); two defenses came out of it:

* ``bake_transforms`` — after every engine tool, fold each path's composed
  transform into its coordinates so raw ``d`` equals effective geometry.
* px user units (viewBox dims = width/height converted at 96 px/inch) make
  the correction transform the identity in the first place;
  ``unit_scale_warning`` nudges documents toward that convention.

``check_scale_drift`` is the backstop: if a transform is dropped or
mis-composed anywhere in the chain, the art's span changes by the document
scale factor, and the tool wrappers refuse the output instead of saving it.
"""

from __future__ import annotations
from cli_anything_inkstitch.svg.attrs import engine_bool

import re

# CSS/Inkscape standard, mirrors the engine's lib/svg/units.py PIXELS_PER_MM.
PIXELS_PER_MM = 96 / 25.4

# px-per-unit factors as the engine resolves them (lib/svg/units.py
# convert_length → inkex.units.convert_unit(..., 'px')).
_UNIT_TO_PX = {
    "px": 1.0,
    "": 1.0,
    "mm": PIXELS_PER_MM,
    "cm": 10 * PIXELS_PER_MM,
    "in": 96.0,
    "pt": 96.0 / 72.0,
    "pc": 16.0,
}

_LENGTH_RE = re.compile(r"^\s*([0-9.eE+-]+)\s*([a-z%]*)\s*$")


def parse_doc_length_px(value: str | None) -> float | None:
    """Parse an SVG root width/height into px, or None if unparseable."""
    if not value:
        return None
    m = _LENGTH_RE.match(value)
    if not m:
        return None
    unit = m.group(2)
    if unit not in _UNIT_TO_PX:
        return None  # e.g. "%" — no basis for a px conversion
    try:
        return float(m.group(1)) * _UNIT_TO_PX[unit]
    except ValueError:
        return None


def document_scale(root) -> tuple[float, float] | None:
    """(sx, sy) the engine will compute for this document, or None if unknown.

    Mirrors the engine's ``lib/svg/units.py get_viewbox_transform``:
    sx = doc_width_px / viewBox_width.  A document without a viewBox or
    without parseable dimensions returns None (the engine then treats user
    units as px, which is safe).
    """
    viewbox = (root.get("viewBox") or "").replace(",", " ").split()
    if len(viewbox) != 4:
        return None
    try:
        vb_w, vb_h = float(viewbox[2]), float(viewbox[3])
    except ValueError:
        return None
    if vb_w <= 0 or vb_h <= 0:
        return None
    w_px = parse_doc_length_px(root.get("width"))
    h_px = parse_doc_length_px(root.get("height"))
    if w_px is None or h_px is None:
        return None
    sx, sy = w_px / vb_w, h_px / vb_h
    # get_viewbox_transform's aspect rule: uniform unless preserveAspectRatio
    # is "none" (min for meet, the default; max for slice)
    par = root.get("preserveAspectRatio", "xMidYMid meet")
    if par != "none":
        sx = sy = max(sx, sy) if "slice" in par else min(sx, sy)
    return sx, sy


def unit_scale_warning(root, tolerance: float = 0.01) -> str | None:
    """Human-readable note when the engine's document scale is not 1.

    In such documents engine tools write px-space coordinates with
    compensating ``transform`` attributes (see module docstring).  This
    tooling bakes those transforms after every engine call, but any external
    code reading raw ``d`` values from intermediate output sees the wrong
    scale — px user units avoid the whole hazard class.
    """
    scale = document_scale(root)
    if scale is None:
        return None
    sx, sy = scale
    if abs(sx - 1.0) <= tolerance and abs(sy - 1.0) <= tolerance:
        return None
    return (
        f"document user unit is not 1 px (engine document scale sx={sx:.4f}, "
        f"sy={sy:.4f}; engine reader lib/svg/units.py get_viewbox_transform). "
        "Engine tools write geometry in px space with compensating transform "
        "attributes in such documents (lib/svg/path.py "
        "get_correction_transform) — rendering-correct, but raw path data is "
        f"{max(sx, sy):.2f}x the user-unit scale until transforms are baked. "
        "Prefer px user units: viewBox dimensions equal to width/height "
        "converted at 96 px/inch (e.g. width='88.2mm' → viewBox 0 0 333.35 "
        "...)."
    )


def bake_transforms(tree) -> int:
    """Fold transform attributes into path coordinates; returns paths changed.

    Engine tools that don't call the engine-side ``apply_transform`` leave
    their correction transform as an attribute (fill_to_stroke does; see
    module docstring).  Raw-``d`` readers ignore it, so bake it: group
    transforms are first distributed onto children, then each path's own
    transform is applied to its coordinates and dropped.  Non-path leaves
    keep their (composed) transform attribute — still correct, just not
    bakeable here.
    """
    from cli_anything_inkstitch.svg.geometry import (
        IDENTITY,
        matrix_multiply,
        parse_transform,
        transform_d,
    )
    root = tree.getroot()

    def local(elem) -> str:
        from lxml import etree
        return etree.QName(elem.tag).localname if isinstance(elem.tag, str) else ""

    # distribute group transforms down to children (top-down so nested
    # groups compose in document order)
    changed = True
    while changed:
        changed = False
        for g in root.iter():
            if local(g) != "g" or g.get("transform") is None:
                continue
            gm = parse_transform(g.get("transform"))
            if gm != IDENTITY:
                for child in list(g):
                    if not isinstance(child.tag, str):
                        continue
                    cm = parse_transform(child.get("transform"))
                    composed = matrix_multiply(gm, cm)
                    child.set(
                        "transform",
                        "matrix(%s)" % ",".join(f"{v:.8g}" for v in composed))
            del g.attrib["transform"]
            changed = True

    baked = 0
    for elem in root.iter():
        if local(elem) != "path":
            continue
        t = elem.get("transform")
        if t is None:
            continue
        m = parse_transform(t)
        d = elem.get("d")
        if d and m != IDENTITY:
            elem.set("d", transform_d(d, m))
            baked += 1
        del elem.attrib["transform"]
    return baked


_ART_TAGS = {"path", "rect", "circle", "ellipse", "line", "polygon", "polyline"}

# shared with svg/document.py enumeration — see svg/attrs.py for the
# engine citations behind both exclusions
from cli_anything_inkstitch.svg.attrs import (  # noqa: E402
    in_nonrendered_container,
    is_command_connector,
)



def _polylines_intersect_py(a, b) -> bool:
    """Whether two polylines share a point, touching included: the engine's rail rule counts
    crossings with shapely's `intersects`, which is true for a rung that ends on a rail or passes
    through a rail's vertex (a C059 Bold "r" 8 mm rung does; counted as no crossing, the rung read
    as a rail)."""
    def orient(p, q, r):
        v = (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
        return 0 if abs(v) < 1e-12 else (1 if v > 0 else -1)

    def on(p, q, r):   # r on segment p-q, given collinear
        return (min(p[0], q[0]) - 1e-12 <= r[0] <= max(p[0], q[0]) + 1e-12
                and min(p[1], q[1]) - 1e-12 <= r[1] <= max(p[1], q[1]) + 1e-12)
    for p1, p2 in zip(a, a[1:]):
        for q1, q2 in zip(b, b[1:]):
            o1, o2 = orient(p1, p2, q1), orient(p1, p2, q2)
            o3, o4 = orient(q1, q2, p1), orient(q1, q2, p2)
            if o1 != o2 and o3 != o4 and 0 not in (o1, o2, o3, o4):
                return True
            if (o1 == 0 and on(p1, p2, q1)) or (o2 == 0 and on(p1, p2, q2)) \
                    or (o3 == 0 and on(q1, q2, p1)) or (o4 == 0 and on(q1, q2, p2)):
                return True
    return False


# Segment pairs whose bounding boxes are further apart than this (px) are skipped before the
# exact test. Far larger than any float error of the orientation products (coordinates of a few
# thousand px, segments longer than 1e-6 px), and far smaller than any real gap, so skipping them
# never changes an answer; tests/test_rail_indices_speed.py checks the two tests agree.
_SEGMENT_BOX_MARGIN = 1e-3


def _polylines_intersect(a, b) -> bool:
    """`_polylines_intersect_py`, the same answer for every input, computed with numpy on only the
    segment pairs whose boxes meet. The pure-Python double loop called `orient` 29.5 million
    times for one 100 mm wolf badge (45 satins) and made `tools sequence --branch` take 10 s;
    this version runs the identical float expressions, in the same order, on the few pairs that
    can touch. Without numpy (it ships with the trace and satin extras) the loop is used."""
    try:
        import numpy as np
    except ImportError:   # pragma: no cover - numpy comes with the satin extra
        return _polylines_intersect_py(a, b)
    if len(a) < 2 or len(b) < 2:
        return False
    A = np.asarray(a, dtype=float)[:, :2]
    B = np.asarray(b, dtype=float)[:, :2]
    p1, p2, q1, q2 = A[:-1], A[1:], B[:-1], B[1:]
    m = _SEGMENT_BOX_MARGIN
    lo_a, hi_a = np.minimum(p1, p2), np.maximum(p1, p2)
    lo_b, hi_b = np.minimum(q1, q2), np.maximum(q1, q2)
    meet = ((lo_a[:, None, 0] <= hi_b[None, :, 0] + m) & (lo_b[None, :, 0] <= hi_a[:, None, 0] + m)
            & (lo_a[:, None, 1] <= hi_b[None, :, 1] + m) & (lo_b[None, :, 1] <= hi_a[:, None, 1] + m))
    i, j = np.nonzero(meet)
    if not len(i):
        return False
    p1, p2, q1, q2 = p1[i], p2[i], q1[j], q2[j]

    def orient(p, q, r):   # same expression as _polylines_intersect_py's orient
        v = (q[:, 0] - p[:, 0]) * (r[:, 1] - p[:, 1]) - (q[:, 1] - p[:, 1]) * (r[:, 0] - p[:, 0])
        return np.where(np.abs(v) < 1e-12, 0, np.where(v > 0, 1, -1))

    def on(p, q, r):
        return ((np.minimum(p[:, 0], q[:, 0]) - 1e-12 <= r[:, 0]) & (r[:, 0] <= np.maximum(p[:, 0], q[:, 0]) + 1e-12)
                & (np.minimum(p[:, 1], q[:, 1]) - 1e-12 <= r[:, 1]) & (r[:, 1] <= np.maximum(p[:, 1], q[:, 1]) + 1e-12))
    o1, o2 = orient(p1, p2, q1), orient(p1, p2, q2)
    o3, o4 = orient(q1, q2, p1), orient(q1, q2, p2)
    cross = (o1 != o2) & (o3 != o4) & (o1 != 0) & (o2 != 0) & (o3 != 0) & (o4 != 0)
    touch = (((o1 == 0) & on(p1, p2, q1)) | ((o2 == 0) & on(p1, p2, q2))
             | ((o3 == 0) & on(q1, q2, p1)) | ((o4 == 0) & on(q1, q2, p2)))
    return bool((cross | touch).any())


def satin_rails_d(d: str) -> str | None:
    """Only the two rails of a satin column's path data, or None when the
    path has no rung subpaths to drop.

    Rung subpaths reach past the rails on purpose (the engine scales its own
    synthesized rungs 1.1x so they surely cross; auto_satin writes them out),
    so a bbox that counts them reads as growth. Measured: a 10.8 mm word
    whose old-style satins (two rails, no rungs) went through auto_satin
    came back 8.8% taller, and check_scale_drift refused it. Rail choice
    mirrors the engine reader lib/elements/satin_column.py
    `SatinColumn.rail_indices`: rails are the subpaths that cross more than
    two others (exactly one with three subpaths), else the two longest.
    """
    from cli_anything_inkstitch.svg.path import flatten_path

    from cli_anything_inkstitch.svg.path import split_subpaths
    chunks = split_subpaths(d)
    if len(chunks) <= 2:
        return None   # no rungs
    lines = [flatten_path(c) for c in chunks]
    if any(len(pl) < 2 for pl in lines):
        return None
    return " ".join(chunks[i] for i in sorted(satin_rail_indices(lines)))


def satin_rail_indices(lines) -> list[int]:
    """Which of a satin's flattened subpaths the engine reads as its rails, mirroring
    lib/elements/satin_column.py `SatinColumn.rail_indices`: with two subpaths, both; with three,
    the ones crossing exactly one other; else the ones crossing more than two others; and if that
    doesn't give exactly two, the two longest.

    Returned in INDEX order, because that is the order the engine sews them
    in: ``SatinColumn.rails`` takes ``[subpath for i, subpath in
    enumerate(filtered_subpaths) if i in rail_indices]``, so rail 0 (which
    sets the sewing direction) is the lower index whatever order
    rail_indices listed them in. The two-longest fallback used to come back
    longest first, which swapped the rails of a '#'-shaped satin."""
    import math
    lines = [list(pl) for pl in lines]
    n = len(lines)
    if n <= 2:
        return list(range(n))
    # crossing is symmetric (the test swaps the same four orientations), so each pair once
    counts = [0] * n
    for i in range(n):
        for j in range(i + 1, n):
            if _polylines_intersect(lines[i], lines[j]):
                counts[i] += 1
                counts[j] += 1
    length = [sum(math.dist(p, q) for p, q in zip(pl, pl[1:])) for pl in lines]
    if n == 3:
        rails = [i for i in range(n) if counts[i] == 1 and length[i] > 0.1]
    else:
        rails = [i for i in range(n) if counts[i] > 2 and length[i] > 0.1]
    if len(rails) != 2:
        rails = sorted(range(n), key=lambda i: -length[i])[:2]
    return sorted(rails)


def art_bbox(tree):
    """Union bbox of the design's shape geometry, in root coordinates.

    Deliberately excludes `use`/`text`/`image` and anything inside
    defs/symbol/marker containers: the engine's trim/stop command markers
    are `use` references to origin-centered symbol templates — both the
    reference placement and the template shapes would read as art growth
    (measured +9% on a small design routed with --trim), which is marker
    plumbing, not a geometry rescale.

    Also excludes command-CONNECTOR paths (inkscape:connection-start/-end,
    engine reader inkstitch/lib/commands.py is_command): they stretch from
    the command icon to its attachment point by design, and counting one
    as art overstated the rose-bag design's height by 58% — which then fed
    a resize computation (FINDINGS-stitch-geometry.md Bug 1).
    """
    from lxml import etree as _etree
    from cli_anything_inkstitch.svg.geometry import element_bbox_in_root

    boxes = []
    for elem in tree.getroot().iter():
        if not isinstance(elem.tag, str) or not elem.get("id"):
            continue
        if _etree.QName(elem.tag).localname not in _ART_TAGS:
            continue
        if is_command_connector(elem):
            continue
        if in_nonrendered_container(elem):
            continue
        rails = None
        if engine_bool(elem.get("{http://inkstitch.org/namespace}satin_column")):
            rails = satin_rails_d(elem.get("d") or "")
        d = rails if rails is not None else (
            elem.get("d") if _etree.QName(elem.tag).localname == "path" else None)
        if d is not None and not re.search(r"[Aa]", d):
            # The curve itself, not its control points (path_bbox's bound): a curved rail's
            # handles reach well past it, and an engine tool that writes the same rail as a
            # polyline (auto_satin) then read as a rescale. Measured: text-to-satin's keep-curves
            # rails on Lora "b" at 8 mm bounded 15 % wider than the letter, and the drift check
            # refused auto_satin's correct output (P1-26f; 8 census letters at 8 mm failed so).
            from cli_anything_inkstitch.svg.path import flatten_path
            from cli_anything_inkstitch.svg.geometry import IDENTITY, ctm_for, transformed_bbox
            pts = flatten_path(d)
            bb = None
            if pts:
                xs = [q[0] for q in pts]
                ys = [q[1] for q in pts]
                bb = (min(xs), min(ys), max(xs), max(ys))
                m = ctm_for(elem)
                if m != IDENTITY:
                    bb = transformed_bbox(bb, m)
        else:
            bb, _meta = element_bbox_in_root(elem)
        if bb is not None:
            boxes.append(bb)
    if not boxes:
        return None
    return (
        min(b[0] for b in boxes), min(b[1] for b in boxes),
        max(b[2] for b in boxes), max(b[3] for b in boxes),
    )


def check_scale_drift(tool_name: str, before, after, tolerance: float) -> None:
    """Raise UserError when a tool's output rescaled the art beyond tolerance.

    `before`/`after` are art bboxes (from art_bbox, transform-aware);
    tolerance is the allowed relative span deviation per axis.  Position
    shifts are deliberately NOT checked: engine tools legitimately translate
    output (px-space origin), and callers re-align; a multiplicative rescale
    is the unrecoverable failure this refuses.  With correction transforms
    intact (or baked) this never fires — it catches a transform dropped or
    mis-composed anywhere in the chain.
    """
    from cli_anything_inkstitch.errors import UserError
    if before is None or after is None:
        return
    w0, h0 = before[2] - before[0], before[3] - before[1]
    w1, h1 = after[2] - after[0], after[3] - after[1]
    for axis, s0, s1 in (("width", w0, w1), ("height", h0, h1)):
        if s0 < 2 or s1 < 2:
            continue  # too small for a meaningful ratio
        ratio = s1 / s0
        if abs(ratio - 1.0) > tolerance:
            raise UserError(
                f"{tool_name} rescaled the design ({axis} span "
                f"{s0:.1f} -> {s1:.1f} user units, x{ratio:.3f}); output "
                "discarded. Engine tools write px-space coordinates with a "
                "compensating transform (engine readers lib/svg/path.py "
                "get_correction_transform, lib/svg/units.py "
                "get_viewbox_transform); a drift like this means that "
                "transform was dropped or mis-composed. Rebuild the SVG with "
                "px user units (viewBox dimensions = width/height converted "
                "at 96 px/inch) so the correction transform is the identity, "
                "and re-run."
            )


# ---------------------------------------------------------------- P6-6 resize

# Root children that are not art: never scaled (defs holds the command-marker
# symbols, drawn at a fixed size; see scale_design).
_NOT_ART_TOP = {"defs", "metadata", "namedview", "style", "title", "desc", "script"}


def mm_per_user_unit(root) -> float:
    """mm per user unit as the engine resolves it (doc scale / PIXELS_PER_MM)."""
    scale = document_scale(root)
    sx = scale[0] if scale else 1.0
    return sx / PIXELS_PER_MM


def user_units_per_mm(root) -> float:
    """User units per mm: THE inverse of mm_per_user_unit. Every caller that
    needs a document's scale goes through this pair (no local 96/25.4 maths)."""
    return 1.0 / mm_per_user_unit(root)


def _engine_stroke_scale(m) -> float:
    """lib/elements/element.py EmbroideryElement.stroke_scale: the mean length
    of the transformed unit x and y vectors (translation removed)."""
    import math
    a, b, c, d, _e, _f = m
    return (math.hypot(a, b) + math.hypot(c, d)) / 2.0


def _inherited_style(elem, prop: str) -> str | None:
    """A presentation property as the cascade resolves it (style beats the
    attribute; the nearest ancestor that sets it wins)."""
    node = elem
    while node is not None and isinstance(node.tag, str):
        for decl in (node.get("style") or "").split(";"):
            k, _, v = decl.partition(":")
            if k.strip() == prop and v.strip():
                return v.strip()
        if node.get(prop):
            return node.get(prop).strip()
        node = node.getparent()
    return None


def _set_style(elem, prop: str, value: str) -> None:
    decls = [d for d in (elem.get("style") or "").split(";") if d.strip()]
    decls = [d for d in decls if d.partition(":")[0].strip() != prop]
    decls.append(f"{prop}:{value}")
    elem.set("style", ";".join(decls))
    if prop in elem.attrib:
        del elem.attrib[prop]


def _scale_length_attr(value: str | None, s: float) -> str | None:
    if not value:
        return value
    m = _LENGTH_RE.match(value)
    if not m:
        return value
    return f"{float(m.group(1)) * s:.6g}{m.group(2)}"


def scale_design(tree, s: float) -> dict:
    """Scale the whole design uniformly by ``s`` about the user-unit origin,
    canvas included, so the engine re-stitches the new size (P6-6).

    The stitch density does not scale: every engine length param is in mm
    (tools/svg_scale.py makes the same point for the .rde converter), so
    scaling the ELEMENTS leaves the engine to lay the same spacing over the
    new shape. What a resize does change is every decision that was made from
    a width (underlay, pull compensation, satin spacing, split); that is
    embroidery/resize.py's job, not this function's.

    Engine facts this preserves (each with its reader):

    * stroke width: ``lib/elements/element.py stroke_width`` = declared
      ``stroke-width`` x ``stroke_scale`` (the transform's mean axis scale).
      Baking a path's transform away drops that factor, so the baked path's
      ``stroke-width`` is multiplied by it. A zigzag stroke uses it as its
      width (``lib/elements/stroke.py``) and a satin under the satin threshold
      sews as running stitch by it (``Stroke`` line ``stroke_width <=
      satin_threshold``), so it must follow the geometry.
    * command markers: ``lib/commands.py Command.parse_command`` takes the
      target point from the ``<use>``'s x/y through its transform. The point
      moves with the design; the icon keeps its size (as tools/svg_scale.py
      keeps defs unscaled).
    * the canvas: width/height and viewBox scale together, so the engine's
      document scale (``lib/svg/units.py get_viewbox_transform``) is unchanged
      and mm params keep meaning mm.

    Returns {"scale", "baked_paths", "strokes_rescaled", "commands_moved"}.
    """
    from lxml import etree as _etree
    from cli_anything_inkstitch.svg.geometry import (
        apply_matrix, ctm_for, matrix_multiply, parse_transform)

    if not s > 0:
        raise ValueError("scale must be positive")
    root = tree.getroot()

    def local(e) -> str:
        return _etree.QName(e.tag).localname if isinstance(e.tag, str) else ""

    tops = [c for c in root if isinstance(c.tag, str) and local(c) not in _NOT_ART_TOP]
    # what each leaf looks like to the engine before the change
    strokes, uses = [], []
    for top in tops:
        for el in top.iter():
            if not isinstance(el.tag, str) or in_nonrendered_container(el):
                continue
            if local(el) == "path":
                sw = _inherited_style(el, "stroke-width")
                if sw is not None or _inherited_style(el, "stroke") not in (None, "none"):
                    px = parse_doc_length_px(sw or "1")
                    if px is not None:
                        strokes.append((el, px * _engine_stroke_scale(ctm_for(el))))
            elif local(el) == "use" and (el.get("{http://www.w3.org/1999/xlink}href")
                                          or el.get("href") or "").startswith("#inkstitch_"):
                m = ctm_for(el)
                xy = (float(el.get("x", 0)), float(el.get("y", 0)))
                uses.append((el, m, apply_matrix(m, *xy), xy))

    scale_m = (s, 0.0, 0.0, s, 0.0, 0.0)
    for top in tops:
        composed = matrix_multiply(scale_m, parse_transform(top.get("transform")))
        top.set("transform", "matrix(%s)" % ",".join(f"{v:.10g}" for v in composed))
    baked = bake_transforms(tree)

    for el, width_px in strokes:
        _set_style(el, "stroke-width", f"{width_px * s:.6g}")
    for el, m, (px, py), (x, y) in uses:
        a, b, c, d, _e, _f = m
        tx, ty = s * px, s * py
        e = tx - (a * x + c * y)
        f = ty - (b * x + d * y)
        el.set("transform", "matrix(%s)" % ",".join(f"{v:.10g}" for v in (a, b, c, d, e, f)))

    for attr in ("width", "height"):
        if root.get(attr):
            root.set(attr, _scale_length_attr(root.get(attr), s))
    vb = (root.get("viewBox") or "").replace(",", " ").split()
    if len(vb) == 4:
        root.set("viewBox", " ".join(f"{float(v) * s:.6g}" for v in vb))
    return {"scale": s, "baked_paths": baked, "strokes_rescaled": len(strokes),
            "commands_moved": len(uses)}


def engine_rail_indices(paths) -> tuple[int, int]:
    """Which two of a satin's flattened subpaths the engine takes as its rails, in index order (rail
    0 sets the sewing direction): svg/units.py satin_rail_indices, the one mirror of
    lib/elements/satin_column.py rail_indices + rails. A rung can be longer than the rails (a short
    crossbar), and auto_satin's output can list a rung first, so neither "the first two" nor "the
    two longest" is safe on its own."""
    if len(paths) <= 2:
        return 0, 1
    i, j = satin_rail_indices(paths)
    return i, j
