"""tools lettering commands: shapes-to-satin, review, text-to-satin and helpers.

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
from cli_anything_inkstitch.svg.document import collapse_len_mm
from cli_anything_inkstitch.svg.units import user_units_per_mm
from cli_anything_inkstitch.svg.attrs import SVG_NS
from cli_anything_inkstitch.svg.curvefit import uu_tolerance
from cli_anything_inkstitch.embroidery.fabric_presets import (
    FABRICS,
    _schema_known,
    shape_band_width_mm,
    _lettering_satin_params,
)
from cli_anything_inkstitch.embroidery.shapes_plan import (  # noqa: F401  moved down (M-5b), used through tools
    OVERRIDE_KEYS, PlanOptions, _design_warnings, _hairline_run, _load_overrides, _median_w, _override_params,
    _sews_as_fill, _shape_warning, _thin_shape, _wide_fill_reason, geometry_hash, plan_artwork,
)
from cli_anything_inkstitch.embroidery.shapes_write import _ancestor_matrix, trim_between_shapes, write_plan  # noqa: F401
from cli_anything_inkstitch.svg.path import element_d as _element_d
from cli_anything_inkstitch.commands.tools import (
    _routed_handoffs,
    tools,
)


_SHAPE_TAGS = ("path", "circle", "ellipse", "rect", "polygon")


_NOT_ART = ("defs", "clipPath", "mask", "symbol", "pattern", "marker")


def _path_contours_mm(el, uu_per_mm: float, step_mm: float = 0.2) -> list[list[tuple[float, float]]]:
    """A filled element's subpaths as polygons in mm, y up (the planner's frame), with the
    transforms of the element and its ancestors applied. Curves are sampled every ~step_mm."""
    import svgelements as se

    m = se.Matrix()
    chain, e = [], el
    while e is not None and isinstance(e.tag, str):
        if e.get("transform"):
            chain.append(e.get("transform"))
        e = e.getparent()
    for t in chain:                      # the path's own first, then each ancestor's (svgelements:
        m = m * se.Matrix(t)             # a * b applies a, then b)
    path = se.Path(_element_d(el), transform=m)
    # Bake the transform into the coordinates: as_subpaths() hands back raw segments, so an
    # un-reified path loses it. (svgelements 1.9 has reify(), in place; the old reified() guard
    # never ran, so an EPS export's matrix(.1,0,0,-.1,...) on every path planned a 70 mm emblem at
    # 640 mm: North Stars, Thready's overfit check 11/15.)
    path.reify()
    out = []
    for sp in path.as_subpaths():
        sp = se.Path(sp)
        if not len(sp):
            continue
        n = max(16, int(sp.length() / (step_mm * uu_per_mm)))
        pts = []
        for i in range(n):
            q = sp.point(i / n)
            pts.append((q.x / uu_per_mm, -q.y / uu_per_mm))
        if len(pts) >= 3:
            out.append(pts)
    out.sort(key=lambda c: -abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(c, c[1:] + c[:1]))))
    return out


def _route(ctx, proj, tree, id_sets: list[list[str]]) -> None:
    """engine_tools.route_groups on the open project, in place. Each id set is
    one letter's or shape's satins, which share a parent group."""
    if not id_sets:
        return
    from cli_anything_inkstitch.binary import require
    from cli_anything_inkstitch.checkpoints import record_checkpoint
    from cli_anything_inkstitch.engine_tools import route_groups
    from cli_anything_inkstitch.svg.document import find_by_id
    record_checkpoint(proj, tree, "auto: before auto_satin", auto=True)
    groups = {find_by_id(tree, ids[0]).getparent().get("id"): ids for ids in id_sets}
    before_xml = etree.tostring(tree.getroot()).decode("utf-8")
    routed = route_groups(require(ctx.obj.get("binary_override"), proj.session),
                          proj.svg_path, tree, groups)
    push(proj.history, make_entry(
        command=f"tools auto_satin ({len(groups)} group(s))",
        patch=document_replace(before_xml, etree.tostring(routed.getroot()).decode("utf-8"))))
    tree._setroot(routed.getroot())


def _filled_shapes(root, want):
    """(element, fill) for every visible filled shape to digitize, in drawing order. A fill set by
    a CSS class (design-program exports) counts; shapes in defs/clip paths/masks and hidden layers
    don't; satins already planned are skipped."""
    from cli_anything_inkstitch.svg.attrs import qname
    from cli_anything_inkstitch.trace import shape_prep as sp

    sat = qname("satin_column")
    out = []
    for el in root.iter(*[f"{{{SVG_NS}}}{t}" for t in _SHAPE_TAGS]):
        if want is not None and el.get("id") not in want:
            continue
        if any(etree.QName(a).localname in _NOT_ART for a in el.iterancestors() if isinstance(a.tag, str)):
            continue
        fill = sp.element_fill(el)
        if engine_bool(el.get(sat)) or not fill or sp.hidden(el):
            if want is not None:
                raise UserError(f"{el.get('id')}: not a visible filled shape")
            continue
        out.append((el, fill))
    return out


