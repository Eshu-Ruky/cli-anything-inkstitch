"""`tools puff`: turn satin columns into 3D puff columns (P8-1).

Registered on the tools group from cli.py so the logic stays out of
tools.py. Rules and sources: embroidery/puff.py, skills/3d-puff/SKILL.md.
"""

from __future__ import annotations

import math

import click
from lxml import etree

from cli_anything_inkstitch.commands._helpers import open_project
from cli_anything_inkstitch.errors import UserError
from cli_anything_inkstitch.output import emit

from cli_anything_inkstitch.cap import CAP_SUFFIX  # noqa: E402,F401  moved down (M-4 B2)
from cli_anything_inkstitch.embroidery.puff import (  # noqa: E402
    satin_rails as _rails,
    stitchables as _stitchables,
)


def _invert(m):
    from cli_anything_inkstitch.svg.geometry import invert_matrix
    inv = invert_matrix(m)
    if inv is None:
        raise UserError("an element's transform is degenerate (zero scale)")
    return inv


def _move_after(elem, anchor) -> None:
    """Move elem to just after anchor (another parent maybe), keeping where it
    renders: its new transform is inv(ctm(new parent)) x ctm(elem)."""
    from cli_anything_inkstitch.svg.geometry import IDENTITY, ctm_for, matrix_multiply
    full = ctm_for(elem)
    parent = anchor.getparent()
    local = matrix_multiply(_invert(ctm_for(parent)), full)
    elem.getparent().remove(elem)
    parent.insert(parent.index(anchor) + 1, elem)
    if all(abs(x - y) < 1e-9 for x, y in zip(local, IDENTITY)):
        elem.attrib.pop("transform", None)
    else:
        elem.set("transform", "matrix(" + ",".join(f"{v:.6g}" for v in local) + ")")


def _local_scale(elem) -> float:
    from cli_anything_inkstitch.svg.geometry import ctm_for
    a, b, c, d, _e, _f = ctm_for(elem)
    return math.sqrt(abs(a * d - b * c)) or 1.0


def _widths_mm(rails, mm_per_local):
    from cli_anything_inkstitch.svg.polyline import point_to_poly_dist, sample_poly
    w = sorted(point_to_poly_dist(p, rails[1]) * mm_per_local for p in sample_poly(rails[0], 24))
    inner = w[1:-1] if len(w) > 4 else w
    return min(inner), max(inner)


@click.command("puff")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--ids", "ids_csv", required=True,
              help="Comma-separated satin column ids to sew over foam.")
@click.option("--foam-mm", type=click.FloatRange(1.0, 6.0), default=3.0, show_default=True,
              help="Foam thickness (Wilcom: 3-4 mm dense embroidery foam).")
@click.option("--spacing-mm", type=click.FloatRange(0.1, 0.4), default=None,
              help="Satin spacing, peak to peak (default 0.18, Wilcom's puff density).")
@click.option("--cap-depth-mm", type=click.FloatRange(0.5, 4.0), default=None,
              help="How far an end cap reaches into the column (default 1.5).")
@click.option("--no-caps", is_flag=True, help="Do not add end caps.")
@click.option("--no-stop", is_flag=True,
              help="Do not stop the machine before the puff columns.")
@click.option("--keep-rungs", is_flag=True,
              help="Keep the columns' own rungs (default: rungs square to the centre line "
                   "every 1 mm, so curved columns turn smoothly).")
@click.option("--fills", is_flag=True,
              help="Also puff filled shapes too big for satin: a fill over the foam with a "
                   "3 mm satin border that cuts it (rays and points become satin columns). "
                   "Without it a fill is skipped.")
