"""`knots` command group (G-4): French knots placed one by one, along a line
or scattered in a shape. Geometry: embroidery/knots.py; the knots are manual
stitch paths, written like the motif stitches (commands/motif.py make_manual
cites the engine readers)."""

from __future__ import annotations

import json
import re

import click
from lxml import etree

from cli_anything_inkstitch.commands.motif import (
    INKSCAPE_LABEL,
    SOURCE_ATTR,
    SVG_NS,
    _ids,
    _polygons,
    make_manual,
    mm_per_local_unit,
    paint,
    subpaths,
)
from cli_anything_inkstitch.commands.open_fills import _apply, _by_id, _fresh
from cli_anything_inkstitch.embroidery import knots as K
from cli_anything_inkstitch.errors import UserError
from cli_anything_inkstitch.output import emit


@click.group("knots")
def knots():
    """French knots: single, along a line, or scattered in a shape."""


def _knot_options(f):
    for opt in reversed([
        click.option("--size-mm", type=click.FloatRange(*K.SIZE_RANGE_MM), default=K.SIZE_MM,
                     show_default=True, help="Width of one knot."),
        click.option("--layers", type=click.IntRange(1, 3), default=2, show_default=True,
                     help="Rounds of thread on top of each other: more stand higher."),
        click.option("--trims/--no-trims", default=True, show_default=True,
                     help="Trim between knots, so no thread lies on the fabric between them."),
        click.option("--dry-run", is_flag=True),
    ]):
        f = opt(f)
    return f


def _write(group, by_id, centres, colour, mm, size_mm, layers, trims) -> list[str]:
    """One manual stitch path per knot, in sewing order."""
    ids = []
    for i, (x, y) in enumerate(centres, 1):
        p = etree.SubElement(group, f"{{{SVG_NS}}}path")
        pid = _fresh(by_id, f"{group.get('id')}_{i}")
        p.set("id", pid)
        by_id[pid] = p
        pts = K.knot_points(x, y, size_mm / mm, layers=layers, turn=i * 0.7, mm=mm)
        # lib/elements/element.py trim_after
        make_manual(p, [pts], colour, 0.3 / mm,
                    {"trim_after": "true"} if trims and i < len(centres) else {})
        ids.append(pid)
    return ids


def _group(by_id, gid, label, transform):
    g = etree.Element(f"{{{SVG_NS}}}g")
    g.set("id", gid)
    g.set(INKSCAPE_LABEL, label)
    if transform:
        g.set("transform", transform)
    by_id[gid] = g
    return g


def _from_elements(ctx, project_path, ids_csv, kind, prop, centres_of, command, keep, size_mm,
                   layers, trims, dry_run):
    """Shared by `run` and `fill`: element (or earlier knot group) -> knots."""
    def mutate(tree):
        by_id = _by_id(tree)
        rows, skipped, touched, removed = [], [], [], []
        for sid in _ids(ids_csv):
            elem = by_id.get(sid)
            src = None
            if elem is not None and etree.QName(elem).localname == "g" and elem.get(SOURCE_ATTR):
                src = json.loads(elem.get(SOURCE_ATTR))
                if src.get("kind") != kind:
                    src = None
            if src:
                d, colour, transform = src["d"], src["colour"], src.get("transform")
            elif elem is not None and etree.QName(elem).localname == "path" and paint(elem, prop):
                d, colour, transform = elem.get("d"), paint(elem, prop), elem.get("transform")
            else:
                skipped.append({"id": sid, "reason": f"not a path with a {prop} colour "
                                "(or an earlier group of these knots)"})
                continue
            mm = mm_per_local_unit(elem)
            centres = centres_of(subpaths(d), mm, sid)
            if not centres:
                skipped.append({"id": sid, "reason": f"no room for a {size_mm:g} mm knot"})
                continue
            gid = sid if src else _fresh(by_id, f"{sid}_knots")
            rows.append({"id": sid, "group": gid, "knots": len(centres), "size_mm": size_mm,
                         "stitches": len(centres) * (len(K.knot_points(0, 0, size_mm, layers=layers)) - 1),
                         "trims": len(centres) - 1 if trims else 0})
            if dry_run:
                continue
            if src:
                group = elem
                for node in list(group):
                    removed.append(node.get("id"))
                    by_id.pop(node.get("id"), None)
                    group.remove(node)
            else:
                group = _group(by_id, gid, f"{sid} French knots", transform)
                group.set(SOURCE_ATTR, json.dumps({"kind": kind, "d": d, "colour": colour,
                                                   "transform": transform, "shape": sid}))
                parent = elem.getparent()
                parent.insert(parent.index(elem) + 1, group)
                if not keep:
                    parent.remove(elem)
                    removed.append(sid)
            touched.extend(_write(group, by_id, centres, colour, mm, size_mm, layers, trims))
        return {"dry_run": dry_run, "elements": rows, "skipped": skipped, "_touched": touched,
                "_removed": [r for r in removed if r and r not in touched]}
    emit(ctx, _apply(ctx, project_path, command, mutate, dry_run))


