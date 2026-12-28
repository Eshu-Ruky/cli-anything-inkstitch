"""`export` command group."""

from __future__ import annotations

from pathlib import Path

import click

from cli_anything_inkstitch.binary import require, run_extension_full
from cli_anything_inkstitch.commands._helpers import open_project, require_ids
from cli_anything_inkstitch.engine_output import (
    check_machine_file,
    check_zip,
    engine_check,
    long_stitches,
    readable_member,
    require_writable,
    writable_formats,
)
from cli_anything_inkstitch.errors import BinaryError, UserError
from cli_anything_inkstitch.export_knockout import engine_svg, knockout_options, wanted
from cli_anything_inkstitch.output import emit
from cli_anything_inkstitch.project import require_absolute


@click.group("export")
def export():
    """Export to machine embroidery formats."""


@export.command("formats")
@click.pass_context
def formats(ctx):
    """List the formats `export file` can write (from pyembroidery).

    `schema list-machine-formats` has the read-only ones too."""
    try:
        rows = []
        for f in writable_formats():
            rows.append({
                "extension": f.get("extension"),
                "description": f.get("description", ""),
                "writer": "writer" in f,
                "reader": "reader" in f,
            })
        emit(ctx, {"formats": rows})
    except Exception as e:  # noqa: BLE001
        emit(ctx, {"formats": [], "error": str(e)})


@export.command("file")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--format", "fmt", required=True)
@click.option("--out", required=True, type=click.Path())
@click.option("--id", "ids", multiple=True)
@click.option("--require-gate", is_flag=True,
              help="Run the engine-stitch gate first and refuse to export if it "
                   "reports errors (e.g. a satin column sewn in two passes).")
@click.option("--no-engine-check", "engine_check_on", flag_value=False, default=True,
              help="Skip the engine's own validation pass (troubleshoot) after "
                   "writing; saves one engine run.")
@knockout_options
@click.pass_context
def file_cmd(ctx, project_path, fmt, out, ids, require_gate, engine_check_on, knockout, overlay):
    out = require_absolute(out, "out")
    require_writable([fmt])
    if require_gate:
        from cli_anything_inkstitch.artifact.gate import require_gate as _require
        from cli_anything_inkstitch.commands._helpers import get_project_path
        _require(get_project_path(ctx, project_path),
                 engine_binary=ctx.obj.get("binary_override"))
    with open_project(ctx, project_path) as (proj, _tree):
        require_ids(_tree, ids)
        binary = require(ctx.obj.get("binary_override"), proj.session)
        with engine_svg(proj, wanted(knockout, overlay)) as (svg, ko):
            stdout, stderr = run_extension_full(binary, "output", svg,
                                                args={"format": fmt}, ids=list(ids),
                                                capture_stdout=True)
            # exit 0 proves nothing: an empty design exits 0 with no output
            # (engine_output.py). Check before writing, so no bad file is left behind.
            stitches = check_machine_file(stdout, fmt, stderr)
            Path(out).parent.mkdir(parents=True, exist_ok=True)
            Path(out).write_bytes(stdout)
            result = {"out": out, "format": fmt, "bytes": len(stdout)}
            if stitches is not None:
                result["stitches"] = stitches     # decoded from the file just written
                result["long_stitches"] = _long_stitches(ctx, proj, stdout, fmt)
            result["knockout"] = ko if ko is not None else "off"
            if engine_check_on:
                result["engine_check"] = _engine_check(ctx, binary, svg, list(ids))
        emit(ctx, result)


@export.command("zip")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--formats", "fmts", required=True, help="Comma-separated formats.")
@click.option("--out", required=True, type=click.Path())
@click.option("--png-realistic", is_flag=True,
              help="Add the engine's realistic render (<name>_realistic.png). "
                   "Needs Inkscape on PATH: Ink/Stitch calls it to rasterize.")
