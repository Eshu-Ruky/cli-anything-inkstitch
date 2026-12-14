"""`multihoop` command group: sew a design larger than the hoop in several
hoopings, with alignment marks (P7-8). Logic: embroidery/multihoop.py."""

from __future__ import annotations

import json
import re
from pathlib import Path

import click

from cli_anything_inkstitch.export_knockout import knockout_options, wanted
from lxml import etree

from cli_anything_inkstitch.commands._helpers import open_project
from cli_anything_inkstitch.errors import UserError
from cli_anything_inkstitch.output import emit
from cli_anything_inkstitch.project import require_absolute


@click.group("multihoop")
def multihoop():
    """Split a design that is larger than the hoop into several hoopings."""


def _field(session_hoop: dict, hoop: str | None, margin_mm: float) -> tuple[float, float, str]:
    from cli_anything_inkstitch.commands.document import HOOP_PRESETS
    if hoop:
        if hoop in HOOP_PRESETS:
            w, h, name = HOOP_PRESETS[hoop]["width_mm"], HOOP_PRESETS[hoop]["height_mm"], hoop
        else:
            m = re.fullmatch(r"\s*([0-9.]+)\s*[xX]\s*([0-9.]+)\s*", hoop)
            if not m:
                raise UserError(f"--hoop must be a preset ({', '.join(sorted(HOOP_PRESETS))}) "
                                "or WxH in mm, e.g. 130x180")
            w, h, name = float(m.group(1)), float(m.group(2)), hoop
    else:
        w = float(session_hoop.get("width_mm") or 0)
        h = float(session_hoop.get("height_mm") or 0)
        name = session_hoop.get("name") or f"{w:g}x{h:g}"
    w, h = w - 2 * margin_mm, h - 2 * margin_mm
    if w <= 0 or h <= 0:
        raise UserError("the hoop's sewing field is empty after --margin-mm")
    return w, h, name


@multihoop.command("split")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--out-dir", "out_dir", type=click.Path(), default=None,
              help="Folder for hoop_<n>.svg (+ machine files) and hoops.json. "
                   "Required unless --dry-run.")
@click.option("--hoop", default=None,
              help="Hoop preset or WxH mm (default: the project's hoop).")
@click.option("--margin-mm", type=float, default=0.0,
              help="Keep this far inside the hoop's sewing field on every side.")
@click.option("--overlap-mm", type=float, default=20.0,
              help="Least overlap between neighbouring hoopings; the alignment "
                   "marks sit in it (default 20).")
@click.option("--seam-overlap-mm", type=float, default=1.0,
              help="How far the pieces of a cut object overlap across the seam, "
                   "so a small rehooping error leaves no gap (default 1).")
@click.option("--fill-seam-overlap-mm", type=float, default=2.0,
              help="Overlap of tatami fill pieces across the seam (default 2): fill rows "
                   "pull in at their ends, so fills need more than satins and runs.")
@click.option("--seam-stagger-mm", type=float, default=3.0,
              help="Where a tatami fill's rows cross a seam, cut it on a staggered line "
                   "this wide, so the row ends do not line up into a visible seam "
                   "(default 3; 0 = straight).")
@click.option("--stagger-band-mm", type=float, default=2.0,
              help="Length of each step of the staggered seam along it (default 2).")
@click.option("--parallel-band-mm", type=float, default=10.0,
              help="Step length of the stagger where a fill's rows run along the seam "
                   "(default 10: each step cuts rows into a tab the engine must travel "
                   "to; 0 = cut those seams straight).")
@click.option("--mark-mm", type=float, default=6.0, help="Alignment cross size (default 6).")
@click.option("--mark-color", default="#ff00ff",
              help="Thread colour of the alignment marks (default #ff00ff).")
@click.option("--format", "fmts", multiple=True,
              help="Also export each hooping in this machine format (repeatable).")
