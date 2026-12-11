"""`applique` command group: turn filled shapes into appliqué (P8-2).
Logic and engine readers: embroidery/applique.py."""

from __future__ import annotations

from pathlib import Path

import click
from lxml import etree

from cli_anything_inkstitch.commands._helpers import open_project
from cli_anything_inkstitch.errors import UserError
from cli_anything_inkstitch.history import document_replace, make_entry, push
from cli_anything_inkstitch.output import emit
from cli_anything_inkstitch.project import require_absolute


@click.group("applique")
def applique():
    """Appliqué: placement line, tack-down, cover satin and cutting outline."""


def _find(root, i):
    for e in root.iter():
        if isinstance(e.tag, str) and e.get("id") == i:
            return e
    return None


def _remove_groups(root, proj, ids: set[str] | None) -> list[str]:
    """Remove appliqué groups (all, or those holding any of ids) and unhide
    their fabric shapes. Returns the fabric ids restored."""
    from cli_anything_inkstitch.embroidery import applique as ap
    restored = []
    for g in [e for e in root.iter() if ap.is_applique_group(e)]:
        fabric = [s for s in (g.get(ap.MARK) or "").split(",") if s]
        if ids is not None and not ids & set(fabric):
            continue
        for leaf in g.iter():
            if isinstance(leaf.tag, str) and leaf.get("id"):
                proj.elements.pop(leaf.get("id"), None)
        g.getparent().remove(g)
        for fid in fabric:
            f = _find(root, fid)
            if f is not None:
                ap.unhide(f)
                restored.append(fid)
    return restored


def _pieces_for(root, ids):
    """[(fabric elem, [polygons in root uu])] in document order."""
    from cli_anything_inkstitch.embroidery import applique as ap
    from cli_anything_inkstitch.svg.elements import has_fill
    order = {e: n for n, e in enumerate(root.iter()) if isinstance(e.tag, str)}
    out = []
    for i in ids:
        e = _find(root, i)
        if e is None:
            raise UserError(f"no element with id={i!r} in SVG")
        if etree.QName(e).localname != "path":
            raise UserError(f"{i}: only paths can be converted (convert the object to a path first)")
        if not has_fill(e):
            raise UserError(f"{i}: has no fill; an appliqué replaces a filled shape")
        polys = ap.polygons(ap.shape_of(e))
        if not polys:
            raise UserError(f"{i}: has no area")
        out.append((e, polys))
    out.sort(key=lambda t: order[t[0]])
    return out


def _first_of(batch, col):
    """Position of a colour's first record: covers keep document order within
    a colour and colours keep the order they first appear in."""
    return next(n for n, r in enumerate(batch) if r[4] == col)


@applique.command("convert")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--ids", "ids_csv", required=True,
              help="Filled shapes to replace with fabric (comma separated).")
@click.option("--cover-width-mm", type=float, default=None,
              help="Width of the cover satin, centred on the outline (default 3.4: the "
                   "engine's appliqué font).")
@click.option("--cover-spacing-mm", type=float, default=None,
              help="Zigzag spacing of the cover (default 0.3).")
@click.option("--pull-comp-mm", type=float, default=None,
              help="Pull compensation of the cover (default 0.3).")
@click.option("--tackdown", type=click.Choice(["zigzag", "run"]), default="zigzag",
              show_default=True, help="Tack-down stitch.")
@click.option("--tackdown-width-mm", type=float, default=None,
              help="Width of the zigzag tack-down (default 1.5).")
@click.option("--tackdown-spacing-mm", type=float, default=None,
              help="Zigzag spacing of the tack-down (default 1.0).")
@click.option("--color", default=None,
              help="Cover thread (default: each shape's fill colour).")
@click.option("--tack-color", default=None,
              help="Thread for the placement lines and tack-downs, which the cover hides "
                   "(default: the first cover's thread, so no extra colour change).")
@click.option("--sequence", "seq", type=click.Choice(["together", "each"]), default="together",
              show_default=True,
              help="together: all placement lines, stop, all tack-downs, stop, all covers "
                   "(two stops in all); each: every piece on its own (two stops per piece; "
                   "for pieces that overlap, sewn in document order).")
@click.option("--cut-file", type=click.Path(), default=None,
              help="Also write the fabric pieces' outlines to this mm-unit SVG for a "
                   "cutting machine (absolute path).")
@click.option("--mirror-cut", is_flag=True,
              help="Mirror the cut file (fabric cut face down).")
