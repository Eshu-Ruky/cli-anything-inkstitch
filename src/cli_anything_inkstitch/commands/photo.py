"""`photo` command group: photo stitch (P8-8), layered thread painting
(P8-9), engraving (P9-2m) and sfumato (G-7).  Logic: trace/photo_stitch.py,
trace/engrave.py and trace/sfumato.py (the tone models, their measurements and the engine
readers they write for)."""

from __future__ import annotations

from pathlib import Path

import click

from cli_anything_inkstitch.errors import UserError
from cli_anything_inkstitch.output import emit
from cli_anything_inkstitch.project import ProjectFile, project_lock, require_absolute


@click.group("photo")
def photo():
    """Turn a photo into stitches: tone carried by row spacing."""


def _common(f):
    opts = [
        click.option("--project", "project_path", required=True, type=click.Path()),
        click.option("--image", "image_path", required=True, type=click.Path(),
                     help="Source photo (PNG/JPG/...)."),
        click.option("--svg-out", type=click.Path(), default=None,
                     help="Where to write the SVG (default: next to the project)."),
        click.option("--width-mm", type=float, default=None),
        click.option("--height-mm", type=float, default=None,
                     help="Physical size; give one, the other follows the aspect."),
        click.option("--threads", default=None,
                     help="Comma-separated #rrggbb thread colours to use "
                          "(default: picked from the photo)."),
        click.option("--fabric", default="#ffffff", show_default=True,
                     help="Fabric colour: shows between the rows, so it is part "
                          "of every tone."),
        click.option("--levels", type=click.IntRange(1, 12), default=None,
                     help="Coverage levels per thread, sparsest fill to solid, "
                          "evenly spaced in how they look on the fabric "
                          "[default: 6]."),
        click.option("--angle", type=float, default=None,
                     help="Row angle in degrees (engine convention: CCW, "
                          "0 = horizontal) [default: 45]."),
        click.option("--blur-mm", type=float, default=None,
                     help="Smooth the photo first [default: 0.5]."),
        click.option("--min-area-mm2", type=float, default=None,
                     help="Regions smaller than this join the most similar "
                          "neighbour [default: 6]."),
        click.option("--min-width-mm", type=float, default=None,
                     help="...and regions thinner than this [default: 1]."),
        click.option("--palette", default=None,
                     help="Snap the threads to this thread palette before the "
                          "tones are computed (names land in the payload)."),
        click.option("--preview", "preview_path", type=click.Path(), default=None,
                     help="PNG: resampled source | predicted thread-on-fabric."),
        click.option("--check", "check_path", type=click.Path(), default=None,
                     help="Run the engine and write a render of its stitch plan "
                          "here; the payload then has measured coverage per "
                          "level and Delta-E against the prediction."),
        click.option("--trims/--no-trims", default=True, show_default=True,
                     help="Run the engine's Jump to Trim over the result: every "
                          "same-colour jump of 3 mm or more (its default, the "
                          "engine's collapse_len) gets a trim, so no thread "
                          "lies loose across the photo."),
        click.option("--force", is_flag=True,
                     help="Overwrite an existing SVG / re-point an attached project."),
    ]
    for o in reversed(opts):
        f = o(f)
    return f


def _paths(kw):
    """(project, image, svg_out) from the common options, checked."""
    project_path = require_absolute(kw["project_path"], "project")
    image_path = kw["image_path"]
    if not Path(image_path).exists():
        raise UserError(f"image not found: {image_path}")
    svg_out = kw["svg_out"]
    if svg_out is None:
        stem = Path(project_path).with_suffix("")
        if str(stem).endswith(".inkstitch-cli"):
            stem = Path(str(stem)[: -len(".inkstitch-cli")])
        svg_out = f"{stem}.svg"
    svg_out = require_absolute(str(Path(svg_out).resolve()), "svg-out")
    if Path(svg_out).exists() and not kw["force"]:
        raise UserError(f"{svg_out} exists (use --force to overwrite)")
    return project_path, image_path, svg_out


