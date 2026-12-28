"""`preview` command group."""

from __future__ import annotations

import math
import re
from pathlib import Path

import click

from cli_anything_inkstitch.binary import require, run_extension_full
from cli_anything_inkstitch.export_knockout import engine_svg, knockout_options, wanted
from cli_anything_inkstitch.engine_output import check_plan_svg
from cli_anything_inkstitch.commands._helpers import open_project, require_ids
from cli_anything_inkstitch.errors import UserError
from cli_anything_inkstitch.output import emit
from cli_anything_inkstitch.project import require_absolute

from cli_anything_inkstitch.svg.attrs import SVG_NS as _SVG_NS  # noqa: E402,F401  one namespace constant
from cli_anything_inkstitch.svg.attrs import INKSCAPE_NS as _INKSCAPE_NS  # noqa: E402,F401  one namespace constant
_STROKE_RE = re.compile(r"stroke:\s*(#[0-9a-fA-F]{3,6})")
_NUM_RE = re.compile(r"[-+]?[0-9]*\.?[0-9]+")


from cli_anything_inkstitch.engine_output import parse_plan_stats as _parse_stitch_stats  # noqa: E402,F401  moved down (M-4 B2)


@click.group("preview")
def preview():
    """Stitch-plan preview generation and stats."""


@preview.command("generate")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--out", required=True, type=click.Path())
@click.option("--id", "ids", multiple=True)
@click.option("--render-mode", type=click.Choice(["simple", "realistic-300", "realistic-600", "realistic-vector"]),
              default="simple")
@click.option("--needle-points", is_flag=True)
@click.option("--visual-commands", is_flag=True)
@click.option("--render-jumps", is_flag=True)
@click.option("--insensitive", is_flag=True)
@click.option("--raster", is_flag=True,
              help="Also rasterize the preview SVG to PNG via Inkscape "
                   "so it can be loaded as an image. PNG is written "
                   "alongside --out with .png extension.")
@click.option("--dpi", type=int, default=150, show_default=True,
              help="Rasterization DPI (only used with --raster).")
@knockout_options
@click.pass_context
def generate(ctx, project_path, out, ids, render_mode, needle_points, visual_commands, render_jumps, insensitive, raster, dpi,
             knockout, overlay):
    out = require_absolute(out, "out")
    with open_project(ctx, project_path) as (proj, _tree):
        require_ids(_tree, ids)
        binary = require(ctx.obj.get("binary_override"), proj.session)
        args = {
            "render-mode": render_mode,
            "needle-points": str(needle_points).lower(),
            "visual-commands": str(visual_commands).lower(),
            "render-jumps": str(render_jumps).lower(),
            "insensitive": str(insensitive).lower(),
        }
        with engine_svg(proj, wanted(knockout, overlay)) as (svg, ko):
            stdout, stderr = run_extension_full(binary, "stitch_plan_preview", svg,
                                                args=args, ids=list(ids), capture_stdout=True)
        # an empty design echoes the input SVG with no plan in it (exit 0)
        check_plan_svg(stdout, stderr)
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_bytes(stdout)
        result = {"preview": out, "bytes": len(stdout),
                  "knockout": ko if ko is not None else "off"}
        if raster:
            from cli_anything_inkstitch.inkscape import rasterize
            png_path = str(Path(out).with_suffix(".png"))
            png_bytes = rasterize(out, png_path, dpi=dpi)
            result["raster"] = png_path
            result["raster_bytes"] = png_bytes
            result["raster_dpi"] = dpi
        emit(ctx, result)


@preview.command("rasterize")
@click.option("--svg", "svg_in", required=True, type=click.Path(),
              help="Path to an SVG file (e.g. a stitch-plan preview).")
@click.option("--out", required=True, type=click.Path(),
              help="Output PNG path.")