def _doc_mm_frame(root, uu_per_mm):
    """(to_doc_mm, from_doc_mm) between the planner's frame (root user units / uu_per_mm, y up)
    and document mm (x right, y down from the viewBox's top-left), the frame review and
    --overrides use."""
    vb = (root.get("viewBox") or "0 0 0 0").replace(",", " ").split()
    vx, vy = (float(vb[0]), float(vb[1])) if len(vb) == 4 else (0.0, 0.0)
    ox, oy = vx / uu_per_mm, vy / uu_per_mm
    return (lambda p: (p[0] - ox, -p[1] - oy)), (lambda p: (p[0] + ox, -(p[1] + oy)))


@tools.command("shapes-to-satin")
@click.option("--project", "project_path", type=click.Path())
@click.option("--ids", default=None,
              help="Comma-separated ids of filled shapes to convert (default: every visible filled "
                   "shape that isn't already a satin).")
@click.option("--fallback", type=click.Choice(["fill", "satin"]), default="fill", show_default=True,
              help="A shape whose plan fails its check: keep it as its fill, or use the failing "
                   "satin plan anyway.")
@click.option("--joints", type=click.Choice(["knockout", "mitre", "auto"]), default="knockout", show_default=True,
              help="Where two shapes of one thread overlap (a V drawn as two strokes): knockout tucks the "
                   "later one 0.3 mm under the first; mitre cuts both on the V's bisector; auto mitres only a "
                   "wide symmetric V (both strokes >= 6 mm, within 20 %) and knocks out the rest.")
@click.option("--fabric", type=click.Choice(sorted(FABRICS)), default=None,
              help="Satin spacing, pull compensation and underlay ladder for this fabric (FABRICS). "
                   "Default: the project's fabric (document set-fabric), else standard.")
@click.option("--pull-comp-mm", type=float, default=None,
              help="Pull compensation, mm (default: the fabric preset's, 0.2 for standard/twill).")
@click.option("--travel", type=click.Choice(["trim", "route", "leave"]), default="trim", show_default=True,
              help="Travel between a shape's columns that would cross bare fabric: trim it (the "
                   "columns stay whole), route the shape through the engine's auto_satin (no trim, "
                   "but it cuts columns where they cross, adding seams), or leave it.")
@click.option("--route/--no-route", default=None, hidden=True,
              help="Old spelling: --route = --travel route, --no-route = --travel leave.")
@click.option("--one-column/--no-one-column", default=True, show_default=True,
              help="Join columns that meet end to end with no drawn corner (one stroke the planner "
                   "cut in two, as an S at its bowls) into one column whose rails follow the outline.")
@click.option("--end-style", type=click.Choice(["path", "ease", "engine"]), default="path",
              show_default=True,
              help="Free slanted or pointed column ends (a V's point, a Y's arms): path keeps the "
                   "stitches at the end cut's slant for 4 mm, then turns them square over the next "
                   "~15 mm (crisp points); ease starts that turn right at the tip; engine leaves the "
                   "planner's rungs. Where holding the slant would fan the stitches, the end is left.")
@click.option("--spread-turns/--no-spread-turns", default=True, show_default=True,
              help="Tilt the rungs into tight turns so the inner ends spread along the inner curve "
                   "instead of pinching at one point (the inside of an S's bowl).")
@click.option("--tidy-joins/--no-tidy-joins", default=True, show_default=True,
              help="Where columns meet: every butting end is laid flat along the edge it meets and runs "
                   "--joint-overlap-mm under it (deep overlaps cut back, short ends run on), the column "
                   "on top sews after the one tucked under it, and bare wedges at junctions are closed "
                   "by running the nearest end on into its neighbour.")
@click.option("--joint-overlap-mm", type=float, default=None,
              help="How far a column's end runs under the column it butts into (laid flat along its "
                   "edge; that one sews on top). Default: the fabric preset's (0.4 mm; more on knit and "
                   "fleece, which pull apart). 0 butts the ends exactly on the edge. Per shape: the "
                   "override key joint_overlap_mm.")
@click.option("--one-pass/--no-one-pass", default=True, show_default=True,
              help="Sew every satin in one pass: end_at_nearest_point off (the engine default splits a "
                   "column's top layer to finish near the next element, a seam mid-column), each column "
                   "oriented to finish nearest the next one, a trim where a handoff would jump (> 3 mm) "
                   "or cross bare fabric, and columns after a trim starting exactly at their end. "
                   "Not with --travel route (auto_satin re-orders the columns).")
@click.option("--merge-colors-de", type=float, default=None,
              help="Fills closer than this CIEDE2000 distance sew as one thread (default "
                   f"{8.0:g}; 0 keeps every fill its own thread).")
