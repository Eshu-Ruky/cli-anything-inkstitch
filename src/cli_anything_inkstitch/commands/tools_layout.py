"""tools layout commands: laydown, auto-overlap/auto-knockout, letter-spacing, wide-satins (split from commands/tools.py, M-4 B7).

Import these names through `cli_anything_inkstitch.commands.tools` (it re-exports them); this module
is loaded by it, at its end."""
from __future__ import annotations
from cli_anything_inkstitch.svg.attrs import engine_bool
import click
from lxml import etree
from cli_anything_inkstitch.commands._helpers import open_project
from cli_anything_inkstitch.errors import UserError
from cli_anything_inkstitch.history import document_replace, make_entry, push
from cli_anything_inkstitch.output import emit
from cli_anything_inkstitch.svg.attrs import SVG_NS
from cli_anything_inkstitch.embroidery.fabric_presets import (
    FABRICS,
)
from cli_anything_inkstitch.commands.tools import (
    _attach_flow_guide,
    run_tool_core,
    tools,
)


# ---------------------------------------------------------------- laydown (P7-5)

@tools.command("laydown")
@click.option("--project", "project_path", type=click.Path())
@click.option("--style", type=click.Choice(["open", "grid"]), default=None,
              help="open: one direction of open rows; grid: crossed rows (towels, fleece). "
                   "Default: the project fabric's (embroidery/laydown.py PRESETS).")
@click.option("--spacing-mm", type=float, default=None,
              help="Row spacing of the laydown (default: the fabric's, 1.5-2 mm).")
@click.option("--margin-mm", type=float, default=None,
              help="How far it reaches past the design (default: the fabric's, 1-1.5 mm).")
@click.option("--bridge-mm", type=float, default=None,
              help="Gaps narrower than twice this are pressed down too (default 3; 0: follow "
                   "each shape).")
@click.option("--angle", type=float, default=None, help="Row angle, degrees (default 45).")
@click.option("--shape", type=click.Choice(["contour", "follow", "smooth", "hull"]),
              default="contour", show_default=True,
              help="Outline: contour = the design grown by the margin (the negative space "
                   "stays bare; follow is the old name); smooth = notches closed; hull = one "
                   "convex outline per separate piece.")
@click.option("--edge/--no-edge", default=True, show_default=True,
              help="Run a line round each piece just inside its edge (a clean edge instead "
                   "of the rows' staircase).")
@click.option("--color", default=None,
              help="Thread colour (default: the garment colour from the context "
                   "(garment_color, fabric_color, cap_color), else the design's first thread).")
