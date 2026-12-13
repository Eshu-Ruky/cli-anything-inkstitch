"""`motif` command group: motif runs and motif fills (P8-6), and
`fishbone`: fishbone satin columns (P8-7). Geometry lives in
embroidery/motif.py and embroidery/fishbone.py.

All three write their needle points as an Ink/Stitch manual stitch path: the
engine sews every node of each subpath as one needle drop
(lib/elements/stroke.py Stroke._get_paths, `stroke_method ==
"manual_stitch"`), so what is computed here is what sews. They work in the
element's own user units (its transform stays on it), converting mm through
the element's full transform and the document scale.
"""

from __future__ import annotations

import json
import math

import click
from lxml import etree

from cli_anything_inkstitch.commands._helpers import open_project
from cli_anything_inkstitch.errors import UserError
from cli_anything_inkstitch.history import document_replace, make_entry, push
from cli_anything_inkstitch.output import emit

SVG_NS = "http://www.w3.org/2000/svg"
INKSCAPE_LABEL = "{http://www.inkscape.org/namespaces/inkscape}label"
# Where a command keeps the geometry it replaced, so running it again works
# from the original line / shape / satin instead of its own output. Plain
# data-* attributes: the engine reads only inkstitch:* params.
SOURCE_ATTR = "data-cli-source"

# What the engine reads for a manual stitch path (lib/elements/stroke.py
# Stroke.stroke_method / bean_stitch_repeats; lib/elements/element.py
# EmbroideryElement.force_lock_stitches / trim_after). Manual stitch turns the
# element's tack stitches off "unless they force them" (Stroke.to_stitch_groups),
# so every motif / fishbone path forces them.
MANUAL = {"stroke_method": "manual_stitch", "force_lock_stitches": "true"}
# params a manual-stitch element must not keep from its old life: a satin
# param would make the engine build a SatinColumn (lib/elements/utils/nodes.py
# node_to_elements), a fill one is meaningless on a stroke.
_KEEP_PARAMS = {"trim_after", "stop_after", "lock_start", "lock_end", "lock_custom_start",
                "lock_custom_end", "lock_start_scale_mm", "lock_end_scale_mm",
                "lock_start_scale_percent", "lock_end_scale_percent", "ties",
                "min_stitch_length_mm", "min_jump_stitch_length_mm"}


@click.group("motif")
def motif():
    """Motif runs and fills: a small figure repeated along a line or across a shape."""


# --------------------------------------------------------------------- helpers

def mm_per_local_unit(elem) -> float:
    """mm per unit of the element's own coordinates: the document scale
    (svg/units.py mm_per_user_unit, as the engine resolves it) times the
    scale of every transform from the root down to the element."""
    from cli_anything_inkstitch.svg.geometry import ctm_for
    from cli_anything_inkstitch.svg.units import mm_per_user_unit
    a, b, c, d, _e, _f = ctm_for(elem)
    s = math.sqrt(abs(a * d - b * c)) or 1.0
    return mm_per_user_unit(elem.getroottree().getroot()) * s


def subpaths(d: str) -> list[dict]:
    """Each subpath of a path's d: {"nodes": end points, "pts": flattened
    polyline, "closed": bool}. Arcs and relative commands are normalised to
    absolute M/L/C first (svg/geometry.py transform_d)."""
    import re

    from cli_anything_inkstitch.artifact.gate import flatten_path
    from cli_anything_inkstitch.svg.geometry import IDENTITY, transform_d
    norm = transform_d(d or "", IDENTITY)
    out = []
    for chunk in [c for c in re.split(r"(?=M)", norm) if c.strip()]:
        nums = re.findall(r"[MLCZ]|[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?", chunk)
        nodes, cmd, i = [], None, 0
        while i < len(nums):
            t = nums[i]
            if t in "MLCZ":
                cmd = t
                i += 1
                continue
            if cmd in ("M", "L"):
                nodes.append((float(nums[i]), float(nums[i + 1])))
                i += 2
            elif cmd == "C":
                nodes.append((float(nums[i + 4]), float(nums[i + 5])))
                i += 6
            else:
                i += 1
        closed = "Z" in chunk
        pts = flatten_path(chunk, per_curve=24)
        if closed and pts and math.dist(pts[0], pts[-1]) > 1e-9:
            pts = pts + [pts[0]]
        if len(pts) >= 2:
            out.append({"nodes": nodes, "pts": pts, "closed": closed})
    return out


