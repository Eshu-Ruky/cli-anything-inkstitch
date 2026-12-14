"""`gradient` command group (P8-3): colour blends in a fill.

Pure logic and the engine-reader citations live in embroidery/gradient.py.
Two ways to sew a blend, both the engine's own:

* `gradient set` (default --method blend): the element keeps one path and
  fill_method = linear_gradient_fill; the engine interleaves the stop colours
  row by row (lib/stitches/linear_gradient_fill.py).
* `gradient set --method keep` then `gradient blocks`: the engine's
  gradient_blocks extension splits the fill into solid blocks with a ramped
  row spacing (lib/extensions/gradient_blocks.py).
"""

from __future__ import annotations
from cli_anything_inkstitch.svg.attrs import engine_bool

import click
from lxml import etree

from cli_anything_inkstitch.commands._helpers import open_project, record, require_id
from cli_anything_inkstitch.errors import UserError
from cli_anything_inkstitch.history import document_replace
from cli_anything_inkstitch.output import emit
from cli_anything_inkstitch.svg.attrs import del_inkstitch, get_inkstitch, set_inkstitch

_METHOD = "linear_gradient_fill"


@click.group("gradient")
def gradient():
    """Colour blends: linear gradient fills, sewn as interleaved rows or blocks."""


def _blend_method() -> str:
    """The engine's fill_method value for a blend, checked against the mined schema.

    fill_method options are AST-mined from lib/elements/fill_stitch.py
    (schema/extract.py -> engine_params.json); refuse rather than write a
    value the engine would silently treat as tatami.
    """
    from cli_anything_inkstitch.schema.bootstrap import load_param_table
    table = load_param_table().get("stitch_types", {})
    opts = (table.get(_METHOD, {}).get("fill_method", {}) or {}).get("options") or []
    if _METHOD not in opts:
        raise UserError(f"the mined engine schema has no fill_method {_METHOD!r}; "
                        "re-run `schema refresh` against Ink/Stitch >= 3.0")
    return _METHOD


def _xy(spec: str, name: str) -> tuple[float, float]:
    try:
        x, y = (float(v) for v in spec.split(","))
    except ValueError:
        raise UserError(f"--{name} must be X,Y in document user units") from None
    return x, y


def _check_fill(elem):
    if engine_bool(get_inkstitch(elem, "satin_column")):
        raise UserError(f"{elem.get('id')!r} is a satin column; a gradient fill needs a fill shape")
    tag = etree.QName(elem).localname
    if tag not in ("path", "rect", "circle", "ellipse", "polygon"):
        raise UserError(f"{elem.get('id')!r} is a <{tag}>; give a filled shape")


@gradient.command("set")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--id", "svg_id", required=True)
@click.option("--colors", required=True,
              help="Stop colours in order, e.g. '#c00,#fc0,#00c'. 'none' leaves "
                   "that band unsewn (engine reads stop-opacity 0 as 'none').")
@click.option("--offsets", default=None,
              help="Stop positions 0..1, one per colour (default: evenly spaced).")
@click.option("--angle", type=float, default=0.0, show_default=True,
              help="Blend direction on the page in degrees: 0 = first colour at the "
                   "left, 90 = first colour at the top. Ignored with --from/--to.")
@click.option("--from", "from_xy", default=None,
              help="Gradient start X,Y in document user units (with --to).")
@click.option("--to", "to_xy", default=None, help="Gradient end X,Y (with --from).")
@click.option("--method", type=click.Choice(["blend", "keep"]), default="blend",
              show_default=True,
              help="blend: set fill_method=linear_gradient_fill (rows interleave the "
                   "colours). keep: leave fill_method alone, e.g. before `gradient blocks`.")
@click.option("--no-underlay", is_flag=True,
              help="Turn the fill underlay off. The engine sews a blend's underlay in the "
                   "FIRST stop colour across the whole shape (FillStitch.do_underlay), "
                   "where it can show under a light or contrasting end colour.")