@click.option("--remove", is_flag=True, help="Remove the laydown.")
@click.option("--dry-run", is_flag=True, help="Report, write nothing.")
@click.pass_context
def laydown(ctx, project_path, style, spacing_mm, margin_mm, bridge_mm, angle, shape, edge,
            color, remove, dry_run):
    """Sew a light open fill under the design first, so it sits on top of pile (P7-5).

    For towels, fleece and chunky knits: the laydown (knockdown) presses the
    pile flat before the design, so letters don't sink. It covers the design's
    footprint grown by a margin (one path per separate piece, each trimmed
    after), and replaces any laydown this command added before. `tools
    sequence` never moves it. Defaults follow the project fabric
    (`document set-fabric`).
    """
    from cli_anything_inkstitch.binary import installed_version
    from cli_anything_inkstitch.svg.elements import sewn_elements
    from cli_anything_inkstitch.commands.params import _apply_params_to_element
    from cli_anything_inkstitch.embroidery import laydown as ld
    from cli_anything_inkstitch.schema.cache import load_schema
    from cli_anything_inkstitch.svg.attrs import INKSCAPE_NS
    from cli_anything_inkstitch.svg.elements import set_params_on
    from cli_anything_inkstitch.svg.units import mm_per_user_unit

    with open_project(ctx, project_path, mutate=not dry_run, require_svg=True) as (proj, tree):
        root = tree.getroot()
        before_xml = etree.tostring(root).decode("utf-8")
        old = [e for e in root.iter() if isinstance(e.tag, str) and ld.is_laydown_id(e.get("id"))]
        for e in old:
            e.getparent().remove(e)
            proj.elements.pop(e.get("id"), None)
        fabric = (proj.session.get("context") or {}).get("fabric")
        p_style, p_spacing, p_margin = ld.preset(fabric)
        style = style or p_style
        spacing_mm = spacing_mm or p_spacing
        margin_mm = p_margin if margin_mm is None else margin_mm
        bridge_mm = ld.BRIDGE_MM if bridge_mm is None else bridge_mm
        angle = ld.ANGLE if angle is None else angle
        payload = {"fabric": fabric, "removed": len(old), "dry_run": dry_run}
        if remove:
            payload["laydown"] = None
        else:
            if spacing_mm < 0.8:
                raise UserError("a laydown is an open fill: --spacing-mm under 0.8 is a "
                                "normal fill, use params instead")
            mm = mm_per_user_unit(root)
            targets = list(sewn_elements(root))
            if not targets:
                raise UserError("the design has nothing to sew a laydown under")
            geom = ld.footprint(root, mm, margin_mm=margin_mm, bridge_mm=bridge_mm)
            if geom is None or geom.is_empty:
                raise UserError("could not find the design's footprint")
            geom = ld.silhouette(geom, shape, mm)
            first = targets[0][0]
            from cli_anything_inkstitch.embroidery.sequence import paints
            ctx_ = proj.session.get("context") or {}
            color_source = "option" if color else None
            if color is None:
                # the garment's colour when it is known: the margin past the art
                # shows, and in the garment's colour it disappears (one more colour
                # change). P7-9 gate: in the first thread (purple) the margin
                # framed the orange flower in purple stubs.
                for k in ("garment_color", "fabric_color", "cap_color"):
                    if ctx_.get(k):
                        color, color_source = str(ctx_[k]), f"context {k}"
                        break
            if color is None:
                color = (paints(first) or ["#000000"])[0]
                color_source = "first thread"
            others = sorted({c for e, _k in targets for c in paints(e)
                             if c.lower() != color.lower()})
            # a root child placed before the top-level branch that holds the first art
            # element: it sews first (iterate_nodes: document order) and needs no transform
            top = first
            while top.getparent() is not root:
                top = top.getparent()
            schema = load_schema(prefer_version=installed_version(
                ctx.obj.get("binary_override") if ctx.obj else None))
            ids = []
            for n, piece in enumerate(ld.pieces(geom)):
                el = etree.Element(f"{{{SVG_NS}}}path")
                pid = ld.LAYDOWN_ID if n == 0 else f"{ld.LAYDOWN_ID}_part{n}"
                el.set("id", pid)
                el.set(f"{{{INKSCAPE_NS}}}label", ld.LAYDOWN_LABEL)
                el.set("d", ld.to_d(piece))
                el.set("style", f"fill:{color};stroke:none")
                top.addprevious(el)
                _apply_params_to_element(el, None, ld.params(style, spacing_mm, angle), schema,
                                         force=True)
                proj.elements.setdefault(pid, {})["set_params"] = set_params_on(el)
                proj.elements[pid]["stitch_type"] = "auto_fill"
                ids.append(pid)
                ed = ld.edge_d(piece, mm) if edge else None
                if ed:
                    # the fill ends nearest the edge's start (fill_stitch.py
                    # get_ending_point), so only the edge carries the trim
                    el.attrib.pop("{http://inkstitch.org/namespace}trim_after", None)
                    proj.elements[pid]["set_params"] = set_params_on(el)
                    eid = f"{pid}_edge"
                    e2 = etree.Element(f"{{{SVG_NS}}}path")
                    e2.set("id", eid)
                    e2.set(f"{{{INKSCAPE_NS}}}label", ld.LAYDOWN_LABEL + " edge")
                    e2.set("d", ed)
                    e2.set("style", f"fill:none;stroke:{color};stroke-width:0.26")
                    top.addprevious(e2)
                    _apply_params_to_element(e2, None, {"trim_after": "true"}, schema,
                                             force=True)
                    proj.elements.setdefault(eid, {})["set_params"] = set_params_on(e2)
                    proj.elements[eid]["stitch_type"] = "running_stitch"
                    ids.append(eid)
            area_mm2 = geom.area * mm * mm
            payload["laydown"] = {
                "id": ld.LAYDOWN_ID, "pieces": ids, "style": style, "spacing_mm": spacing_mm,
                "margin_mm": margin_mm, "bridge_mm": bridge_mm, "angle": angle,
                "shape": shape, "edge": edge, "color": color, "color_source": color_source, "area_mm2": round(area_mm2, 1),
                # rough: one stitch per 3 mm of row (the default max stitch length) per row
                "approx_stitches": int(area_mm2 / spacing_mm / 3.0 * (2 if style == "grid" else 1)),
            }
            if color_source == "first thread" and others:
                payload["warnings"] = [
                    f"the laydown's {margin_mm:g} mm margin shows in {color} around art of "
                    f"other colours ({', '.join(others[:6])}); sew it in the garment's colour: "
                    "--color, or document set-context --set garment_color=#rrggbb"]
        if (not remove or old) and not dry_run:   # dry run: open_project saves nothing
            push(proj.history, make_entry(
                command="tools laydown" + (" --remove" if remove else ""),
                patch=document_replace(before_xml, etree.tostring(root).decode("utf-8"))))
        payload["next"] = ("preview the plan: the laydown sews first; on towels add a "
                           "water-soluble topping too")
        emit(ctx, payload)