def paint(elem, prop: str) -> str | None:
    from cli_anything_inkstitch.svg.units import _inherited_style
    v = _inherited_style(elem, prop)
    return None if v in (None, "none") else v


def d_of(chains: list[list[tuple[float, float]]]) -> str:
    return " ".join("M " + " L ".join(f"{x:.4f},{y:.4f}" for x, y in ch) for ch in chains if len(ch) >= 2)


def make_manual(elem, chains, colour: str, width_uu: float, extra: dict | None = None) -> None:
    """Turn elem into a manual stitch path sewing `chains` (one subpath each)."""
    from cli_anything_inkstitch.svg.attrs import qname
    ns = "{http://inkstitch.org/namespace}"
    for k in [k for k in elem.attrib if k.startswith(ns) and k[len(ns):] not in _KEEP_PARAMS]:
        del elem.attrib[k]
    for k in ("fill", "stroke", "stroke-width"):
        elem.attrib.pop(k, None)
    elem.set("style", f"fill:none;stroke:{colour};stroke-width:{width_uu:.4f}")
    elem.set("d", d_of(chains))
    for k, v in {**MANUAL, **(extra or {})}.items():
        elem.set(qname(k), str(v))


def _ids(ids_csv: str | None) -> list[str]:
    return [s.strip() for s in (ids_csv or "").split(",") if s.strip()]


def resolve_motif(name: str | None, motif_from: str | None, by_id: dict):
    """(Motif, drawn length, drawn width, drawn-in elem) -- the last three only
    for --motif-from, in that element's own units."""
    from cli_anything_inkstitch.embroidery import motif as M
    if motif_from:
        src = by_id.get(motif_from)
        if src is None or etree.QName(src).localname != "path":
            raise UserError(f"--motif-from {motif_from!r}: no path with that id")
        subs = subpaths(src.get("d") or "")
        if not subs:
            raise UserError(f"--motif-from {motif_from!r}: the path is empty")
        # a drawn motif's nodes are its needle points; curves are flattened
        try:
            m, length, width = M.motif_from_points(subs[0]["pts"], name=motif_from)
        except ValueError as e:
            raise UserError(f"--motif-from {motif_from!r}: {e}") from e
        return m, length, width, src
    if name not in M.MOTIFS:
        raise UserError(f"unknown motif {name!r}; one of: {', '.join(M.MOTIFS)} "
                        "(or --motif-from ID)")
    return M.MOTIFS[name], None, None, None


def _save(ctx, project_path, command: str, mutate) -> dict:
    from cli_anything_inkstitch.svg.elements import classify, set_params_on
    with open_project(ctx, project_path, mutate=True) as (proj, tree):
        if tree is None:
            raise UserError("the project has no SVG")
        before = etree.tostring(tree.getroot()).decode("utf-8")
        result = mutate(tree)
        after = etree.tostring(tree.getroot()).decode("utf-8")
        if after != before:
            push(proj.history, make_entry(command=command, patch=document_replace(before, after)))
            by_id = {e.get("id"): e for e in tree.getroot().iter() if isinstance(e.tag, str) and e.get("id")}
            for sid in result.get("_touched", []):
                if sid in by_id:
                    entry = proj.elements.setdefault(sid, {})
                    entry["stitch_type"] = classify(by_id[sid])
                    entry["set_params"] = set_params_on(by_id[sid])
            for sid in result.get("_removed", []):
                proj.elements.pop(sid, None)
        result.pop("_touched", None)
        result.pop("_removed", None)
        return result