@click.option("--dry-run", is_flag=True, help="Report, write nothing.")
@click.pass_context
def convert(ctx, project_path, ids_csv, cover_width_mm, cover_spacing_mm, pull_comp_mm,
            tackdown, tackdown_width_mm, tackdown_spacing_mm, color, tack_color, seq, cut_file,
            mirror_cut, dry_run):
    """Replace filled shapes with appliqué fabric.

    Writes, before the first shape: a placement line (STOP: lay the fabric),
    a tack-down (STOP: trim the fabric) and a cover satin centred on the
    outline. The shapes stay in the document hidden (not sewn); running
    convert again on them replaces the earlier conversion, `applique remove`
    brings them back.
    """
    from cli_anything_inkstitch.binary import installed_version
    from cli_anything_inkstitch.commands.params import _apply_params_to_element
    from cli_anything_inkstitch.embroidery import applique as ap
    from cli_anything_inkstitch.embroidery.overlap import uu_per_mm
    from cli_anything_inkstitch.embroidery.sequence import _paint
    from cli_anything_inkstitch.schema.cache import load_schema
    from cli_anything_inkstitch.svg.attrs import INKSCAPE_NS, SVG_NS
    from cli_anything_inkstitch.svg.elements import set_params_on
    from cli_anything_inkstitch.svg.geometry import ctm_for

    ids = [s.strip() for s in ids_csv.split(",") if s.strip()]
    cover_w = ap.COVER_WIDTH_MM if cover_width_mm is None else cover_width_mm
    cover_sp = ap.COVER_SPACING_MM if cover_spacing_mm is None else cover_spacing_mm
    pull = ap.COVER_PULL_MM if pull_comp_mm is None else pull_comp_mm
    tack_w = ap.TACKDOWN_WIDTH_MM if tackdown_width_mm is None else tackdown_width_mm
    tack_sp = ap.TACKDOWN_SPACING_MM if tackdown_spacing_mm is None else tackdown_spacing_mm
    if cover_w <= 0 or tack_w <= 0:
        raise UserError("widths must be positive")
    if tackdown == "zigzag" and tack_w >= cover_w:
        raise UserError("the tack-down must be narrower than the cover, or it shows")
    if cut_file:
        cut_file = require_absolute(cut_file, "cut-file")

    with open_project(ctx, project_path, mutate=not dry_run) as (proj, tree):
        if tree is None:
            raise UserError("project has no SVG; run `document open --svg` first")
        root = tree.getroot()
        before_xml = etree.tostring(root).decode("utf-8")
        replaced = _remove_groups(root, proj, set(ids))
        uu = uu_per_mm(root)
        items = _pieces_for(root, ids)
        first = items[0][0]
        parent = first.getparent()
        pm = ctm_for(parent)
        inv = ap.invert(pm)
        if inv is None:
            raise UserError(f"{first.get('id')}: its group's transform can't be inverted")
        # stroke widths are read through the node's composed transform
        # (EmbroideryElement.stroke_width), so write them in the parent's units
        w_scale = ap.scale_of(pm)

        # one record per outline loop: (fabric id, piece n, loop n, loop, colour)
        records, problems, cut_polys, cut_labels, cut_colors = [], [], [], [], []
        for e, polys in items:
            col = color or _paint(e, "fill") or "#000000"
            for pn, poly in enumerate(polys):
                cut_polys.append(poly)
                cut_labels.append(f"{e.get('id')}" + (f" piece {pn + 1}" if len(polys) > 1 else ""))
                cut_colors.append(_paint(e, "fill") or "#000000")
                for ln, loop in enumerate(ap.loops(poly, uu)):
                    sat = ap.ring_satin(loop, cover_w * uu, uu)
                    if sat is None:
                        problems.append({"id": e.get("id"), "piece": pn + 1, "outline": ln + 1,
                                         "why": f"too narrow somewhere for a {cover_w:g} mm "
                                                "cover; try a smaller --cover-width-mm"})
                        continue
                    records.append((e.get("id"), pn, ln, loop, col, sat))
        if problems:
            raise UserError("cannot cover every outline: " + "; ".join(
                f"{p['id']} piece {p['piece']} outline {p['outline']}: {p['why']}"
                for p in problems))

        schema = load_schema(prefer_version=installed_version(
            ctx.obj.get("binary_override") if ctx.obj else None))
        gid = ap.GROUP_PREFIX + "_".join(ids)[:60]
        group = etree.Element(f"{{{SVG_NS}}}g")
        group.set("id", gid)
        group.set(f"{{{INKSCAPE_NS}}}label", "Appliqué " + ", ".join(ids))
        group.set(ap.MARK, ",".join(e.get("id") for e, _ in items))

        # sewing order: together = phase by phase over all pieces; each = per fabric shape
        if seq == "together":
            batches = [records]
        else:
            batches = [[r for r in records if r[0] == e.get("id")] for e, _ in items]
        # placement and tack-down are hidden under the cover: one thread for
        # both (the first cover's), and covers in that thread sew first, so a
        # batch costs no colour change before its covers
        tcol = tack_color or records[0][4]
        batches = [(b, sorted(b, key=lambda r: (r[4] != tcol, _first_of(b, r[4])))) for b in batches]
        written = []

        def add(eid, label, d, style, kind, params):
            el = etree.SubElement(group, f"{{{SVG_NS}}}path")
            el.set("id", eid)
            el.set(f"{{{INKSCAPE_NS}}}label", label)
            el.set("d", d)
            el.set("style", style)
            _apply_params_to_element(el, kind, params, schema, force=True)
            proj.elements.setdefault(eid, {})["set_params"] = set_params_on(el)
            proj.elements[eid]["stitch_type"] = kind
            written.append({"id": eid, "step": label.split(" ")[0].lower(), "stitch_type": kind})

        for bn, (batch, covers) in enumerate(batches):
            tag = "" if len(batches) == 1 else f"{bn + 1}_"
            n = len(batch)
            for k, (fid, pn, ln, loop, col, _s) in enumerate(batch):
                last = k == n - 1
                add(f"{gid}_{tag}place{k + 1}", f"Placement {fid}",
                    ap.loop_d(loop, inv), f"fill:none;stroke:{tcol};stroke-width:{0.26 * uu / w_scale:.4f}",
                    "running_stitch", ap.placement_params(stop=last, trim=not last))
            for k, (fid, pn, ln, loop, col, _s) in enumerate(batch):
                last = k == n - 1
                kind, params = ap.tackdown_params(tackdown, tack_sp, stop=last, trim=not last)
                width = (tack_w if tackdown == "zigzag" else 0.26) * uu / w_scale
                add(f"{gid}_{tag}tack{k + 1}", f"Tack-down {fid}",
                    ap.loop_d(loop, inv), f"fill:none;stroke:{tcol};stroke-width:{width:.4f}",
                    kind, params)
            for k, (fid, pn, ln, loop, col, (outer, inner, rungs)) in enumerate(covers):
                add(f"{gid}_{tag}cover{k + 1}", f"Cover {fid}",
                    ap.satin_d(outer, inner, rungs, inv),
                    f"fill:none;stroke:{col};stroke-width:{0.26 * uu / w_scale:.4f}",
                    "satin_column", ap.cover_params(cover_sp, pull))

        first.addprevious(group)
        for e, _ in items:
            ap.hide(e)

        payload = {
            "group": gid, "fabric": [e.get("id") for e, _ in items],
            "replaced_previous": bool(replaced), "sequence": seq,
            "outlines": len(records), "stops": 2 * len(batches),
            "cover_width_mm": cover_w, "tackdown": tackdown,
            "tackdown_width_mm": tack_w if tackdown == "zigzag" else None,
            "tack_color": tcol, "elements": written, "dry_run": dry_run,
            "fabric_area_mm2": round(sum(p.area for p in cut_polys) / uu / uu, 1),
        }
        if cut_file:
            from shapely.affinity import scale as _scale
            mm_polys = [_scale(p, xfact=1 / uu, yfact=1 / uu, origin=(0, 0)) for p in cut_polys]
            data = ap.cut_svg(mm_polys, mirror=mirror_cut, labels=cut_labels, colors=cut_colors)
            if not dry_run:
                Path(cut_file).parent.mkdir(parents=True, exist_ok=True)
                Path(cut_file).write_bytes(data)
            payload["cut_file"] = {"path": cut_file, "pieces": len(mm_polys), "mirrored": mirror_cut}
        if not dry_run:
            push(proj.history, make_entry(
                command=f"applique convert --ids {','.join(ids)}",
                patch=document_replace(before_xml, etree.tostring(root).decode("utf-8"))))
        payload["next"] = ("preview the plan; the machine stops after the placement line (lay "
                           "the fabric) and after the tack-down (trim it)")
        emit(ctx, payload)


@applique.command("remove")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--ids", "ids_csv", default=None,
              help="Fabric shapes to restore (default: every appliqué).")
@click.pass_context
def remove(ctx, project_path, ids_csv):
    """Remove appliqué stitching and bring the filled shapes back."""
    ids = {s.strip() for s in ids_csv.split(",") if s.strip()} if ids_csv else None
    with open_project(ctx, project_path, mutate=True) as (proj, tree):
        root = tree.getroot()
        before_xml = etree.tostring(root).decode("utf-8")
        restored = _remove_groups(root, proj, ids)
        if restored:
            push(proj.history, make_entry(
                command="applique remove",
                patch=document_replace(before_xml, etree.tostring(root).decode("utf-8"))))
        emit(ctx, {"restored": restored})