@click.option("--dpi", type=int, default=150, show_default=True)
@click.pass_context
def rasterize_cmd(ctx, svg_in, out, dpi):
    """Convert any SVG to PNG via Inkscape.

    Standalone rasterizer — useful for converting previously-generated
    preview SVGs, validation-layer SVGs, or any other SVG into something
    the LLM can visually consume.
    """
    from cli_anything_inkstitch.inkscape import rasterize
    svg_in = require_absolute(svg_in, "svg")
    out = require_absolute(out, "out")
    if not Path(svg_in).exists():
        raise UserError(f"SVG not found: {svg_in}")
    png_bytes = rasterize(svg_in, out, dpi=dpi)
    emit(ctx, {"raster": out, "raster_bytes": png_bytes, "raster_dpi": dpi})


@preview.command("stitch-sim")
@click.option("--dst", "dst_path", required=True, type=click.Path(exists=True),
              help="Embroidery file to simulate (DST, PES, JEF, etc.).")
@click.option("--out", required=True, type=click.Path(),
              help="Output PNG path.")
@click.option("--width", "img_width", type=int, default=1600, show_default=True,
              help="Output image width in pixels.")
@click.option("--height", "img_height", type=int, default=1400, show_default=True,
              help="Output image height in pixels.")
@click.option("--thread-color", "thread_color", default=None,
              help="Override thread color as hex (e.g. #e85454).  "
                   "Defaults to the color stored in the file.")
@click.option("--show-jumps/--hide-jumps", "show_jumps", default=True,
              show_default=True,
              help="Draw jump stitches as dashed gray lines.")
@click.option("--background", "bg_color", default="#f5f5f5", show_default=True,
              help="Background hex color.")
@click.pass_context
def stitch_sim(ctx, dst_path, out, img_width, img_height,
               thread_color, show_jumps, bg_color):
    """Render the actual needle path of an embroidery file as a PNG.

    Unlike 'preview generate' (which renders filled stitch areas via Inkscape),
    this command draws every individual stitch segment so you can see exactly
    where the needle travels, where jumps occur, and how fill sections connect.

    Jump stitches are drawn as thin dashed gray lines.  Regular stitches are
    drawn in the thread color.  Useful for catching fill-order problems, messy
    travel stitches, and unintended needle paths before a physical test-sew.

    Example:

        preview stitch-sim --dst design.dst --out sim.png
    """
    from PIL import Image, ImageDraw

    from cli_anything_inkstitch.embroidery.needle_path import (
        read_pattern, split_limit_mm, thread_blocks,
    )

    dst_path = require_absolute(dst_path, "dst")
    out = require_absolute(out, "out")

    pattern = read_pattern(dst_path)
    if pattern is None:
        raise UserError(f"could not read embroidery file: {dst_path}")
    fmt = Path(dst_path).suffix.lstrip(".").lower()
    # Follow the thread, one colour per block (P2-7): a long stitch the format
    # stores as jump + stitch (DST > 12.1 mm on an axis) is drawn as the
    # stitch it is, not as travel. See embroidery/needle_path.py.
    blocks = thread_blocks(pattern, fmt)

    pts = [q for b in blocks for seg in b["segments"]
           if show_jumps or seg[2] != "jump" for q in seg[:2]]
    if not pts:
        raise UserError("embroidery file contains no stitches")
    xs = [q[0] for q in pts]
    ys = [q[1] for q in pts]
    x_min, x_max = min(xs), max(xs)
    y_min, y_max = min(ys), max(ys)
    design_w = x_max - x_min or 1
    design_h = y_max - y_min or 1

    PADDING = 0.06   # 6% padding on each side
    pad_x = design_w * PADDING
    pad_y = design_h * PADDING
    scale = min(img_width / (design_w + 2 * pad_x), img_height / (design_h + 2 * pad_y))
    off_x = (img_width - (design_w + 2 * pad_x) * scale) / 2 + pad_x * scale
    off_y = (img_height - (design_h + 2 * pad_y) * scale) / 2 + pad_y * scale

    def to_px(q):
        return (off_x + (q[0] - x_min) * scale, off_y + (q[1] - y_min) * scale)

    def _hex_to_rgb(h: str):
        h = h.lstrip("#")
        return tuple(int(h[i:i+2], 16) for i in (0, 2, 4))

    jump_rgb = (180, 180, 180)
    travel_rgb = (90, 90, 90)
    bg_rgb = _hex_to_rgb(bg_color)

    img = Image.new("RGB", (img_width, img_height), bg_rgb)
    draw = ImageDraw.Draw(img)
    # scale is px per mm; a thread is ~0.37 mm wide (lib/svg/rendering.py)
    STITCH_W = max(1, int(scale * 0.08))
    JUMP_W = max(1, STITCH_W - 1)

    def dashed(p0, p1, rgb):
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        seg_len = max(scale * 0.3, 4)
        steps = max(1, int(math.hypot(dx, dy) / (seg_len * 2)))
        for i in range(steps):
            t0, t1 = i / steps, (i + 0.5) / steps
            draw.line([(p0[0] + dx * t0, p0[1] + dy * t0),
                       (p0[0] + dx * t1, p0[1] + dy * t1)], fill=rgb, width=JUMP_W)

    counts = {"stitch": 0, "split": 0, "travel": 0, "jump": 0}
    for b in blocks:
        rgb = _hex_to_rgb(thread_color or b["color"])
        for a, c, kind in b["segments"]:
            counts[kind] += 1
            if kind in ("stitch", "split"):
                draw.line([to_px(a), to_px(c)], fill=rgb, width=STITCH_W)
            elif show_jumps:
                dashed(to_px(a), to_px(c), travel_rgb if kind == "travel" else jump_rgb)

    Path(out).parent.mkdir(parents=True, exist_ok=True)
    img.save(out)

    import pyembroidery
    cmds = [c & pyembroidery.COMMAND_MASK for _, _, c in pattern.stitches]
    emit(ctx, {
        "sim_png":   out,
        "stitches":  cmds.count(pyembroidery.STITCH),
        "jumps":     cmds.count(pyembroidery.JUMP),
        "trims":     cmds.count(pyembroidery.TRIM),
        "color_blocks": len(blocks),
        "colors":    [thread_color or b["color"] for b in blocks],
        # needle drops reached through jumps that the format split from one
        # long move (drawn as thread), and untrimmed travel (dashed dark grey)
        "split_stitches": counts["split"],
        "untrimmed_travel": counts["travel"],
        "split_limit_mm": (None if math.isinf(split_limit_mm(fmt))
                           else split_limit_mm(fmt)),
        "size_bytes": Path(out).stat().st_size,
    })