@click.option("--dry-run", is_flag=True, help="Report the plan; change nothing.")
@click.pass_context
def puff_cmd(ctx, project_path, ids_csv, foam_mm, spacing_mm, cap_depth_mm, no_caps,
             no_stop, keep_rungs, fills, dry_run):
    """3D puff (P8-1): sew these satin columns over foam.

    Each column gets the puff settings (0.18 mm spacing, no underlay but one
    4 mm centre run to tack the foam, no pull compensation, no split, stitch
    shortening only on tight curves) and a feathered cap satin on each open
    end that cuts the foam 0.5 mm past the end. An end that runs into another
    puff column gets no cap. The puff columns move after every flat element
    (they sew last) and the last flat element stops the machine so the foam
    can be laid. Widths outside 3-7 mm are warned, under 2 or over 12 mm
    refused. Re-running replaces the caps. One history entry.

    An end that runs on over another puff column is cut back to 0.8 mm inside
    it. A filled shape (--fills) becomes a fill inside a satin border; it
    stands a little lower than satin, so sew a test first.
    """
    wanted = [s.strip() for s in ids_csv.split(",") if s.strip()]
    if not wanted:
        raise UserError("give --ids")
    emit(ctx, run_puff(ctx, project_path, wanted, foam_mm=foam_mm, spacing_mm=spacing_mm,
                       cap_depth_mm=cap_depth_mm, no_caps=no_caps, no_stop=no_stop,
                       dry_run=dry_run, fills=fills,
                       command=f"tools puff --ids {ids_csv}" + (" --fills" if fills else ""),
                       even=not keep_rungs))


def _puff_fills(wanted, by_id, mm_uu, skipped) -> tuple[list, list]:
    """Split each filled shape asked for into fill, border and rays
    (embroidery/puff_fill.py). Returns the report and ``wanted`` with the new
    columns in the fill's place. A fill split by an earlier run keeps its
    parts."""
    from cli_anything_inkstitch.embroidery import puff_fill as fl
    from cli_anything_inkstitch.svg.cascade import specified
    from cli_anything_inkstitch.svg.elements import classify, has_fill
    report, out = [], []
    for sid in wanted:
        elem = by_id[sid]
        if classify(elem) == "satin_column" or not has_fill(elem):
            out.append(sid)
            continue
        made = [i for i in by_id if fl.fill_of(i) == sid]
        if not made:
            try:
                made = fl.convert(elem, specified(elem, "fill", "#000000"),
                                  mm_uu * _local_scale(elem))
            except fl.CannotPuff as e:
                skipped.append({"id": sid, "reason": f"this filled shape can't be puffed: {e}"})
                continue
            for new in elem.getparent():
                if new.get("id") in made:
                    by_id[new.get("id")] = new
        report.append({"id": sid, "columns": made})
        out += [i for i in made if i not in wanted]
    return report, out


def _set_rungs(c, even: bool) -> None:
    """The column's rungs as path data: even ones square to its centre line,
    or its own."""
    from cli_anything_inkstitch.embroidery import puff as pf
    from cli_anything_inkstitch.embroidery import puff_fill as pfl
    # a fill's border comes with rungs square to the shape's edge, fanned at notches
    even = even and pfl.BORDER_SUFFIX not in c["id"]
    rungs = (pf.even_rungs(*c["rails"], 1.0 / c["mm_local"], rungs=c["drawn"]) if even else [])
    rung_d = ["M " + " L ".join(f"{x:.4f},{y:.4f}" for x, y in ln) for ln in rungs or c["drawn"]]
    if len(rung_d) == 2:
        # Two rails and two rungs all cross exactly two others, so the
        # engine can't tell them apart and takes the two LONGEST as
        # the rails (lib/elements/satin_column.py rail_indices): a
        # piece shorter than it is wide sewed sideways, crushing the
        # foam. One rung is unambiguous there.
        rung_d = rung_d[:1]
    c.update(rung_d=rung_d, rungs=len(rungs), rebuild=bool(rungs) or "cut_mm" in c)