@click.option("--svg", "include_svg", is_flag=True)
@click.option("--threadlist", is_flag=True)
@click.option("--png-simple", is_flag=True,
              help="Add the engine's simple line render (<name>_simple.png). "
                   "Needs Inkscape on PATH.")
# lib/extensions/zip.py Zip.__init__: --png-simple-line-width (mm, dest
# line_width, default 0.3; generate_output_files converts "<n>mm" to document
# units), --dpi-realistic / --dpi-simple (int, default 300 each, passed to
# generate_png). Defaults here are the engine's.
@click.option("--png-simple-line-width-mm", "png_simple_line_width_mm", type=float, default=0.3,
              help="Line width of the simple render, mm (engine default 0.3).")
@click.option("--dpi-realistic", "dpi_realistic", type=int, default=300,
              help="Resolution of the realistic render (engine default 300).")
@click.option("--dpi-simple", "dpi_simple", type=int, default=300,
              help="Resolution of the simple render (engine default 300).")
@click.option("--x-repeats", "x_repeats", type=int, default=1)
# lib/extensions/zip.py Zip.__init__ --y-repeats (int, default 1); without it
# _make_offsets lays out a single row and --y-spacing-mm does nothing (P1-25).
@click.option("--y-repeats", "y_repeats", type=int, default=1)
# Repeat spacing, mm. Defaults are the engine's own (lib/extensions/zip.py
# Zip.__init__ --x-spacing/--y-spacing default=100; _make_offsets multiplies by
# PIXELS_PER_MM). Tunable: the distance between repeated copies of the design.
@click.option("--x-spacing-mm", "x_spacing_mm", type=float, default=100.0,
              help="Horizontal distance between --x-repeats copies, mm (engine default 100).")
@click.option("--y-spacing-mm", "y_spacing_mm", type=float, default=100.0,
              help="Vertical repeat distance, mm (engine default 100).")
@click.option("--no-engine-check", "engine_check_on", flag_value=False, default=True,
              help="Skip the engine's own validation pass (troubleshoot) after "
                   "writing; saves one engine run.")
@knockout_options
@click.pass_context
def zip_cmd(ctx, project_path, fmts, out, png_realistic, include_svg, threadlist,
            png_simple, png_simple_line_width_mm, dpi_realistic, dpi_simple, x_repeats, y_repeats,
            x_spacing_mm, y_spacing_mm, engine_check_on, knockout, overlay):
    out = require_absolute(out, "out")
    args = {f"format-{f.strip().lower()}": "true" for f in fmts.split(",") if f.strip()}
    require_writable([k[len("format-"):] for k in args], in_zip=True)
    if png_realistic:
        # lib/extensions/zip.py Zip.__init__ reads --format-png-realistic (dest
        # png_realistic); generate_output_files writes <base>_realistic.png via
        # render_stitch_plan(realistic=True). `format-png` is pyembroidery's plain
        # PNG writer instead -- the wrong picture, and nothing said so (P1-16).
        args["format-png-realistic"] = "true"
    if png_simple:
        # Zip.__init__ --format-png-simple (dest png_simple) -> <base>_simple.png
        args["format-png-simple"] = "true"
    if png_realistic or png_simple:
        args["dpi-realistic"] = str(dpi_realistic)
        args["dpi-simple"] = str(dpi_simple)
    if png_simple:
        args["png-simple-line-width"] = str(png_simple_line_width_mm)
    if include_svg:
        args["format-svg"] = "true"
    if threadlist:
        args["format-threadlist"] = "true"
    args["x-repeats"] = str(x_repeats)
    args["y-repeats"] = str(y_repeats)
    args["x-spacing"] = str(x_spacing_mm)
    args["y-spacing"] = str(y_spacing_mm)
    with open_project(ctx, project_path) as (proj, _tree):
        binary = require(ctx.obj.get("binary_override"), proj.session)
        with engine_svg(proj, wanted(knockout, overlay)) as (svg, ko):
            try:
                stdout, stderr = run_extension_full(binary, "zip", svg, args=args,
                                                    capture_stdout=True)
            except BinaryError as e:
                # png_simple.py generate_png shells out to `inkscape`; without it the
                # engine dies with inkex CommandNotFound at the end of a long
                # traceback that BinaryError's message truncates away.
                if (png_realistic or png_simple) and "CommandNotFound" in (e.stderr or ""):
                    flag = "--png-realistic" if png_realistic else "--png-simple"
                    raise UserError(f"{flag} needs Inkscape on PATH (Ink/Stitch calls it to "
                                    f"render the PNG); install Inkscape or drop {flag}") from e
                raise
            # an empty design makes the engine echo the input SVG (exit 0); no
            # formats makes an empty zip -- check the archive holds what was asked
            requested = [k[len("format-"):] for k, v in args.items()
                         if k.startswith("format-") and v == "true"]
            files = check_zip(stdout, requested, stderr)
            Path(out).parent.mkdir(parents=True, exist_ok=True)
            Path(out).write_bytes(stdout)
            result = {"out": out, "formats": list(args.keys()), "bytes": len(stdout),
                      "files": files, "knockout": ko if ko is not None else "off"}
            member = readable_member(stdout, [f.lower() for f in requested])
            if member:
                result["long_stitches"] = _long_stitches(ctx, proj, *member)
            if engine_check_on:
                result["engine_check"] = _engine_check(ctx, binary, svg, [])
        emit(ctx, result)