@click.option("--max-colors", type=int, default=None,
              help="Also merge the closest threads until at most this many are left.")
@click.option("--keep-order", is_flag=True,
              help="Sew shapes in drawing order instead of one block per thread.")
@click.option("--keep-duplicates", is_flag=True,
              help="Digitize shapes hidden under an identical later shape too.")
@click.option("--overrides", "overrides_path", type=click.Path(exists=True, dir_okay=False), default=None,
              help="JSON: shape id (or sha:<hash> from the report) → {split: \"none\" | [[x, y], ...], "
                   "seam: [x, y], rungs: [[[x1, y1], [x2, y2]], ...], underlay, density_mm, pull_comp_mm, "
                   "short_stitch_inset, short_stitch_distance_mm, angle, stitch: fill|satin, reason}. "
                   "Points are document mm, x right, y down from the page's top-left (as tools review "
                   "reports them).")
@click.option("--cases", "cases_path", type=click.Path(dir_okay=False), default=None,
              help="Append each applied override (shape hash, override, reason, outline, result) to "
                   "this JSON-lines file, a fixture for planner tests (default: next to the project).")
@click.option("--keep-curves/--no-keep-curves", default=True, show_default=True,
              help="Write each column with a few explicit rungs and bezier rails (a handful of "
                   "handles in the editor) instead of one rail node per stitch pair.")
@click.option("--wide-as-fill/--no-wide-as-fill", default=True, show_default=True,
              help="Keep a shape as its fill when a column is over 7 mm wide and its width at least "
                   "doubles along it (a disc, a wedge): the satin-or-fill rule of `element describe` "
                   "width_advice (embroidery/wide_shapes.py). Override per shape: stitch: satin.")
@click.pass_context
def shapes_to_satin(ctx, project_path, ids, fallback, fabric, pull_comp_mm, travel, route, one_column,
                    spread_turns, end_style, tidy_joins, joint_overlap_mm, one_pass, merge_colors_de, max_colors, keep_order, keep_duplicates, overrides_path,
                    cases_path, keep_curves, wide_as_fill=True, joints="knockout"):
    """Digitize filled artwork shapes (a logo) as per-stroke satin columns.

    The planner that text-to-satin uses for letters, applied to any filled
    outline: each shape is cut into strokes at its junctions, each stroke
    becomes a satin column with its rails paired by construction, and the
    shape is checked against its outline (bare area, overhang, overlap,
    crossed pairs). A shape that fails stays a fill (--fallback fill).

    Before planning, the art is cleaned the way a digitizer would
    (trace/shape_prep.py): fills set by CSS classes are read, a shape hidden
    under an identical later copy is dropped (exports often draw the art
    twice), fills a few ΔE apart become one thread, and each thread sews as
    one block wherever that doesn't change which shape lies on top. The
    report lists every drop and merge. Each shape's columns carry its
    thread colour, with a trim after each shape. Underlay, pull compensation
    and split satin are chosen per column as for lettering.
    """
    from cli_anything_inkstitch.binary import installed_version
    from cli_anything_inkstitch.schema.cache import load_schema

    schema = load_schema(prefer_version=installed_version(
        ctx.obj.get("binary_override") if ctx.obj else None))
    want = {i.strip() for i in ids.split(",")} if ids else None
    if route is not None:
        travel = "route" if route else "leave"
    with open_project(ctx, project_path, mutate=True) as (proj, tree):
        if fabric is None:   # Auto Fabric (P7-1): the project's fabric
            fabric = (proj.session.get("context") or {}).get("fabric")
            if fabric not in FABRICS:
                fabric = "standard"
        if tree is None:
            raise UserError("the project has no SVG: document open --svg first")
        root = tree.getroot()
        uu_per_mm = user_units_per_mm(root)
        before_xml = etree.tostring(root).decode("utf-8")
        targets = _filled_shapes(root, want)
        if want is not None and len(targets) != len(want):
            missing = want - {el.get("id") for el, _ in targets}
            raise UserError(f"no such filled shape(s): {', '.join(sorted(missing))}")
        for k, (el, _) in enumerate(targets):          # circles etc. from exports may have no id
            if not el.get("id"):
                el.set("id", f"shape{k}")
        to_doc, from_doc = _doc_mm_frame(root, uu_per_mm)
        opts = PlanOptions(
            fabric=fabric, fallback=fallback, joints=joints, travel=travel, one_column=one_column,
            end_style=end_style, spread_turns=spread_turns, tidy_joins=tidy_joins,
            joint_overlap_mm=joint_overlap_mm, one_pass=one_pass, merge_colors_de=merge_colors_de,
            max_colors=max_colors, keep_order=keep_order, keep_duplicates=keep_duplicates,
            wide_as_fill=wide_as_fill, trim_mm=collapse_len_mm(tree))
        plan = plan_artwork([(el.get("id"), fill, _path_contours_mm(el, uu_per_mm)) for el, fill in targets],
                            opts, _load_overrides(overrides_path) if overrides_path else {}, to_doc, from_doc)
        for i in plan.dropped:
            targets[i][0].getparent().remove(targets[i][0])
        written = write_plan(plan, [targets[i][0] for i in plan.kept], root, schema, uu_per_mm, to_doc,
                             pull_comp_mm=pull_comp_mm, keep_curves=keep_curves)
        push(proj.history, make_entry(command="tools shapes-to-satin",
                                      patch=document_replace(before_xml, etree.tostring(root).decode("utf-8"))))
    with open_project(ctx, project_path, mutate=True) as (proj, tree):
        _route(ctx, proj, tree, written.to_route)
        root = tree.getroot()
        before_xml = etree.tostring(root).decode("utf-8")
        trim_between_shapes(root, written, schema)
        push(proj.history, make_entry(command="tools shapes-to-satin (trims between shapes)",
                                      patch=document_replace(before_xml, etree.tostring(root).decode("utf-8"))))
    if written.cases:
        _save_cases(ctx, project_path, cases_path, written.cases)
    emit(ctx, _shapes_payload(plan, written, overrides_given=bool(overrides_path)))


