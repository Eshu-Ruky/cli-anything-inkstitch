"""`tools carve` and `tools hand-stitch`: texture effects (P8-5).

Registered on the tools group from cli.py. Rules, sources and engine
readers: embroidery/texture.py.
"""

from __future__ import annotations

import math

import click
from lxml import etree

from cli_anything_inkstitch.commands._helpers import open_project
from cli_anything_inkstitch.errors import ProjectError, UserError
from cli_anything_inkstitch.output import emit

SVG_NS = "http://www.w3.org/2000/svg"
_SHAPES = ("path", "rect", "circle", "ellipse", "line", "polygon", "polyline")
SOURCE_ATTR = "data-cli-hand-source"      # the line's own d before hand-stitch (ours)
_FILLS = ("auto_fill", "tatami_fill", "contour_fill", "guided_fill", "circular_fill",
          "linear_gradient_fill")


def _ensure_pattern_marker(root) -> None:
    """A marker definition so Inkscape draws the pattern sign; the engine
    reads only the style (lib/marker.py get_marker_elements)."""
    defs = root.find(f"{{{SVG_NS}}}defs")
    if defs is None:
        defs = etree.Element(f"{{{SVG_NS}}}defs")
        root.insert(0, defs)
    if any(e.get("id") == "inkstitch-pattern-marker" for e in defs.iter()):
        return
    m = etree.SubElement(defs, f"{{{SVG_NS}}}marker")
    m.set("id", "inkstitch-pattern-marker")
    m.set("refX", "10")
    m.set("refY", "5")
    m.set("orient", "auto")
    m.set("style", "overflow:visible")
    m.set("markerUnits", "userSpaceOnUse")
    m.set("markerWidth", "0.5")
    m.set("viewBox", "0 0 1 1")
    c = etree.SubElement(m, f"{{{SVG_NS}}}circle")
    c.set("cx", "5")
    c.set("cy", "5")
    c.set("r", "4.8")
    c.set("style", "fill:#fafafa;stroke:#ff5500;stroke-width:0.5")


def _own_group(elem, by_id) -> etree._Element:
    """The target's parent group if the target is alone in it (with its
    patterns), else a new group wrapped round it: every element of a group
    takes that group's patterns (lib/marker.py "./parent::svg:g/*")."""
    from cli_anything_inkstitch.embroidery.texture import PATTERN_MARK
    parent = elem.getparent()
    others = [c for c in parent if c is not elem and isinstance(c.tag, str)
              and etree.QName(c).localname in _SHAPES
              and PATTERN_MARK not in (c.get("style") or "")]
    if not others and etree.QName(parent).localname == "g":
        return parent
    g = etree.Element(f"{{{SVG_NS}}}g")
    gid, n = f"{elem.get('id')}_texture", 1
    while gid in by_id:
        n += 1
        gid = f"{elem.get('id')}_texture{n}"
    g.set("id", gid)
    by_id[gid] = g
    parent.insert(parent.index(elem), g)
    g.append(elem)
    return g


@click.command("carve")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--ids", "ids_csv", required=True, help="Fills or satins to carve.")
@click.option("--angle", type=float, default=45.0, show_default=True,
              help="Carving line angle, degrees counter-clockwise from horizontal on screen.")
@click.option("--spacing-mm", type=click.FloatRange(0.5, 50.0), default=None,
              help="Distance between carving lines (default 3).")
@click.option("--interval", default="1", show_default=True,
              help="Pattern interval: keep every n-th crossing ('1', '2', '1 3' ...).")
@click.option("--emboss", "emboss_csv", default=None,
              help="Closed shapes (ids) that become emboss areas of the target: inside them "
                   "the target's splits are removed and its stitches float. One target only.")
@click.option("--no-lines", is_flag=True, help="Only the emboss areas, no carving lines.")
@click.option("--remove", is_flag=True,
              help="Take the carving lines away and un-mark the emboss areas.")
@click.option("--split-floats", is_flag=True,
              help="Fills: add split lines inside the emboss areas (a stroke pattern square "
                   "to the rows) until the longest float is 7.5 mm or less. Needs the engine.")
@click.option("--no-measure", is_flag=True,
              help="Don't run the engine to measure the emboss floats; estimate them from "
                   "the shapes instead (an upper bound).")