def _long_stitches(ctx, proj, data, fmt):
    """engine_output.long_stitches at the project's limits, plus one stderr line
    (as _engine_check): the file is written either way, and nothing else in an
    export says that `validate lint` would call its stitches too long (AU-2)."""
    from cli_anything_inkstitch import limits as LIM
    from cli_anything_inkstitch.lint import LONG_WARN_MM
    max_mm = LIM.effective(proj.session.get("limits"))["machine"]["longest_stitch"]
    found = long_stitches(data, fmt, warn_mm=LONG_WARN_MM, max_mm=max_mm)
    if found and found["count"] and not (ctx.obj and ctx.obj.get("json")):
        click.echo(f"warning: file written, but {found['count']} stitch(es) are longer than "
                   f"{LONG_WARN_MM:g} mm (longest {found['longest_mm']} mm): loose thread snags. "
                   "`validate lint` shows where", err=True)
    return found


def _engine_check(ctx, binary, svg_path, ids):
    """engine_output.engine_check, plus one stderr line when it found
    something: the file is already written (the check never blocks), so this
    is how a human running without --json hears about it (AUDIT H4). With
    --json the payload's engine_check carries it and stderr stays quiet."""
    check = engine_check(binary, svg_path, ids)
    if ctx.obj and ctx.obj.get("json"):
        return check
    left = check.get("warnings", 0) - check.get("harmless", 0)
    if check.get("checked") and (check["errors"] or left):
        names = sorted({i["name"] for i in check["issues"]
                        if i["category"] in ("error", "warning") and not i.get("harmless")})
        click.echo(f"warning: file written, but Ink/Stitch reports {check['errors']} error(s), "
                   f"{left} warning(s): {', '.join(names)} "
                   f"(see engine_check; `validate run` for detail)", err=True)
    elif not check.get("checked"):
        click.echo(f"warning: file written, but the engine check did not run: {check['reason']}",
                   err=True)
    return check


@export.command("worksheet")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--out", required=True, type=click.Path(), help="PDF to write.")
@click.option("--format", "fmt", default=None,
              help="Machine format the counts are read from (default: the project's "
                   "machine target, `document set-machine-target`).")
@click.option("--title", default=None, help="Design name on the sheet (default: the SVG's name).")
@click.option("--spm", type=int, default=800, show_default=True,
              help="Machine speed, stitches per minute, for the run-time estimate.")