# --- P7-2 / P7-3: automatic overlaps and knockouts (embroidery/overlap.py) ---------------------

def _overlap_fabric(proj, fabric):
    """--fabric, else the project's fabric context (P7-1), else standard."""
    name = fabric or ((proj.session.get("context") or {}).get("fabric")) or "standard"
    if name not in FABRICS:
        raise UserError(f"unknown fabric {name!r}; one of {', '.join(FABRICS)}")
    return name


def _overlap_run(ctx, project_path, mode, ids, fabric, margin_mm, dry_run, verify=False,
                 min_width_mm=None, **kw):
    from cli_anything_inkstitch.embroidery import overlap as ov
    with open_project(ctx, project_path, mutate=not dry_run) as (proj, tree):
        root = tree.getroot()
        fname = _overlap_fabric(proj, fabric)
        uu = ov.uu_per_mm(root)
        items = ov.collect(root, set(ids) if ids else None)
        if min_width_mm:
            ov.leave_narrow_whole(items, min_width_mm, uu)
        planner = ov.plan_overlaps if mode == "overlap" else ov.plan_knockouts
        changes, skipped = planner(items, FABRICS[fname], margin_mm=margin_mm, uu=uu, **kw)
        rejected = []
        if verify and changes:
            from cli_anything_inkstitch.binary import discover
            binary = discover(None, proj.session)
            if binary is None:
                raise UserError("auto-knockout checks each cut with the Ink/Stitch binary, "
                                "which wasn't found; pass --no-verify to cut without the check")
            changes, rejected = ov.verify_knockouts(binary, root, items, changes)
        payload = {"fabric": fname, "dry_run": dry_run, "changes": ov.describe(changes, uu)}
        if rejected:
            payload["not_worth_it"] = ov.describe(rejected, uu)
        if skipped:
            payload["skipped"] = skipped
        if changes and not dry_run:
            before_xml = etree.tostring(root).decode("utf-8")
            payload["changes"] = ov.apply(root, items, changes)
            push(proj.history, make_entry(
                command=f"tools auto-{mode} ({len(changes)} changed)",
                patch=document_replace(before_xml, etree.tostring(root).decode("utf-8"))))
        emit(ctx, payload)


@tools.command("auto-overlap")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--id", "ids", multiple=True, help="Only grow these fills (default: all).")
@click.option("--fabric", default=None,
              help="Fabric preset for the margin (default: the project's fabric context, "
                   "else standard).")
@click.option("--margin-mm", type=float, default=None,
              help="Underlap depth (default: max(fabric joint overlap, 2 x pull compensation)).")
@click.option("--touch-mm", type=float, default=0.2, show_default=True,
              help="A gap this narrow between two colours counts as touching and is closed.")