def _save_cases(ctx, project_path, cases_path, cases: list[dict]) -> None:
    """Append the applied overrides to the cases file (--cases, else next to the project)."""
    import datetime
    import json
    from pathlib import Path

    from cli_anything_inkstitch.commands._helpers import get_project_path
    # the project comes from the subcommand's --project or the global one:
    # Path(".").with_suffix raised ValueError when only the global was given
    path = (Path(cases_path) if cases_path else
            Path(get_project_path(ctx, project_path)).with_suffix(".override_cases.jsonl"))
    stamp = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    with open(path, "a", encoding="utf-8") as fh:
        for case in cases:
            fh.write(json.dumps({"when": stamp, **case}) + "\n")


def _shapes_payload(plan, written, overrides_given: bool) -> dict:
    """What shapes-to-satin reports: each shape in sewing order, and the design as a whole."""
    report = written.report
    sewn_threads = [r["thread"] for r in report]
    blocks = [t for k, t in enumerate(sewn_threads) if k == 0 or t != sewn_threads[k - 1]]
    warnings = _design_warnings(plan.planned, plan.fill_of, plan.run_of, plan.polys)
    payload = {"shapes": report, "failed_plans": [r["shape"] for r in report if not r["plan_ok"]],
               "routed_shapes": len(written.to_route), "trims_added": written.trims_added,
               "satin_tips_cut": written.tips_cut,
               **({"knockouts": plan.knockouts} if plan.knockouts else {}),
               **({"thin_column_shapes": [r["shape"] for r in report if r.get("warning")]}
                  if any(r.get("warning") for r in report) else {}),
               **({"design_warnings": warnings} if warnings else {}),
               "duplicates_dropped": plan.duplicates,
               "threads": sorted(set(sewn_threads)),
               "color_merges": plan.threads.merges,
               "color_changes": max(0, len(blocks) - 1),
               **({"overrides_applied": len(written.cases)} if overrides_given else {}),
               "sew_order": "keep" if plan.opts.keep_order else FABRICS[plan.opts.fabric]["order"],
               **({"thread_order_splits": plan.order_splits} if plan.order_splits else {})}
    if written.skipped:
        payload["params_skipped"] = {"names": sorted(written.skipped),
                                     "why": "the loaded schema doesn't know them (run with the engine source mined)"}
    if written.param_errors:
        payload["param_errors"] = written.param_errors
    return payload


@tools.command("review")
@click.option("--project", "project_path", type=click.Path())
@click.option("--out", "out_png", type=click.Path(dir_okay=False), default=None,
              help="Draw the stitch plan with every flag circled and numbered (PNG).")
@click.option("--zoom", "zoom_shape", default=None,
              help="Crop the drawing to one shape's flags (its id) at a larger scale.")
@click.option("--warn", type=float, default=20.0, show_default=True,
              help="Density flag level, needle penetrations per mm².")