@knockout_options
@click.pass_context
def worksheet_cmd(ctx, project_path, out, fmt, title, spm, knockout, overlay):
    """Write a one-page production worksheet PDF for the machine operator (P7-6).

    The thread weight and needle size to use (T-1: `document
    set-thread-weight`, or picked from the design when that was not run),
    thread order with swatches, names and numbers, stitches per thread, total
    stitches, trims, colour changes, sewn size, run time, the hoop or cap frame
    with the design drawn in it to scale, fabric and backing (from
    `document set-context`; anything not recorded is left as a line to write
    on). Counts come from the machine file the engine writes, thread names
    and size from the engine's own thread list (embroidery/worksheet.py).
    """
    import os
    import tempfile

    from cli_anything_inkstitch.embroidery import worksheet as ws
    from cli_anything_inkstitch.embroidery.needle_path import (
        read_pattern,
        thread_blocks,
    )
    from cli_anything_inkstitch.embroidery.thread_weight import sheet_advice
    from cli_anything_inkstitch.engine_output import engine_message

    out = require_absolute(out, "out")
    with open_project(ctx, project_path) as (proj, _tree):
        if not proj.svg_path:
            raise UserError("project has no SVG attached")
        fmt = (fmt or proj.session.get("machine_target") or "dst").lower().lstrip(".")
        binary = require(ctx.obj.get("binary_override"), proj.session)
        # lib/extensions/thread_list.py ThreadList.effect: writes get_threadlist()
        # to stdout, or nothing at all when there are no elements (exit 0)
        tl_out, tl_err = run_extension_full(binary, "thread_list", proj.svg_path,
                                            capture_stdout=True)
        text = (tl_out or b"").decode("utf-8", "replace")
        try:
            threadlist = ws.parse_threadlist(text)
        except ValueError as e:
            raise BinaryError(f"could not read the engine's thread list: {e}") from e
        if not threadlist["threads"] or threadlist["width_mm"] is None:
            raise UserError("the engine stitched nothing, so there is no worksheet to write"
                            + (f": {engine_message(tl_err)}" if tl_err else ""))
        # the machine file the operator sews: same call as `export file`
        with engine_svg(proj, wanted(knockout, overlay)) as (svg, ko):
            data, stderr = run_extension_full(binary, "output", svg,
                                              args={"format": fmt}, capture_stdout=True)
        check_machine_file(data, fmt, stderr)
        fd, tmp = tempfile.mkstemp(suffix=f".{fmt}")
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
            pattern = read_pattern(tmp)
        finally:
            os.unlink(tmp)
        if pattern is None:
            raise UserError(f"pyembroidery cannot read .{fmt} back; pick another --format")
        machine = ws.machine_summary(pattern)
        sheet = ws.build(threadlist, machine, proj.session,
                         title=title or Path(proj.svg_path).stem, fmt=fmt, spm=spm,
                         laydown=ws.laydown_thread(_tree.getroot()) if _tree is not None
                         else None,
                         weights=sheet_advice(_tree, proj.session) if _tree is not None
                         else None)
        # thread as sewn: stitches, split stitches and untrimmed travel; not
        # frame moves after a cut (needle_path.py)
        segments = [[(a, b) for a, b, kind in blk["segments"] if kind != "jump"]
                    for blk in thread_blocks(pattern, fmt)]
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        ws.render_pdf(sheet, segments, out)
        emit(ctx, {"out": out, "bytes": Path(out).stat().st_size, **sheet,
                   "knockout": ko if ko is not None else "off"})


# ---------------------------------------------------------------- P9-2h
@export.command("stitch-map")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--format", "fmt", default="dst", show_default=True)
@click.option("--out", required=True, type=click.Path(),
              help="JSON map to write (e.g. design.objects.json).")
@click.option("--file", "file_out", type=click.Path(), default=None,
              help="Also write the machine file the map describes (the same bytes `export file` writes).")