@preview.command("density")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--cell-mm", type=float, default=1.0, show_default=True,
              help="Coverage cell size (rounded to whole raster pixels).")
@click.option("--warn", type=float, default=20.0, show_default=True,
              help="Needle penetrations/mm² that mark a high-density region "
                   "(same default as tools density-map).")
@click.option("--error", "error_", type=float, default=35.0, show_default=True)
@click.option("--out", "out_path", type=click.Path(), default=None,
              help="Heat map PNG (default: <svg dir>/density.png).")
@click.pass_context
def density_cmd(ctx, project_path, cell_mm, warn, error_, out_path):
    """Low / ok / high heat map over the design, from the engine's plan.

    Low = art the thread does not cover enough to hide the fabric
    (embroidery/coverage.py: coverage under what 0.6 mm row spacing gives,
    with the engine's 0.37 mm render thread). High = needle-penetration
    hotspots (embroidery/density.py, as tools density-map). Running stitches
    have no area and are not judged. Requires the Ink/Stitch binary.
    """
    from lxml import etree

    from cli_anything_inkstitch.artifact.design_model import (
        _uu_per_mm, extract_stitch_blocks, stitch_plan_svg)
    from cli_anything_inkstitch.commands._helpers import get_project_path
    from cli_anything_inkstitch.embroidery import coverage as cov
    from cli_anything_inkstitch.embroidery.density import density_grid, hotspots
    from cli_anything_inkstitch.project import ProjectFile

    proj_file = get_project_path(ctx, project_path)
    proj = ProjectFile.load(proj_file)
    root = etree.parse(proj.svg_path).getroot()
    uu = _uu_per_mm(root)
    blocks = extract_stitch_blocks(stitch_plan_svg(proj_file))["blocks"]
    paths = [p["points"] if isinstance(p, dict) else p for b in blocks for p in b["paths"]]
    points = [q for p in paths for q in p]
    if not points:
        raise UserError("the stitch plan has no stitches")
    area = cov.art_area(root)
    grid = cov.coverage_grid(paths, area, uu, cell_mm) if area is not None else None
    dgrid = density_grid(points, cell_mm=0.5, uu_per_mm=uu)
    spots = hotspots(dgrid, warn=warn, error=error_)
    payload = {
        "thread_width_mm": round(cov.THREAD_WIDTH_MM, 3),
        "low_coverage_below": round(cov.LOW_COVERAGE, 3),
        "peak_per_mm2": round(dgrid.peak(), 1),
        "high": spots,
        "total_stitches": len(points),
    }
    if grid is None:
        payload["coverage"] = None
        payload["note"] = "no filled or satin area to judge coverage on"
    else:
        payload["cell_mm"] = round(grid.cell_mm, 3)
        payload["coverage"] = cov.judged_summary(grid)
        payload["low"] = cov.low_regions(grid)
        high_cells = set()
        for r in range(dgrid.rows):
            for c in range(dgrid.cols):
                if dgrid.density(r, c) >= warn:
                    x = dgrid.x0_mm + (c + 0.5) * dgrid.cell_mm
                    y = dgrid.y0_mm + (r + 0.5) * dgrid.cell_mm
                    high_cells.add((int((y - grid.y0) / grid.cell_mm),
                                    int((x - grid.x0) / grid.cell_mm)))
        # only cells that are part of a reported hotspot region are painted
        if not spots:
            high_cells = set()
        out_path = out_path or str(Path(proj.svg_path).parent / "density.png")
        payload["heatmap"] = cov.render_coverage(grid, out_path, high_cells=high_cells)
    emit(ctx, payload)