def _bars_before_stems(columns, sew_before, companions, by_id) -> dict:
    """Re-order puff columns inside each group so a column that runs into
    another sews before it (Ruky's 2nd review: the stem sews after the bars
    so it covers their overlap). A column moves with its caps. The satin
    router's travel runs in a re-ordered group joined the old order's ends,
    so they are removed; the engine connects the columns (stitching through
    gaps under collapse_len, lib/stitch_plan). Groups are never merged:
    a join across groups keeps the document order."""
    from cli_anything_inkstitch.embroidery import puff as pf
    out = {"moved": [], "travel_removed": [], "kept_across_groups": []}
    by_parent = {}
    for c in columns:
        by_parent.setdefault(id(c["elem"].getparent()), []).append(c)
    for group in by_parent.values():
        par = group[0]["elem"].getparent()
        ids = [c["id"] for c in sorted(group, key=lambda c: par.index(c["elem"]))]
        local = {k: {x for x in v if x in ids} for k, v in sew_before.items() if k in ids}
        for k, v in sew_before.items():
            if k in ids and v - set(ids):
                out["kept_across_groups"] += sorted(v - set(ids))
        want = pf.sew_order(ids, local)
        if want == ids:
            continue
        units = {}
        for cid in ids:
            e = by_id[cid]
            unit = [x for x in par if (x.get("id") or "").startswith(f"{cid}{CAP_SUFFIX}")]
            units[cid] = unit + [e]
        first = min(par.index(x) for u in units.values() for x in u)
        for u in units.values():
            for x in u:
                par.remove(x)
        at = first
        for cid in want:
            for x in units[cid]:
                par.insert(at, x)
                at += 1
        for x in list(par):
            if x.get("id") in companions:
                par.remove(x)
                out["travel_removed"].append(x.get("id"))
        out["moved"].append({"group": par.get("id"), "before": ids, "after": want})
    return out


def _trim_between(root, block_ids: set, mm_uu: float) -> list[str]:
    """Trim after each puff element whose next one doesn't touch it. The
    machine carries the thread across the foam otherwise (23 mm on the P8-1
    demo), and the foam has to be torn out from under it. Reader:
    lib/elements/element.py trim_after."""
    from shapely.geometry import LineString

    from cli_anything_inkstitch.embroidery import puff as pf
    from cli_anything_inkstitch.svg.attrs import qname
    from cli_anything_inkstitch.svg.geometry import apply_matrix, ctm_for
    from cli_anything_inkstitch.svg.path import flatten_path, split_subpaths

    def shape(e):
        m = ctm_for(e)
        at = lambda pts: [apply_matrix(m, x, y) for x, y in pts]  # noqa: E731
        rails = _rails(e) if e.get(qname("satin_column")) else None
        if rails:
            return pf.outline_polygon(*(at(r) for r in rails))
        pts = [p for d in split_subpaths(e.get("d") or "") for p in flatten_path(d)]
        return LineString(at(pts)) if len(pts) > 1 else None

    run = [e for e in _stitchables(root) if e.get("id") in block_ids]
    shapes = [shape(e) for e in run]
    out = []
    for e, a, b in zip(run, shapes, shapes[1:]):
        if a is not None and b is not None and a.distance(b) * mm_uu > pf.TRIM_GAP_MM:
            e.set(qname("trim_after"), "True")
            out.append(e.get("id"))
    return out


