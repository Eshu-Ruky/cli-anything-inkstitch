"""`document set-machine` / `document list-machines` (P9-2i).

Logic and sources: embroidery/machines.py. Registered on the `document` group
from cli.py so document.py stays untouched.
"""

from __future__ import annotations

import click

from cli_anything_inkstitch.commands._helpers import open_project
from cli_anything_inkstitch.errors import UserError
from cli_anything_inkstitch.output import emit


@click.command("list-machines")
@click.option("--brand", default=None, help="Only this brand (case-insensitive).")
@click.option("--search", default=None, help="Only machines whose id or name contains this.")
@click.option("--fits", "fits", default=None, metavar="WxH",
              help="Only machines with a hoop this design size (mm) fits, either way round.")
@click.pass_context
def list_machines(ctx, brand, search, fits):
    """List the machine profiles `document set-machine` takes."""
    from cli_anything_inkstitch.embroidery import machines as m
    size = None
    if fits:
        try:
            h = m.parse_hoop(fits)
        except ValueError as e:
            raise UserError(str(e)) from e
        size = (h["width_mm"], h["height_mm"])
    rows = []
    for p in m.profiles():
        if brand and p["brand"].lower() != brand.lower():
            continue
        if search and search.lower() not in (p["id"] + " " + p["name"]).lower():
            continue
        row = {"id": p["id"], "name": p["name"], "brand": p["brand"],
               "hoops": p["hoops"], "default_hoop": p["default_hoop"],
               "format": p.get("format"), "tested": bool(p.get("tested"))}
        if p.get("min_stitch_mm"):
            row["min_stitch_mm"] = p["min_stitch_mm"]
        if size:
            hoops = [m.parse_hoop(x) for x in p["hoops"]]
            fit = m.fit_hoops(size[0], size[1], hoops)
            if not fit:
                continue
            row["smallest_hoop"] = fit[0]["name"]
            row["rotated"] = fit[0]["rotated"]
        rows.append(row)
    emit(ctx, {"machines": rows, "count": len(rows), "source": m.PROFILES_SOURCE})


@click.command("set-machine")
@click.argument("name", required=False)
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--hoop", default=None, metavar="WxH",
              help="Which of the machine's hoops to use (default: its default hoop).")
@click.option("--hoops", "custom_hoops", default=None, metavar="WxH,WxH",
              help="A machine of your own: its hoops, comma-separated (needs --format; "
                   "NAME is then just a label).")
@click.option("--format", "custom_format", default=None,
              help="A machine of your own: the file format it reads (dst, pes, exp, ...).")
@click.option("--min-stitch-mm", "custom_min", type=float, default=None,
              help="A machine of your own: the shortest stitch it sews.")
@click.option("--keep-min-stitch", is_flag=True,
              help="Leave the engine's min_stitch_len_mm alone even when the profile "
                   "has a shortest stitch.")
@click.pass_context
def set_machine(ctx, name, project_path, hoop, custom_hoops, custom_format, custom_min,
                keep_min_stitch):
    """Set the machine: its hoops, export format and shortest stitch.

    NAME is a profile id or a unique piece of its name (`document
    list-machines`). Sets the hoop (`--hoop`, else the machine's default),
    the machine target (export and worksheet format) and, when the profile
    knows the machine's shortest stitch, the engine's min_stitch_len_mm in
    the SVG metadata, so the engine drops those stitches rather than the
    machine. `validate lint` then names the smallest of the machine's hoops
    the design fits and counts stitches longer than one record of its
    format. One undo step.
    """
    from cli_anything_inkstitch.commands.document import _record_session_change
    from cli_anything_inkstitch.embroidery import machines as m
    from cli_anything_inkstitch.svg.document import set_inkstitch_metadata

    if custom_hoops:
        if not custom_format:
            raise UserError("--hoops needs --format (the file format the machine reads)")
        try:
            hoops = [m.parse_hoop(x) for x in custom_hoops.split(",") if x.strip()]
        except ValueError as e:
            raise UserError(str(e)) from e
        label = name or "custom"
        profile = {"id": "custom", "name": label, "brand": "custom",
                   "hoops": [h["name"] for h in hoops], "default_hoop": hoops[0]["name"],
                   "format": custom_format.lower().lstrip("."),
                   "source": "given on the command line", "tested": False}
        if custom_min:
            profile["min_stitch_mm"] = custom_min
    else:
        if not name:
            raise UserError("name a machine (`document list-machines`), or give --hoops "
                            "and --format for one of your own")
        try:
            profile = m.find(name)
        except LookupError as e:
            raise UserError(str(e)) from e
        if custom_format or custom_min is not None:
            raise UserError("--format and --min-stitch-mm go with --hoops (a machine of "
                            "your own); a profile brings its own")
    record = m.machine_record(profile)
    want = hoop or record["default_hoop"]
    chosen = next((h for h in record["hoops"] if h["name"] == want.strip()), None)
    if chosen is None:
        raise UserError(f"{record['name']} has no {want} hoop "
                        f"(it has {', '.join(h['name'] for h in record['hoops'])})")
    if record["format"] and not record["format_writable"]:
        raise UserError(f"{record['name']} reads .{record['format']}, which the engine "
                        "cannot write")

    warnings = []
    with open_project(ctx, project_path, mutate=True) as (proj, tree):
        keys = ["machine", "hoop", "machine_target", "min_stitch_len_mm"]
        before = {k: proj.session.get(k) for k in keys}
        proj.session["machine"] = record
        proj.session["hoop"] = dict(chosen)
        if record["format"]:
            proj.session["machine_target"] = record["format"]
        else:
            warnings.append(f"{record['name']}: the profile names no file format "
                            f"({record['source']}); the machine target stays "
                            f"{proj.session.get('machine_target')}")
        lo = record["min_stitch_mm"]
        if lo and not keep_min_stitch:
            # lib/extensions/output.py reads metadata['min_stitch_len_mm'] and
            # color_block.py filter_duplicate_stitches drops stitches <= it
            proj.session["min_stitch_len_mm"] = float(lo)
            if tree is not None:
                set_inkstitch_metadata(tree, "min_stitch_len_mm", float(lo))
        after = {k: proj.session.get(k) for k in keys}
        # session.undo syncs min_stitch_len_mm back into the SVG metadata
        _record_session_change(proj, "document set-machine", before, after)
        if not record["tested"]:
            warnings.append("profile from the maker's published specs, not a sew-out: "
                            + record["source"])
        emit(ctx, {"machine": record, "hoop": proj.session["hoop"],
                   "machine_target": proj.session.get("machine_target"),
                   "min_stitch_len_mm": proj.session.get("min_stitch_len_mm"),
                   **({"warnings": warnings} if warnings else {})})