def _load_tree(ctx, project_path):
    with open_project(ctx, project_path) as (_proj, tree):
        if tree is None:
            raise UserError("the project has no SVG")
        return tree


# ------------------------------------------------------------------------ list

@motif.command("list")
@click.pass_context
def list_cmd(ctx):
    """The built-in motifs."""
    from cli_anything_inkstitch.embroidery import motif as M
    rows = [{"name": m.name, "description": m.description, "two_pass": bool(m.back),
             "alternating": m.alternate,
             "one_sided": m.v_extent()[0] >= 0 or m.v_extent()[1] <= 0}
            for m in M.MOTIFS.values()]
    emit(ctx, {"motifs": rows,
               "custom": "--motif-from ID: any path; its first-to-last chord is the "
                         "direction it repeats in, its nodes are the needle points"})


# ------------------------------------------------------------------------- run

@motif.command("run")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--ids", "ids_csv", required=True, help="Comma-separated stroke ids.")
@click.option("--motif", "name", default="wave", show_default=True,
              help="Built-in motif (motif list).")
@click.option("--motif-from", default=None,
              help="Id of a path drawn as the motif (overrides --motif). Its own size is "
                   "kept unless --length-mm / --width-mm are given.")
@click.option("--length-mm", type=click.FloatRange(1.0, 50.0), default=None,
              help="Length of one repeat (default 5; stretched so whole repeats fit).")
@click.option("--width-mm", type=click.FloatRange(0.5, 30.0), default=None,
              help="Width of the band the motif fills across the line (default 3).")
@click.option("--flip", is_flag=True, help="Mirror the motif to the other side of the line.")
@click.option("--max-stitch-mm", type=click.FloatRange(1.0, 7.0),
              default=None, help="Split motif strokes longer than this (default 3).")
@click.option("--bean", type=click.IntRange(0, 4), default=0,
              help="Sew each stitch 1 + 2N times (the engine's bean_stitch_repeats) for a "
                   "bolder line.")
