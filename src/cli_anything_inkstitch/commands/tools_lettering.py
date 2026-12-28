"""tools lettering commands: shapes-to-satin, review, text-to-satin and helpers.

Import these names through `cli_anything_inkstitch.commands.tools` (it re-exports them); this module
is loaded by it, at its end."""
from __future__ import annotations
from cli_anything_inkstitch.svg.attrs import engine_bool
from collections import Counter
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
    SATIN_END_MAX_CUT_MM,
    UNDERLAY_PEER_RATIO,
    _median_width,
    underlay_regions,
    _lettering_satin_params,
)
from cli_anything_inkstitch.svg.path import element_d as _element_d
from cli_anything_inkstitch.commands.tools import (
    _routed_handoffs,
    tools,
)


_SHAPE_TAGS = ("path", "circle", "ellipse", "rect", "polygon")


_NOT_ART = ("defs", "clipPath", "mask", "symbol", "pattern", "marker")


def _ancestor_matrix(el):
    """The composed transform of el's ancestors (not el's own), svgelements Matrix."""
    import svgelements as se

    m = se.Matrix()
    e = el.getparent()
    while e is not None and isinstance(e.tag, str):
        if e.get("transform"):
            m = m * se.Matrix(e.get("transform"))
        e = e.getparent()
    return m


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