def _attach(project_path, svg_out, tree, force):
    """Write the SVG and point the project at it -> (proj, created)."""
    from cli_anything_inkstitch.svg.document import save_svg
    with project_lock(project_path):
        proj, created = ProjectFile.load_or_create(project_path)
        if proj.svg_path and proj.svg_path != svg_out and not force:
            raise UserError(
                f"project already attached to {proj.svg_path} (use --force to switch)")
        proj.svg_sha256 = save_svg(tree, svg_out)
        proj.svg_path = svg_out
        proj.save()
    return proj, created


def _run(ctx, kw, *, gray=False, layered=False, follow=False, n_threads=1):
    from cli_anything_inkstitch.trace import photo_stitch as ps

    width_mm, height_mm = kw["width_mm"], kw["height_mm"]
    if (width_mm is None) == (height_mm is None):
        raise UserError("give exactly one of --width-mm / --height-mm")
    project_path, image_path, svg_out = _paths(kw)
    pal_threads = None
    if kw["palette"]:
        from cli_anything_inkstitch.embroidery.palettes import (
            list_palettes,
            read_palette,
        )
        pal = read_palette(kw["palette"])
        if pal is None:
            raise UserError(f"unknown palette {kw['palette']!r}; known: "
                            + ", ".join(list_palettes()))
        pal_threads = pal["threads"]
    threads = [t for t in (kw["threads"] or "").split(",") if t.strip()] or None
    knobs = {"levels": (kw["levels"], ps.DEFAULT_LEVELS),
             "angle": (kw["angle"], ps.DEFAULT_ANGLE),
             "blur_mm": (kw["blur_mm"], ps.BLUR_MM),
             "min_area_mm2": (kw["min_area_mm2"], ps.MIN_AREA_MM2),
             "min_width_mm": (kw["min_width_mm"], ps.MIN_WIDTH_MM)}
    knobs = {k: (d if v is None else v) for k, (v, d) in knobs.items()}
    if min(knobs["blur_mm"], knobs["min_area_mm2"], knobs["min_width_mm"]) < 0:
        raise UserError("--blur-mm / --min-area-mm2 / --min-width-mm must be >= 0")
    try:
        result = ps.photo_stitch(
            image_path, width_mm, height_mm, threads=threads, n_threads=n_threads,
            fabric=kw["fabric"], gray=gray, layered=layered, follow_direction=follow,
            palette_threads=pal_threads, **knobs)
        tree = ps.build_document(result)
    except ValueError as exc:
        raise UserError(str(exc)) from exc
    if kw["palette"]:
        from cli_anything_inkstitch.svg.document import set_inkstitch_metadata
        set_inkstitch_metadata(tree, "thread-palette", kw["palette"])

    proj, created = _attach(project_path, svg_out, tree, kw["force"])

    trims = None
    if kw["trims"]:
        # The engine's own tool (lib/extensions/jump_to_trim.py JumpToTrim:
        # sets inkstitch:trim_after on the element before every same-colour
        # jump of at least --minimum-jump-length mm), not a rule of ours.
        # Without it the cameraman's DST had 26 jumps and 2 trims, and
        # 28.6 mm of thread lay uncut across the face of the design.
        from cli_anything_inkstitch.commands.tools import run_tool_core
        run_tool_core(ctx, project_path, "jump_to_trim", [],
                      {"minimum-jump-length": 3.0, "maximum-jump-length": 0,
                       "command": "trim", "use-command-symbols": "false"})
        from lxml import etree
        tree = etree.parse(svg_out)
        trims = sum(1 for el in tree.getroot().iter()
                    if el.get("{http://inkstitch.org/namespace}trim_after") in ("true", "True"))

    payload = {"project": project_path, "svg": svg_out, "created_project": created,
               "mode": "paint" if layered else ("gray" if gray else "color"),
               "follow_direction": follow, **ps.summary(result)}
    if trims is not None:
        payload["trims_added"] = trims
    if kw["preview_path"]:
        ps.preview_png(result, kw["preview_path"])
        payload["preview"] = str(kw["preview_path"])
    if kw["check_path"]:
        from cli_anything_inkstitch.binary import require
        binary = require(ctx.obj.get("binary_override") if ctx.obj else None,
                         proj.session)
        blocks = ps.plan_blocks(svg_out, binary, threads=result.threads)
        size = (result.size[0] * result.mm_per_px, result.size[1] * result.mm_per_px)
        render = ps.render_plan(blocks, size, result.fabric)
        render.save(kw["check_path"])
        payload["check"] = {
            "render": str(kw["check_path"]),
            "stitches": sum(len(p) for b in blocks for p in b["paths"]),
            "levels": ps.measure_levels(tree, blocks),
            "fidelity": ps.fidelity(result, render),
        }
    emit(ctx, payload, human=(
        f"{len(result.threads)} thread(s), {payload['regions']} region(s) -> {svg_out}"))