@preview.command("stats")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--id", "ids", multiple=True)
@click.option("--spm", "spm", type=int, default=800,
              help="Stitches per minute (for runtime estimate).")
@knockout_options
@click.pass_context
def stats(ctx, project_path, ids, spm, knockout, overlay):
    """Run stitch_plan_preview and parse counts out of the generated SVG."""
    from cli_anything_inkstitch.embroidery.simplify import element_color_of, element_colors
    with open_project(ctx, project_path) as (proj, _tree):
        require_ids(_tree, ids)
        binary = require(ctx.obj.get("binary_override"), proj.session)
        with engine_svg(proj, wanted(knockout, overlay)) as (svg, ko):
            stdout, stderr = run_extension_full(binary, "stitch_plan_preview", svg,
                                                args={"render-mode": "simple"},
                                                ids=list(ids), capture_stdout=True)
        # no plan layer = the engine stitched nothing (it exits 0); don't
        # report that as a 0-stitch design
        root = check_plan_svg(stdout, stderr)
        counts = _parse_stitch_stats(root, spm)
        # the threads as they sew: the plan draws white and other light thread darker
        colors = element_colors(_tree.getroot())
        for stop in counts["color_stops"]:
            stop["rgb"] = element_color_of(stop["rgb"].lower(), colors).upper()
        emit(ctx, {**counts,
                   "knockout": ko if ko is not None else "off"})


# ---------------------------------------------------------------- P7-7
# Realistic preview and cap-front mockup. Rendering is the engine's own
# realistic render (lib/extensions/png_realistic.py PngRealistic); the pure
# logic (page colour, matting, cap model) is embroidery/mockup.py.

def _engine_realistic_png(ctx, proj, ids, dpi: int, pagecolor: str | None,
                          knock: bool = True, recolour=None) -> bytes:
    """Run png_realistic on a temporary copy of the project SVG whose
    sodipodi:namedview/@pagecolor is `pagecolor` (None: the document's own).

    Engine reads: PngRealistic.__init__ takes --dpi (default 300);
    png_simple.py generate_png exports with export-background =
    lib/utils/svg_data.py get_pagecolor(svg.namedview)."""
    import tempfile
    from cli_anything_inkstitch.embroidery.mockup import MockupError, check_png, set_pagecolor
    binary = require(ctx.obj.get("binary_override"), proj.session)
    with engine_svg(proj, knock) as (svg, _ko):     # automatic knockout (P8 review 3b)
        src = Path(svg).read_bytes()
    if pagecolor is not None:
        src = set_pagecolor(src, pagecolor)
    if recolour is not None:
        src = recolour(src)
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td) / Path(proj.svg_path).name
        tmp.write_bytes(src)
        stdout, stderr = run_extension_full(binary, "png_realistic", str(tmp),
                                            args={"dpi": str(dpi)}, ids=list(ids),
                                            capture_stdout=True)
    try:
        return check_png(stdout, stderr)
    except MockupError as e:
        raise UserError(str(e)) from e