def run_puff(ctx, project_path, wanted, *, foam_mm=3.0, spacing_mm=None, cap_depth_mm=None,
             no_caps=False, no_stop=False, dry_run=False, command="tools puff",
             strict=True, even=True, fills=False) -> dict:
    """The puff itself (tools puff, tools raise-lettering --style puff).
    strict: raise when no column can be puffed; else report it."""
    from shapely.geometry import LineString
    from shapely.ops import unary_union

    from cli_anything_inkstitch.embroidery.puff_fill import fill_of
    from cli_anything_inkstitch.commands.document import _ensure_context, _record_session_change
    from cli_anything_inkstitch.commands.tools import _satin_colour
    from cli_anything_inkstitch.embroidery import puff as pf
    from cli_anything_inkstitch.history import document_replace, make_entry, push
    from cli_anything_inkstitch.schema.cache import load_schema
    from cli_anything_inkstitch.schema.validate import validate_param
    from cli_anything_inkstitch.svg.attrs import engine_bool, qname
    from cli_anything_inkstitch.svg.elements import classify, set_params_on
    from cli_anything_inkstitch.svg.path import flatten_path
    from cli_anything_inkstitch.svg.units import mm_per_user_unit, satin_parts

    spacing = spacing_mm or pf.SPACING_MM
    depth = cap_depth_mm or pf.CAP_DEPTH_MM
    schema = load_schema()
    st = schema["stitch_types"]["satin_column"]
    satin_vals = pf.satin_settings(spacing)
    cap_vals = pf.cap_settings()
    # our own constants: names the loaded schema knows are checked against
    # it; the built-in bootstrap schema (no mined engine source) lacks some
    # (center_walk_underlay_repeats, random_width_decrease_percent), whose
    # readers puff.py cites and tests/test_puff.py TestEngine proves
    known = set(st.get("params") or {})
    for vals in (satin_vals, cap_vals):
        for k, v in vals.items():
            if v != "" and k in known:
                vals[k] = validate_param(st, k, v)

    with open_project(ctx, project_path, mutate=not dry_run, require_svg=True) as (proj, tree):
        root = tree.getroot()
        before_xml = etree.tostring(root).decode("utf-8")
        mm_uu = mm_per_user_unit(root)
        by_id = {e.get("id"): e for e in root.iter() if isinstance(e.tag, str) and e.get("id")}
        missing = [i for i in wanted if i not in by_id]
        if missing:
            raise UserError(f"unknown id(s): {', '.join(missing)}")

        # old caps of these columns go first: a re-run rebuilds them
        old_caps = [e for e in list(root.iter()) if isinstance(e.tag, str)
                    and any((e.get("id") or "").startswith(f"{s}{CAP_SUFFIX}") for s in wanted)]
        for e in old_caps:
            e.getparent().remove(e)

        columns, skipped, findings = [], [], []
        filled, wanted = _puff_fills(wanted, by_id, mm_uu, skipped) if fills else ([], wanted)
        for sid in wanted:
            elem = by_id[sid]
            if classify(elem) != "satin_column":
                skipped.append({"id": sid, "reason": "puff needs a satin column (Hatch: satin "
                                "only); a fill has nothing to cut the foam at its edge"})
                continue
            rails = _rails(elem)
            if rails is None:
                skipped.append({"id": sid, "reason": "needs two rails"})
                continue
            mm_local = mm_uu * _local_scale(elem)
            closed = pf._closed(rails[0], 0.05 / mm_local)
            body, tips = pf.split_tips(pf.width_profile(*rails, mm_local), closed)
            narrow, wide = pf.sustained_widths(body)
            f = [dict(x, id=sid) for x in pf.width_findings(narrow, wide)]
            findings += f
            if any(x["severity"] == "error" for x in f):
                skipped.append({"id": sid, "reason": f[0]["message"]})
                continue
            own, own_rungs = satin_parts(elem.get("d") or "")
            # Keep the rails' own curves: flattening them to a polygon (12
            # points a curve) put corners in the rails, and the stitches
            # kinked into wedges at every corner (seen on the arch). Only the
            # rungs are replaced; joined ends extend the rails (below).
            drawn = [r for r in (flatten_path(x) for x in own_rungs) if len(r) >= 2]
            col = {"id": sid, "elem": elem, "rails": rails, "mm_local": mm_local,
                   "own": [x.strip() for x in own], "drawn": drawn}
            _set_rungs(col, even)
            columns.append({**col,
                            "narrowest_mm": round(narrow, 2), "widest_mm": round(wide, 2),
                            "typical_mm": sorted(x[1] for x in body)[len(body) // 2]})
        if not columns and not strict:
            return {"dry_run": dry_run, "columns": [], "skipped": skipped,
                    "findings": findings, "reordered": False, "stop_after": None,
                    "warnings": []}
        if not columns:
            raise UserError("no column can be puffed: " + "; ".join(
                f"{s['id']}: {s['reason']}" for s in skipped))

        # ends that run on over another puff column stop just inside it
        polys = {c["id"]: pf.outline_polygon(*c["rails"]) for c in columns}
        for c in sorted(columns, key=lambda c: polys[c["id"]].area):
            rest = unary_union([p for i, p in polys.items() if i != c["id"]])
            got = pf.trim_covered_ends(*c["rails"], rest, 1.0 / c["mm_local"], c["drawn"])
            if got is None:
                continue
            c["rails"], c["cut_mm"] = [got[0], got[1]], got[2]
            polys[c["id"]] = pf.outline_polygon(*c["rails"])
            c["own"] = ["M " + " L ".join(f"{x:.4f},{y:.4f}" for x, y in r) for r in c["rails"]]
            lines = [LineString(r) for r in c["rails"]]
            c["drawn"] = [r for r in c["drawn"] if all(LineString(r).intersects(x) for x in lines)]
            _set_rungs(c, even)

        # caps: one per open end
        outlines = {c["id"]: pf.outline_polygon(*c["rails"]) for c in columns}
        caps = []
        sew_before = {}          # stem id -> ids of the bars that run into it
        ends = {c["id"]: list(zip(pf.end_edges(*c["rails"]),
                                  [e["outward"] for e in pf.end_caps(
                                      c["rails"][0], c["rails"][1], 1.0 / c["mm_local"],
                                      depth_mm=depth, rungs=c["drawn"]) if "outward" in e]))
                for c in columns}           # a closed ring has none
        for c in columns:
            c["caps"] = []
            uu_per_mm = 1.0 / c["mm_local"]
            others = {i: p for i, p in outlines.items() if i != c["id"]}
            for end in pf.end_caps(c["rails"][0], c["rails"][1], uu_per_mm, depth_mm=depth,
                                   rungs=c["drawn"]):
                rec = {"end": end["end"]}
                if "probe" not in end:                       # a closed ring
                    c["caps"].append({**rec, "cap": None, "reason": end["reason"]})
                    continue
                into = pf.joined_to(end["probe"], others)
                if into is None and pf.joined_to(end["probe"], {c["id"]: outlines[c["id"]]}):
                    # the column comes back onto itself (a 9 drawn as one
                    # stroke: its bowl ends on its stem): a join, not an end
                    into = c["id"]
                part = (pf.exposed_cap(end["rails"], unary_union(list(others.values())), uu_per_mm)
                        if into not in (None, c["id"]) and end["rails"] and not no_caps else None)
                if into not in (None, c["id"]) and pf.continues(end["probe"], end["outward"],
                                                     ends[into], 0.6 * uu_per_mm):
                    # end to end with the next piece of the same stroke (the
                    # satin router cuts a stem where a bar meets it): no cap,
                    # no overlap, no order to keep
                    rec["cap"] = None
                    rec["reason"] = "continues into another puff column"
                    rec["continues"] = into
                elif into is not None:
                    # Ruky's 2nd review: at a T-junction foam compression and
                    # pull open a gap; the bar runs 0.8 mm into the stem and
                    # sews first, so the stem covers its end
                    rec["cap"] = None
                    rec["reason"] = "runs into another puff column"
                    rec["joins"] = into
                    rec["overlap_mm"] = pf.JOIN_OVERLAP_MM
                    # only what is missing: a re-run used to add 0.8 mm each
                    # time, pushing the bar on through the stem
                    b = 0.3 * uu_per_mm          # end_caps puts the probe 0.3 mm out
                    mid = tuple(p - o * b for p, o in zip(end["probe"], end["outward"]))
                    want = pf.JOIN_OVERLAP_MM * uu_per_mm
                    more = want - (0 if into == c["id"] else
                                   pf.depth_inside(mid, end["outward"], others[into], 2 * want))
                    if more > 0.02 * uu_per_mm and not part:
                        v = (end["outward"][0] * more, end["outward"][1] * more)
                        c["own"] = [pf.extend_end(r, end["probe"], v) for r in c["own"]]
                    c["rebuild"] = True
                    if into != c["id"]:
                        sew_before.setdefault(into, set()).add(c["id"])
                elif no_caps:
                    continue
                elif end["rails"] is None:
                    rec["cap"] = None
                    rec["reason"] = end["reason"]
                else:
                    part = end["rails"]
                if part:
                    if "reason" in rec:
                        rec["reason"] += "; the part that sticks out is capped"
                    rec["cap"] = f"{c['id']}{CAP_SUFFIX}{end['end']}"
                    rec["_d"] = pf.cap_d(part)
                    rec["_spacing"] = f"{pf.cap_spacing(part):g}"
                c["caps"].append(rec)
                if rec["cap"]:
                    caps.append(rec["cap"])
            c["new_d"] = " ".join(c["own"] + c["rung_d"]) if c["rebuild"] else None
            c["split"] = pf.split_settings(c["widest_mm"], c["typical_mm"]) \
                if c["widest_mm"] > pf.SPLIT_FROM_MM else None

        # order: every flat element first, then each puff column and its caps
        puff_ids = {c["id"] for c in columns}
        order = _stitchables(root)
        # auto_satin's travel runs (inkstitch:path_type="satin-underpath",
        # written by the engine's satin router, lib/stitches/auto_satin.py
        # _route_single_satin and name_elements; the marker its own
        # lib/extensions/select_elements.py selects them by) in a puff
        # column's group travel under the puff: they sew with it after the
        # stop, not with the flat part
        parents = [c["elem"].getparent() for c in columns]
        under = {fill_of(i) for i in puff_ids} & set(by_id)     # fills inside a puffed border
        companions = under | {e.get("id") for e in order if e.get("id") not in puff_ids
                      and e.get(qname("path_type")) == "satin-underpath"
                      and any(e.getparent() is p for p in parents)}
        block = [e for e in order if e.get("id") in puff_ids | companions]
        flats = [e for e in order if e.get("id") not in puff_ids | companions]
        first_puff = order.index(block[0])
        moved = bool(flats) and order.index(flats[-1]) > first_puff

        ctx_obj = _ensure_context(proj)
        prev = dict(ctx_obj.get("puff") or {})
        stop_on = None if (no_stop or not flats) else flats[-1].get("id")
        payload = {
            "dry_run": dry_run, "foam_mm": foam_mm, "spacing_mm": spacing,
            "columns": [{k: c[k] for k in ("id", "narrowest_mm", "widest_mm", "rungs")}
                        | ({"split_mm": float(c["split"]["max_stitch_length_mm"])}
                           if c["split"] else {})
                        | ({"cut_mm": c["cut_mm"]} if "cut_mm" in c else {})
                        | {"caps": [{k: v for k, v in r.items() if not k.startswith("_")}
                                    for r in c["caps"]]} for c in columns],
            "skipped": skipped, "findings": findings,
            **({"fills": filled} if fills else {}),
            "reordered": moved, "stop_after": stop_on,
            "travel_with_puff": sorted(companions),
        }
        warnings = []
        if filled:
            warnings.append("a filled shape stands lower than satin on foam, and its fill settings "
                            "are starting points: sew a test on the real foam first")
        if foam_mm > pf.FOAM_MAX_MM:
            warnings.append(f"{foam_mm:g} mm foam: over {pf.FOAM_MAX_MM:g} mm the needle "
                            "deflects and the satin cannot close over it (Wilcom)")
        if not flats and not no_stop:
            warnings.append("nothing sews before the puff: lay the foam before starting "
                            "the machine")

        if not dry_run:
            # the previous run's stop goes, unless the hand put it there
            if prev.get("stop_after") and prev["stop_after"] != stop_on \
                    and prev["stop_after"] in by_id:
                by_id[prev["stop_after"]].attrib.pop(qname("stop_after"), None)
            anchor = flats[-1] if moved else None
            by_col = {c["id"]: c for c in columns}
            for elem in block:
                c = by_col.get(elem.get("id"))
                if c is None:                    # a companion run
                    if anchor is not None:
                        _move_after(elem, anchor)
                        anchor = elem
                    continue
                if c["new_d"]:
                    elem.set("d", c["new_d"])
                turn = pf.rails_param(*c["rails"])
                if turn:
                    elem.set(qname("reverse_rails"), turn)
                for k, v in {**satin_vals, **(c["split"] or {})}.items():
                    if v == "":
                        elem.attrib.pop(qname(k), None)
                    else:
                        elem.set(qname(k), v)
                if anchor is not None:
                    _move_after(elem, anchor)
                colour = _satin_colour(elem)
                made = [rec for rec in c["caps"] if rec.get("cap")]
                # a column told to start at its rail's first point (lettering:
                # start_at_nearest_point off, satin_column.py first_stitch)
                # does so whatever cap came before it: sew the cap at that
                # end last, or the thread runs back along the whole column
                fixed = not engine_bool(elem.get(qname("start_at_nearest_point"), "True"))
                if fixed:
                    made.reverse()
                for rec in made:
                    cap = etree.Element(elem.tag)
                    cap.set("id", rec["cap"])
                    cap.set("d", rec.pop("_d"))
                    if elem.get("transform"):
                        cap.set("transform", elem.get("transform"))
                    cap.set("style", f"fill:none;stroke:{colour};stroke-width:0.3")
                    for k, v in {**cap_vals,
                                 "zigzag_spacing_mm": rec.pop("_spacing")}.items():
                        if v != "":
                            cap.set(qname(k), v)
                    if len(made) == 2 and rec is made[0]:
                        # the two caps sit at opposite ends of the column, so
                        # the move from the first to the second is the
                        # column's length: trim it (P9-3c: an 18 mm untrimmed
                        # jump on a 20 mm column; the gate called it an error
                        # and both skill-eval runs added the trim by hand).
                        # Reader: lib/elements/element.py trim_after.
                        cap.set(qname("trim_after"), "True")
                    if fixed and rec is made[-1] and rec["end"] == "end":
                        cap.set(qname("trim_after"), "True")
                    # Ruky's 2nd review: the cap sews first and the column's
                    # end covers its inner part (tucked under the column)
                    par = elem.getparent()
                    par.insert(par.index(elem), cap)
                if anchor is not None:
                    anchor = elem
            reorder = _bars_before_stems(columns, sew_before, companions, by_id)
            payload["sew_order"] = reorder
            payload["trims_after"] = _trim_between(root, puff_ids | companions | set(caps), mm_uu)
            if stop_on:
                by_id[stop_on].set(qname("stop_after"), "True")
            after_xml = etree.tostring(root).decode("utf-8")
            push(proj.history, make_entry(command=command,
                                          patch=document_replace(before_xml, after_xml)))
            # the design context remembers the puff (worksheet, re-runs);
            # its own history entry, as document set-fabric does
            before_ctx = dict(ctx_obj)
            ctx_obj["puff"] = {"foam_mm": foam_mm, "spacing_mm": spacing,
                               "cap_depth_mm": depth, "ids": sorted(puff_ids | set(prev.get("ids") or [])),
                               "caps": sorted(set(caps) | {c for c in prev.get("caps") or []
                                                           if c in {e.get("id") for e in root.iter()
                                                                    if isinstance(e.tag, str)}}),
                               "stop_after": stop_on}
            _record_session_change(proj, command,
                                   {"context": before_ctx}, {"context": dict(ctx_obj)})
            new_ids = {e.get("id"): e for e in root.iter() if isinstance(e.tag, str) and e.get("id")}
            for sid in list(puff_ids) + sorted(under) + caps + ([stop_on] if stop_on else []):
                if sid in new_ids:
                    rec = proj.elements.setdefault(sid, {})
                    rec["stitch_type"] = classify(new_ids[sid])
                    rec["set_params"] = set_params_on(new_ids[sid])
            for e in old_caps:
                if e.get("id") not in caps:
                    proj.elements.pop(e.get("id"), None)
        else:
            for c in columns:
                for r in c["caps"]:
                    r.pop("_d", None)
                    r.pop("_spacing", None)
        payload["warnings"] = warnings
        payload["next"] = ("preview the plan: puff sews last after a stop; sew a test on "
                           "the real foam and fabric (skills/3d-puff)")
    return payload


@click.command("puff-check")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--ids", "ids_csv", default=None,
              help="Only these columns. Satin columns that are not puffed yet are allowed: "
                   "their shape is checked (default: every puffed column).")
@click.option("--no-stitches", is_flag=True,
              help="Check the shapes, settings and order only; don't run Ink/Stitch.")
@click.pass_context
def puff_check_cmd(ctx, project_path, ids_csv, no_stitches):
    """Check 3D puff columns: will the foam be cut cleanly and stay hidden?

    Reports what is wrong and where (page mm): columns too thin or wide, open
    ends, sharp corners, gaps and holes too small to tear foam out of, stacked
    columns, changed puff settings, a missing foam stop, flat stitching after
    the puff; and, measured on Ink/Stitch's own stitches, edges the needle
    does not cut, bare foam, holes through a column and thread over loose
    foam. Changes nothing. `ok` is false when any finding is an error.
    """
    from cli_anything_inkstitch.commands._helpers import get_project_path
    from cli_anything_inkstitch.embroidery.puff_check import check_puff
    ids = [s.strip() for s in ids_csv.split(",") if s.strip()] if ids_csv else None
    emit(ctx, check_puff(get_project_path(ctx, project_path), ids=ids,
                         stitches=not no_stitches))