@click.option("--dry-run", is_flag=True, help="Report the plan; change nothing.")
@click.pass_context
def run_cmd(ctx, project_path, ids_csv, name, motif_from, length_mm, width_mm, flip,
            max_stitch_mm, bean, dry_run):
    """Sew a motif repeated along each stroke, bent with the line.

    The stroke becomes a manual stitch path whose nodes are the motif's needle
    points (the engine sews them as they are). The original line is kept on
    the element (data-cli-source), so running the command again restyles
    from it; undo restores the stroke. A drawn motif (--motif-from) is left
    in place: delete or hide it, or it sews too.
    """
    from cli_anything_inkstitch.embroidery import motif as M
    ids = _ids(ids_csv)
    max_stitch_mm = max_stitch_mm or M.DEFAULT_MAX_STITCH_MM

    def mutate(tree):
        root = tree.getroot()
        by_id = {e.get("id"): e for e in root.iter() if isinstance(e.tag, str) and e.get("id")}
        m, dl, dw, src_el = resolve_motif(name, motif_from, by_id)
        rows, skipped, touched = [], [], []
        for sid in ids:
            elem = by_id.get(sid)
            if elem is None or etree.QName(elem).localname != "path":
                skipped.append({"id": sid, "reason": "not a path"})
                continue
            colour = paint(elem, "stroke") or paint(elem, "fill")
            if colour is None:
                skipped.append({"id": sid, "reason": "no stroke colour"})
                continue
            source = elem.get(SOURCE_ATTR)
            d = json.loads(source)["d"] if source else elem.get("d")
            subs = subpaths(d)
            if not subs:
                skipped.append({"id": sid, "reason": "empty path"})
                continue
            k = 1.0 / mm_per_local_unit(elem)          # local units per mm
            if src_el is not None:
                kd = mm_per_local_unit(src_el)          # drawn motif: its units -> mm
                L_mm = length_mm or dl * kd
                W_mm = width_mm or dw * kd
            else:
                L_mm, W_mm = length_mm or 5.0, width_mm or 3.0
            chains, copies, tight = [], 0, None
            for sp in subs:
                line = M.Line(sp["pts"], closed=sp["closed"])
                pts, st = M.motif_along(line, m, L_mm * k, W_mm * k,
                                        max_stitch=max_stitch_mm * k,
                                        min_stitch=M.MIN_STITCH_MM * k, flip=flip)
                if len(pts) >= 2:
                    chains.append(pts)
                copies += st["copies"]
                if st.get("tightest_radius") is not None:
                    r = st["tightest_radius"] / k
                    tight = r if tight is None else min(tight, r)
            seg = [math.dist(a, b) / k for ch in chains for a, b in zip(ch, ch[1:])]
            row = {"id": sid, "motif": m.name, "copies": copies,
                   "repeat_mm": round(sum(sp_len(sp) for sp in subs) / k / max(copies, 1), 2),
                   "width_mm": round(W_mm, 2), "needle_points": sum(len(c) for c in chains),
                   "longest_stitch_mm": round(max(seg), 2) if seg else 0,
                   "shortest_stitch_mm": round(min(seg), 2) if seg else 0}
            if tight is not None and tight < W_mm / 2:
                row["warning"] = (f"the line bends tighter (radius {tight:.1f} mm) than half the "
                                  f"band ({W_mm / 2:.1f} mm): the motif folds over itself on the "
                                  "inside of the bend")
            rows.append(row)
            if dry_run:
                continue
            if not source:
                elem.set(SOURCE_ATTR, json.dumps({"kind": "motif-run", "d": elem.get("d")}))
            extra = {"bean_stitch_repeats": str(bean)} if bean else {}
            make_manual(elem, chains, colour, 0.3 * k, extra)
            touched.append(sid)
        return {"dry_run": dry_run, "elements": rows, "skipped": skipped, "_touched": touched}

    if dry_run:
        payload = mutate(_load_tree(ctx, project_path))
        payload.pop("_touched", None)
    else:
        payload = _save(ctx, project_path, f"motif run --motif {motif_from or name}", mutate)
    emit(ctx, payload)


def sp_len(sp) -> float:
    return sum(math.dist(a, b) for a, b in zip(sp["pts"], sp["pts"][1:]))


# ------------------------------------------------------------------------ fill

def _polygons(subs) -> list:
    """The fill's shape as the engine builds it (lib/elements/fill_stitch.py
    FillStitch.original_shape: the largest subpath is the outline, every
    other subpath a hole; FillStitch.shape: make_valid), as a list of
    polygons."""
    from shapely.geometry import Polygon
    from shapely.validation import make_valid
    rings = [sp["pts"] for sp in subs if len(sp["pts"]) >= 3]
    if not rings:
        return []
    rings.sort(key=lambda r: Polygon(r).area, reverse=True)
    shape = make_valid(Polygon(rings[0], rings[1:]))
    geoms = getattr(shape, "geoms", [shape])
    return [g for g in geoms if g.geom_type == "Polygon" and g.area > 0]


@motif.command("fill")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--ids", "ids_csv", required=True, help="Comma-separated filled-shape ids.")
@click.option("--motif", "name", default="diamond", show_default=True)
@click.option("--motif-from", default=None, help="Id of a path drawn as the motif.")
@click.option("--length-mm", type=click.FloatRange(1.0, 50.0), default=None,
              help="Length of one repeat along a row (default 5).")
@click.option("--width-mm", type=click.FloatRange(0.5, 30.0), default=None,
              help="Width of one row's band (default 4).")
@click.option("--row-spacing-mm", type=click.FloatRange(0.5, 50.0), default=None,
              help="Distance between rows (default: the width, so rows touch).")
