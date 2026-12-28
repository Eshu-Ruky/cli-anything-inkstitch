"""`document import-design`: a design from the shared embroidery editor as an
Ink/Stitch project. Logic: embroidery/design_import.py. Registered on the
`document` group from cli.py."""

from __future__ import annotations

import json
import tempfile
import time
from pathlib import Path

import click

from cli_anything_inkstitch.errors import UserError
from cli_anything_inkstitch.output import emit
from cli_anything_inkstitch.project import ProjectFile, project_lock, require_absolute

STEP_TIMEOUT_S = 600


@click.command("import-design")
@click.option("--project", "project_path", required=True, type=click.Path())
@click.option("--design", "design_path", required=True, type=click.Path(),
              help="The editor's design file (.tatami.json, format tatami-project version 1).")
@click.option("--svg-out", type=click.Path(), default=None,
              help="Where to write the SVG (default: next to the project, same stem).")
@click.option("--no-finish", is_flag=True,
              help="Only write the elements: no satin columns for filled shapes, puff or trims.")
@click.option("--allow-missing", is_flag=True,
              help="Go on when some objects have a stitch the engine has no equal for and the "
                   "file has no stitches of the editor's own for them; they are left out.")
@click.option("--force", is_flag=True,
              help="Overwrite an existing SVG / re-point an attached project.")
@click.pass_context
def import_design(ctx, project_path, design_path, svg_out, no_finish, allow_missing, force):
    """Open a design drawn in the browser editor, for the engine to stitch.

    Fills, satins and lines become Ink/Stitch elements with the settings the
    customer chose, in the same sewing order and thread colours. Satin on
    filled shapes and lettering gets its columns from `tools shapes-to-satin`,
    3D puff from `tools puff`, and every same-colour move longer than the
    design's trim length gets a trim.

    A stitch the engine has no equal for (a motif fill, a chain stitch, ...)
    is sewn from the editor's own stitches when the file carries them
    (`sewn` on the object); otherwise the command stops and names it.
    """
    from cli_anything_inkstitch.commands.tools import run_tool_core
    from cli_anything_inkstitch.embroidery import design_import as di
    from cli_anything_inkstitch.embroidery.artwork_batch import StepFailed, _cli
    from cli_anything_inkstitch.svg.document import save_svg

    project_path = require_absolute(project_path, "project")
    if not Path(design_path).is_file():
        raise UserError(f"design file not found: {design_path}")
    try:
        design = di.read_design(Path(design_path).read_text(encoding="utf-8"))
        tree, report = di.build(design)
    except di.DesignError as exc:
        raise UserError(f"{design_path}: {exc}") from exc
    except (KeyError, TypeError, ValueError, IndexError, AttributeError) as exc:
        raise UserError(f"{design_path}: damaged design ({type(exc).__name__}: {exc})") from exc
    if report["unsupported"] and not allow_missing:
        raise UserError("no engine stitch for: " + "; ".join(
            f"{u['name']} ({u['why']})" for u in report["unsupported"]))
    if not report["objects"]:
        raise UserError(f"{design_path}: nothing to sew")

    svg_out = svg_out or str(Path(project_path).with_suffix(".svg"))
    svg_out = require_absolute(str(Path(svg_out).resolve()), "svg-out")
    if Path(svg_out).exists() and not force:
        raise UserError(f"{svg_out} exists (use --force to overwrite)")
    with project_lock(project_path):
        proj, created = ProjectFile.load_or_create(project_path)
        if proj.svg_path and proj.svg_path != svg_out and not force:
            raise UserError(f"project already attached to {proj.svg_path} (use --force to switch)")
        proj.svg_sha256 = save_svg(tree, svg_out)
        proj.svg_path = svg_out
        w, h = report["hoop_mm"]
        proj.session["hoop"] = {"name": f"{w:g}x{h:g}", "width_mm": w, "height_mm": h}
        # shapes-to-satin and resize read the fabric here
        proj.session.setdefault("context", {})["fabric"] = report["fabric"]
        proj.save()

    to_satin, puff = report.pop("to_satin"), report.pop("puff")
    trim_mm = report.pop("trim_above_mm")
    payload = {"project": project_path, "svg": svg_out, "source": str(Path(design_path).resolve()),
               "created_project": created, **report}

    if not no_finish:
        binary = (ctx.obj or {}).get("binary_override")

        def step(*args):
            try:
                return _cli(["--project", project_path, *args], time.monotonic() + STEP_TIMEOUT_S, binary)
            except StepFailed as exc:
                raise UserError(f"{' '.join(args[:2])}: {exc}") from exc

        columns = {}
        if to_satin:
            with tempfile.TemporaryDirectory() as tmp:
                extra = []
                overrides = {k: v for k, v in to_satin.items() if v}
                if overrides:
                    path = Path(tmp) / "overrides.json"
                    path.write_text(json.dumps(overrides), encoding="utf-8")
                    extra = ["--overrides", str(path), "--cases", str(Path(tmp) / "cases.jsonl")]
                # the customer chose the threads, the order and what lies on what
                got = step("tools", "shapes-to-satin", "--ids", ",".join(to_satin), "--keep-order",
                           "--keep-duplicates", "--merge-colors-de", "0", *extra)
            columns = {r["shape"]: r for r in got["shapes"]}
            payload["satin_shapes"] = {k: {"stitch": r["stitch"], "columns": r["columns"]}
                                       for k, r in columns.items()}
        if puff:
            ids = [i for p in puff for i in
                   ([f"{p}_c{k}" for k in range(columns[p]["columns"])] or [p] if p in columns else [p])]
            payload["puff"] = step("tools", "puff", "--ids", ",".join(ids), "--fills")
        # lib/extensions/jump_to_trim.py: trim_after before every same-colour jump this long
        run_tool_core(ctx, project_path, "jump_to_trim", [],
                      {"minimum-jump-length": trim_mm, "maximum-jump-length": 0,
                       "command": "trim", "use-command-symbols": "false"})

    own = sum(o["as"] == "editor stitches" for o in payload["objects"])
    human = f"{design_path} -> {svg_out}: {len(payload['objects'])} objects"
    if own:
        human += f", {own} with the editor's own stitches"
    if payload["unsupported"]:
        human += f", {len(payload['unsupported'])} left out"
    emit(ctx, payload, human=human)
