"""`tools trapunto` (G-2) and `tools ripple-fill` (G-3): open fills that let
the fabric show, using the engine's own settings and stitch types."""

from __future__ import annotations

import json
import math
import re

import click
from lxml import etree

from cli_anything_inkstitch.commands.motif import (
    INKSCAPE_LABEL,
    SOURCE_ATTR,
    SVG_NS,
    _ids,
    _load_tree,
    _polygons,
    _save,
    mm_per_local_unit,
    paint,
    subpaths,
)
from cli_anything_inkstitch.errors import UserError
from cli_anything_inkstitch.output import emit
from cli_anything_inkstitch.svg.attrs import get_inkstitch, qname

# Rows closer than this cover the fabric, so nobody sees the travel under them
# and there is nothing for trapunto to do (thread is about 0.4 mm wide).
OPEN_ROW_MM = 1.0


def _by_id(tree) -> dict:
    return {e.get("id"): e for e in tree.getroot().iter()
            if isinstance(e.tag, str) and e.get("id")}


def _apply(ctx, project_path, command, mutate, dry_run) -> dict:
    if dry_run:
        payload = mutate(_load_tree(ctx, project_path))
        payload.pop("_touched", None)
        payload.pop("_removed", None)
        return payload
    return _save(ctx, project_path, command, mutate)


# -------------------------------------------------------------------- trapunto

@click.command("trapunto")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--ids", "ids_csv", required=True, help="Comma-separated fill ids.")
@click.option("--row-spacing-mm", type=click.FloatRange(0.2, 20.0), default=None,
              help="Also set the distance between rows (default: keep the fill's own).")
@click.option("--keep-underlay", is_flag=True,
              help="Keep the fill's underlay (default: off, it shows between open rows).")
@click.option("--off", is_flag=True,
              help="Take trapunto off again: back to the engine's defaults for travel "
                   "and underlay (the row spacing stays).")
@click.option("--dry-run", is_flag=True)
@click.pass_context
def trapunto(ctx, project_path, ids_csv, row_spacing_mm, keep_underlay, off, dry_run):
    """Open fills with clean fabric between the rows: travel goes round the edge.

    A fill normally hides its travel under its own rows; with rows far apart
    that travel shows. This sets the engine's "Underpath" off, so the thread
    between sections runs along the shape's outline
    (lib/elements/fill_stitch.py FillStitch.underpath, used by
    lib/stitches/tatami_fill.py build_travel_graph), and turns the underlay
    off (FillStitch.fill_underlay).
    """
    from cli_anything_inkstitch.schema.cache import load_schema
    from cli_anything_inkstitch.schema.validate import validate_param
    from cli_anything_inkstitch.svg.elements import classify
    types = load_schema()["stitch_types"]

    def mutate(tree):
        by_id = _by_id(tree)
        rows, skipped, touched = [], [], []
        for sid in _ids(ids_csv):
            elem = by_id.get(sid)
            if elem is None:
                skipped.append({"id": sid, "reason": "no element with that id"})
                continue
            kind = classify(elem)
            params = (types.get(kind) or {}).get("params") or {}
            if "underpath" not in params:
                skipped.append({"id": sid, "reason": f"a {kind} has no travel setting; trapunto "
                                "works on row fills, guided and circular fills"})
                continue
            values = {} if off else {"underpath": "false"}
            if not keep_underlay and not off:
                values["fill_underlay"] = "false"
            if row_spacing_mm is not None:
                values["row_spacing_mm"] = f"{row_spacing_mm:g}"
            values = {k: validate_param(types[kind], k, v) for k, v in values.items()}
            spacing = float(values.get("row_spacing_mm")
                            or get_inkstitch(elem, "row_spacing_mm")
                            or (params.get("row_spacing_mm") or {}).get("default") or 0.25)
            row = {"id": sid, "stitch_type": kind, "row_spacing_mm": spacing,
                   "set": values, "cleared": ["underpath", "fill_underlay"] if off else []}
            if not off and spacing < OPEN_ROW_MM:
                row["warning"] = (f"rows {spacing:g} mm apart cover the fabric, so there is nothing "
                                  "to see between them; give --row-spacing-mm 1.5 or more")
            pull = f"{get_inkstitch(elem, 'pull_compensation_mm') or ''} {get_inkstitch(elem, 'pull_compensation_percent') or ''}"
            if not off and re.search(r"[1-9]", pull):
                # adjust_shape_for_pull_compensation (lib/stitches/tatami_fill.py) redraws the edge
                # with very many points, all of them in the travel graph
                row["note"] = ("pull compensation makes the engine very slow on this fill (30 s for a "
                               "30 mm square, 2 s without); set pull_compensation_mm to 0")
            rows.append(row)
            if dry_run:
                continue
            for k in row["cleared"]:
                elem.attrib.pop(qname(k), None)
            for k, v in values.items():
                elem.set(qname(k), str(v))
            touched.append(sid)
        return {"dry_run": dry_run, "off": off, "elements": rows, "skipped": skipped,
                "_touched": touched}

    emit(ctx, _apply(ctx, project_path, f"tools trapunto --ids {ids_csv}", mutate, dry_run))