@click.pass_context
def review(ctx, project_path, out_png, zoom_shape, warn):
    """List a digitized design's problem areas by shape, and draw them.

    The review half of the shapes-to-satin loop: fans, hard seams and ring
    seams in the satin columns, density hot spots and long stitches in the
    engine's stitch plan, and the thread count and colour changes. Each flag
    gives the shape id and where it is in document mm (x right, y down from
    the page's top-left), which is what shapes-to-satin --overrides takes.
    Read-only.
    """
    import math as _m

    from cli_anything_inkstitch.artifact.design_model import extract_stitch_blocks, stitch_plan_svg
    from cli_anything_inkstitch.svg.attrs import qname
    from cli_anything_inkstitch.svg.units import document_scale
    from cli_anything_inkstitch.trace import review as rv

    with open_project(ctx, project_path, require_svg=True) as (proj, tree):
        root = tree.getroot()
        scale = document_scale(root) or (1.0, 1.0)
        uu_per_mm = user_units_per_mm(root)
        vb = (root.get("viewBox") or "0 0 0 0").replace(",", " ").split()
        vx, vy = (float(vb[0]), float(vb[1])) if len(vb) == 4 else (0.0, 0.0)
        to_mm = lambda p: ((p[0] - vx) / uu_per_mm, (p[1] - vy) / uu_per_mm)
        sat = qname("satin_column")
        by_shape: dict = {}
        for el in root.iter(f"{{{SVG_NS}}}path"):
            if not engine_bool(el.get(sat)):
                continue
            pairs = rv.satin_pairs(el.get("d") or "", step=0.5 * uu_per_mm)
            if pairs is None:
                continue
            closed = _m.dist(pairs[0][0], pairs[-1][0]) < 0.5 * uu_per_mm and len(pairs) > 4 and \
                _m.dist(pairs[0][1], pairs[-1][1]) < 0.5 * uu_per_mm
            by_shape.setdefault(rv.shape_of(el), []).append((el.get("id"), pairs, closed))
        outlines = {}
        for g in root.iter(f"{{{SVG_NS}}}g"):
            if g.get("data-outline-mm") and (g.get("id") or "").endswith("_sat"):
                outlines[g.get("id")[:-4]] = [[tuple(map(float, xy.split(","))) for xy in ring.split()]
                                              for ring in g.get("data-outline-mm").split(";") if ring.strip()]
    flags = rv.column_flags(by_shape, to_mm, outlines)
    bodies = []
    from shapely.geometry import Point, Polygon
    for shape, cols in by_shape.items():
        for _, pairs, _ in cols:
            ring = [to_mm(l) for l, _ in pairs] + [to_mm(r) for _, r in reversed(pairs)]
            poly = Polygon(ring)
            bodies.append((shape, poly if poly.is_valid else poly.buffer(0)))

    def nearest(pt):
        if not bodies:
            return "?"
        return min(bodies, key=lambda b: b[1].distance(Point(pt)))[0]

    from cli_anything_inkstitch.commands._helpers import get_project_path
    blocks = extract_stitch_blocks(stitch_plan_svg(str(get_project_path(ctx, project_path)),
                                                   binary_override=(ctx.obj or {}).get("binary_override")))["blocks"]
    # the plan is in px with the viewBox origin taken off after scaling (measured: a 305 mm design's
    # plan spans 305 mm x 96/25.4 px and its corner sits at origin x scale - origin); back to user units
    plan_mm = lambda p: to_mm(((p[0] + vx) / scale[0], (p[1] + vy) / scale[1]))
    sflags, totals = rv.stitch_flags(blocks, plan_mm, nearest, warn=warn)
    flags += sflags
    order = {"hard_seam": 0, "fan": 1, "density": 2, "long_stitch": 3, "ring_seam": 4, "turn": 5}
    flags.sort(key=lambda f: (order.get(f["kind"], 9), f["shape"]))
    for n, f in enumerate(flags, 1):
        f["n"] = n
    counts: dict = {}
    for f in flags:
        counts[f["kind"]] = counts.get(f["kind"], 0) + 1
    payload = {**totals, "flag_counts": counts, "flags": flags}
    if out_png:
        box = None
        if zoom_shape:
            mine = [b for s_, b in bodies if s_ == zoom_shape]
            if not mine:
                raise UserError(f"--zoom {zoom_shape}: no satin columns for that shape")
            from shapely.ops import unary_union
            x0, y0, x1, y1 = unary_union(mine).bounds
            box = (x0 - 3, y0 - 3, x1 + 3, y1 + 3)
        rv.render(blocks, plan_mm, flags, out_png, px_per_mm=14.0 if box else 4.0, box=box)
        payload["image"] = out_png
    emit(ctx, payload)


@tools.command("text-to-satin")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--font", "font_path", type=click.Path(exists=True, dir_okay=False),
              required=True, help="TrueType/OpenType font file.")
@click.option("--text", required=True, help="One line of text.")
@click.option("--height-mm", type=float, required=True,
              help="Capital height in mm (the font's cap height, as "
                   "EmbroideryStudio's lettering Height).")
@click.option("--wght", type=float, default=None,
              help="Weight for a variable font (e.g. 600).")
@click.option("--letter-spacing-pct", type=float, default=None,
              help="Extra space between letters, % of the height.")
@click.option("--width-mm", type=float, default=None,
              help="Fit the text to this ink width by letter spacing "
                   "(overrides --letter-spacing-pct).")