@click.option("--id", "ids", multiple=True)
@click.option("--plan", "with_plan", is_flag=True,
              help="Also map the stitch plan (simulator / CSV numbering), not only the machine file.")
@knockout_options
@click.pass_context
def stitch_map_cmd(ctx, project_path, fmt, out, file_out, ids, with_plan, knockout, overlay):
    """Map every record of the machine file to the element it came from.

    `machine[i]` is record i of the file as pyembroidery reads it: [x_mm, y_mm,
    command, element index]. Readers do not give back exactly what the encoder
    wrote (a DST STOP reads as a colour change, PES is re-centred), so the read
    records are matched to the encoded ones by needle position; `aligned` is
    false if any encoded stitch or read record went unmatched. Needs the engine from source (INKSTITCH_SRC_PYTHON
    or a warm engine)."""
    import json as _json
    import tempfile

    from cli_anything_inkstitch.binary import run_trace
    from cli_anything_inkstitch.embroidery.plan_trace import (
        align_records,
        element_summary,
    )
    out = require_absolute(out, "out")
    if file_out:
        file_out = require_absolute(file_out, "file")
    with open_project(ctx, project_path) as (proj, tree):
        require_ids(tree, ids)
        with engine_svg(proj, wanted(knockout, overlay)) as (svg, ko):
            trace = run_trace(svg, fmt, list(ids))
    data = bytes.fromhex(trace.pop("file_hex", "") or "")
    if not data:
        raise BinaryError("trace", 1, "the engine wrote no machine file")
    import pyembroidery
    names = pyembroidery.get_common_name_dictionary()
    with tempfile.TemporaryDirectory(prefix="stitch-map-") as td:
        path = Path(td) / f"design.{fmt}"
        path.write_bytes(data)
        from cli_anything_inkstitch.embroidery.needle_path import read_pattern
        pat = read_pattern(str(path))
    records = [(x, y, names.get(c & pyembroidery.COMMAND_MASK, str(c)))
               for x, y, c in (pat.stitches if pat else [])]
    check = align_records(trace, records)
    per_record = check.pop("elements")
    elements = element_summary(trace)
    for e in elements:                       # counts in the file's own numbering
        e["machine_stitches"] = 0
        e["first_machine_i"] = e["last_machine_i"] = None
    for i, (rec, el) in enumerate(zip(records, per_record)):
        if el is None:
            continue
        e = elements[el]
        if rec[2] == "STITCH":
            e["machine_stitches"] += 1
        if e["first_machine_i"] is None:
            e["first_machine_i"] = i
        e["last_machine_i"] = i
    doc = {
        "format": fmt,
        "aligned": check["aligned"],
        "check": check,
        "elements": elements,
        "machine_columns": ["x_mm", "y_mm", "command", "element"],
        "machine": [[round(r[0] / 10, 2), round(r[1] / 10, 2), r[2], el]
                    for r, el in zip(records, per_record)],
    }
    if with_plan:
        doc["plan_columns"] = ["x_mm", "y_mm", "command", "role", "element", "color"]
        doc["plan"] = [[p["x_mm"], p["y_mm"], p["cmd"], p["role"], p["element"], p["color"]]
                       for p in trace["plan"]]
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(_json.dumps(doc), encoding="utf-8")
    if file_out:
        Path(file_out).parent.mkdir(parents=True, exist_ok=True)
        Path(file_out).write_bytes(data)
    unknown = sum(1 for p in trace["plan"] if p["role"] == "unknown")
    emit(ctx, {"out": out, "file": file_out, "format": fmt, "aligned": check["aligned"],
               "records": len(records), "check": check,
               "unattributed_plan_stitches": unknown,
               "elements": [{k: e[k] for k in ("id", "type", "machine_stitches",
                                                "first_machine_i", "last_machine_i")}
                            for e in elements],
               "knockout": ko if ko is not None else "off"})