@click.option("--dry-run", is_flag=True)
@click.pass_context
def carve(ctx, project_path, ids_csv, angle, spacing_mm, interval, emboss_csv, no_lines,
          remove, split_floats, no_measure, dry_run):
    """Carving lines and emboss areas on fills and satins (P8-5).

    Carving: parallel lines at --angle, --spacing-mm apart, become the
    engine's stroke pattern for the target: a needle penetration wherever a
    stitch crosses a line, a carved groove. Emboss: --emboss shapes become a
    fill pattern: inside them the target's split points are removed, so its
    stitches float across. The longest float through the emboss areas is
    measured on the engine's plan: over 8.0 mm it is warned (snags, machine
    auto-split), 3.0-7.5 mm is ideal; --split-floats cuts it down. Each target is
    put in a group of its own so no other element takes its pattern. The
    pattern elements are not sewn. Re-running replaces the lines. One undo
    step.
    """
    from cli_anything_inkstitch.commands.puff import _local_scale, _move_after
    from cli_anything_inkstitch.embroidery import texture as tx
    from cli_anything_inkstitch.history import document_replace, make_entry, push
    from cli_anything_inkstitch.svg.attrs import qname
    from cli_anything_inkstitch.svg.elements import classify
    from cli_anything_inkstitch.svg.geometry import element_bbox
    from cli_anything_inkstitch.svg.units import mm_per_user_unit

    ids = [s.strip() for s in ids_csv.split(",") if s.strip()]
    emboss = [s.strip() for s in (emboss_csv or "").split(",") if s.strip()]
    if emboss and len(ids) != 1:
        raise UserError("--emboss works on one target (--ids with one id)")
    try:
        iv = [int(x) for x in interval.split()]
        if not iv or any(x < 1 for x in iv):
            raise ValueError
    except ValueError:
        raise UserError("--interval is one or more whole numbers >= 1, e.g. '1' or '1 3'")
    spacing = spacing_mm or tx.CARVE_SPACING_MM
    with open_project(ctx, project_path, mutate=not dry_run) as (proj, tree):
        if tree is None:
            raise ProjectError("project has no SVG; run `document open --svg` first")
        root = tree.getroot()
        before = etree.tostring(root).decode("utf-8")
        by_id = {e.get("id"): e for e in root.iter() if isinstance(e.tag, str) and e.get("id")}
        missing = [i for i in ids + emboss if i not in by_id]
        if missing:
            raise UserError(f"unknown id(s): {', '.join(missing)}")
        mm_uu = mm_per_user_unit(root)
        report, skipped, warnings, guards = [], [], [], []
        for tid in ids:
            elem = by_id[tid]
            kind = classify(elem)
            if kind != "satin_column" and kind not in _FILLS + ("legacy_fill",):
                skipped.append({"id": tid, "reason": f"a {kind}: carving works on fills and "
                                "satins"})
                continue
            old = [c for c in elem.getparent()
                   if (c.get("id") or "").startswith((f"{tid}_carve", f"{tid}_emboss_split"))]
            entry = {"id": tid, "kind": kind, "removed_lines": len(old)}
            if remove:
                for c in old:
                    c.getparent().remove(c)
                unmarked = []
                for c in elem.getparent():
                    if c is not elem and tx.PATTERN_MARK in (c.get("style") or "") \
                            and c.get(qname("pattern_interval")) is None:
                        c.set("style", ";".join(s for s in (c.get("style") or "").split(";")
                                                if "inkstitch-pattern-marker" not in s))
                        unmarked.append(c.get("id"))
                entry["unmarked"] = unmarked
                report.append(entry)
                continue
            for c in old:
                c.getparent().remove(c)
            group = _own_group(elem, by_id)
            entry["group"] = group.get("id")
            mm_local = mm_uu * _local_scale(elem)
            if not no_lines:
                bb = element_bbox(elem)
                if bb is None:
                    skipped.append({"id": tid, "reason": "no geometry"})
                    continue
                lines = tx.carve_lines(bb, angle, spacing / mm_local, 1.0 / mm_local)
                pat = etree.Element(f"{{{SVG_NS}}}path")
                pat.set("id", f"{tid}_carve")
                pat.set("d", tx.lines_d(lines))
                if elem.get("transform"):
                    pat.set("transform", elem.get("transform"))
                pat.set("style", f"fill:none;stroke:#ff5500;stroke-width:{0.1 / mm_local:.4g};"
                                 + tx.PATTERN_STYLE)
                pat.set(qname("pattern_interval"), " ".join(str(x) for x in iv))
                pat.set(qname("pattern_offset"), "0")
                group.insert(group.index(elem) + 1, pat)
                entry["lines"] = len(lines)
            areas = []
            for eid in emboss:
                shape = by_id[eid]
                if shape is elem:
                    raise UserError("an emboss area can't be the target itself")
                if shape.getparent() is not group:
                    _move_after(shape, elem)
                style = shape.get("style") or ""
                if tx.PATTERN_MARK not in style:
                    shape.set("style", (style.rstrip(";") + ";" if style else "") + tx.PATTERN_STYLE)
                for k in ("pattern_interval", "pattern_offset"):
                    shape.attrib.pop(qname(k), None)
                areas.append(eid)
            entry["emboss"] = areas
            if areas:
                guards.append((entry, elem, group, kind, areas))
            report.append(entry)
        if guards and not remove:
            _ensure_pattern_marker(root)
            for entry, elem, group, kind, areas in guards:
                _float_guard(ctx, proj, root, by_id, entry, elem, group, kind, areas,
                             split_floats, no_measure, warnings)
        if not dry_run:
            _ensure_pattern_marker(root)
            push(proj.history, make_entry(
                command=f"tools carve --ids {ids_csv}" + (" --remove" if remove else ""),
                patch=document_replace(before, etree.tostring(root).decode("utf-8"))))
    emit(ctx, {"dry_run": dry_run, "angle": angle, "spacing_mm": spacing, "interval": iv,
               "targets": report, "skipped": skipped, "warnings": warnings,
               "next": "look at the whole stitch plan: the carving shows as rows of "
                       "penetrations; sew a test (spacing and angle are starting points)"})