@click.option("--dry-run", is_flag=True, help="Report what would grow; change nothing.")
@click.pass_context
def auto_overlap(ctx, project_path, ids, fabric, margin_mm, touch_mm, dry_run):
    """Grow each fill under the later colours it touches (P7-2).

    Fabric pull opens a line of bare fabric where two colours meet edge to edge.
    Each fill is extended into every element of another colour sewn after it that
    it touches, by the margin, and never outside that element, so the new edge is
    always under thread. See embroidery/overlap.py.
    """
    _overlap_run(ctx, project_path, "overlap", ids, fabric, margin_mm, dry_run,
                 touch_mm=touch_mm)


@tools.command("auto-knockout")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--id", "ids", multiple=True, help="Only cut these fills (default: all).")
@click.option("--fabric", default=None,
              help="Fabric preset for the margin (default: the project's fabric context, "
                   "else standard).")
@click.option("--margin-mm", type=float, default=None,
              help="Underlap kept at the covering element's edge (default as auto-overlap).")
@click.option("--min-area-mm2", type=float, default=4.0, show_default=True,
              help="Leave smaller hidden areas alone.")
@click.option("--min-width-mm", type=click.FloatRange(min=0), default=None,
              help="Leave shapes narrower than this whole (2 x area / perimeter). Before "
                   "`shapes-to-satin`: 7, so a border ring keeps its shape and sews as satin.")
@click.option("--verify/--no-verify", default=True, show_default=True,
              help="Keep a cut only if the engine then sews fewer stitches for that element "
                   "(a small hole inside a fill can cost more travel than it saves).")
@click.option("--dry-run", is_flag=True, help="Report what would be cut; change nothing.")
@click.pass_context
def auto_knockout(ctx, project_path, ids, fabric, margin_mm, min_area_mm2, min_width_mm, verify,
                  dry_run):
    """Cut fill stitching hidden under later covering elements (P7-3).

    The area of a fill under later dense fills and satins is removed, except a
    margin band at their edges (the overlap). A fill with nothing left in view is
    removed; one cut into pieces becomes several paths. Open stitching (meander,
    tartan, cross-stitch, e-stitch, wide spacing) hides nothing. Each cut is
    kept only if the engine then sews fewer stitches for that element; the rest
    are listed under not_worth_it. See embroidery/overlap.py.
    """
    _overlap_run(ctx, project_path, "knockout", ids, fabric, margin_mm, dry_run,
                 verify=verify, min_area_mm2=min_area_mm2, min_width_mm=min_width_mm)


# --- R-1: thin lettering up to what a satin column can sew (embroidery/overlap.py thicken) ------

@tools.command("thicken")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--ids", required=True,
              help="Comma-separated filled shapes that belong together (the letters of one line). "
                   "All grow by the same amount.")
@click.option("--min-mm", type=click.FloatRange(0.1, 5.0), default=0.9, show_default=True,
              help="Stroke width to reach. Under 0.8 mm `shapes-to-satin` sews a stroke as one "
                   "line of running stitch.")
@click.option("--max-grow-mm", type=click.FloatRange(0.01, 1.0), default=0.2, show_default=True,
              help="Most a shape may grow, each side.")
@click.option("--dry-run", is_flag=True, help="Report, change nothing.")
@click.pass_context
def thicken_cmd(ctx, project_path, ids, min_mm, max_grow_mm, dry_run):
    """Grow thin filled shapes evenly so their strokes sew as satin.

    Run it once per line of lettering, before `tools shapes-to-satin`. The
    middle letter's stroke width speaks for the line, and every shape named
    grows by the same amount, so the line keeps its look. Nothing changes when
    the line is thick enough already.
    """
    from cli_anything_inkstitch.commands._helpers import require_ids
    from cli_anything_inkstitch.embroidery import overlap as ov
    wanted = [i.strip() for i in ids.split(",") if i.strip()]
    if not wanted:
        raise UserError("--ids names no shape")
    with open_project(ctx, project_path, mutate=not dry_run) as (proj, tree):
        root = tree.getroot()
        require_ids(tree, wanted)
        before_xml = etree.tostring(root).decode("utf-8")
        got = ov.thicken(root, wanted, min_mm=min_mm, max_grow_mm=max_grow_mm, write=not dry_run)
        if got["changed"] and not dry_run:
            push(proj.history, make_entry(
                command=f"tools thicken ({len(got['changed'])} shapes)",
                patch=document_replace(before_xml, etree.tostring(root).decode("utf-8"))))
        emit(ctx, {**got, "min_mm": min_mm, "dry_run": dry_run})