def _median_w(c) -> float:
    w = sorted(c.widths())
    return w[len(w) // 2] if w else 0.0


def _thin_shape(lt) -> bool:
    from cli_anything_inkstitch.trace import glyph_columns as gc
    return bool(lt.columns) and all(_median_w(c) < gc.MIN_SATIN_MM for c in lt.columns)


def _hairline_run(lt, spec: dict):
    """A shape that is a long drawn line thinner than MIN_SATIN_MM (a hairline arc): its centre
    line (mm), to sew as a bean stitch. Whether or not a satin plan came out of it: a 0.4 mm satin
    is a thread line and a fill can't sew it at all (Thready 11/15: apply the answer to every
    hairline). A shape with a good satin plan at least SATIN_MIN_WIDTH_MM wide stays satin: a thin
    letter is satin like the letters beside it. None otherwise; an override's stitch wins."""
    from cli_anything_inkstitch.limits import SATIN_MIN_WIDTH_MM
    from cli_anything_inkstitch.trace import glyph_columns as gc
    if spec.get("stitch") in ("fill", "satin"):
        return None
    if lt.columns and not _thin_shape(lt):
        return None
    width = gc.outline_width_mm(lt.contours)
    if width >= gc.MIN_SATIN_MM or (lt.ok and lt.columns and width >= SATIN_MIN_WIDTH_MM):
        return None
    line = gc.hairline_centre(lt.contours)
    if not line:
        return None
    length = sum(((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5 for a, b in zip(line, line[1:]))
    return line if length >= gc.HAIRLINE_RUN_MM else None


def _shape_warning(lt, chk: dict, as_fill: bool, run_line) -> str | None:
    """One line per shape about thin strokes at this size (Thready 11/15: one line, not one per
    column)."""
    from cli_anything_inkstitch.trace import glyph_columns as gc
    lim = f"{gc.MIN_SATIN_MM:g}"
    if run_line:
        w = gc.outline_width_mm(lt.contours)
        length = sum(((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5 for a, b in zip(run_line, run_line[1:]))
        return f"a hairline {w:.2f} mm wide, {length:.0f} mm long: sewn as a bean stitch"
    thin = chk.get("thin_columns") or []
    if not thin or as_fill:
        return None
    hair = [t for t in thin if t["hint"] == "hairline"]
    small = [t for t in thin if t["hint"] != "hairline"]
    parts = []
    if small:
        lo, hi = min(t["width_mm"] for t in small), max(t["width_mm"] for t in small)
        rng = f"{lo:.2f}" if abs(hi - lo) < 0.005 else f"{lo:.2f}-{hi:.2f}"
        parts.append(f"{len(small)} column{'s' if len(small) > 1 else ''} {rng} mm wide, under {lim} mm "
                     f"at this size: thicken the art or enlarge the design")
    if hair:
        parts.append(f"{len(hair)} hairline column{'s' if len(hair) > 1 else ''} "
                     f"({min(t['width_mm'] for t in hair):.2f} mm): sew as a running/bean stitch")
    msg = "; ".join(parts)
    if not lt.ok:
        msg += (f" (its plan failed, {chk.get('sewable_bare_pct')} % bare; kept as satin, since a stroke "
                f"this thin can't sew as a fill)")
    return msg


def _design_warnings(planned, fill_of, run_of, polys) -> list[str]:
    """One design-level line with the fix for small strokes: how much to enlarge the design so its
    typical thin (non-hairline) stroke reaches MIN_SATIN_MM (Thready 11/15)."""
    import statistics
    from cli_anything_inkstitch.trace import glyph_columns as gc

    small, shapes = [], 0
    for lt, f, r in zip(planned, fill_of, run_of):
        if r or not lt.columns or f:
            continue
        hair = {t["column"] for t in ((lt.check or {}).get("thin_columns") or []) if t["hint"] == "hairline"}
        ws = [w for k, c in enumerate(lt.columns) if k not in hair and (w := _median_w(c)) < gc.MIN_SATIN_MM]
        if ws:
            small += ws
            shapes += 1
    if not small:
        return []
    wm = statistics.median(small)
    k = gc.MIN_SATIN_MM / wm
    boxes = [q.bounds for q in polys if q is not None]
    width = (max(b[2] for b in boxes) - min(b[0] for b in boxes)) if boxes else 0
    return [f"small strokes ~{wm:.2f} mm wide in {shapes} shape{'s' if shapes > 1 else ''}: enlarge the design "
            f"about {k:.1f}x (to ~{width * k:.0f} mm wide) or thicken the art to {gc.MIN_SATIN_MM:g} mm"]


def _sews_as_fill(lt, spec: dict, fallback: str) -> bool:
    """Whether a planned shape is written as its fill: a failed plan under --fallback fill, no
    columns at all, or an override's stitch: fill / satin."""
    # a thin shape (every column under MIN_SATIN_MM) whose plan failed stays satin, with a warning:
    # tatami can't sew a 0.5 mm stroke at all (Thready, North Stars 11/15)
    as_fill = (not lt.ok and fallback == "fill" and not _thin_shape(lt)) or not lt.columns
    if spec.get("stitch") == "fill":
        as_fill = True
    elif spec.get("stitch") == "satin" and lt.columns:
        as_fill = False
    return as_fill


def _wide_fill_reason(lt, spec: dict) -> str | None:
    """Why a planned shape should sew as its fill rather than satin, or None.

    The rule `element describe` gives as width_advice (embroidery/wide_shapes.py advise): a column
    over 7 mm whose widest interior point is at least twice its narrowest is a fill, because a
    split satin's stitches would change length along it (a disc planned as one 17 mm column). An
    override's stitch: satin keeps the satin."""
    if spec.get("stitch") == "satin":
        return None
    from cli_anything_inkstitch.embroidery.wide_shapes import advise
    for c in lt.columns:
        w = c.widths()
        if not w:
            continue
        inner = sorted(w[1:-1]) if len(w) > 4 else sorted(w)
        adv = advise(sorted(w)[len(w) // 2], inner[0], inner[-1])
        if adv["choice"] == "fill":
            return adv["reason"]
    return None


_UNDERLAY_KEYS = {"center": "center_walk_underlay", "contour": "contour_underlay",
                  "edge": "contour_underlay", "zigzag": "zigzag_underlay"}


def _override_params(spec: dict, satin: bool) -> dict:
    """Stitch params a per-shape override sets (readers: lib/elements/satin_column.py and
    fill_stitch.py). underlay: "center", "contour" (or "edge"), "zigzag", joined with "+", or
    "none"; density_mm: satin spacing; pull_comp_mm; short_stitch_inset ("30 50", percent of the
    width, one value per level) and short_stitch_distance_mm (keep it below the satin spacing, or
    every stitch is shortened); angle: a fill's stitch angle (degrees)."""
    p = {}
    if satin:
        if "underlay" in spec:
            want = {_UNDERLAY_KEYS[u.strip()] for u in str(spec["underlay"]).split("+")
                    if u.strip() and u.strip() != "none"}
            for k in set(_UNDERLAY_KEYS.values()):
                p[k] = "true" if k in want else "false"
        if "density_mm" in spec:
            p["zigzag_spacing_mm"] = f"{float(spec['density_mm']):g}"
        if "pull_comp_mm" in spec:
            p["pull_compensation_mm"] = f"{float(spec['pull_comp_mm']):g}"
        if "short_stitch_inset" in spec:
            v = spec["short_stitch_inset"]
            p["short_stitch_inset"] = " ".join(f"{float(x):g}" for x in (v if isinstance(v, list) else str(v).split()))
        if "short_stitch_distance_mm" in spec:
            p["short_stitch_distance_mm"] = f"{float(spec['short_stitch_distance_mm']):g}"
    elif "angle" in spec:
        p["angle"] = f"{float(spec['angle']):g}"
    return p


OVERRIDE_KEYS = {"split", "seam", "rungs", "joint_overlap_mm", "underlay", "density_mm", "pull_comp_mm", "short_stitch_inset",
                 "short_stitch_distance_mm", "angle", "stitch", "reason"}


def _load_overrides(path) -> dict:
    import json as _json

    try:
        data = _json.loads(open(path, encoding="utf-8").read())
    except (OSError, ValueError) as exc:
        raise UserError(f"--overrides {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise UserError("--overrides: a JSON object of shape id (or sha:<hash>) → override")
    for key, spec in data.items():
        bad = set(spec) - OVERRIDE_KEYS if isinstance(spec, dict) else {"(not an object)"}
        if bad:
            raise UserError(f"--overrides {key}: unknown key(s) {', '.join(sorted(bad))}; "
                            f"known: {', '.join(sorted(OVERRIDE_KEYS))}")
        if spec.get("underlay") is not None:
            for u in str(spec["underlay"]).split("+"):
                if u.strip() not in set(_UNDERLAY_KEYS) | {"none"}:
                    raise UserError(f"--overrides {key}: underlay {u!r} (use center, contour, zigzag, none)")
        if spec.get("stitch") not in (None, "fill", "satin"):
            raise UserError(f"--overrides {key}: stitch is fill or satin")
        if spec.get("rungs") is not None:
            r = spec["rungs"]
            ok = isinstance(r, list) and all(
                isinstance(s, list) and len(s) == 2 and all(isinstance(q, list) and len(q) == 2 for q in s) for s in r)
            if not ok:
                raise UserError(f"--overrides {key}: rungs is a list of [[x1, y1], [x2, y2]] segments")
    return data


def geometry_hash(contours) -> str:
    """A shape's identity that survives renamed ids: its outline rounded to 0.1 mm, hashed."""
    import hashlib

    h = hashlib.sha1()
    for c in contours:
        for x, y in c:
            h.update(f"{round(x, 1):.1f},{round(y, 1):.1f};".encode())
        h.update(b"|")
    return h.hexdigest()[:12]


def _outline_attr(contours, to_doc, tol_mm: float = 0.05) -> str:
    """Contours as 'x,y x,y ...;x,y ...' in document mm, simplified to tol_mm."""
    from shapely.geometry import LinearRing

    rings = []
    for c in contours:
        if len(c) < 3:
            continue
        r = LinearRing([to_doc(p) for p in c]).simplify(tol_mm)
        rings.append(" ".join(f"{x:.2f},{y:.2f}" for x, y in list(r.coords)[:-1]))
    return ";".join(rings)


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
    from cli_anything_inkstitch.commands.params import _apply_params_to_element
    from cli_anything_inkstitch.schema.cache import load_schema
    from cli_anything_inkstitch.svg.attrs import INKSCAPE_NS, qname
    from cli_anything_inkstitch.trace import glyph_columns as gc
    from cli_anything_inkstitch.trace import shape_prep as sp

    schema = load_schema(prefer_version=installed_version(
        ctx.obj.get("binary_override") if ctx.obj else None))
    want = {i.strip() for i in ids.split(",")} if ids else None
    max_de = sp.MERGE_DE if merge_colors_de is None else merge_colors_de
    if route is not None:
        travel = "route" if route else "leave"
    report, param_errors, to_route, groups = [], [], [], []
    skipped: set = set()
    trims_added = 0
    tips_cut = 0
    with open_project(ctx, project_path, mutate=True) as (proj, tree):
        if fabric is None:   # Auto Fabric (P7-1): the project's fabric
            fabric = (proj.session.get("context") or {}).get("fabric")
            if fabric not in FABRICS:
                fabric = "standard"
        if tree is None:
            raise UserError("the project has no SVG: document open --svg first")
        root = tree.getroot()
        uu_per_mm = user_units_per_mm(root)
        tx = gc.make_transform(uu_per_mm, 0.0, 0.0)
        before_xml = etree.tostring(root).decode("utf-8")
        targets = _filled_shapes(root, want)
        if want is not None and len(targets) != len(want):
            missing = want - {el.get("id") for el, _ in targets}
            raise UserError(f"no such filled shape(s): {', '.join(sorted(missing))}")
        for k, (el, _) in enumerate(targets):          # circles etc. from exports may have no id
            if not el.get("id"):
                el.set("id", f"shape{k}")
        contours = [_path_contours_mm(el, uu_per_mm) for el, _ in targets]
        duplicates = []
        if not keep_duplicates:
            keep, duplicates = sp.dedupe([(el.get("id"), c) for (el, _), c in zip(targets, contours)])
            for i in sorted(set(range(len(targets))) - set(keep)):
                targets[i][0].getparent().remove(targets[i][0])
            targets = [targets[i] for i in keep]
            contours = [contours[i] for i in keep]
        polys = [sp.outline_polygon(c) for c in contours]
        areas: dict[str, float] = {}
        for (_, fill), poly in zip(targets, polys):
            areas[fill] = areas.get(fill, 0.0) + (poly.area if poly is not None else 0.0)
        threads = sp.merge_colors(areas, max_de=max_de, max_colors=max_colors) if areas else sp.ThreadPlan({})
        thread_of = [threads.thread.get(fill, fill) for _, fill in targets]
        boxes = [q.bounds for q in polys if q is not None]
        sew_order = FABRICS[fabric]["order"]
        sew_origin = None
        if boxes:   # planner frame is y up: the bottom edge is the smallest y
            mid_x = (min(b[0] for b in boxes) + max(b[2] for b in boxes)) / 2
            sew_origin = (mid_x, min(b[1] for b in boxes) if sew_order == "bottom_out"
                          else (min(b[1] for b in boxes) + max(b[3] for b in boxes)) / 2)
        outward = sew_order in ("centre_out", "bottom_out") and not keep_order and sew_origin is not None
        if keep_order or len(targets) < 2:
            order, order_splits = list(range(len(targets))), []
        elif outward:
            order, order_splits = sp.centre_out_order(thread_of, polys, sew_origin)
        else:
            order, order_splits = sp.thread_order(thread_of, polys)

        to_doc, from_doc = _doc_mm_frame(root, uu_per_mm)
        hashes = [geometry_hash([[to_doc(p) for p in c] for c in cs]) for cs in contours]
        overrides = _load_overrides(overrides_path) if overrides_path else {}
        spec_of = [overrides.get(el.get("id")) or overrides.get(f"sha:{h}") or {}
                   for (el, _), h in zip(targets, hashes)]
        plan_ov = {}
        for (el, _), spec in zip(targets, spec_of):
            ov = {}
            if spec.get("split") == "none":
                ov["split"] = "none"
            elif isinstance(spec.get("split"), list):
                ov["split"] = [from_doc(tuple(map(float, q))) for q in spec["split"]]
            if spec.get("seam") is not None:
                ov["seam"] = from_doc(tuple(map(float, spec["seam"])))
            if spec.get("rungs"):
                ov["rungs"] = [tuple(from_doc(tuple(map(float, q))) for q in seg) for seg in spec["rungs"]]
            if spec.get("joint_overlap_mm") is not None:
                ov["joint_overlap_mm"] = float(spec["joint_overlap_mm"])
            if ov:
                plan_ov[el.get("id")] = ov
        # same-thread overlaps (a V joint drawn as two strokes): the later one tucks under the first
        plan_contours, knockouts = sp.knockout_overlaps(contours, polys, thread_of, order,
                                                        [el.get("id") for el, _ in targets], joints=joints)
        planned = gc.plan_shapes([(el.get("id"), c) for (el, _), c in zip(targets, plan_contours)],
                                 one_column=one_column, overrides=plan_ov, spread_turns_on=spread_turns,
                                 tidy_joins_on=tidy_joins,
                                 end_style=end_style,
                                 joint_overlap_mm=FABRICS[fabric]["joint_overlap_mm"]
                                 if joint_overlap_mm is None else joint_overlap_mm)
        if travel == "trim":
            # Sew each shape's columns in an order that keeps travel off bare fabric, so a connected
            # shape runs end to end instead of filling one part, jumping, and filling the rest from the
            # other way (a mid-shape jump --travel trim would trim). Geometry is unchanged; only the sew
            # order. On an outward fabric (centre_out / bottom_out) the reorder may not undo that push
            # (Bob 11/16). --travel route orders via auto_satin itself, so it's skipped there.
            for lt in planned:
                from cli_anything_inkstitch.trace.joins import apply_order
                apply_order(lt, gc.route_order(lt, outward_from=sew_origin if outward else None))
        stroke_w = f"{0.1 * uu_per_mm:.3f}"
        fill_of = [_sews_as_fill(lt, spec, fallback) for lt, spec in zip(planned, spec_of)]
        wide_of = [_wide_fill_reason(lt, spec) if wide_as_fill and not f else None
                   for lt, spec, f in zip(planned, spec_of, fill_of)]
        fill_of = [f or bool(w) for f, w in zip(fill_of, wide_of)]
        run_of = [_hairline_run(lt, spec) for lt, spec in zip(planned, spec_of)]
        fill_of = [f or bool(r) for f, r in zip(fill_of, run_of)]    # not a satin: one-pass etc. skip it
        # One underlay setting per design region (same thread, near each other): see underlay_regions.
        region_of, region_w = underlay_regions(planned, thread_of, fill_of)
        region_size = Counter(r for r in region_of if r is not None)

        def _peer(w, rw):
            return rw is not None and bool(w) and 1 / UNDERLAY_PEER_RATIO <= w / rw <= UNDERLAY_PEER_RATIO
        # One pass per satin, decided in SEWING order (thread order), so each shape's first column
        # knows where the needle arrives from. A shape kept as fill ends somewhere we don't model.
        one_pass_plan: dict[int, dict] = {}
        if one_pass and travel != "route":
            arrival = None
            for i in order:
                if fill_of[i]:
                    arrival = None
                    continue
                one_pass_plan[i] = gc.plan_one_pass(planned[i], arrival=arrival,
                                                    trim_handoffs=travel == "trim",
                                                    trim_mm=collapse_len_mm(tree),
                                                    outward_from=sew_origin if outward else None)
                arrival = one_pass_plan[i]["exit"]
        made_groups, cases = [], []
        for i, ((el, _fill), color, lt, spec, gh) in enumerate(zip(targets, thread_of, planned, spec_of, hashes)):
            parent = el.getparent()
            g = etree.Element(f"{{{SVG_NS}}}g")
            g.set("id", f"{el.get('id')}_sat")
            g.set(f"{{{INKSCAPE_NS}}}label", el.get(f"{{{INKSCAPE_NS}}}label") or el.get("id"))
            # the shape's outline (document mm), for tools review's seam check: the shape itself is
            # replaced by its columns. A plain data- attribute: the engine reads only inkstitch:*.
            g.set("data-outline-mm", _outline_attr(lt.contours, to_doc))
            as_fill = fill_of[i]
            op = one_pass_plan.get(i)
            made = []
            if as_fill and run_of[i]:
                # a hairline: a bean stitch on its centre line (readers: lib/elements/stroke.py
                # running_stitch_length_mm, bean_stitch_repeats)
                p = etree.SubElement(g, f"{{{SVG_NS}}}path")
                p.set("id", f"{el.get('id')}_run")
                p.set("d", "M " + " ".join(f"{x:.3f},{y:.3f}" for x, y in (tx(q) for q in run_of[i])))
                p.set("style", f"fill:none;stroke:{color};stroke-width:{stroke_w}")
                made.append((p, "running_stitch", _schema_known(
                    schema, "running_stitch", {"running_stitch_length_mm": "1.8", "bean_stitch_repeats": "1"},
                    skipped)))
            elif as_fill:
                cp = el.__copy__()
                style = (cp.get("style") or "").rstrip(";")
                cp.set("style", (style + ";" if style else "") + f"fill:{color}")
                g.append(cp)
                made.append((g[-1], "auto_fill" if _override_params(spec, False) else None,
                             _override_params(spec, False)))
            else:
                if op is not None:
                    hops = set(op["trim_after"])
                else:
                    hops = {k for k, mm in gc.exposed_hops(lt) if mm > gc.EXPOSED_TRAVEL_MM} \
                        if travel == "trim" else set()
                shape_w = shape_band_width_mm(lt.columns)   # one underlay band for the whole shape
                rw = region_w.get(region_of[i]) if region_of[i] is not None else None
                band_w = rw if shape_w is not None and _peer(shape_w, rw) else shape_w   # ...and region
                # A region of several shapes (a knot's strands) sews one zigzag choice; inside one
                # shape a column much narrower than the shape's own width (a crossbar beside a wide
                # stem) still decides for itself, and one too thin for an edge walk never zigzags.
                region_zz = rw if rw is not None and region_size[region_of[i]] > 1 else None
                from cli_anything_inkstitch.trace import column_checks as _cc
                from cli_anything_inkstitch.trace import joins as _joins
                concavities = lt.check.get("concavities") or []
                # Columns that fill to an acute-V point keep their short stitches (that tip is handled
                # by the fill, not a kink); the suppression is for a ring/bowl with a tail-join kink.
                acute_cols: set[int] = set()
                for ai in range(len(lt.columns)):
                    for bj in range(ai + 1, len(lt.columns)):
                        if _joins._acute_v(lt.columns[ai], lt.columns[bj]):
                            acute_cols |= {ai, bj}
                for k, c in enumerate(lt.columns):
                    p = etree.SubElement(g, f"{{{SVG_NS}}}path")
                    p.set("id", f"{el.get('id')}_c{k}")
                    p.set("style", f"fill:none;stroke:{color};stroke-width:{stroke_w}")
                    kink = k not in acute_cols and _cc.short_stitch_kink(list(zip(c.left, c.right)), concavities)
                    extra = _schema_known(schema, "satin_column",
                                          _lettering_satin_params(
                                              c.widths(), pull_comp_mm, fabric, band_w, suppress_short_stitch=kink,
                                              zigzag_width_mm=region_zz
                                              if region_zz is not None and _peer(_median_width(c.widths()), shape_w)
                                              and _median_width(c.widths()) >= FABRICS[fabric]["center_below_mm"]
                                              else None,
                                              shortest_rail_mm=min(c.rail_lengths())),
                                          skipped)
                    # Points stack zigzag + edge walk + top layer + lock on one spot: cut a zigzagged
                    # column's pointed ends back (FABRICS end_min_mm). Thin text keeps its points.
                    cut_s = cut_e = False
                    if FABRICS[fabric]["end_min_mm"] and extra.get("zigzag_underlay") == "true":
                        cut_s, cut_e = gc.end_at_min_width(c, FABRICS[fabric]["end_min_mm"], SATIN_END_MAX_CUT_MM)
                        tips_cut += cut_s + cut_e
                    p.set("d", gc.satin_d_curves(c, tx, uu_tolerance(uu_per_mm)) if keep_curves else gc.satin_d(c, tx))
                    if op is not None:
                        # readers: lib/elements/satin_column.py end_at_nearest_point (end_point,
                        # _split_top_layer: on, the top layer is split in two passes meeting
                        # mid-column) and start_at_nearest_point (start_point / first_stitch: off,
                        # the column starts at its first rail point instead of a hidden entry run)
                        one = {"end_at_nearest_point": "false"}
                        if k in op["start_exact"]:
                            one["start_at_nearest_point"] = "false"
                        extra.update(_schema_known(schema, "satin_column", one, skipped))
                    # a cut point gets a simple lock: the default tack sews more stitches on that spot
                    # (readers: lib/elements/element.py lock_start / lock_end, lib/stitches/lock_stitch)
                    locks = ({"lock_start": "simple"} if cut_s else {}) | ({"lock_end": "simple"} if cut_e else {})
                    if locks:
                        extra.update(_schema_known(schema, "satin_column", locks, skipped))
                    extra.update(_override_params(spec, True))
                    if k in hops:            # reader: lib/elements/element.py trim_after
                        extra["trim_after"] = "true"
                        trims_added += 1
                    made.append((p, "satin_column", extra))
            anc = _ancestor_matrix(el)
            made_groups.append((g, as_fill, anc))
            parent.replace(el, g)
            if not as_fill and not anc.is_identity():
                # satin rails are in the root frame (_path_contours_mm applied every transform);
                # left inside the transformed parent, the group undoes the parent's transform
                inv = ~anc
                g.set("transform", f"matrix({inv.a:.10g},{inv.b:.10g},{inv.c:.10g},{inv.d:.10g},{inv.e:.10g},{inv.f:.10g})")
            for p, st, extra in made:
                if st is None:
                    continue
                try:
                    _apply_params_to_element(p, st, extra, schema, force=True)
                except UserError as exc:
                    param_errors.append({"id": p.get("id"), "error": str(exc)})
            ids_here = [p.get("id") for p, st, _ in made if st == "satin_column"]
            if spec:
                cases.append({"shape": el.get("id"), "hash": gh,
                              "override": {k: v for k, v in spec.items() if k != "reason"},
                              "reason": spec.get("reason", ""),
                              "outline_mm": [[[round(x, 3), round(y, 3)] for x, y in (to_doc(p) for p in c)]
                                             for c in lt.contours]})
            if travel == "route" and len(ids_here) >= 2 and gc.exposed_travel_mm(lt) > gc.EXPOSED_TRAVEL_MM:
                to_route.append(ids_here)
            chk = lt.check or {}
            sr = gc.seam_report(lt) if lt.columns and not as_fill else {"hard_seams": 0, "fans": 0}
            report.append({"shape": lt.char, "group": g.get("id"), "thread": color, "hash": gh,
                           **({"override": sorted(k for k in spec if k != "reason")} if spec else {}),
                           "hard_seams": sr["hard_seams"], "fans": sr["fans"],
                           **({"joined_strokes": chk["joined_strokes"]} if chk.get("joined_strokes") else {}),
                           **({"spread_turns": chk["spread_turns"]} if chk.get("spread_turns") else {}),
                           **({"joins_trimmed": len(chk["joins_trimmed"])} if chk.get("joins_trimmed") else {}),
                           **({"wedges_closed": len(chk["wedges_closed"])} if chk.get("wedges_closed") else {}),
                           **({"joint_ends_flattened": len(chk["joint_ends_flattened"])}
                              if chk.get("joint_ends_flattened") else {}),
                           **({"sew_order_changed": True} if chk.get("sew_order_changed") else {}),
                           **({"squared_tucked_ends": len(chk["squared_tucked_ends"])}
                              if chk.get("squared_tucked_ends") else {}),
                           **({"rungs_placed": chk["rungs_placed"]} if "rungs_placed" in chk else {}),
                           **({"one_pass": {"reversed": len(op["reversed"]), "trims_inside": len(op["trim_after"]),
                                            "longest_entry_run_mm": round(max(op["hidden_runs"] or [0.0]), 1)}}
                              if op is not None and not as_fill else {}),
                           **({"underlay_region": region_of[i],
                               "region_width_mm": round(region_w[region_of[i]], 2),
                               "column_widths_mm": [round(_median_width(c.widths()), 2) for c in lt.columns]}
                              if region_of[i] is not None and region_of[i] in region_w else {}),
                           **({"warning": warn} if (warn := _shape_warning(lt, chk, as_fill, run_of[i])) else {}),
                           **({"wide_as_fill": wide_of[i]} if wide_of[i] else {}),
                           "stitch": "run" if run_of[i] else ("fill" if as_fill else "satin"),
                           "columns": 0 if as_fill else len(lt.columns), "plan_ok": lt.ok,
                           **({"error": lt.error} if lt.error else {}),
                           **{k: chk[k] for k in ("sewable_bare_pct", "sewable_bare_mm2", "outside_pct", "outside_mm2", "overlap_mm2",
                                                  "crossed_pairs") if k in chk}})
        if order != sorted(order):
            # Sew by thread: the groups move, in the new order, into one container where the first
            # of them was. Satin rails are written in the root frame (the planner applied every
            # ancestor transform); a fill kept as fill is in its old parent's frame, so its group
            # takes that parent chain's transform with it.
            first = made_groups[0][0]
            top = first
            while top.getparent() is not None and top.getparent() is not root:
                top = top.getparent()
            box = etree.Element(f"{{{SVG_NS}}}g")
            box.set("id", "shapes_by_thread")
            box.set(f"{{{INKSCAPE_NS}}}label",
                    {"centre_out": "Shapes, sewn centre-out", "bottom_out": "Shapes, sewn bottom-centre out"}
                    .get(sew_order, "Shapes, sewn by thread") if outward else "Shapes, sewn by thread")
            top.addprevious(box)
            for i in order:
                g, as_fill, m = made_groups[i]
                if as_fill and not m.is_identity():
                    g.set("transform", f"matrix({m.a:g},{m.b:g},{m.c:g},{m.d:g},{m.e:g},{m.f:g})")
                elif not as_fill:
                    g.attrib.pop("transform", None)        # root frame: the box is at the root
                box.append(g)
            report = [report[i] for i in order]
        groups = [made_groups[i][0].get("id") for i in order]
        for case in cases:
            r = next(x for x in report if x["shape"] == case["shape"])
            case["result"] = {k: r.get(k) for k in ("stitch", "columns", "hard_seams", "fans",
                                                    "sewable_bare_pct", "sewable_bare_mm2", "outside_mm2", "plan_ok")}
        push(proj.history, make_entry(command="tools shapes-to-satin",
                                      patch=document_replace(before_xml, etree.tostring(root).decode("utf-8"))))
    with open_project(ctx, project_path, mutate=True) as (proj, tree):
        _route(ctx, proj, tree, to_route)
        root = tree.getroot()
        before_xml = etree.tostring(root).decode("utf-8")
        sat, ptype = qname("satin_column"), qname("path_type")
        for gid in groups:
            g = next((e for e in root.iter() if e.get("id") == gid), None)
            if g is None:
                continue
            sewn = [e for e in g.iter(f"{{{SVG_NS}}}path")
                    if not e.get(ptype) and (engine_bool(e.get(sat))
                                             or "fill:none" not in (e.get("style") or ""))]
            if sewn:
                try:
                    _apply_params_to_element(sewn[-1], None, {"trim_after": "true"}, schema, force=True)
                except UserError as exc:
                    param_errors.append({"id": sewn[-1].get("id"), "error": str(exc)})
        push(proj.history, make_entry(command="tools shapes-to-satin (trims between shapes)",
                                      patch=document_replace(before_xml, etree.tostring(root).decode("utf-8"))))
    if cases:
        import datetime
        import json as _json
        from pathlib import Path as _P
        from cli_anything_inkstitch.commands._helpers import get_project_path
        # the project comes from the subcommand's --project or the global one:
        # Path(".").with_suffix raised ValueError when only the global was given
        cpath = (_P(cases_path) if cases_path else
                 _P(get_project_path(ctx, project_path)).with_suffix(".override_cases.jsonl"))
        stamp = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
        with open(cpath, "a", encoding="utf-8") as fh:
            for case in cases:
                fh.write(_json.dumps({"when": stamp, **case}) + "\n")
    sewn_threads = [r["thread"] for r in report]
    blocks = [t for k, t in enumerate(sewn_threads) if k == 0 or t != sewn_threads[k - 1]]
    payload = {"shapes": report, "failed_plans": [r["shape"] for r in report if not r["plan_ok"]],
               "routed_shapes": len(to_route), "trims_added": trims_added, "satin_tips_cut": tips_cut,
               **({"knockouts": knockouts} if knockouts else {}),
               **({"thin_column_shapes": [r["shape"] for r in report if r.get("warning")]}
                  if any(r.get("warning") for r in report) else {}),
               **({"design_warnings": dw} if (dw := _design_warnings(planned, fill_of, run_of, polys)) else {}),
               "duplicates_dropped": duplicates,
               "threads": sorted(set(sewn_threads)),
               "color_merges": threads.merges,
               "color_changes": max(0, len(blocks) - 1),
               **({"overrides_applied": len(cases)} if overrides_path else {}),
               "sew_order": "keep" if keep_order else FABRICS[fabric]["order"],
               **({"thread_order_splits": order_splits} if order_splits else {})}
    if skipped:
        payload["params_skipped"] = {"names": sorted(skipped),
                                     "why": "the loaded schema doesn't know them (run with the engine source mined)"}
    if param_errors:
        payload["param_errors"] = param_errors
    emit(ctx, payload)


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