def _engine_float(binary, root, tid, zone, uu) -> float:
    """Longest stitch (mm) the engine plans for ``tid`` through ``zone``."""
    import tempfile
    from pathlib import Path

    from cli_anything_inkstitch.artifact.design_model import _render_plan, extract_stitch_blocks
    from cli_anything_inkstitch.embroidery import texture as tx
    with tempfile.TemporaryDirectory(prefix="inkstitch-emboss-") as td:
        path = Path(td) / "design.svg"
        path.write_bytes(etree.tostring(root))
        blocks = extract_stitch_blocks(_render_plan(binary, str(path), [tid]))["blocks"]
    paths = [p["points"] if isinstance(p, dict) else p for b in blocks for p in b["paths"]]
    return tx.longest_float(paths, zone, 1.0 * uu) / uu


def _estimate_float(elem, zone, angle_deg, uu) -> float:
    """Without the engine: a fill row's penetrations sit max_stitch_length_mm
    apart (lib/stitches/fill.py stitch_row), so a chord c of the zone along
    the rows is spanned by at most floor(c / step) + 2 of those steps once the
    points inside are taken away. An upper bound; the 10 mm dot gives
    4 x (2 + 2) = 16 mm, what the engine plans (tests/test_texture.py)."""
    from shapely.geometry import LineString
    from cli_anything_inkstitch.embroidery import texture as tx
    from cli_anything_inkstitch.svg.attrs import qname
    try:
        step = float(elem.get(qname("max_stitch_length_mm")) or 4.0)   # FillStitch default 4.0
    except ValueError:
        step = 4.0
    lines = tx.carve_lines(zone.bounds, angle_deg, 0.1 * uu, 1.0 * uu)
    chord = 0.0
    for ln in lines:
        g = LineString(ln).intersection(zone)
        for part in getattr(g, "geoms", [g]):
            chord = max(chord, part.length)
    return step * (math.floor(chord / uu / step) + 2)