@click.option("--angle", type=float, default=0.0, show_default=True,
              help="Direction of the rows, degrees.")
@click.option("--stagger", type=click.FloatRange(0.0, 1.0), default=0.0, show_default=True,
              help="Shift every other row by this fraction of a repeat (0.5 = brick).")
@click.option("--edge/--no-edge", default=True, show_default=True,
              help="Finish with a run round the shape's edge (the travel between rows "
                   "runs on the edge, so this makes it read as one outline).")
@click.option("--max-travel-mm", type=click.FloatRange(0.0, 200.0), default=30.0,
              show_default=True,
              help="Longest run along the edge between two pieces; further apart, the "
                   "pieces become separate paths with a trim between.")
@click.option("--max-stitch-mm", type=click.FloatRange(1.0, 7.0), default=None)
@click.option("--keep-fill", is_flag=True,
              help="Keep the original fill under the motifs (default: the motifs replace it).")
@click.option("--dry-run", is_flag=True)
@click.pass_context
def fill_cmd(ctx, project_path, ids_csv, name, motif_from, length_mm, width_mm, row_spacing_mm,
             angle, stagger, edge, max_travel_mm, max_stitch_mm, keep_fill, dry_run):
    """Fill shapes with rows of a motif, an open decorative fill.

    Rows are clipped to the shape and sewn nearest first, travelling along
    the edge between pieces. The result is a group (`<id>_motif`) of manual
    stitch paths in the shape's colour, one per connected chain, each
    trimmed after (lib/elements/element.py trim_after) except the last.
    The shape is removed unless --keep-fill; its outline is kept on the
    group (data-cli-source), and `motif fill --ids <id>_motif` redoes it.
    """
    from cli_anything_inkstitch.embroidery import motif as M
    ids = _ids(ids_csv)
    max_stitch_mm = max_stitch_mm or M.DEFAULT_MAX_STITCH_MM

    def mutate(tree):
        root = tree.getroot()
        by_id = {e.get("id"): e for e in root.iter() if isinstance(e.tag, str) and e.get("id")}
        m, dl, dw, src_el = resolve_motif(name, motif_from, by_id)
        rows, skipped, touched, removed = [], [], [], []
        for sid in ids:
            elem = by_id.get(sid)
            redo = elem is not None and etree.QName(elem).localname == "g" and elem.get(SOURCE_ATTR)
            if redo:
                src = json.loads(elem.get(SOURCE_ATTR))
                d, colour, transform = src["d"], src["colour"], src.get("transform")
                group, shape_el = elem, None
                ref = elem
            elif elem is not None and etree.QName(elem).localname == "path":
                colour = paint(elem, "fill")
                if colour is None:
                    skipped.append({"id": sid, "reason": "not a filled shape"})
                    continue
                d, transform, group, shape_el, ref = (elem.get("d"), elem.get("transform"),
                                                      None, elem, elem)
            else:
                skipped.append({"id": sid, "reason": "not a filled path (or a motif fill group)"})
                continue
            polys = _polygons(subpaths(d))
            if not polys:
                skipped.append({"id": sid, "reason": "empty shape"})
                continue
            k = 1.0 / mm_per_local_unit(ref)       # a redo group carries the shape's transform
            if src_el is not None:
                kd = mm_per_local_unit(src_el)
                L_mm, W_mm = length_mm or dl * kd, width_mm or dw * kd
            else:
                L_mm, W_mm = length_mm or 5.0, width_mm or 4.0
            sp_mm = row_spacing_mm or W_mm
            chains, st = [], {"rows": 0, "pieces": 0, "travel": 0.0}
            for poly in polys:
                ch, s1 = M.motif_fill(poly, m, L_mm * k, W_mm * k, row_spacing=sp_mm * k,
                                      angle_deg=angle, stagger=stagger,
                                      max_stitch=max_stitch_mm * k,
                                      min_stitch=M.MIN_STITCH_MM * k,
                                      travel_stitch=M.TRAVEL_STITCH_MM * k,
                                      max_travel=max_travel_mm * k, edge=edge)
                chains += ch
                for key in ("rows", "pieces", "travel"):
                    st[key] += s1.get(key, 0)
            gid = sid if redo else f"{sid}_motif"
            seg = [math.dist(a, b) / k for ch in chains for a, b in zip(ch, ch[1:])]
            rows.append({"id": sid, "group": gid, "motif": m.name, "rows": st["rows"],
                         "pieces": st["pieces"], "paths": len(chains),
                         "travel_on_edge_mm": round(st.get("travel", 0.0) / k, 1),
                         "needle_points": sum(len(c) for c in chains),
                         "longest_stitch_mm": round(max(seg), 2) if seg else 0,
                         "kept_fill": bool(keep_fill and not redo)})
            if dry_run or not chains:
                continue
            if group is None:
                n = 2
                while gid in by_id:
                    gid = f"{sid}_motif{n}"
                    n += 1
                rows[-1]["group"] = gid
                group = etree.Element(f"{{{SVG_NS}}}g")
                group.set("id", gid)
                group.set(INKSCAPE_LABEL, f"{sid} motif fill")
                if transform:
                    group.set("transform", transform)
                group.set(SOURCE_ATTR, json.dumps({"kind": "motif-fill", "d": d,
                                                   "colour": colour, "transform": transform,
                                                   "shape": sid}))
                parent = shape_el.getparent()
                parent.insert(parent.index(shape_el) + 1, group)
                by_id[gid] = group
                if not keep_fill:
                    parent.remove(shape_el)
                    removed.append(sid)
            else:
                for child in list(group):
                    if child.get("id"):
                        removed.append(child.get("id"))
                    group.remove(child)
            for i, ch in enumerate(chains):
                p = etree.SubElement(group, f"{{{SVG_NS}}}path")
                pid, n = f"{gid}_{i + 1}", 2
                while pid in by_id:
                    pid = f"{gid}_{i + 1}_{n}"
                    n += 1
                p.set("id", pid)
                by_id[pid] = p
                extra = {"trim_after": "true"} if i < len(chains) - 1 else {}
                make_manual(p, [ch], colour, 0.3 * k, extra)
                touched.append(pid)
        return {"dry_run": dry_run, "elements": rows, "skipped": skipped,
                "_touched": touched, "_removed": [r for r in removed if r not in touched]}

    if dry_run:
        payload = mutate(_load_tree(ctx, project_path))
        payload.pop("_touched", None)
        payload.pop("_removed", None)
    else:
        payload = _save(ctx, project_path, f"motif fill --motif {motif_from or name}", mutate)
    emit(ctx, payload)


