"""`tools cutwork` (G-6): cut lines for a set of cutwork needles, through the
engine's own Cutwork segmentation (lib/extensions/cutwork_segmentation.py)."""

from __future__ import annotations

import re

import click
from lxml import etree

from cli_anything_inkstitch.commands.motif import INKSCAPE_LABEL, SVG_NS, d_of, paint, subpaths
from cli_anything_inkstitch.commands.open_fills import _by_id, _fresh
from cli_anything_inkstitch.errors import UserError
from cli_anything_inkstitch.output import emit
from cli_anything_inkstitch.svg.attrs import get_inkstitch, qname

NEEDLES = "abcd"        # the extension's argument letters, needle 1 to 4


def needle_args(specs) -> dict:
    """The extension's arguments for `N:START-END[:#RRGGBB]` specs. None: no
    arguments at all, so the engine's own four needles apply
    (CutworkSegmentation.__init__). Otherwise a needle that is not named is
    switched off, by start == end (CutworkSegmentation.effect)."""
    if not specs:
        return {}
    args, seen = {}, set()
    for letter in NEEDLES:
        args[f"{letter}_start"] = args[f"{letter}_end"] = "0"
    for spec in specs:
        m = re.fullmatch(r"([1-4]):(\d{1,3})-(\d{1,3})(?::(#[0-9a-fA-F]{6}))?", spec.strip())
        if not m or int(m.group(2)) > 180 or int(m.group(3)) > 180:
            raise UserError(f"--needle {spec!r}: use N:START-END[:#RRGGBB], needle 1-4 and "
                            "angles 0-180, e.g. 1:67-113:#ffff00")
        if m.group(1) in seen:
            raise UserError(f"--needle: needle {m.group(1)} is given twice")
        if m.group(2) == m.group(3):
            raise UserError(f"--needle {spec!r}: start and end are the same, which switches the "
                            "needle off; leave it out instead")
        seen.add(m.group(1))
        letter = NEEDLES[int(m.group(1)) - 1]
        args[f"{letter}_start"], args[f"{letter}_end"] = m.group(2), m.group(3)
        if m.group(4):
            args[f"{letter}_color"] = m.group(4)
    return args


def leave_gaps(subs, gap: float, count: int) -> list:
    """Each closed line opened at `count` places by `gap` (bridges that hold
    the cut-out in the fabric), as open polylines; open lines unchanged."""
    from shapely.geometry import LineString
    from shapely.ops import substring
    out = []
    for sp in subs:
        line = LineString(sp["pts"])
        if not (sp["closed"] or line.is_ring) or count < 1 or gap * count >= line.length * 0.8:
            out.append(list(line.coords))
            continue
        each = line.length / count
        # turned so the seam of the ring lies in the first gap
        out += [list(substring(line, k * each + gap / 2, (k + 1) * each - gap / 2).coords)
                for k in range(count)]
    return out


@click.command("cutwork")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--ids", "ids_csv", required=True,
              help="Comma-separated lines or shapes to cut along (a shape: along its edge).")
@click.option("--needle", "needles", multiple=True,
              help="Your needle set, N:START-END[:#RRGGBB] per needle (repeatable), angles "
                   "0-180; needles you leave out are not used. Default: the engine's own "
                   "four-needle set.")
@click.option("--gaps", type=click.IntRange(0, 12), default=0, show_default=True,
              help="Leave this many bridges in each closed cut, so the cut-out stays put and "
                   "the machine cannot pull it in.")
@click.option("--gap-mm", type=click.FloatRange(0.3, 10.0), default=1.5, show_default=True,
              help="Width of each bridge.")
@click.option("--keep", is_flag=True, help="Keep the original lines or shapes as well.")
@click.pass_context
def cutwork(ctx, project_path, ids_csv, needles, gaps, gap_mm, keep):
    """Split outlines into cut lines for cutwork needles, by direction.

    Each cutwork needle cuts along one range of directions. The engine sorts
    every bit of the line to the needle that can cut it, gives each needle its
    own colour (the machine stops for it) and a 1 mm stitch
    (lib/extensions/cutwork_segmentation.py). Do not turn the design
    afterwards: the needles would no longer match the lines. Sew a border
    (a satin edge) after the cut to finish the hole.
    """
    from cli_anything_inkstitch.commands.tools import run_tool_core
    from cli_anything_inkstitch.commands.motif import mm_per_local_unit
    ids = [s.strip() for s in ids_csv.split(",") if s.strip()]
    if not ids:
        raise UserError("--ids is empty")
    args = needle_args(needles)
    skipped, taken = [], set()

    def pre(tree, asked):
        by_id = _by_id(tree)
        taken.update(by_id)
        lines = []
        for sid in asked:
            elem = by_id[sid]
            colour = paint(elem, "stroke") or paint(elem, "fill")
            subs = subpaths(elem.get("d")) if etree.QName(elem).localname == "path" else []
            if not subs or colour is None or get_inkstitch(elem, "satin_column"):
                skipped.append({"id": sid, "reason": "not a line or a filled shape"})
                continue
            if paint(elem, "fill"):
                for sp in subs:             # a fill's edge is closed, Z or not
                    if sp["pts"][0] != sp["pts"][-1]:
                        sp["pts"].append(sp["pts"][0])
                    sp["closed"] = True
            mm = mm_per_local_unit(elem)
            chains = leave_gaps(subs, gap_mm / mm, gaps)
            # a plain line of our own: the engine cuts Stroke elements only
            # (CutworkSegmentation.effect) and keeps the original's style
            line = etree.Element(f"{{{SVG_NS}}}path")
            lid = _fresh(by_id, f"{sid}_cut")
            line.set("id", lid)
            line.set(INKSCAPE_LABEL, f"{sid} cut line")
            line.set("d", d_of(chains))
            line.set("style", f"fill:none;stroke:{colour}")
            line.set(qname("stroke_method"), "running_stitch")
            if elem.get("transform"):
                line.set("transform", elem.get("transform"))
            elem.addnext(line)
            by_id[lid] = line
            lines.append(lid)
            if not keep:
                elem.getparent().remove(elem)
        return lines, ({"cut_from": [i for i in asked
                                     if i not in {s["id"] for s in skipped}]} if lines else {})

    payload = run_tool_core(ctx, project_path, "cutwork_segmentation", ids, args, pre_process=pre)
    payload["skipped"] = skipped
    payload["needles"] = _needles_in(ctx, project_path, taken)
    payload["next"] = ("do not turn the design now; put the needles in their numbers' places and "
                       "sew a border after the cut")
    emit(ctx, payload)


def _needles_in(ctx, project_path, before: set) -> list[dict]:
    """What each needle cuts, read back from the lines the engine made
    (the needle is in the name `engine_tools` gives each line)."""
    from cli_anything_inkstitch.commands.motif import _load_tree, mm_per_local_unit, sp_len
    found: dict[str, dict] = {}
    for e in _by_id(_load_tree(ctx, project_path)).values():
        m = re.match(r"cut_needle(\d+)_\d+$", e.get("id"))
        if not m or e.get("id") in before:
            continue
        n = m.group(1)
        rec = found.setdefault(n, {"needle": int(n), "color": paint(e, "stroke"), "lines": [],
                                   "length_mm": 0.0})
        rec["lines"].append(e.get("id"))
        rec["length_mm"] += sum(sp_len(sp) for sp in subpaths(e.get("d"))) * mm_per_local_unit(e)
    return [{**r, "length_mm": round(r["length_mm"], 1)}
            for _n, r in sorted(found.items())]