def _float_guard(ctx, proj, root, by_id, entry, elem, group, kind, areas, split, no_measure,
                 warnings):
    """Ruky's review of PR 44, item 3a: measure the longest float through the
    emboss areas; warn over 8.0 mm; with --split-floats add a stroke pattern of
    split lines square to the rows (lib/patterns.py _apply_stroke_patterns runs
    after _apply_fill_patterns, so its penetrations survive the emboss)."""
    from shapely.ops import unary_union

    from cli_anything_inkstitch.binary import discover
    from cli_anything_inkstitch.embroidery import texture as tx
    from cli_anything_inkstitch.embroidery.overlap import _invert, uu_per_mm
    from cli_anything_inkstitch.svg.attrs import qname
    from cli_anything_inkstitch.svg.geometry import apply_matrix, ctm_for

    uu = uu_per_mm(root)
    zones = [z for z in (tx.zone_polygon(by_id[e]) for e in areas) if z is not None]
    if not zones:
        return
    zone = unary_union(zones)
    if kind != "satin_column":
        body = tx.zone_polygon(elem)
        if body is not None:
            zone = zone.intersection(body)
    if zone.is_empty:
        entry["float"] = {"longest_mm": 0.0, "note": "the emboss areas miss the target"}
        return
    try:
        fill_angle = float(elem.get(qname("angle")) or 0.0)      # FillStitch.angle, degrees
    except ValueError:
        fill_angle = 0.0
    binary = None if no_measure else discover(ctx.obj.get("binary_override"), proj.session)
    if split and binary is None:
        raise UserError("--split-floats measures each try with the Ink/Stitch binary, which "
                        "wasn't found (or --no-measure was given)")
    tid = elem.get("id")
    if binary is not None:
        longest, how = _engine_float(binary, root, tid, zone, uu), "engine"
    elif kind == "satin_column":
        longest, how = None, "not measured (satin without the engine)"
    else:
        longest, how = _estimate_float(elem, zone, fill_angle, uu), "estimate (upper bound)"
    info = {"longest_mm": None if longest is None else round(longest, 2), "measured_by": how,
            "max_mm": tx.FLOAT_MAX_MM, "ideal_mm": list(tx.FLOAT_IDEAL_MM)}
    if split and longest is not None and longest > tx.FLOAT_IDEAL_MM[1]:
        if kind == "satin_column":
            info["split"] = ("not for satins: a satin stitch spans the column; narrow it or "
                             "give it max_stitch_length_mm")
        else:
            inv = _invert(ctm_for(group))
            piece, sp = tx.SPLIT_START_MM, None
            while True:
                if sp is not None:
                    sp.getparent().remove(sp)
                lines = tx.split_lines(zone, fill_angle, piece * uu, 0.5 * uu)
                lines = [[apply_matrix(inv, x, y) for x, y in ln] for ln in lines]
                sp = etree.Element(f"{{{SVG_NS}}}path")
                sp.set("id", f"{tid}_emboss_split")
                sp.set("d", tx.lines_d(lines))
                sp.set("style", f"fill:none;stroke:#ff00aa;stroke-width:{0.1 * uu:.4g};"
                                + tx.PATTERN_STYLE)
                sp.set(qname("pattern_interval"), "1")
                sp.set(qname("pattern_offset"), "0")
                group.insert(group.index(elem) + 1, sp)
                longest = _engine_float(binary, root, tid, zone, uu)
                if longest <= tx.FLOAT_IDEAL_MM[1] or piece <= tx.SPLIT_MIN_MM:
                    break
                piece -= 1.0
            info["split"] = {"id": sp.get("id"), "spacing_mm": piece, "lines": len(lines)}
            info["longest_mm"] = round(longest, 2)
    if longest is not None and longest > tx.FLOAT_MAX_MM:
        warnings.append(f"{tid} ({', '.join(areas)}): {tx.FLOAT_WARNING} "
                        f"(longest {longest:.1f} mm, {how})")
        if not split and kind != "satin_column":
            info["next"] = "rerun with --split-floats, or make the emboss area smaller"
    elif longest is not None and longest < tx.FLOAT_IDEAL_MM[0]:
        info["note"] = (f"floats under {tx.FLOAT_IDEAL_MM[0]:g} mm: the emboss will barely "
                        "show")
    entry["float"] = info


@click.command("hand-stitch")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--ids", "ids_csv", required=True, help="Running stitches, satins or fills.")
@click.option("--length-mm", type=click.FloatRange(1.0, 8.0), default=None,
              help="Running stitch length (default 4.0, Wilcom's hand-made look).")
@click.option("--length-jitter", type=click.FloatRange(0, 60), default=None,
              help="Stitch length variation, ± % (default 25).")
@click.option("--angle", type=click.FloatRange(0, 25), default=None,
              help="Running stitches: angle variation in degrees (default 6; 0 = the "
                   "engine's own random length only, the line unchanged).")
@click.option("--spacing-jitter", type=click.FloatRange(0, 80), default=None,
              help="Satins: random zig-zag spacing, ± % (default 30).")
