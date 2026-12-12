"""`document import-machine`: a DST/PES/... file back into editable elements
(P8-10). Logic: embroidery/machine_import.py. Registered on the `document`
group from cli.py so document.py stays untouched."""

from __future__ import annotations

from pathlib import Path

import click

from cli_anything_inkstitch.errors import UserError
from cli_anything_inkstitch.output import emit
from cli_anything_inkstitch.project import ProjectFile, project_lock, require_absolute


@click.command("import-machine")
@click.option("--project", "project_path", required=True, type=click.Path())
@click.option("--file", "machine_path", required=True, type=click.Path(),
              help="Machine embroidery file (.dst, .pes, .jef, .exp, .vp3, ...; "
                   "any format the Ink/Stitch importer reads).")
@click.option("--svg-out", type=click.Path(), default=None,
              help="Where to write the SVG (default: next to the project, same stem).")
@click.option("--exact", is_flag=True,
              help="Skip recognition: every run stays a manual-stitch path (the "
                   "engine's own import; re-sews needle drop for needle drop, "
                   "not editable).")
@click.option("--no-check", is_flag=True,
              help="Skip re-sewing the result with the engine and comparing it "
                   "with the file (the `check` payload).")
@click.option("--force", is_flag=True,
              help="Overwrite an existing SVG / re-point an attached project.")
@click.pass_context
def import_machine(ctx, project_path, machine_path, svg_out, exact, no_check, force):
    """Turn a machine file back into editable Ink/Stitch elements.

    The engine's own importer reads the file; each run of stitches is then
    rebuilt as the stitch type it was sewn as, with parameters measured from
    the stitches: zigzag columns as satin columns (rails through the needle
    points, zigzag spacing, split length, contour / center-walk / zigzag
    underlay), back-and-forth rows as tatami fills (outline, angle, row
    spacing, stitch length, fill underlay), the rest as running stitch.
    Travel and ties are dropped (the engine makes its own). A run that
    matches nothing stays a manual-stitch path, so nothing the file sews is
    lost.

    The `check` payload sews the result with the engine and compares it with
    the file per colour block: `outline_within_0_5mm` (share of the sewn
    outline within 0.5 mm, worst way round), `outline_p95_mm` and
    `thread_ratio` (thread length, re-plan over file).
    """
    from cli_anything_inkstitch.binary import require
    from cli_anything_inkstitch.embroidery import machine_import as mi
    from cli_anything_inkstitch.engine_output import EngineOutputError
    from cli_anything_inkstitch.svg.document import save_svg

    project_path = require_absolute(project_path, "project")
    if not Path(machine_path).is_file():
        raise UserError(f"machine file not found: {machine_path}")
    machine_path = str(Path(machine_path).resolve())
    if svg_out is None:
        stem = Path(project_path).with_suffix("")
        if str(stem).endswith(".inkstitch-cli"):
            stem = Path(str(stem)[: -len(".inkstitch-cli")])
        svg_out = f"{stem}.svg"
    svg_out = require_absolute(str(Path(svg_out).resolve()), "svg-out")
    if Path(svg_out).exists() and not force:
        raise UserError(f"{svg_out} exists (use --force to overwrite)")

    binary = require((ctx.obj or {}).get("binary_override"))
    try:
        tree, payload = mi.import_machine_file(binary, machine_path, exact=exact)
    except ValueError as exc:
        raise UserError(str(exc)) from exc

    with project_lock(project_path):
        proj, created = ProjectFile.load_or_create(project_path)
        if proj.svg_path and proj.svg_path != svg_out and not force:
            raise UserError(
                f"project already attached to {proj.svg_path} (use --force to switch)")
        proj.svg_sha256 = save_svg(tree, svg_out)
        proj.svg_path = svg_out
        proj.save()

    reference = payload.pop("_reference")
    payload = {"project": project_path, "svg": svg_out, "source": machine_path,
               "created_project": created, **payload}
    if not no_check:
        try:
            payload["check"] = mi.replan_check(binary, svg_out, reference)
        except EngineOutputError as exc:
            payload["check"] = {"error": str(exc)}
    el = payload["elements"]
    human = (f"{machine_path} -> {svg_out}: {el['satin']} satin, {el['fill']} fill, "
             f"{el['running']} running, {el['manual']} manual-stitch")
    chk = payload.get("check") or {}
    if "outline_p95_mm" in chk:
        human += (f"; re-sewn outline within 0.5 mm: {chk['outline_within_0_5mm']:.1%}, "
                  f"p95 {chk['outline_p95_mm']} mm, thread x{chk['thread_ratio']}")
    emit(ctx, payload, human=human)
