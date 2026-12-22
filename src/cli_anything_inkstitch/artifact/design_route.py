"""Editor overlay entry/exit routing: route_plan (split from artifact/design_model.py, M-4 B7).

Import these names through `cli_anything_inkstitch.artifact.design_model` (it re-exports them); this module
is loaded by it, at its end."""
from __future__ import annotations
from typing import Any
from lxml import etree
from cli_anything_inkstitch.svg.elements import classify
from cli_anything_inkstitch.svg.elements import (
    SHAPE_TAGS as _SHAPE_TAGS,
    engine_kind as _kind_of,
    is_command_plumbing as _is_command_plumbing,
    is_command_use as _is_command_use,
)
from cli_anything_inkstitch.artifact.design_model import (  # noqa: E402  staying names (loaded before this module)
    _open_locked,
    _uu_per_mm,
    read_design,
    split_subpaths,
)


def _shape_id_for(elem) -> str:
    """The id of the group a column belongs to (its logical shape), so the
    editor can tell whether every column of one shape sews as a single run.
    A satin's immediate parent <g> is its shape group (the planner writes each
    shape as a `shapeNN_sat` group of columns); with no such group the element
    stands alone and is its own shape."""
    parent = elem.getparent()
    if (parent is not None and isinstance(parent.tag, str)
            and etree.QName(parent.tag).localname == "g" and parent.get("id")):
        return parent.get("id")
    return elem.get("id")


def route_plan(project_file: str) -> dict[str, Any]:
    """Entry/exit points for every satin column, in sewing order, for the
    editor's Entry/Exit overlay.

    Each column reports where its stitching starts (`entry`) and ends (`exit`)
    in design user coordinates -- the same space as /preview and the canvas, so
    the client overlays them directly -- plus which shape group it belongs to
    and whether the travel into it from the previous column crosses bare fabric
    (`is_jump_before`). The entry/exit decision and the bare-fabric test are the
    engine's start_at_nearest_point sew-walk, shared with the trim model
    (trace.glyph_columns.route_walk / glyph_polygon), so these markers match
    what auto-route and the exposed-travel checks see. Read-only.

    Columns are walked in document order (element order IS stitch order). The
    covered area is the union of every satin band plus any fill shape, so travel
    that stays under thread is not flagged. `exposed` and the threshold are in
    millimetres. Without the geometry libraries (shapely), entry/exit still come
    back; no travel is classified as a jump.
    """
    from cli_anything_inkstitch.svg.path import flatten_path
    from cli_anything_inkstitch.svg.units import satin_parts
    from cli_anything_inkstitch.svg.geometry import apply_matrix, ctm_for
    from cli_anything_inkstitch.trace.glyph_columns import (
        EXPOSED_TRAVEL_MM,
        centre_line,
        column_ends,
        route_walk,
    )

    def _off(elem, name):
        # readers: lib/elements/satin_column.py start_at_nearest_point / end_at_nearest_point
        # (get_boolean_param, default True)
        return (elem.get(f"{{http://inkstitch.org/namespace}}{name}") or "").strip().lower() in ("false", "0", "no", "off")

    with _open_locked(project_file) as (proj, tree):
        root = tree.getroot()
        uu_per_mm = _uu_per_mm(root)
        columns: list[dict[str, Any]] = []
        fill_rings: list[list[tuple[float, float]]] = []
        for elem in root.iter():
            if not isinstance(elem.tag, str):
                continue
            if etree.QName(elem.tag).localname not in _SHAPE_TAGS:
                continue
            if _is_command_use(elem) or _is_command_plumbing(elem) or not elem.get("id"):
                continue
            d = elem.get("d")
            if not d:
                continue
            stitch_type = classify(elem)
            kind = _kind_of(elem, stitch_type)
            ctm = ctm_for(elem)
            root_pts = lambda pts: [apply_matrix(ctm, x, y) for x, y in pts]
            if kind == "satin":
                rails, _rungs = satin_parts(d)
                if len(rails) < 2:
                    continue
                left, right = (root_pts(flatten_path(r)) for r in rails)
                if len(left) < 2 or len(right) < 2:
                    continue
                columns.append({
                    "element_id": elem.get("id"),
                    "shape_id": _shape_id_for(elem),
                    "ends": column_ends(left, right),
                    "band": left + right[::-1],
                    "left": left, "right": right,
                    # end_at_nearest_point off: sewn as drawn (route_walk as_drawn)
                    "as_drawn": _off(elem, "end_at_nearest_point"),
                    "exact": _off(elem, "start_at_nearest_point"),
                })
            elif kind == "fill":
                for sub in split_subpaths(d):
                    ring = root_pts(flatten_path(sub))
                    if len(ring) >= 3:
                        fill_rings.append(ring)

    covered = None
    try:
        from shapely.geometry import Polygon
        from shapely.ops import unary_union
        polys = []
        for c in columns:
            band = c["band"]
            if len(band) >= 3:
                p = Polygon(band)
                polys.append(p if p.is_valid else p.buffer(0))
        for ring in fill_rings:
            p = Polygon(ring)
            polys.append(p if p.is_valid else p.buffer(0))
        if polys:
            covered = unary_union(polys).buffer(0.05 * uu_per_mm)
    except Exception:  # noqa: BLE001 — without geometry libs, show dots, flag no jumps
        covered = None

    ends = [c["ends"] for c in columns]
    lines = None
    if any(c["as_drawn"] for c in columns):
        try:
            lines = [centre_line(c["left"], c["right"]) for c in columns]
        except Exception:  # noqa: BLE001 — without shapely: entry at end_a, no hidden run
            lines = None
    records = route_walk(ends, covered, as_drawn=[c["as_drawn"] for c in columns],
                         centre_lines=lines, exact=[c["exact"] for c in columns])
    threshold_uu = EXPOSED_TRAVEL_MM * uu_per_mm
    rnd = lambda p: [round(p[0], 3), round(p[1], 3)]
    out = []
    for col, rec in zip(columns, records):
        exposed_mm = rec["exposed"] / uu_per_mm if uu_per_mm else 0.0
        out.append({
            "order": rec["order"],
            "shape_id": col["shape_id"],
            "element_id": col["element_id"],
            "entry": rnd(rec["entry"]),
            "exit": rnd(rec["exit"]),
            "is_jump_before": rec["exposed"] > threshold_uu,
            "exposed_mm": round(exposed_mm, 3),
        })
    # A starting_point / ending_point command wins over nearest-point routing in the engine
    # (satin_column.py _get_command_point), so the overlay shows the pinned point (checked: the engine's first stitch is the command point)
    # once Bob drags a dot or adds a start/end point (2026-11-21).
    try:
        pins = {o["id"]: o for o in read_design(project_file)["objects"]
                if (o.get("start") and not o["start"].get("legacy"))
                or (o.get("end") and not o["end"].get("legacy"))}
    except Exception:  # noqa: BLE001 — the overlay never fails over a marker
        pins = {}
    for col, rec in zip(columns, out):
        o = pins.get(col["element_id"])
        if not o:
            continue
        for role, key in (("start", "entry"), ("end", "exit")):
            h = o.get(role)
            if h and not h.get("legacy"):
                rec[key] = rnd((h["x"], h["y"]))   # the engine sews from/to the command point itself
                rec[key + "_pinned"] = True
    return {
        "columns": out,
        "viewBox": root.get("viewBox"),
        "uu_per_mm": uu_per_mm,
        "exposed_threshold_mm": EXPOSED_TRAVEL_MM,
    }