@photo.command("stitch")
@_common
@click.option("--gray", is_flag=True,
              help="Grayscale photo stitch: tone only, one thread (black on a "
                   "light fabric, white on a dark one, or --threads).")
@click.option("--thread-count", type=click.IntRange(1, 16), default=6, show_default=True,
              help="Colour mode: how many threads to pick from the photo.")
@click.pass_context
def stitch_cmd(ctx, gray, thread_count, **kw):
    """Photo stitch (P8-8): each pixel one thread at one coverage level.

    The photo is resampled to 0.25 mm per pixel and blurred; every pixel
    takes the nearest of fabric + (thread, level) mixes; specks join their
    most similar neighbour; each region becomes a tatami fill whose row
    spacing gives its coverage (measured on the engine's own plan),
    underlay off, one group per thread, lightest first.
    """
    _run(ctx, kw, gray=gray, n_threads=1 if gray else thread_count)


@photo.command("paint")
@_common
@click.option("--thread-count", type=click.IntRange(1, 8), default=4, show_default=True,
              help="How many threads to pick from the photo.")
@click.option("--follow-direction/--fixed-angle", default=True, show_default=True,
              help="Rows follow the photo's strokes in each region (structure "
                   "tensor); --angle where a region has no direction.")
@click.pass_context
def paint_cmd(ctx, thread_count, follow_direction, **kw):
    """Thread painting (P8-9): up to two threads stacked per pixel.

    Like `photo stitch`, but a pixel can be two sparse layers of different
    threads crossing at different angles (each thread its own angle, 180/N
    apart), which mix to colours neither thread has; the model is
    top-layer-covers (fabric (1-a)(1-b), bottom a(1-b), top b).  With
    --follow-direction each region's rows run along the photo's strokes.
    """
    _run(ctx, kw, layered=True, follow=follow_direction, n_threads=thread_count)


@photo.command("engrave")
@click.option("--project", "project_path", required=True, type=click.Path())
@click.option("--image", "image_path", required=True, type=click.Path(),
              help="Source photo (PNG/JPG/...); only its tone is used.")
@click.option("--svg-out", type=click.Path(), default=None,
              help="Where to write the SVG (default: next to the project).")
@click.option("--width-mm", type=float, default=None)
@click.option("--height-mm", type=float, default=None,
              help="Physical size; give one, the other follows the aspect.")
@click.option("--thread", default=None,
              help="#rrggbb thread colour [default: black on a light fabric, "
                   "white on a dark one].")
@click.option("--fabric", default="#ffffff", show_default=True,
              help="Fabric colour: shows between the rows, so it is part of "
                   "every tone.")
@click.option("--pitch-mm", type=float, default=None,
              help="Row to row [default: 1.6; 0.8-4]. Closer rows show more "
                   "detail in more stitches; the lightest tone is a running "
                   "stitch, 0.37/pitch of the fabric covered.")