# -------------------------------------------------------------------- fishbone

@click.group("fishbone")
def fishbone():
    """Fishbone satin: columns filled with stitches that cross at a centre vein."""


@fishbone.command("apply")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--ids", "ids_csv", required=True, help="Comma-separated satin column ids.")
@click.option("--spacing-mm", type=click.FloatRange(0.2, 3.0), default=0.4, show_default=True,
              help="Distance along the centre between one stitch and the next (they "
                   "alternate sides, so each side gets a stitch every 2x this, laid twice).")
@click.option("--angle", type=click.FloatRange(5.0, 80.0), default=None,
              help="Tilt of the stitches from square across, degrees (default 40). Sets the "
                   "overlap: tan(angle) = spacing / (2 x overlap).")
@click.option("--overlap-mm", type=click.FloatRange(0.05, 5.0), default=None,
              help="How far each stitch reaches past the centre (instead of --angle).")
@click.option("--underlay/--no-underlay", default=True, show_default=True,
              help="An edge-walk underlay first, 0.4 mm inside each rail.")
@click.option("--reverse", is_flag=True, help="Sew from the other end of the column.")
@click.option("--dry-run", is_flag=True)
@click.pass_context
def fishbone_apply(ctx, project_path, ids_csv, spacing_mm, angle, overlap_mm, underlay,
                   reverse, dry_run):
    """Turn satin columns into fishbone satins.

    Stitches run from each edge across the centre line to --overlap-mm past
    it, tilted towards the end of the column (the end the rails run to;
    --reverse for the other), alternating sides, so the two sets cross in a
    braid down the middle. No stitch is longer than a little over half the
    width, so a fishbone covers a leaf about twice as wide as a satin can.
    The column becomes a manual stitch path (the engine sews its nodes as
    they are); its satin path is kept on the element (data-cli-source), so
    running the command again restyles from it, and undo restores it.
    """
    from cli_anything_inkstitch.embroidery import fishbone as FB
    from cli_anything_inkstitch.embroidery import motif as M
    from cli_anything_inkstitch.svg.elements import classify
    ids = _ids(ids_csv)
    if angle is not None and overlap_mm is not None:
        raise UserError("give --angle or --overlap-mm, not both")
    if angle is None and overlap_mm is None:
        angle = 40.0

    def mutate(tree):
        root = tree.getroot()
        by_id = {e.get("id"): e for e in root.iter() if isinstance(e.tag, str) and e.get("id")}
        rows, skipped, touched = [], [], []
        for sid in ids:
            elem = by_id.get(sid)
            source = elem.get(SOURCE_ATTR) if elem is not None else None
            src = json.loads(source) if source else None
            if elem is None or etree.QName(elem).localname != "path":
                skipped.append({"id": sid, "reason": "not a path"})
                continue
            if not (src and src.get("kind") == "fishbone") and classify(elem) != "satin_column":
                skipped.append({"id": sid, "reason": "not a satin column"})
                continue
            colour = paint(elem, "stroke") or paint(elem, "fill")
            if colour is None:
                skipped.append({"id": sid, "reason": "no stroke colour"})
                continue
            d = src["d"] if src else elem.get("d")
            try:
                ra, rb, rungs = FB.rails_and_rungs(subpaths(d))
            except ValueError as e:
                skipped.append({"id": sid, "reason": str(e)})
                continue
            k = 1.0 / mm_per_local_unit(elem)
            pts, st = FB.fishbone(FB.Column(ra, rb, rungs), spacing=spacing_mm * k,
                                  angle_deg=angle,
                                  overlap=None if overlap_mm is None else overlap_mm * k,
                                  underlay_inset=0.4 * k if underlay else None,
                                  underlay_stitch=2.0 * k, reverse=reverse,
                                  min_stitch=0.1 * k)
            row = {"id": sid, "angle_deg": st["angle_deg"],
                   "overlap_mm": round(st["overlap"] / k, 3),
                   "spacing_mm": spacing_mm, "needle_points": len(pts),
                   "length_mm": round(st["length"] / k, 1),
                   "widest_mm": round(st["widest"] / k, 2),
                   "longest_stitch_mm": round(st["longest"] / k, 2)}
            if st["longest"] / k > FB.MAX_STITCH_MM:
                row["warning"] = (f"stitches up to {st['longest'] / k:.1f} mm: longer than "
                                  f"{FB.MAX_STITCH_MM:g} mm snag; lower --angle or split the leaf "
                                  "into two columns")
            rows.append(row)
            if dry_run:
                continue
            if not src:
                elem.set(SOURCE_ATTR, json.dumps({"kind": "fishbone", "d": d}))
            make_manual(elem, [M.drop_short(pts, 0.1 * k)], colour, 0.3 * k)
            touched.append(sid)
        return {"dry_run": dry_run, "elements": rows, "skipped": skipped, "_touched": touched}

    if dry_run:
        payload = mutate(_load_tree(ctx, project_path))
        payload.pop("_touched", None)
    else:
        payload = _save(ctx, project_path, "fishbone apply", mutate)
    emit(ctx, payload)