def _context_color(proj, *keys) -> str | None:
    c = proj.session.get("context") or {}
    for k in keys:
        if c.get(k):
            return str(c[k])
    return None


def _puff_mask(ctx, proj, ids, dpi: int, knock: bool, size):
    """(mask of the puff parts for a render of `size`, or None; why not).
    One more engine render, of the same plan (embroidery/puff_relief.py)."""
    from cli_anything_inkstitch.embroidery import puff_relief as pr
    want = pr.puff_ids(proj.session)
    found: list[str] = []

    def recolour(src):
        out, hit = pr.paint_mask(src, want)
        found.extend(hit)
        return out
    if not want:
        return None, "the project has no 3D puff (tools puff records it)"
    png = _engine_realistic_png(ctx, proj, ids, dpi, pr.OUTSIDE, knock, recolour)
    if not found:
        return None, "the puff parts tools puff recorded are not in the design"
    mask = pr.mask_from_render(png, size)
    if mask is None:
        return None, "the puff mask came out a different size from the picture"
    if not mask.getbbox():
        return None, "none of the puff parts are in this picture"
    return mask, None


def _page_color(tree, color: str | None) -> str:
    """The colour the render's background has: `color`, else the document's
    page colour, white without one (lib/utils/svg_data.py get_pagecolor)."""
    from cli_anything_inkstitch.embroidery.mockup import SODIPODI_NS, MockupError, norm_color
    if color:
        return color
    nv = tree.getroot().find(f"{{{SODIPODI_NS}}}namedview")
    try:
        return norm_color(nv.get("pagecolor") if nv is not None else "")
    except MockupError:
        return "#FFFFFF"


def _norm(value: str, what: str) -> str:
    from cli_anything_inkstitch.embroidery.mockup import MockupError, norm_color
    try:
        return norm_color(value)
    except MockupError as e:
        raise UserError(f"{what}: {e}") from e


@preview.command("realistic")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--out", required=True, type=click.Path(), help="Output PNG path.")
@click.option("--id", "ids", multiple=True, help="Render only these elements.")
@click.option("--dpi", type=int, default=300, show_default=True,
              help="Render resolution (the engine's png_realistic default is 300).")
@click.option("--fabric-color", default=None,
              help="Background fabric colour #RRGGBB. Default: context garment_color, "
                   "else the document's page colour (white).")
@click.option("--raised/--flat", "raised", default=False, show_default=True,
              help="Shade the 3D puff parts so they look raised: light and shade on their "
                   "edges and a shadow on the fabric. The picture gets a margin for it.")
@knockout_options
@click.pass_context
def realistic_cmd(ctx, project_path, out, ids, dpi, fabric_color, raised, knockout, overlay):
    """The engine's realistic thread render as a PNG, on the fabric colour.

    Same picture as `export zip --png-realistic`: thread palette applied,
    cropped to the design. --raised shades what `tools puff` put over foam."""
    import io

    from PIL import Image
    out = require_absolute(out, "out")
    if dpi < 10 or dpi > 1200:
        raise UserError("--dpi must be between 10 and 1200")
    with open_project(ctx, project_path) as (proj, tree):
        require_ids(tree, ids)
        color = fabric_color or _context_color(proj, "garment_color", "fabric_color")
        color = _norm(color, "fabric colour") if color else None
        knock = wanted(knockout, overlay)
        png = _engine_realistic_png(ctx, proj, ids, dpi, color, knock)
        img = Image.open(io.BytesIO(png))
        w, h = size = img.size
        extra = {}
        if raised:
            mask, why = _puff_mask(ctx, proj, ids, dpi, knock, size)
            extra = {"raised": mask is not None}
            if mask is None:
                extra["warning"] = f"not shaded: {why}"
            else:
                from cli_anything_inkstitch.embroidery.puff_relief import add_relief
                shaded, pad = add_relief(img, mask, dpi / 25.4, fabric=_page_color(tree, color))
                buf = io.BytesIO()
                shaded.save(buf, format="PNG")
                png, size = buf.getvalue(), shaded.size
                extra["margin_px"] = pad
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_bytes(png)
    emit(ctx, {"preview": out, "bytes": len(png), "dpi": dpi, "size_px": list(size),
               "design_mm": [round(w * 25.4 / dpi, 1), round(h * 25.4 / dpi, 1)],
               "fabric_color": color, "engine": "png_realistic", **extra})