@click.option("--dry-run", is_flag=True, help="Plan only: report the hoopings, cut nothing.")
@knockout_options
@click.pass_context
def split_cmd(ctx, project_path, out_dir, hoop, margin_mm, overlap_mm, seam_overlap_mm,
              fill_seam_overlap_mm, seam_stagger_mm, stagger_band_mm, parallel_band_mm,
              mark_mm, mark_color,
              fmts, dry_run, knockout="true", overlay=False):
    """Plan the hoopings, cut the objects no hooping can hold, write one SVG
    (and machine file) per hooping with alignment marks.

    Each hooping's file has its origin at the hoop centre (the engine's
    origin command), so `move_mm` in the result is how far the fabric moves
    between hoopings. Hooping n sews the marks it shares with earlier
    hoopings first (stop: check they land on the stitched ones) and the
    marks it shares with later hoopings last. The project is not changed.

    Tatami fills overlap --fill-seam-overlap-mm across a seam and are cut on
    a staggered line (--seam-stagger-mm), so a rehooping shift does not
    show as one straight gap or ridge. `fill_seams` in the
    result says which cut got what.
    """
    from cli_anything_inkstitch.embroidery import multihoop as mh
    if not dry_run:
        if not out_dir:
            raise UserError("--out-dir is required (or --dry-run)")
        out_dir = require_absolute(out_dir, "out-dir")
    with open_project(ctx, project_path) as (proj, tree):
        if tree is None:
            raise UserError("the project has no SVG")
        fw, fh, hoop_name = _field(proj.session.get("hoop") or {}, hoop, margin_mm)
        work = etree.ElementTree(etree.fromstring(etree.tostring(tree.getroot())))
        try:
            plan = mh.split(work, field_w_mm=fw, field_h_mm=fh, min_overlap_mm=overlap_mm,
                            seam_overlap_mm=seam_overlap_mm, mark_mm=mark_mm,
                            session=proj.session, cut=not dry_run,
                            fill_seam_overlap_mm=fill_seam_overlap_mm,
                            seam_stagger_mm=seam_stagger_mm, stagger_band_mm=stagger_band_mm,
                            parallel_band_mm=parallel_band_mm)
        except ValueError as e:
            raise UserError(str(e)) from e
        uu = plan["mm_per_uu"]
        frames = plan["frames"]
        c1 = frames[0].center
        dbb = plan["design_bbox"]

        def mm(v):
            return round(v * uu, 2)

        rows = []
        for f in frames:
            cx, cy = f.center
            rows.append({
                "hoop": f.index, "row": f.row + 1, "col": f.col + 1,
                "frame_mm": [mm(f.x0), mm(f.y0), mm(f.x1), mm(f.y1)],
                "move_mm": [mm(cx - c1[0]), mm(cy - c1[1])],
                "elements": list(f.ids),
                "marks_first": [m["id"] for m in plan["marks"] if m["pair"][1] == f.index],
                "marks_last": [m["id"] for m in plan["marks"] if m["pair"][0] == f.index],
            })
        marks = []
        for m in plan["marks"]:
            a = frames[m["pair"][0] - 1].center
            b = frames[m["pair"][1] - 1].center
            marks.append({"id": m["id"], "hoops": list(m["pair"]),
                          "design_mm": [mm(m["x"]), mm(m["y"])],
                          # where the mark sews in each hooping's file (origin = hoop centre)
                          "in_hoop_mm": {str(m["pair"][0]): [mm(m["x"] - a[0]), mm(m["y"] - a[1])],
                                         str(m["pair"][1]): [mm(m["x"] - b[0]), mm(m["y"] - b[1])]},
                          "clear_of_stitching": m["clear_of_stitching"]})
        warnings = []
        if len(frames) == 1:
            warnings.append(f"the design fits one {hoop_name} hooping; nothing to split")
        if plan["unplaced"]:
            warnings.append("these objects fit no hooping and could not be cut: "
                            + ", ".join(plan["unplaced"]))
        if any(not m["clear_of_stitching"] for m in plan["marks"]):
            warnings.append("some alignment marks land on stitching (no bare fabric in the "
                            "overlap); widen --overlap-mm or remove them by hand")
        result = {
            "hoop": hoop_name, "field_mm": [fw, fh],
            "design_mm": [mm(dbb[2] - dbb[0]), mm(dbb[3] - dbb[1])],
            "hoopings": len(frames),
            "seams_mm": {"x": [mm(s) for s in plan["seams"]["x"]],
                         "y": [mm(s) for s in plan["seams"]["y"]]},
            "hoops": rows, "marks": marks,
            "cut": plan["cut"], "fill_seams": plan["fill_seams"],
            "needs_cut": plan["needs_cut"], "unplaced": plan["unplaced"],
            "warnings": warnings, "dry_run": dry_run,
        }
        if dry_run:
            emit(ctx, result)
            return
        if plan["unplaced"]:
            raise UserError(warnings[-1] if len(warnings) == 1 else "; ".join(warnings))

        from cli_anything_inkstitch.svg.document import write_svg_atomic
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        binary = None
        if fmts:
            from cli_anything_inkstitch.binary import require
            binary = require(ctx.obj.get("binary_override"), proj.session)
        for f, row in zip(frames, rows):
            ht = mh.hoop_tree(work, f, plan["marks"], mark_color=mark_color, mm_per_uu=uu)
            svg_path = out / f"hoop_{f.index}.svg"
            write_svg_atomic(ht, svg_path)
            row["svg"] = str(svg_path)
            row["files"] = []
            for fmt in fmts:
                row["files"].append(_export(binary, str(svg_path), fmt, fw, fh,
                                            session=proj.session if wanted(knockout, overlay) else None))
        bad = [f"hoop {r['hoop']} .{x['format']}" for r in rows for x in r["files"]
               if not x["fits_field"]]
        if bad:
            result["warnings"].append("stitches outside the sewing field: " + ", ".join(bad))
        (out / "hoops.json").write_text(json.dumps(result, indent=2))
        result["plan"] = str(out / "hoops.json")
        emit(ctx, result)