@click.option("--cx-mm", type=float, default=None,
              help="Centre of the text, mm from the document's left edge "
                   "(default: the page centre).")
@click.option("--cy-mm", type=float, default=None,
              help="Centre of the text, mm from the document's top edge.")
@click.option("--rotate-deg", type=float, default=0.0,
              help="Counter-clockwise tilt in degrees (+5 = slight upward tilt).")
@click.option("--merge-joins", is_flag=True,
              help="Script fonts: union touching letters and plan each "
                   "connected piece as one shape, so joins are one stroke.")
@click.option("--fallback", type=click.Choice(["fill", "satin"]), default="fill",
              show_default=True,
              help="A letter whose plan fails its check: tatami fill of the "
                   "outline, or keep the failing satin plan anyway.")
@click.option("--color", default="#ffffff", show_default=True)
@click.option("--pull-comp-mm", type=float, default=0.2, show_default=True)
@click.option("--auto-params/--no-auto-params", default=True, show_default=True,
              help="Underlay, pull compensation and split satin chosen per "
                   "column (see _lettering_satin_params).")
@click.option("--one-pass/--no-one-pass", default=True, show_default=True,
              help="Sew every satin in one pass (as shapes-to-satin): end_at_nearest_point off, each "
                   "column oriented to finish nearest the next, a trim where a handoff inside a letter "
                   "would jump (> 3 mm) or cross bare fabric, columns after a trim starting exactly at "
                   "their start. Letters routed through auto_satin keep its order and direction.")
@click.option("--route/--no-route", default=True, show_default=True,
              help="Route letters whose planned order would leave travel "
                   "on bare fabric (an E's arms) with the engine's "
                   "auto_satin, so travel runs under columns not yet sewn. "
                   "--no-route keeps the planned order everywhere.")
@click.option("--end-style", type=click.Choice(["path", "ease", "engine"]), default="path",
              show_default=True,
              help="Free slanted or pointed column ends (a V's point, a Y's arms): path keeps the "
                   "stitches at the end cut's slant for 4 mm, then turns them square over the next "
                   "~15 mm (crisp points); ease starts that turn right at the tip; engine leaves the "
                   "planner's rungs. Where holding the slant would fan the stitches, the end is left.")
@click.option("--keep-curves/--no-keep-curves", default=True, show_default=True,
              help="Write each column with a few explicit rungs and bezier rails (a handful of "
                   "handles in the editor) instead of one rail node per stitch pair.")