@preview.command("cap-mockup")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--out", required=True, type=click.Path(), help="Output PNG path.")
@click.option("--id", "ids", multiple=True, help="Render only these elements.")
@click.option("--cap-style", type=click.Choice(["structured", "unstructured", "trucker", "beanie"]),
              default=None, help="Default: context cap_style, else structured.")
@click.option("--cap-color", default=None,
              help="Cap colour #RRGGBB. Default: context cap_color / garment_color, else khaki.")
@click.option("--bill-gap-mm", type=float, default=None,
              help="Design bottom above the bill seam. Default: context cap_bill_gap_mm, "
                   "else 12.7 (1/2 in).")
@click.option("--show-limits/--no-show-limits", default=None,
              help="Draw the sewable box from the cap limits (default: on when the "
                   "project has cap context).")
@click.option("--dpi", type=int, default=254, show_default=True,
              help="Resolution of the engine render that is wrapped onto the cap.")
@click.option("--px-per-mm", type=float, default=4.0, show_default=True,
              help="Mockup image scale.")
@click.option("--elevation", type=float, default=12.0, show_default=True,
              help="View angle above the cap, degrees (0 = straight on).")
@click.option("--raised/--flat", "raised", default=True, show_default=True,
              help="Shade 3D puff parts so they look raised (one more engine render; "
                   "designs without puff are not affected).")
@knockout_options
@click.pass_context
def cap_mockup_cmd(ctx, project_path, out, ids, cap_style, cap_color, bill_gap_mm,
                   show_limits, dpi, px_per_mm, elevation, raised, knockout, overlay):
    """The design on a cap front: the engine's realistic render wrapped onto
    the crown by arc length, as a cap frame sews it.

    Two engine renders (on black and on white) give the thread's alpha. The
    cap is a drawing, not a measurement; sizes and limits come from the
    cap context (`document set-context --cap-style ...`)."""
    from cli_anything_inkstitch import cap as cap_mod
    from cli_anything_inkstitch.artifact.gate import _finding
    from cli_anything_inkstitch.embroidery.mockup import matte, render_cap_mockup
    from cli_anything_inkstitch.embroidery.puff_relief import add_relief, puff_ids
    out = require_absolute(out, "out")
    if not 0 <= elevation <= 30:
        raise UserError("--elevation must be between 0 and 30 degrees")
    if not 1 <= px_per_mm <= 12:
        raise UserError("--px-per-mm must be between 1 and 12")
    if dpi < 50 or dpi > 600:
        raise UserError("--dpi must be between 50 and 600")
    try:
        import numpy  # noqa: F401
    except ImportError as e:
        raise UserError("cap-mockup needs numpy (pip install numpy)") from e
    with open_project(ctx, project_path) as (proj, tree):
        require_ids(tree, ids)
        context = dict(proj.session.get("context") or {})
        style = cap_style or context.get("cap_style") or "structured"
        color = _norm(cap_color or _context_color(proj, "cap_color", "garment_color")
                      or "#D8D2C4", "cap colour")
        if bill_gap_mm is None and context.get("cap_bill_gap_mm") not in (None, ""):
            bill_gap_mm = float(context["cap_bill_gap_mm"])
        knock = wanted(knockout, overlay)
        on_black = _engine_realistic_png(ctx, proj, ids, dpi, "#000000", knock)
        on_white = _engine_realistic_png(ctx, proj, ids, dpi, "#FFFFFF", knock)
        design = matte(on_black, on_white)
        pad, mask = 0, None
        if raised and puff_ids(proj.session):
            mask, _why = _puff_mask(ctx, proj, ids, dpi, knock, design.size)
            if mask is not None:
                design, pad = add_relief(design, mask, dpi / 25.4)
    lim_ctx = {**context, "cap_style": style}
    lim = cap_mod.limits(lim_ctx)
    if show_limits is None:
        show_limits = bool(context.get("cap_style") or context.get("cap_frame"))
    box = None
    if show_limits and lim and lim["max_height_mm"]:
        box = (lim["max_width_mm"] or cap_mod.MAX_WIDTH_MM["standard"], lim["max_height_mm"])
    img, info = render_cap_mockup(design, dpi, style=style, cap_color=color,
                                  bill_gap_mm=bill_gap_mm, px_per_mm=px_per_mm,
                                  elevation_deg=elevation, limit_box_mm=box, pad_px=pad)
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    w_mm, h_mm = info["design_mm"]
    gap_ctx = dict(lim_ctx)
    if style != "beanie":
        gap_ctx["cap_bill_gap_mm"] = info["bottom_above_seam_mm"]
    emit(ctx, {"mockup": out, "cap_style": style, "cap_color": color, **info,
               "raised": mask is not None,
               "findings": cap_mod.findings(w_mm, h_mm, gap_ctx, _finding),
               "engine": "png_realistic (x2: black and white page colour, matted)"})