def _export(binary, svg_path: str, fmt: str, fw: float, fh: float, *,
            session: dict | None = None) -> dict:
    """Export one hooping with the engine and judge the file, not the exit
    code (engine_output.py): decoded, its stitches must lie inside the
    sewing field around the origin (lib/output.py writes coordinates
    relative to the origin command)."""
    from cli_anything_inkstitch.binary import run_extension_full
    from cli_anything_inkstitch.engine_output import (
        check_machine_file,
        decode_machine_file,
    )
    import tempfile

    from lxml import etree
    engine_path = svg_path
    td = None
    if session is not None:
        # the automatic fill knockout on the copy the engine sews, as
        # `export file` does (export_knockout.py); hoop_N.svg stays as cut
        from cli_anything_inkstitch.export_knockout import apply_knockouts
        tree = etree.parse(svg_path)
        if apply_knockouts(tree, session)["changes"]:
            td = tempfile.mkdtemp(prefix="hoop-knockout-")
            engine_path = str(Path(td) / Path(svg_path).name)
            tree.write(engine_path, xml_declaration=True, encoding="utf-8")
    try:
        stdout, stderr = run_extension_full(binary, "output", engine_path, args={"format": fmt},
                                            capture_stdout=True)
    finally:
        if td:
            import shutil
            shutil.rmtree(td, ignore_errors=True)
    check_machine_file(stdout, fmt, stderr)
    path = str(Path(svg_path).with_suffix(f".{fmt}"))
    Path(path).write_bytes(stdout)
    info = {"format": fmt, "path": path}
    try:
        dec = decode_machine_file(path, fmt)
    except ValueError as e:
        info.update({"fits_field": True, "decoded": False, "reason": str(e)})
        return info
    bb = dec.get("bounding_box") or {}
    from cli_anything_inkstitch.embroidery.multihoop import FIT_TOL_MM
    tol = FIT_TOL_MM
    fits = bool(bb) and (bb["min_x_mm"] >= -fw / 2 - tol and bb["max_x_mm"] <= fw / 2 + tol
                         and bb["min_y_mm"] >= -fh / 2 - tol and bb["max_y_mm"] <= fh / 2 + tol)
    info.update({"stitches": dec["stitches"], "color_changes": dec["color_changes"],
                 "trims": dec["trims"], "bounding_box_mm": bb, "fits_field": fits,
                 "decoded": True})
    return info