@click.pass_context
def text_to_satin(ctx, project_path, font_path, text, height_mm, wght,
                  letter_spacing_pct, width_mm, cx_mm, cy_mm, rotate_deg, merge_joins,
                  fallback, color, pull_comp_mm, auto_params, one_pass, route, keep_curves,
                  end_style):
    """Set TEXT from a TTF as per-stroke satin columns: no rung review.

    Each letter is cut at its junctions into strokes, and each stroke gets
    its own satin column with rails paired by construction
    (trace/glyph_columns.py). Every letter is checked against its outline:
    bare area, overhang, overlap between columns, twisted pairs. A letter
    that fails becomes a tatami fill (--fallback fill), and the payload
    says which letters and why. Letters sew left to right, with a trim
    after each one.

    Routing (default): a letter whose planned order would lay travel on
    bare fabric (an E's arms) goes through the engine's auto_satin, which
    re-orders and cuts its columns so travel runs under strokes still to
    come. Letters are trimmed apart either way.
    """
    from cli_anything_inkstitch.binary import installed_version
    from cli_anything_inkstitch.commands.params import _apply_params_to_element
    from cli_anything_inkstitch.schema.cache import load_schema
    from cli_anything_inkstitch.svg.attrs import INKSCAPE_NS, qname
    from cli_anything_inkstitch.trace import glyph_columns as gc

    font = gc.static_font(font_path, wght)
    with open_project(ctx, project_path, require_svg=True):
        pass                # a wrong path fails here, not after the planning
    letters = gc.plan_text(font, text, height_mm,
                           letter_spacing_pct=letter_spacing_pct,
                           width_mm=width_mm, merge_joins=merge_joins)
    if end_style != "engine":
        # P4-6 (Ruky: slanted ends follow the slant): free ends only; a letter's tucked junction
        # ends stay as the planner cut them (its letters skip tidy_joins). Rails never move, so the
        # letter's outline check still holds.
        for lt in letters:
            if lt.ok and lt.columns:
                gc.ease_letter_ends(lt, end_style=end_style, tucked=False)
    schema = load_schema(prefer_version=installed_version(
        ctx.obj.get("binary_override") if ctx.obj else None))

    with open_project(ctx, project_path, mutate=True, require_svg=True) as (proj, tree):
        root = tree.getroot()
        uu_per_mm = user_units_per_mm(root)
        vb = [float(v) for v in (root.get("viewBox") or "").replace(",", " ").split()] or None
        if vb and len(vb) == 4:
            cx = vb[0] + (cx_mm * uu_per_mm if cx_mm is not None else vb[2] / 2)
            cy = vb[1] + (cy_mm * uu_per_mm if cy_mm is not None else vb[3] / 2)
        else:
            cx = (cx_mm or 0.0) * uu_per_mm
            cy = (cy_mm or 0.0) * uu_per_mm
        tx = gc.make_transform(uu_per_mm, cx, cy, rotate_deg)
        before_xml = etree.tostring(root).decode("utf-8")
        taken = {e.get("id") for e in root.iter() if e.get("id")}
        n = 0
        while f"text{n}" in taken:
            n += 1
        top = etree.SubElement(root, f"{{{SVG_NS}}}g")
        top.set("id", f"text{n}")
        top.set(f"{{{INKSCAPE_NS}}}label", text)
        report, last_elems, param_errors = [], [], []
        to_route, groups = [], []
        skipped: set = set()
        routed_groups: list[str] = []
        stroke_w = f"{0.1 * uu_per_mm:.3f}"
        arrival = None                      # where the needle is before this letter (one-pass plan)
        for li, lt in enumerate(letters):
            g = etree.SubElement(top, f"{{{SVG_NS}}}g")
            g.set("id", f"text{n}_l{li}")
            g.set(f"{{{INKSCAPE_NS}}}label", lt.char)
            as_fill = (not lt.ok and fallback == "fill") or not lt.columns
            routes = False
            made = []
            if as_fill:
                for k, d in enumerate(gc.fill_ds(lt.contours, tx)):
                    p = etree.SubElement(g, f"{{{SVG_NS}}}path")
                    p.set("id", f"text{n}_l{li}_f{k}")
                    p.set("d", d)
                    p.set("style", f"fill:{color};stroke:none")
                    made.append((p, "auto_fill", {}))
            else:
                band_w = shape_band_width_mm(lt.columns)   # one underlay band for the whole glyph
                # A letter auto_satin will route keeps auto_satin's order and direction (it reverses
                # each satin to follow its route); the rest get the one-pass plan, in sewing order.
                routes = route and len(lt.columns) >= 2 and gc.exposed_travel_mm(lt) > gc.EXPOSED_TRAVEL_MM
                op = None
                if one_pass and not routes:
                    op = gc.plan_one_pass(lt, arrival=arrival, trim_handoffs=True,
                                          trim_mm=collapse_len_mm(tree))
                    arrival = op["exit"]
                else:
                    arrival = None
                for k, c in enumerate(lt.columns):
                    p = etree.SubElement(g, f"{{{SVG_NS}}}path")
                    p.set("id", f"text{n}_l{li}_c{k}")
                    p.set("d", gc.satin_d_curves(c, tx, uu_tolerance(uu_per_mm)) if keep_curves else gc.satin_d(c, tx))
                    p.set("style", f"fill:none;stroke:{color};stroke-width:{stroke_w}")
                    extra = (_lettering_satin_params(c.widths(), pull_comp_mm, band_width_mm=band_w,
                                                     shortest_rail_mm=min(c.rail_lengths()))
                             if auto_params else {})
                    if op is not None:
                        # readers: lib/elements/satin_column.py end_at_nearest_point (end_point /
                        # _split_top_layer), start_at_nearest_point (start_point / first_stitch),
                        # lib/elements/element.py trim_after
                        one = {"end_at_nearest_point": "false"}
                        if k in op["start_exact"]:
                            one["start_at_nearest_point"] = "false"
                        if k in op["trim_after"]:
                            one["trim_after"] = "true"
                        extra.update(_schema_known(schema, "satin_column", one, skipped))
                    made.append((p, "satin_column", extra))
                if one_pass and routes:
                    routed_groups.append(g.get("id"))
            for p, st, extra in made:
                try:
                    _apply_params_to_element(p, st, extra, schema, force=True)
                except UserError as exc:
                    param_errors.append({"id": p.get("id"), "error": str(exc)})
            if as_fill:
                arrival = None
            if made:
                last_elems.append(made[-1][0])
            ids_here = [p.get("id") for p, st, _ in made if st == "satin_column"]
            if routes:
                to_route.append(ids_here)
            groups.append(g.get("id"))
            chk = lt.check or {}
            report.append({
                "letter": lt.char, "group": g.get("id"),
                "stitch": "fill" if as_fill else "satin",
                "columns": 0 if as_fill else len(lt.columns),
                "plan_ok": lt.ok,
                "routed": bool(to_route and to_route[-1] == ids_here) if not as_fill else False,
                **({"error": lt.error} if lt.error else {}),
                **{k: chk[k] for k in ("sewable_bare_pct", "sewable_bare_mm2", "outside_pct", "outside_mm2",
                                       "overlap_mm2", "crossed_pairs", "stacked_share")
                   if k in chk},
            })
        push(proj.history, make_entry(
            command=f"tools text-to-satin --text {text!r} --height-mm {height_mm:g}",
            patch=document_replace(
                before_xml, etree.tostring(root).decode("utf-8"))))
        failed = [r["letter"] for r in report if not r["plan_ok"]]
        if failed and not (ctx.obj and ctx.obj.get("json")):
            # the payload says it too; a human without --json hears it here
            why = "; ".join(f"{r['letter']!r} sewn as {r['stitch']}"
                            + (f" ({r['error']})" if r.get("error") else "")
                            for r in report if not r["plan_ok"])
            click.echo(f"warning: {len(failed)} letter(s) could not be planned as clean satin: {why}. "
                       f"For small lettering, an Ink/Stitch font (`font compose`) sews cleaner.",
                       err=True)
        payload = {"group": top.get("id"), "font": str(font),
                   "letters": report, "failed_plans": failed,
                   "fallback": fallback if failed else None}
        if param_errors:
            payload["param_errors"] = param_errors
    # route the letters whose planned order would lay travel on bare fabric
    # (trace/glyph_columns.py exposed_travel_mm says why only those), then a trim after each letter but the last. The engine reads
    # trim_after per element (mined schema param; lib/elements/element.py
    # Element.trim_after); set after routing, because auto_satin cuts and
    # re-orders a letter's columns and an earlier trim would land mid-letter.
    with open_project(ctx, project_path, mutate=True) as (proj, tree):
        _route(ctx, proj, tree, to_route)
        root = tree.getroot()
        before_xml = etree.tostring(root).decode("utf-8")
        sat, ptype = qname("satin_column"), qname("path_type")
        routed_trims = routed_travel = 0
        uu_routed = user_units_per_mm(root)
        for gid in routed_groups:
            g = next((e for e in root.iter() if e.get("id") == gid), None)
            for e in (g.iter(f"{{{SVG_NS}}}path") if g is not None else []):
                if not engine_bool(e.get(sat)):
                    continue
                one = _schema_known(schema, "satin_column", {"end_at_nearest_point": "false"}, skipped)
                if one:
                    try:
                        _apply_params_to_element(e, None, one, schema, force=True)
                    except UserError as exc:
                        param_errors.append({"id": e.get("id"), "error": str(exc)})
            # the route's handoffs, now that its satins end where they are drawn: a travel run under
            # stitching still to come where the straight line is covered (as auto_satin's own travel),
            # else a trim
            for h in (_routed_handoffs(g, uu_routed, collapse_len_mm(tree)) if g is not None else []):
                e = h["after"]
                if h["hide"] is not None:
                    (x0, y0), (x1, y1) = h["hide"]
                    t = etree.Element(f"{{{SVG_NS}}}path")
                    t.set("id", f"{e.get('id')}_travel")
                    t.set("d", f"M {x0:.3f},{y0:.3f} L {x1:.3f},{y1:.3f}")
                    # a stroked, un-dashed path sews as running stitch (lib/elements/stroke.py
                    # stroke_method, default running_stitch); marked as auto_satin marks its travel
                    t.set("style", f"fill:none;stroke-width:{0.1 * uu_routed:.3f}")
                    t.set("stroke", color)
                    t.set(qname("path_type"), "satin-underpath")
                    e.addnext(t)
                    routed_travel += 1
                    continue
                try:
                    _apply_params_to_element(e, None, {"trim_after": "true"}, schema, force=True)
                    routed_trims += 1
                except UserError as exc:
                    param_errors.append({"id": e.get("id"), "error": str(exc)})
        for gid in groups[:-1]:
            g = next((e for e in root.iter() if e.get("id") == gid), None)
            if g is None:
                continue
            sewn = [e for e in g.iter(f"{{{SVG_NS}}}path")
                    if not e.get(ptype)
                    and (engine_bool(e.get(sat))
                         or "fill:none" not in (e.get("style") or ""))]
            if not sewn:
                continue
            try:
                _apply_params_to_element(sewn[-1], None, {"trim_after": "true"},
                                         schema, force=True)
            except UserError as exc:
                param_errors.append({"id": sewn[-1].get("id"), "error": str(exc)})
        push(proj.history, make_entry(
            command="tools text-to-satin (trims between letters)",
            patch=document_replace(before_xml, etree.tostring(root).decode("utf-8"))))
    payload["routed_letters"] = len(to_route)
    if routed_trims:
        payload["routed_trims"] = routed_trims
    if routed_travel:
        payload["routed_travel"] = routed_travel
    if skipped:
        payload["params_skipped"] = {"names": sorted(skipped),
                                     "why": "the loaded schema doesn't know them (run with the engine source mined)"}
    if param_errors:
        payload["param_errors"] = param_errors
    emit(ctx, payload)