@click.pass_context
def gradient_set(ctx, project_path, svg_id, colors, offsets, angle, from_xy, to_xy, method,
                 no_underlay):
    """Give a fill a linear colour blend the engine sews."""
    from cli_anything_inkstitch.embroidery import gradient as gr
    if bool(from_xy) != bool(to_xy):
        raise UserError("--from and --to go together")
    try:
        cols = gr.parse_colors(colors)
        offs = gr.parse_offsets(offsets, len(cols))
    except gr.GradientError as exc:
        raise UserError(str(exc)) from None
    fill_method = _blend_method() if method == "blend" else None
    with open_project(ctx, project_path, mutate=True) as (proj, tree):
        elem = require_id(tree, svg_id)
        _check_fill(elem)
        root = tree.getroot()
        before = etree.tostring(root).decode("utf-8")
        try:
            if from_xy:
                p1 = gr.page_to_local(elem, _xy(from_xy, "from"))
                p2 = gr.page_to_local(elem, _xy(to_xy, "to"))
                if p1 == p2:
                    raise UserError("--from and --to are the same point")
            else:
                p1, p2 = gr.endpoints_for_angle(elem, angle)
        except gr.GradientError as exc:
            raise UserError(str(exc)) from None
        gid = gr.apply_gradient(root, elem, cols, offs, p1, p2)
        if fill_method:
            set_inkstitch(elem, "fill_method", fill_method)
        if no_underlay:
            # read by FillStitch.fill_underlay (get_boolean_param, default True)
            set_inkstitch(elem, "fill_underlay", False)
        underlay_on = (get_inkstitch(elem, "fill_underlay") or "true").lower() in (
            "yes", "y", "true", "t", "1")
        record(proj.history, f"gradient set --id {svg_id} --colors {colors}",
               document_replace(before, etree.tostring(root).decode("utf-8")))
        info = gr.read_gradient(root, elem)
    payload = {"id": svg_id, "gradient": info,
               "fill_method": get_inkstitch(elem, "fill_method") or "tatami_fill"}
    if underlay_on and payload["fill_method"] == _METHOD:
        payload["warning"] = (f"underlay is on and sews in the first stop colour {cols[0]} under "
                              "the whole blend (lib/elements/fill_stitch.py do_underlay); "
                              "--no-underlay turns it off.")
    if method == "keep" and payload["fill_method"] != _METHOD:
        payload["note"] = ("fill_method left as-is: a tatami fill sews only the first stop "
                           "colour (FillStitch.color); run `gradient blocks` to split it.")
    emit(ctx, payload, human=f"{svg_id}: blend {' -> '.join(cols)} ({gid})")


@gradient.command("info")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--id", "svg_id", required=True)
@click.pass_context
def gradient_info(ctx, project_path, svg_id):
    """Show the gradient an element is filled with, as the engine will read it."""
    from cli_anything_inkstitch.embroidery import gradient as gr
    with open_project(ctx, project_path) as (_proj, tree):
        elem = require_id(tree, svg_id)
        info = gr.read_gradient(tree.getroot(), elem)
        fm = get_inkstitch(elem, "fill_method") or "tatami_fill"
    payload = {"id": svg_id, "gradient": info, "fill_method": fm}
    if info and fm != _METHOD:
        payload["note"] = (f"fill_method is {fm}: the engine sews only the first stop colour "
                           "(FillStitch.color). Use `gradient set` (blend) or `gradient blocks`.")
    emit(ctx, payload)


@gradient.command("clear")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--id", "svg_id", required=True)
@click.option("--color", default=None, help="Flat fill colour (default: the first sewn stop).")
@click.pass_context
def gradient_clear(ctx, project_path, svg_id, color):
    """Replace an element's gradient with a flat colour."""
    from cli_anything_inkstitch.embroidery import gradient as gr
    with open_project(ctx, project_path, mutate=True) as (proj, tree):
        elem = require_id(tree, svg_id)
        root = tree.getroot()
        if gr.gradient_id(elem) is None:
            raise UserError(f"{svg_id!r} has no gradient fill")
        before = etree.tostring(root).decode("utf-8")
        flat = gr.clear_gradient(root, elem, color)
        # linear_gradient_fill without a gradient still sews spaced single-colour
        # rows (_get_lines_and_colors_without_gradient); go back to the default
        if get_inkstitch(elem, "fill_method") == _METHOD:
            del_inkstitch(elem, "fill_method")
        record(proj.history, f"gradient clear --id {svg_id}",
               document_replace(before, etree.tostring(root).decode("utf-8")))
    emit(ctx, {"id": svg_id, "fill": flat}, human=f"{svg_id}: fill {flat}")


@gradient.command("blocks")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--id", "svg_id", required=True)
@click.option("--end-row-spacing-mm", type=float, default=0.0, show_default=True,
              help="Row spacing at the thin end of each blend block; 0 = twice the "
                   "element's row spacing (the engine's default).")
@click.pass_context
def gradient_blocks(ctx, project_path, svg_id, end_row_spacing_mm):
    """Split a gradient fill into solid colour blocks (engine gradient_blocks)."""
    from cli_anything_inkstitch.commands.tools import run_tool_core
    from cli_anything_inkstitch.embroidery import gradient as gr

    if end_row_spacing_mm < 0:
        raise UserError("--end-row-spacing-mm must be >= 0")

    def pre(tree, ids):
        elem = require_id(tree, svg_id)
        if gr.gradient_id(elem) is None:
            raise UserError(f"{svg_id!r} has no gradient fill; run `gradient set` first")
        changed = {}
        # gradient_blocks copies every inkstitch:* attribute onto each block
        # (duplicate_params.get_inkstitch_attributes). A copied
        # fill_method=linear_gradient_fill would sew each solid block with the
        # gradient method, which never reads end_row_spacing
        # (lib/stitches/linear_gradient_fill.py), so the ramp is lost.
        if get_inkstitch(elem, "fill_method") == _METHOD:
            del_inkstitch(elem, "fill_method")
            changed["fill_method_dropped"] = _METHOD
        return ids, changed

    # CLI arg name from the extension's own argparser
    # (lib/extensions/gradient_blocks.py: "-e", "--end-row-spacing")
    payload = run_tool_core(ctx, project_path, "gradient_blocks", [svg_id],
                            {"end-row-spacing": end_row_spacing_mm}, pre_process=pre)
    emit(ctx, payload)
