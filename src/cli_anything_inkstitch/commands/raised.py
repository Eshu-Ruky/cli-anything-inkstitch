"""`tools raise-lettering`: raised satin or puff for lettering (P8-4).

Registered on the tools group from cli.py. Rules and sources:
embroidery/raised.py (padded) and embroidery/puff.py (puff).
"""

from __future__ import annotations

import copy

import click
from lxml import etree

from cli_anything_inkstitch.commands._helpers import open_project
from cli_anything_inkstitch.errors import ProjectError, UserError
from cli_anything_inkstitch.output import emit

PAD_SUFFIX = "_raise_pad"


def _columns_in(root, line_ids, elem_ids):
    """Satin columns of the chosen lettering lines (all lines when neither
    is given) and of the given element ids, in document order, without our
    own pads and puff caps."""
    from cli_anything_inkstitch.commands.puff import CAP_SUFFIX
    from cli_anything_inkstitch.commands.tools import _letter_lines
    from cli_anything_inkstitch.svg.elements import classify
    lines = _letter_lines(root, set(line_ids) if line_ids else None)
    if line_ids:
        found = {g.get("id") for g, _ in lines}
        missing = [i for i in line_ids if i not in found]
        if missing:
            raise UserError(f"not a lettering line (a group of letter groups): "
                            f"{', '.join(missing)}")
    scopes = [g for g, _ in lines] if (line_ids or not elem_ids) else []
    by_id = {e.get("id"): e for e in root.iter() if isinstance(e.tag, str) and e.get("id")}
    for i in elem_ids:
        if i not in by_id:
            raise UserError(f"unknown id {i!r}")
        scopes.append(by_id[i])
    out, seen = [], set()
    for scope in scopes:
        for e in scope.iter():
            if not isinstance(e.tag, str) or not e.get("id") or e.get("id") in seen:
                continue
            sid = e.get("id")
            if PAD_SUFFIX in sid or CAP_SUFFIX in sid:
                continue
            if classify(e) == "satin_column":
                seen.add(sid)
                out.append(e)
    return out, [g.get("id") for g, _ in lines]


@click.command("raise-lettering")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--id", "line_ids", multiple=True,
              help="Lettering line (group of letter groups); default every line.")
@click.option("--ids", "ids_csv", default=None,
              help="Comma-separated element or group ids to raise as well (or instead).")
@click.option("--style", type=click.Choice(["padded", "puff"]), default="padded",
              show_default=True,
              help="padded: satin over satin padding, no foam; puff: over 3D foam.")
@click.option("--layers", type=click.IntRange(2, 4), default=3, show_default=True,
              help="padded: layers including the top satin (Wilcom: 3 or 4).")
@click.option("--foam-mm", type=click.FloatRange(1.0, 6.0), default=3.0, show_default=True,
              help="puff: foam thickness.")