# ----------------------------------------------------------------- ripple fill

def parse_center(text: str | None):
    """None, ("pct", x, y) from "30%,70%" or ("mm", x, y) from "12,40"."""
    if text is None:
        return None
    parts = [p.strip() for p in text.split(",")]
    pct = [p.endswith("%") for p in parts]
    try:
        if len(parts) != 2 or pct[0] != pct[1]:
            raise ValueError
        x, y = (float(p.rstrip("%")) for p in parts)
        if not (math.isfinite(x) and math.isfinite(y)):
            raise ValueError
    except ValueError:
        raise UserError("--center takes X%,Y% of the shape's box (30%,70%) or X,Y in "
                        "design mm (12,40)") from None
    return ("pct" if pct[0] else "mm"), x, y


def sees_whole(poly, x: float, y: float) -> bool:
    """True when every straight line from (x, y) to the outline stays inside
    the shape: then rings drawn in towards the point stay inside too."""
    from shapely.geometry import Point, Polygon
    if poly.interiors or not poly.buffer(1e-9).contains(Point(x, y)):
        return False
    slack = poly.buffer(math.sqrt(poly.area) * 1e-3)
    ring = list(poly.exterior.coords)
    return all(slack.covers(Polygon([(x, y), a, b])) for a, b in zip(ring, ring[1:])
               if math.dist(a, b) > 1e-9)


def _ring_d(coords) -> str:
    pts = list(coords)[:-1]
    return "M " + " L ".join(f"{x:.4f},{y:.4f}" for x, y in pts) + " Z"


@click.command("ripple-fill")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--ids", "ids_csv", required=True,
              help="Comma-separated filled shapes, or ripple groups to redo.")
@click.option("--center", default=None,
              help="Where the rings close in: X%,Y% of the shape's box, or X,Y in design mm "
                   "(default: the shape's middle).")
@click.option("--spacing-mm", type=click.FloatRange(0.5, 20.0), default=None,
              help="Average distance between rings (default 2). Rings follow the outline "
                   "inwards, so they sit closer where the edge is nearer the centre.")
@click.option("--stitch-length-mm", type=click.FloatRange(0.5, 8.0), default=None,
              help="Running stitch length (default: the engine's 2.5).")
@click.option("--bean", type=click.IntRange(0, 4), default=0,
              help="Sew each stitch 1 + 2N times for a bolder line.")
@click.option("--keep-fill", is_flag=True, help="Keep the fill under the ripples.")
@click.option("--dry-run", is_flag=True)
@click.pass_context
def ripple_fill(ctx, project_path, ids_csv, center, spacing_mm, stitch_length_mm, bean,
                keep_fill, dry_run):
    """Fill shapes with ripples: rings that follow the outline in to a point.

    Uses the engine's ripple stitch on the shape's outline (one spiral, no
    jumps), its target point command as the centre, and, for shapes with holes
    or arms the rings would cross, the engine's own clipping, which runs along
    the edges between the parts. The result is a group (`<id>_ripple`); give
    that id to move the centre or change the spacing.
    """
    at = parse_center(center)
    spacing = spacing_mm or 2.0

    def mutate(tree):
        by_id = _by_id(tree)
        rows, skipped, touched, removed = [], [], [], []
        for sid in _ids(ids_csv):
            elem = by_id.get(sid)
            src = None
            if elem is not None and etree.QName(elem).localname == "g" and elem.get(SOURCE_ATTR):
                src = json.loads(elem.get(SOURCE_ATTR))
            if src and src.get("kind") == "ripple-fill":
                d, colour, transform = src["d"], src["colour"], src.get("transform")
            elif elem is not None and etree.QName(elem).localname == "path" and paint(elem, "fill"):
                src = None
                d, colour, transform = elem.get("d"), paint(elem, "fill"), elem.get("transform")
            else:
                skipped.append({"id": sid, "reason": "not a filled path (or a ripple group)"})
                continue
            polys = _polygons(subpaths(d))
            if not polys:
                skipped.append({"id": sid, "reason": "empty shape"})
                continue
            row = _ripple_one(tree, by_id, sid, elem, src, polys, d, colour, transform,
                              at if at is not None or not src else src.get("center"),
                              spacing, stitch_length_mm, bean, keep_fill, dry_run, removed)
            touched += row.pop("_paths")
            rows.append(row)
        return {"dry_run": dry_run, "elements": rows, "skipped": skipped, "_touched": touched,
                "_removed": [r for r in removed if r not in touched]}

    emit(ctx, _apply(ctx, project_path, f"tools ripple-fill --ids {ids_csv}", mutate, dry_run))