@click.option("--angle", type=float, default=None,
              help="Row angle, degrees CCW, 0 = rows across [default: 0].")
@click.option("--gamma", type=float, default=1.0, show_default=True,
              help="Over 1 sews mid-tones heavier, under 1 lighter (1 = the "
                   "photo's tones in linear light).")
@click.option("--blur-mm", type=float, default=None,
              help="Smooth the photo first [default: 0.5].")
@click.option("--min-swing-mm", type=float, default=None,
              help="Narrowest satin; lighter, the row opens into a zigzag "
                   "this wide [default: 0.5].")
@click.option("--satin-step-mm", type=float, default=None,
              help="Satin stitch-to-stitch along the row [default: 0.2, half "
                   "the engine's 0.4 mm zigzag spacing].")
@click.option("--run-mm", type=float, default=None,
              help="Running stitch / edge link length [default: 2].")
@click.option("--pull-comp-mm", type=float, default=None,
              help="Added to every satin swing (half each side): thread "
                   "pulls a satin narrower than it is sewn [default: 0.15]. "
                   "The --check render shows the needle's swing, so it reads "
                   "darker by it; 0 holds the render to the tone model.")
@click.option("--join", type=click.Choice(["frame", "trim"]), default="frame",
              show_default=True,
              help="frame: every row joined along the picture's edge, one "
                   "line, no trims (the joins show as a border). trim: each "
                   "row on its own, a trim and tie-in/off per row, no border.")
@click.option("--remove-background", is_flag=True,
              help="Sew the subject only, the background left bare: the "
                   "photo's transparency, or else the plain surround its "
                   "edges are in. Rows stop where the subject does; pieces "
                   "of it are trimmed apart.")
@click.option("--background-tolerance", type=float, default=None,
              help="Delta-E from the surround's colour still counted as "
                   "background [default: 12].")
@click.option("--preview", "preview_path", type=click.Path(), default=None,
              help="PNG: resampled source | predicted thread-on-fabric.")
@click.option("--check", "check_path", type=click.Path(), default=None,
              help="Run the engine and write a render of its stitch plan "
                   "here; the payload then has the plan's stitch count and "
                   "Delta-E against the prediction.")
@click.option("--force", is_flag=True,
              help="Overwrite an existing SVG / re-point an attached project.")