@click.option("--seed", default=None, help="Random seed (default: the element id).")
@click.option("--dry-run", is_flag=True)
@click.pass_context
def hand_stitch(ctx, project_path, ids_csv, length_mm, length_jitter, angle, spacing_jitter,
                seed, dry_run):
    """A hand-stitched look (P8-5): random stitch length and angle.

    Running stitches: --length-mm stitches varying by --length-jitter; with
    --angle each needle point also moves off the line (at most 0.4 mm), so
    the line is rewritten as a manual stitch with lock stitches forced (its
    own line is kept and re-used on a re-run). Satins: random width increase
    and decrease (length) and random zig-zag spacing, split off. Fills: the
    engine's random stitch length. One undo step.
    """
    from cli_anything_inkstitch.artifact.design_model import split_subpaths
    from cli_anything_inkstitch.artifact.gate import flatten_path
    from cli_anything_inkstitch.commands.puff import _local_scale
    from cli_anything_inkstitch.embroidery import texture as tx
    from cli_anything_inkstitch.history import document_replace, make_entry, push
    from cli_anything_inkstitch.svg.attrs import qname
    from cli_anything_inkstitch.svg.elements import classify, set_params_on
    from cli_anything_inkstitch.svg.units import mm_per_user_unit

    length_mm = length_mm or tx.HAND_RUN_MM
    jitter = tx.LENGTH_JITTER if length_jitter is None else length_jitter
    angle = tx.ANGLE_DEG if angle is None else angle
    sp_jit = tx.SATIN_SPACING_JITTER if spacing_jitter is None else spacing_jitter
    ids = [s.strip() for s in ids_csv.split(",") if s.strip()]
    with open_project(ctx, project_path, mutate=not dry_run) as (proj, tree):
        if tree is None:
            raise ProjectError("project has no SVG; run `document open --svg` first")
        root = tree.getroot()
        before = etree.tostring(root).decode("utf-8")
        by_id = {e.get("id"): e for e in root.iter() if isinstance(e.tag, str) and e.get("id")}
        missing = [i for i in ids if i not in by_id]
        if missing:
            raise UserError(f"unknown id(s): {', '.join(missing)}")
        mm_uu = mm_per_user_unit(root)
        done, skipped = [], []
        for eid in ids:
            elem = by_id[eid]
            kind = classify(elem)
            src = elem.get(SOURCE_ATTR)
            if src is not None and kind == "manual_stitch":
                kind = "running_stitch"          # ours from a previous run
            values, d = {}, None
            if kind in ("running_stitch", "bean_stitch"):
                if etree.QName(elem).localname != "path" and angle > 0:
                    skipped.append({"id": eid, "reason": "angle jitter needs a <path>"})
                    continue
                if angle > 0:
                    mm_local = mm_uu * _local_scale(elem)
                    line_d = src if src is not None else elem.get("d")
                    pts = []
                    for i, sub in enumerate(split_subpaths(line_d)):
                        poly = flatten_path(sub)
                        if len(poly) < 2:
                            continue
                        pts.append(tx.hand_stitch_points(
                            poly, length_mm / mm_local, jitter, angle,
                            tx.WOBBLE_MAX_MM / mm_local, f"{seed or eid}:{i}"))
                    d = " ".join("M " + " L ".join(f"{x:.4f},{y:.4f}" for x, y in p)
                                 for p in pts)
                    values = {"stroke_method": "manual_stitch", "force_lock_stitches": "True"}
                    done.append({"id": eid, "as": "manual_stitch",
                                 "stitches": sum(len(p) - 1 for p in pts)})
                else:
                    values = tx.run_hand_settings(length_mm, jitter)
                    if src is not None:
                        d = src
                        values["stroke_method"] = ""
                        values["force_lock_stitches"] = ""
                    done.append({"id": eid, "as": "running_stitch"})
            elif kind == "satin_column":
                values = tx.satin_hand_settings(jitter, sp_jit)
                done.append({"id": eid, "as": "satin_column"})
            elif kind in _FILLS:
                values = tx.fill_hand_settings(jitter)
                done.append({"id": eid, "as": kind})
            else:
                skipped.append({"id": eid, "reason": f"a {kind}: hand stitch works on running "
                                "stitches, satins and row fills"})
                continue
            if seed:
                values["random_seed"] = seed
            if not dry_run:
                if d is not None:
                    if src is None and values.get("stroke_method") == "manual_stitch":
                        elem.set(SOURCE_ATTR, elem.get("d"))
                    elem.set("d", d)
                    if values.get("stroke_method") == "":
                        elem.attrib.pop(SOURCE_ATTR, None)
                for k, v in values.items():
                    if v == "":
                        elem.attrib.pop(qname(k), None)
                    else:
                        elem.set(qname(k), v)
                rec = proj.elements.setdefault(eid, {})
                rec["stitch_type"] = classify(elem)
                rec["set_params"] = set_params_on(elem)
        if not dry_run and done:
            push(proj.history, make_entry(
                command=f"tools hand-stitch --ids {ids_csv}",
                patch=document_replace(before, etree.tostring(root).decode("utf-8"))))
    emit(ctx, {"dry_run": dry_run, "length_mm": length_mm, "length_jitter": jitter,
               "angle": angle, "spacing_jitter": sp_jit, "elements": done, "skipped": skipped})