# --- P7-9a: wider letter spacing for small text on pile (Ruky's gate review) -------------------

def _letter_lines(root, ids=None):
    """Groups whose children are letter groups (one character each, by
    inkscape:label): our lettering (text0 > text0_l0 "B", ...) and the
    engine's lettering lines alike. Returns [(line, [letter groups])]."""
    from cli_anything_inkstitch.svg.attrs import INKSCAPE_NS
    lab = f"{{{INKSCAPE_NS}}}label"
    out = []
    for g in root.iter(f"{{{SVG_NS}}}g"):
        if ids and g.get("id") not in ids:
            continue
        kids = [k for k in g if isinstance(k.tag, str) and etree.QName(k.tag).localname == "g"]
        letters = [k for k in kids if len((k.get(lab) or "").strip()) == 1]
        if len(letters) >= 2 and len(letters) == len(kids):
            out.append((g, letters))
    return out


@tools.command("letter-spacing")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--add-mm", type=float, required=True,
              help="Space to add between neighbouring letters (negative closes them up).")
@click.option("--id", "ids", multiple=True, help="Only these text lines (group ids).")
@click.option("--dry-run", is_flag=True)
@click.pass_context
def letter_spacing(ctx, project_path, add_mm, ids, dry_run):
    """Open up (or close) the spacing of sewn lettering, each line about its centre.

    Small text on pile reads better with air between letters: the pile and
    the pull close small gaps first (P7-9 review of "EST 2026" on a towel).
    Each letter group moves sideways by a translate on the group, in its
    parent's space; the engine applies ancestor transforms to every element
    (lib/svg/path.py get_node_transform), and markers inside move with it.
    The order of letters is the document (sewing) order, which is the reading
    order for lettering.
    """
    import math

    from cli_anything_inkstitch.svg.geometry import ctm_for
    from cli_anything_inkstitch.svg.units import mm_per_user_unit

    with open_project(ctx, project_path, mutate=not dry_run, require_svg=True) as (proj, tree):
        root = tree.getroot()
        before_xml = etree.tostring(root).decode("utf-8")
        lines = _letter_lines(root, set(ids) if ids else None)
        if not lines:
            raise UserError("no lettering found: a text line is a group of letter groups, "
                            "each labelled with its character")
        mm = mm_per_user_unit(root)
        moved = []
        for line, letters in lines:
            a, b = ctm_for(line)[0], ctm_for(line)[1]
            scale = math.hypot(a, b) or 1.0
            step = add_mm / mm / scale              # in the line's own units
            n = len(letters)
            for k, g in enumerate(letters):
                dx = step * (k - (n - 1) / 2.0)
                if abs(dx) < 1e-9:
                    continue
                old = g.get("transform")
                g.set("transform", f"translate({dx:.4f},0)" + (f" {old}" if old else ""))
            moved.append({"id": line.get("id"), "letters": n,
                          "width_change_mm": round(add_mm * (n - 1), 2)})
        payload = {"add_mm": add_mm, "lines": moved, "dry_run": dry_run}
        if not dry_run:
            push(proj.history, make_entry(
                command=f"tools letter-spacing --add-mm {add_mm:g}",
                patch=document_replace(before_xml, etree.tostring(root).decode("utf-8"))))
        payload["next"] = "re-run tools laydown and tools optimize-trims --lettering: both follow the letters"
        emit(ctx, payload)


@tools.command("wide-satins")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--ids", "ids_csv", default=None,
              help="Comma-separated satin ids (default: every satin column).")