def _ripple_one(tree, by_id, sid, elem, src, polys, d, colour, transform, at, spacing,
                stitch_length_mm, bean, keep_fill, dry_run, removed) -> dict:
    from shapely.geometry import Point, Polygon
    from shapely.ops import unary_union

    from cli_anything_inkstitch.svg import commands as vc
    from cli_anything_inkstitch.svg.geometry import apply_matrix, ctm_for, invert_matrix
    from cli_anything_inkstitch.svg.units import mm_per_user_unit
    mm = mm_per_local_unit(elem)
    whole = unary_union(polys)
    x0, y0, x1, y1 = whole.bounds
    if at is None:
        # the engine's own default is the centroid (Stroke.get_ripple_target);
        # written out as a command anyway, so it can be dragged
        c = max(polys, key=lambda p: p.area).centroid
        cx, cy = c.x, c.y
    elif at[0] == "pct":
        cx, cy = x0 + (x1 - x0) * at[1] / 100, y0 + (y1 - y0) * at[2] / 100
    else:
        uu = mm_per_user_unit(tree.getroot())
        cx, cy = apply_matrix(invert_matrix(ctm_for(elem)), at[1] / uu, at[2] / uu)
    gid = sid if src else _fresh(by_id, f"{sid}_ripple")
    parts, paths = [], []
    group = None
    if not dry_run:
        if src:
            group = elem
            for node in list(group):
                removed += [n.get("id") for n in node.iter() if isinstance(n.tag, str) and n.get("id")]
                group.remove(node)
            for r in removed:
                by_id.pop(r, None)
        else:
            group = etree.Element(f"{{{SVG_NS}}}g")
            group.set("id", gid)
            group.set(INKSCAPE_LABEL, f"{sid} ripple fill")
            if transform:
                group.set("transform", transform)
            parent = elem.getparent()
            parent.insert(parent.index(elem) + 1, group)
            by_id[gid] = group
            if not keep_fill:
                parent.remove(elem)
                removed.append(sid)
        group.set(SOURCE_ATTR, json.dumps({"kind": "ripple-fill", "d": d, "colour": colour,
                                           "transform": transform, "shape": src["shape"] if src else sid,
                                           "center": at}))
    for i, poly in enumerate(sorted(polys, key=lambda p: -p.area), 1):
        ring = poly.exterior
        pts = [ring.interpolate(t / 180, normalized=True) for t in range(180)]
        dist = [p.distance(Point(cx, cy)) * mm for p in pts]
        count = max(1, round(sum(dist) / len(dist) / spacing))
        clip = not sees_whole(poly, cx, cy)
        part = {"rings": count, "clipped": clip,
                "closest_rings_mm": round(min(dist) / count, 2),
                "widest_rings_mm": round(max(dist) / count, 2),
                "center_inside": Polygon(ring).contains(Point(cx, cy))}
        parts.append(part)
        if dry_run:
            continue
        p = etree.SubElement(group, f"{{{SVG_NS}}}path")
        pid = _fresh(by_id, f"{gid}_{i}")
        p.set("id", pid)
        by_id[pid] = p
        # one closed line only: with two the ripple is spun between them
        # (lib/stitches/ripple_stitch.py _get_helper_lines), so holes go in
        # the clip instead
        p.set("d", _ring_d(ring.coords))
        p.set("style", f"fill:none;stroke:{colour};stroke-width:{0.3 / mm:.4f}")
        # readers: lib/elements/stroke.py Stroke.stroke_method, line_count,
        # running_stitch_length, bean_stitch_repeats
        p.set(qname("stroke_method"), "ripple_stitch")
        p.set(qname("line_count"), str(count))
        if stitch_length_mm:
            p.set(qname("running_stitch_length_mm"), f"{stitch_length_mm:g}")
        if bean:
            p.set(qname("bean_stitch_repeats"), str(bean))
        if i < len(polys):
            p.set(qname("trim_after"), "true")
        if clip:
            # lib/svg/clip.py get_clip_path -> lib/stitches/ripple_stitch.py
            # _route_clipped_stitches: rings are cut to the clip and joined
            # along its edge
            cp = etree.SubElement(group, f"{{{SVG_NS}}}clipPath")
            cid = _fresh(by_id, f"{pid}_clip")
            cp.set("id", cid)
            by_id[cid] = cp
            shape = etree.SubElement(cp, f"{{{SVG_NS}}}path")
            shape.set("id", _fresh(by_id, f"{cid}_shape"))
            by_id[shape.get("id")] = shape
            shape.set("d", " ".join([_ring_d(ring.coords)] + [_ring_d(r.coords) for r in poly.interiors]))
            shape.set("style", "clip-rule:evenodd;fill-rule:evenodd")
            p.set("clip-path", f"url(#{cid})")
        # Stroke.get_ripple_target reads the target_point command
        vc.attach_command(tree, p, "target_point", cx, cy)
        paths.append(pid)
    row = {"id": sid, "group": gid, "parts": parts, "spacing_mm": spacing,
           "kept_fill": bool(keep_fill and not src), "_paths": paths}
    near = min(p["closest_rings_mm"] for p in parts)
    if near < 0.4:
        row["warning"] = (f"rings are only {near:g} mm apart where the edge is nearest the centre: "
                          "thread piles up there; move the centre in or widen --spacing-mm")
    return row


def _fresh(by_id: dict, want: str) -> str:
    name, n = want, 2
    while name in by_id:
        name, n = f"{want}_{n}", n + 1
    return name