# ---------------------------------------------------------------- P9-2g
# Every trim, stop, colour change and jump in the plan, with the elements on
# either side and the engine rule that put it there (embroidery/plan_trace.py
# explain_trims, from the engine trace in engine_trace.py).

@preview.command("trims")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--format", "fmt", default="dst", show_default=True,
              help="Machine format whose encoded commands are listed per event.")
@click.option("--id", "ids", multiple=True, help="Trace only these elements.")
@click.option("--min-jump-mm", type=float, default=None,
              help="Leave out untrimmed jumps shorter than this (trims are always listed).")
@knockout_options
@click.pass_context
def trims_cmd(ctx, project_path, fmt, ids, min_jump_mm, knockout, overlay):
    """List each trim and jump in the stitch plan and why the engine put it there.

    Reasons: color_change, trim_after, trim_command, stop_after, stop_command,
    or, for an untrimmed jump, collapse_len / min_jump_stitch_length /
    force_lock_stitches (the order lib/stitch_plan/stitch_plan.py decides in).
    `avoid` says what it would take not to have it. Needs the engine from
    source (INKSTITCH_SRC_PYTHON, or a warm engine): the binary cannot say
    which element a stitch came from.
    """
    from cli_anything_inkstitch.binary import run_trace
    from cli_anything_inkstitch.embroidery.plan_trace import explain_trims
    with open_project(ctx, project_path) as (proj, tree):
        require_ids(tree, ids)
        with engine_svg(proj, wanted(knockout, overlay)) as (svg, ko):
            trace = run_trace(svg, fmt, list(ids))
    result = explain_trims(trace, long_jump_mm=min_jump_mm)
    result["format"] = fmt
    result["knockout"] = ko if ko is not None else "off"

    def human(console):
        from cli_anything_inkstitch.output import table
        console.print(f"{result['trims']} trims, {result['untrimmed_jumps']} untrimmed jumps "
                      f"(collapse_len {result['collapse_len_mm']:g} mm)")
        rows = [{"#": e["n"], "at mm": f"{e['at_mm'][0]:.1f},{e['at_mm'][1]:.1f}",
                 "gap mm": e["gap_mm"], "before": e["before"], "after": e["after"],
                 "trimmed": "yes" if e["trimmed"] else "NO",
                 "why": ", ".join(r["reason"] for r in e["reasons"])} for e in result["events"]]
        console.print(table(rows, ["#", "at mm", "gap mm", "before", "after", "trimmed", "why"]))
    emit(ctx, result, human=human)