@click.option("--max-mm", type=click.FloatRange(1.0, 12.0), default=None,
              help="Longest stitch a column may sew (default 7, Wilcom's split length).")
@click.option("--to", "to", type=click.Choice(["auto", "split", "fill"]), default="auto",
              show_default=True,
              help="auto: element describe's satin-or-fill rule (a fill when the width at "
                   "least doubles along the column, else a staggered split); split or fill "
                   "forces one.")
@click.option("--dry-run", is_flag=True, help="Report the plan; change nothing.")
@click.pass_context
def wide_satins(ctx, project_path, ids_csv, max_mm, to, dry_run):
    """Sew too-wide satins without a straight seam (P7-9d).

    A satin column that sews stitches longer than --max-mm, or whose split
    lines its cuts up into a seam (the engine's default equal split, or the
    simple split), becomes either:

    * a split into equal parts whose cuts move at random by up to 40 % of a
      part every row (embroidery/wide_shapes.py split_settings): no seam, and
      no piece under 2 mm at the column's edge, where a staggered split can
      put two needle holes 0.1 mm apart; the zigzag underlay split too; or
    * a guided fill: the area between its rails, with the column's own centre
      line as guide, so the rows turn with the column (marked by the engine's
      selection_to_guide_line, as tools guide-fill does).

    Columns that already sew short stitches without a seam are left alone.
    Run params auto-spacing after a split. One history entry.
    """
    from cli_anything_inkstitch.artifact.design_model import read_design
    from cli_anything_inkstitch.svg.units import user_units_per_mm as _uu_per_mm
    from cli_anything_inkstitch.svg.path import flatten_path
    from cli_anything_inkstitch.svg.polyline import point_to_poly_dist, sample_poly
    from cli_anything_inkstitch.artifact.gate import design_mm_per_unit
    from cli_anything_inkstitch.commands._helpers import get_project_path
    from cli_anything_inkstitch.embroidery import wide_shapes as ws
    from cli_anything_inkstitch.schema.cache import load_schema
    from cli_anything_inkstitch.schema.validate import validate_param
    from cli_anything_inkstitch.svg.attrs import qname
    from cli_anything_inkstitch.svg.elements import classify, set_params_on

    max_mm = max_mm or ws.AUTO_SPLIT_MAX_MM
    design = read_design(get_project_path(ctx, project_path))
    scale = design_mm_per_unit(design)
    satins = {o["id"]: o for o in design["objects"] if o["kind"] == "satin"}
    wanted = ([s.strip() for s in ids_csv.split(",") if s.strip()] if ids_csv
              else list(satins))
    plan, skipped = [], []
    for sid in wanted:
        obj = satins.get(sid)
        if obj is None:
            skipped.append({"id": sid, "reason": "not a satin column"})
            continue
        rails = [flatten_path(r) for r in obj.get("rails") or []]
        if len(rails) != 2 or any(len(r) < 2 for r in rails):
            skipped.append({"id": sid, "reason": "needs two rails"})
            continue
        widths = sorted(point_to_poly_dist(p, rails[1]) * scale for p in sample_poly(rails[0], 24))
        inner = sorted(widths[1:-1]) if len(widths) > 4 else widths
        params = obj.get("params") or {}
        step = ws.plan_wide_satin(params, widths[len(widths) // 2], inner[0], inner[-1],
                                  max_mm=max_mm, to=to)
        entry = {"id": sid, "widest_mm": round(inner[-1], 2),
                 "narrowest_mm": round(inner[0], 2), **step}
        if step["action"] == "split":
            zz = engine_bool(params.get("zigzag_underlay"))
            values = ws.split_settings(inner[-1], max_mm, zz)
            entry["set"] = {k: v for k, v in values.items() if v != ""}
            entry["clear"] = [k for k, v in values.items() if v == "" and k in params]
        elif step["action"] == "fill":
            entry["_rails"] = rails
        plan.append(entry)

    splits = {e["id"]: {**e["set"], **{k: "" for k in e["clear"]}}
              for e in plan if e["action"] == "split"}
    fills = [e for e in plan if e["action"] == "fill"]
    payload = {"dry_run": dry_run, "max_mm": max_mm, "to": to, "split": len(splits),
               "filled": len(fills)}
    if not dry_run and (splits or fills):
        schema = load_schema()
        st_sat = schema["stitch_types"]["satin_column"]
        for values in splits.values():
            for k, v in values.items():
                if v != "":
                    validate_param(st_sat, k, v)
        st_fill = schema["stitch_types"]["guided_fill"]
        method = validate_param(st_fill, "fill_method", "guided_fill")
        strat = validate_param(st_fill, "guided_fill_strategy", "copy")
        pos = validate_param(st_fill, "stitch_position_method", "flexible_stagger")
        command = f"tools wide-satins --max-mm {max_mm:g} --to {to}"

        def apply(tree):
            root = tree.getroot()
            by_id = {e.get("id"): e for e in root.iter() if e.get("id")}
            for sid, values in splits.items():
                elem = by_id[sid]
                for k, v in values.items():
                    if v == "":
                        elem.attrib.pop(qname(k), None)
                    else:
                        elem.set(qname(k), v)
            uu = _uu_per_mm(root)
            guides = []
            for e in fills:
                elem = by_id[e["id"]]
                a, b = e["_rails"]
                ring = ws.satin_outline(a, b)
                colour = _satin_colour(elem)
                # a fill now: no satin params (lib/elements/utils/nodes.py
                # node_to_elements makes a FillStitch of any filled path
                # without satin_column); stroke off so no outline is sewn
                for k in [k for k in elem.attrib if k.startswith("{http://inkstitch.org/namespace}")]:
                    del elem.attrib[k]
                elem.set("d", "M " + " L ".join(f"{x:.3f},{y:.3f}" for x, y in ring) + " Z")
                elem.attrib.pop("fill", None)
                elem.attrib.pop("stroke", None)
                elem.set("style", f"fill:{colour};stroke:none")
                g = _attach_flow_guide(elem, by_id, uu, method, strat, True,
                                       pts=ws.centre_line(a, b), position=pos)
                e["guide"] = g.get("guide")
                if g.get("guide"):
                    guides.append(g["guide"])
            return guides

        if fills:
            def pre(tree, _ids):
                guides = apply(tree)
                return guides, {"prepared": len(guides)}
            core = run_tool_core(ctx, project_path, "selection_to_guide_line",
                                 [e["id"] for e in fills], {}, pre_process=pre)
            payload["engine"] = {k: v for k, v in core.items()
                                 if k in ("tool", "changed", "note", "engine_message")}
            with open_project(ctx, project_path, mutate=True) as (proj, tree):
                # the engine rewrote the document: keep the project's element
                # table in step with the new stitch types
                by_id = {e.get("id"): e for e in tree.getroot().iter() if e.get("id")}
                for sid in [e["id"] for e in fills] + list(splits):
                    if sid in by_id:
                        proj.elements.setdefault(sid, {})
                        proj.elements[sid]["stitch_type"] = classify(by_id[sid])
                        proj.elements[sid]["set_params"] = set_params_on(by_id[sid])
        else:
            with open_project(ctx, project_path, mutate=True) as (proj, tree):
                before = etree.tostring(tree.getroot()).decode("utf-8")
                apply(tree)
                push(proj.history, make_entry(command=command, patch=document_replace(
                    before, etree.tostring(tree.getroot()).decode("utf-8"))))
                by_id = {e.get("id"): e for e in tree.getroot().iter() if e.get("id")}
                for sid in splits:
                    proj.elements.setdefault(sid, {})["set_params"] = set_params_on(by_id[sid])
    for e in plan:
        e.pop("_rails", None)
    payload["elements"] = plan
    payload["skipped"] = skipped
    if splits:
        payload["next"] = "params auto-spacing (a split satin's spacing follows the stitch it sews)"
    emit(ctx, payload)


def _satin_colour(elem) -> str:
    """The thread colour of a satin (its stroke), for the fill it becomes."""
    from cli_anything_inkstitch.svg.cascade import specified
    colour = specified(elem, "stroke", "#000000")
    return "#000000" if colour == "none" else colour