@click.option("--dry-run", is_flag=True, help="Report the plan; change nothing.")
@click.pass_context
def raise_lettering(ctx, project_path, line_ids, ids_csv, style, layers, foam_mm, dry_run):
    """Raised satin for lettering (P8-4).

    padded (default): every satin column of the letters is sewn over
    padding satins, each narrower than the one above (a domed stack: Wilcom
    "Raised satin", 3-4 layers, top at 0.3 mm spacing, no underlay; the base
    pad keeps a centre walk to anchor it). Columns over 7 mm, split columns
    and columns under 1.5 mm stay flat and are listed. puff: the letters'
    columns become puff columns (tools puff); those puff cannot take stay
    flat. Re-running replaces the pads. One undo step (puff: as tools puff).
    """
    from cli_anything_inkstitch.commands.puff import _local_scale, _rails, _widths_mm, run_puff
    from cli_anything_inkstitch.embroidery import raised as rs
    from cli_anything_inkstitch.history import document_replace, make_entry, push
    from cli_anything_inkstitch.svg.attrs import qname
    from cli_anything_inkstitch.svg.elements import classify, set_params_on
    from cli_anything_inkstitch.svg.units import mm_per_user_unit

    elem_ids = [s.strip() for s in (ids_csv or "").split(",") if s.strip()]
    command = "tools raise-lettering --style " + style + "".join(f" --id {i}" for i in line_ids)

    if style == "puff":
        with open_project(ctx, project_path) as (_proj, tree):
            if tree is None:
                raise ProjectError("project has no SVG; run `document open --svg` first")
            cols, lines = _columns_in(tree.getroot(), list(line_ids), elem_ids)
        if not cols:
            raise UserError("no satin columns in that lettering")
        out = run_puff(ctx, project_path, [c.get("id") for c in cols], foam_mm=foam_mm,
                       dry_run=dry_run, command=command, strict=False)
        out["style"] = "puff"
        out["lines"] = lines
        out["flat"] = out.pop("skipped")
        emit(ctx, out)
        return

    with open_project(ctx, project_path, mutate=not dry_run) as (proj, tree):
        if tree is None:
            raise ProjectError("project has no SVG; run `document open --svg` first")
        root = tree.getroot()
        before_xml = etree.tostring(root).decode("utf-8")
        cols, lines = _columns_in(root, list(line_ids), elem_ids)
        if not cols:
            raise UserError("no satin columns in that lettering")
        mm_uu = mm_per_user_unit(root)
        col_ids = {c.get("id") for c in cols}
        old = [e for e in list(root.iter()) if isinstance(e.tag, str)
               and any((e.get("id") or "").startswith(f"{s}{PAD_SUFFIX}") for s in col_ids)]
        for e in old:
            e.getparent().remove(e)

        raised, flat = [], []
        for c in cols:
            sid = c.get("id")
            rails = _rails(c)
            if rails is None:
                flat.append({"id": sid, "reason": "needs two rails"})
                continue
            narrow, wide = _widths_mm(rails, mm_uu * _local_scale(c))
            try:
                split = float(c.get(qname("max_stitch_length_mm")) or 0) > 0
            except ValueError:
                split = False
            why = rs.width_reason(narrow, wide, split)
            if why:
                flat.append({"id": sid, "reason": why})
                continue
            # padding stops where this column meets an earlier one of the
            # same letter (same parent and transform: the same local frame)
            from cli_anything_inkstitch.artifact.design_model import split_subpaths
            from cli_anything_inkstitch.artifact.gate import flatten_path
            from cli_anything_inkstitch.embroidery.puff import outline_polygon
            earlier = [outline_polygon(*r["rails"]) for r in raised
                       if r["elem"].getparent() is c.getparent()
                       and r["elem"].get("transform") == c.get("transform")]
            rungs = [flatten_path(x) for x in split_subpaths(c.get("d") or "")[2:]]
            clipped = rs.clip_pad(rails, rungs, earlier, 1.0 / (mm_uu * _local_scale(c)))
            if clipped is None:
                # it lies on an earlier column of its letter, whose padding
                # raises it: no pads of its own, its top at the raised spacing
                raised.append({"id": sid, "elem": c, "narrowest_mm": round(narrow, 2),
                               "widest_mm": round(wide, 2), "pads": [], "rails": rails,
                               "pad_d": None, "junction": True})
                continue
            raised.append({"id": sid, "elem": c, "narrowest_mm": round(narrow, 2),
                           "rails": rails, "junction": clipped[2],
                           "pad_d": rs.rails_d(clipped[0], clipped[1]) if clipped[2] else None,
                           "widest_mm": round(wide, 2),
                           "pads": [f"{sid}{PAD_SUFFIX}{k}" for k in range(1, layers)]})

        if not dry_run:
            top = rs.top_settings()
            for r in raised:
                elem = r["elem"]
                parent = elem.getparent()
                for k, pid in enumerate(r["pads"], start=1):
                    pad = copy.deepcopy(elem)
                    for sub in list(pad):          # no titles/descs carried over
                        pad.remove(sub)
                    pad.set("id", pid)
                    if r["pad_d"]:
                        pad.set("d", r["pad_d"])
                    for name, v in rs.pad_settings(k, layers).items():
                        if v == "":
                            pad.attrib.pop(qname(name), None)
                        else:
                            pad.set(qname(name), v)
                    parent.insert(parent.index(elem), pad)
                for name, v in top.items():
                    elem.set(qname(name), v)
            after_xml = etree.tostring(root).decode("utf-8")
            push(proj.history, make_entry(command=command,
                                          patch=document_replace(before_xml, after_xml)))
            ids_now = {e.get("id"): e for e in root.iter() if isinstance(e.tag, str) and e.get("id")}
            for r in raised:
                for sid in [r["id"], *r["pads"]]:
                    rec = proj.elements.setdefault(sid, {})
                    rec["stitch_type"] = classify(ids_now[sid])
                    rec["set_params"] = set_params_on(ids_now[sid])
            for e in old:
                if e.get("id") not in ids_now:
                    proj.elements.pop(e.get("id"), None)
    emit(ctx, {
        "dry_run": dry_run, "style": "padded", "layers": layers, "lines": lines,
        "raised": [{k: r[k] for k in ("id", "narrowest_mm", "widest_mm", "pads", "junction")}
                   for r in raised],
        "flat": flat,
        "next": ("check preview density (the padding stacks thread) and look at the whole "
                 "plan; sew a test: the layer count and pad step are starting points"),
    })