@knots.command("run")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--ids", "ids_csv", required=True,
              help="Comma-separated stroke ids, or knot groups to redo.")
@click.option("--spacing-mm", type=click.FloatRange(1.0, 100.0), default=5.0, show_default=True,
              help="Knot to knot (stretched a little so whole gaps fit).")
@click.option("--keep-line", is_flag=True, help="Keep the line under the knots.")
@_knot_options
@click.pass_context
def run_cmd(ctx, project_path, ids_csv, spacing_mm, keep_line, size_mm, layers, trims, dry_run):
    """French knots along each line, one at both ends.

    The line is replaced by a group (`<id>_knots`) unless --keep-line; give
    the group's id to change size or spacing."""
    if spacing_mm < size_mm:
        raise UserError("--spacing-mm must be at least the knot's --size-mm")

    def centres(subs, mm, _sid):
        return [c for sp in subs for c in K.along(sp["pts"], spacing_mm / mm, sp["closed"])]
    _from_elements(ctx, project_path, ids_csv, "knots-run", "stroke", centres,
                   f"knots run --ids {ids_csv}", keep_line, size_mm, layers, trims, dry_run)


@knots.command("fill")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--ids", "ids_csv", required=True,
              help="Comma-separated filled shapes, or knot groups to redo.")
@click.option("--spacing-mm", type=click.FloatRange(1.0, 100.0), default=4.0, show_default=True,
              help="Least distance knot to knot.")
@click.option("--seed", default=None, help="Another scatter (default: the shape's id).")
@click.option("--keep-fill", is_flag=True, help="Keep the fill under the knots.")
@_knot_options
@click.pass_context
def fill_cmd(ctx, project_path, ids_csv, spacing_mm, seed, keep_fill, size_mm, layers, trims,
             dry_run):
    """French knots scattered in each filled shape, wholly inside its edge.

    The shape is replaced by a group (`<id>_knots`) unless --keep-fill."""
    if spacing_mm < size_mm:
        raise UserError("--spacing-mm must be at least the knot's --size-mm")

    def centres(subs, mm, sid):
        return K.scatter(_polygons(subs), size_mm / mm, spacing_mm / mm, seed or sid)
    _from_elements(ctx, project_path, ids_csv, "knots-fill", "fill", centres,
                   f"knots fill --ids {ids_csv}", keep_fill, size_mm, layers, trims, dry_run)


@knots.command("place")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--at", "at", multiple=True, required=True,
              help="Centre of a knot, X,Y in design mm (repeatable).")
@click.option("--color", default="#c62828", show_default=True, help="Thread colour, #RRGGBB.")
@_knot_options
@click.pass_context
def place_cmd(ctx, project_path, at, color, size_mm, layers, trims, dry_run):
    """Single French knots at given places, added on top of the design."""
    from cli_anything_inkstitch.svg.units import mm_per_user_unit
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        raise UserError("--color must be #RRGGBB")
    try:
        mms = [tuple(float(v) for v in a.split(",")) for a in at]
        if any(len(p) != 2 for p in mms):
            raise ValueError
    except ValueError:
        raise UserError("--at takes X,Y in design mm, e.g. --at 12,40") from None

    def mutate(tree):
        by_id = _by_id(tree)
        root = tree.getroot()
        uu = mm_per_user_unit(root)
        gid = _fresh(by_id, "knots")
        row = {"group": gid, "knots": len(mms), "size_mm": size_mm,
               "stitches": len(mms) * (len(K.knot_points(0, 0, size_mm, layers=layers)) - 1)}
        touched = []
        if not dry_run:
            group = _group(by_id, gid, "French knots", None)
            root.append(group)
            # root user units: x / uu is the viewBox's own scale; its origin
            # is not moved, as in `ripple-fill --center`
            touched = _write(group, by_id, [(x / uu, y / uu) for x, y in mms], color, uu,
                             size_mm, layers, trims)
        return {"dry_run": dry_run, "elements": [row], "skipped": [], "_touched": touched}
    emit(ctx, _apply(ctx, project_path, "knots place", mutate, dry_run))