@click.pass_context
def engrave_cmd(ctx, **kw):
    """Engraving-style photo stitch (P9-2m): one thread in parallel rows.

    Each row changes how it is sewn along its length: a satin as wide as
    the rows are apart where the photo is dark, narrowing, then opening
    into a zigzag and finally a running stitch where it is light.  By
    default all rows are one line joined along the picture's edge (no
    jumps, no trims), written as one manual-stitch path: the engine sews
    every node as given.  --join trim and --remove-background (P9-2m-a)
    sew pieces, trimmed apart by the engine's Jump to Trim.
    """
    from cli_anything_inkstitch.trace import engrave as eg

    if (kw["width_mm"] is None) == (kw["height_mm"] is None):
        raise UserError("give exactly one of --width-mm / --height-mm")
    project_path, image_path, svg_out = _paths(kw)
    knobs = {"pitch_mm": (kw["pitch_mm"], eg.DEFAULT_PITCH_MM),
             "angle": (kw["angle"], eg.DEFAULT_ANGLE),
             "blur_mm": (kw["blur_mm"], eg.BLUR_MM),
             "min_swing_mm": (kw["min_swing_mm"], eg.MIN_SWING_MM),
             "satin_step_mm": (kw["satin_step_mm"], eg.SATIN_STEP_MM),
             "run_mm": (kw["run_mm"], eg.RUN_MM),
             "pull_comp_mm": (kw["pull_comp_mm"], eg.PULL_COMP_MM)}
    knobs = {k: (d if v is None else v) for k, (v, d) in knobs.items()}
    if knobs["blur_mm"] < 0:
        raise UserError("--blur-mm must be >= 0")
    if not 0.2 <= kw["gamma"] <= 5:
        raise UserError("--gamma must be 0.2-5")
    try:
        tol = kw["background_tolerance"]
        if tol is not None and not 1 <= tol <= 60:
            raise UserError("--background-tolerance must be 1-60")
        result = eg.engrave(image_path, kw["width_mm"], kw["height_mm"],
                            thread=kw["thread"], fabric=kw["fabric"],
                            gamma=kw["gamma"], join=kw["join"],
                            remove_background=kw["remove_background"],
                            background_tolerance=eg.BACKGROUND_DE if tol is None else tol,
                            **knobs)
        tree = eg.build_document(result)
    except ValueError as exc:
        raise UserError(str(exc)) from exc
    proj, created = _attach(project_path, svg_out, tree, kw["force"])
    payload = {"project": project_path, "svg": svg_out, "created_project": created,
               "mode": "engrave", **eg.summary(result)}
    if kw["remove_background"] and result.background == "none":
        payload["warning"] = ("no background found (no transparency, no plain "
                              "surround): sewn as the whole frame")
    if len(result.pieces_mm) > 1:
        # pieces are separate lines: the engine's own Jump to Trim cuts every
        # same-colour jump of 3 mm or more (as photo stitch, _run above);
        # a shorter gap is stitched through (collapse_len)
        from lxml import etree

        from cli_anything_inkstitch.commands.tools import run_tool_core
        run_tool_core(ctx, project_path, "jump_to_trim", [],
                      {"minimum-jump-length": 3.0, "maximum-jump-length": 0,
                       "command": "trim", "use-command-symbols": "false"})
        t = etree.parse(svg_out)
        payload["trims_added"] = sum(
            1 for el in t.getroot().iter()
            if el.get("{http://inkstitch.org/namespace}trim_after") in ("true", "True"))
    if kw["preview_path"]:
        eg.preview_png(result, kw["preview_path"])
        payload["preview"] = str(kw["preview_path"])
    if kw["check_path"]:
        from cli_anything_inkstitch.binary import require
        from cli_anything_inkstitch.trace import photo_stitch as ps
        binary = require(ctx.obj.get("binary_override") if ctx.obj else None,
                         proj.session)
        blocks = ps.plan_blocks(svg_out, binary, threads=[result.thread])
        size = (result.size[0] * result.mm_per_px, result.size[1] * result.mm_per_px)
        render = ps.render_plan(blocks, size, result.fabric)
        render.save(kw["check_path"])
        payload["check"] = {
            "render": str(kw["check_path"]),
            "stitches": sum(len(p) for b in blocks for p in b["paths"]),
            "color_blocks": len(blocks),
            "fidelity": eg.fidelity(result, render),
            # the render shows the needle's swing; pull is what the fabric
            # takes back, so the render reads darker by it
            "pull_comp_mm": knobs["pull_comp_mm"],
        }
    emit(ctx, payload, human=(
        f"{payload['rows']} rows, {payload['needle_points']} stitches -> {svg_out}"))


@photo.command("sfumato")
@click.option("--project", "project_path", required=True, type=click.Path())
@click.option("--image", "image_path", required=True, type=click.Path(),
              help="Source photo (PNG/JPG/...).")
@click.option("--svg-out", type=click.Path(), default=None,
              help="Where to write the SVG (default: next to the project).")
@click.option("--width-mm", type=float, default=None)
@click.option("--height-mm", type=float, default=None,
              help="Physical size; give one, the other follows the aspect.")
@click.option("--threads", default=None,
              help="Comma-separated #rrggbb threads [default: picked from the photo].")
@click.option("--colors", "n_threads", type=click.IntRange(1, 8), default=6, show_default=True,
              help="How many threads to pick when --threads is not given.")
@click.option("--gray", is_flag=True, help="Black and white: shades of grey thread.")
@click.option("--fabric", default="#ffffff", show_default=True,
              help="Fabric colour: shows between the lines, so it is part of every tone.")
@click.option("--density", type=click.FloatRange(0.4, 1.6), default=1.0, show_default=True,
              help="Thread laid, of what the tone model asks: less is softer and quicker.")
@click.option("--blur-mm", type=click.FloatRange(0, 5), default=None,
              help="Smooth the photo first [default: 0.4].")
@click.option("--remove-background", is_flag=True,
              help="Leave a plain or transparent surround bare.")
@click.option("--seed", type=int, default=0, show_default=True, help="Another wander.")
@click.option("--preview", "preview_path", type=click.Path(), default=None,
              help="PNG: resampled source | predicted thread-on-fabric.")
@click.option("--check", "check_path", type=click.Path(), default=None,
              help="Run the engine and write a render of its stitch plan here; the payload "
                   "then has Delta-E against the prediction.")
@click.option("--force", is_flag=True,
              help="Overwrite an existing SVG / re-point an attached project.")
@click.pass_context
def sfumato_cmd(ctx, **kw):
    """Sfumato: a photo drawn by thin running lines that wander (G-7).

    Every thread is a meandering running stitch, close where the photo needs
    that colour and open where it does not; the shades cross and blend, light
    first and dark on top, with no rows or edges to see. Best from about
    100 mm wide. It is dense where the photo is dark: use a stable fabric with
    firm backing.
    """
    from lxml import etree

    from cli_anything_inkstitch.commands.tools import run_tool_core
    from cli_anything_inkstitch.trace import sfumato as sf

    if (kw["width_mm"] is None) == (kw["height_mm"] is None):
        raise UserError("give exactly one of --width-mm / --height-mm")
    project_path, image_path, svg_out = _paths(kw)
    threads = [t.strip() for t in (kw["threads"] or "").split(",") if t.strip()] or None
    try:
        result = sf.sfumato(image_path, kw["width_mm"], kw["height_mm"], threads=threads,
                            n_threads=kw["n_threads"], gray=kw["gray"], fabric=kw["fabric"],
                            density=kw["density"], seed=kw["seed"],
                            blur_mm=sf.BLUR_MM if kw["blur_mm"] is None else kw["blur_mm"],
                            remove_background=kw["remove_background"])
        tree = sf.build_document(result)
    except ValueError as exc:
        raise UserError(str(exc)) from exc
    proj, created = _attach(project_path, svg_out, tree, kw["force"])
    # lines of one thread are apart: the engine's own Jump to Trim, as _run
    run_tool_core(ctx, project_path, "jump_to_trim", [],
                  {"minimum-jump-length": 3.0, "maximum-jump-length": 0,
                   "command": "trim", "use-command-symbols": "false"})
    trims = sum(1 for el in etree.parse(svg_out).getroot().iter()
                if el.get("{http://inkstitch.org/namespace}trim_after") in ("true", "True"))
    payload = {"project": project_path, "svg": svg_out, "created_project": created,
               "mode": "sfumato", **sf.summary(result), "trims_added": trims}
    if kw["preview_path"]:
        sf.preview_png(result, kw["preview_path"])
        payload["preview"] = str(kw["preview_path"])
    if kw["check_path"]:
        from cli_anything_inkstitch.binary import require
        from cli_anything_inkstitch.trace import photo_stitch as ps
        binary = require(ctx.obj.get("binary_override") if ctx.obj else None, proj.session)
        blocks = ps.plan_blocks(svg_out, binary, threads=result.threads)
        size = (result.size[0] * result.mm_per_px, result.size[1] * result.mm_per_px)
        render = ps.render_plan(blocks, size, result.fabric)
        render.save(kw["check_path"])
        payload["check"] = {
            "render": str(kw["check_path"]),
            "stitches": sum(len(p) for b in blocks for p in b["paths"]),
            "color_blocks": len(blocks),
            "fidelity": ps.fidelity(result, render),
        }
    emit(ctx, payload, human=(
        f"{len(result.threads)} thread(s), {payload['stitches']} stitches -> {svg_out}"))
