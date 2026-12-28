"""`font` command group — create and edit Inkstitch embroidery fonts.

Design note: font commands operate on standalone font *directories* (ltr.svg or legacy →.svg +
font.json + preview.png), not on project-attached SVGs, so they deliberately
bypass the project/history system (no --project, no undo/redo, no project
lock). Fonts are portable assets meant to be versioned with git or copied
into Ink/Stitch's font folder; the project undo model doesn't apply to them.
Writes are still atomic (tmp + rename) via svg.document.write_svg_atomic.
"""

from __future__ import annotations

import copy
import re
import secrets
from pathlib import Path

import click
from lxml import etree

from cli_anything_inkstitch.errors import BinaryError, UserError
from cli_anything_inkstitch.output import emit
from cli_anything_inkstitch.svg.attrs import INKSCAPE_NS, SVG_NS

# Pure-logic helpers were moved out of this module into the embroidery/ and
# font_format/ packages; only the names this module uses are imported here
# (the 16 unused back-compat re-exports were dropped in M-4 B7: import from
# the owning module).
from cli_anything_inkstitch.embroidery.files import (
    _SVG_MM_PER_PX,
)
from cli_anything_inkstitch.font_format.metadata import (
    _default_font_json,
    _load_font_json,
    _save_font_json,
)
from cli_anything_inkstitch.font_format.svg_build import (
    font_svg_path,
    _build_font_svg,
    _elem_x_range,
    _find_elem_by_id,
    _find_elems_by_label,
    _find_source_baseline_y,
    _get_font_baseline_y,
    _load_font_svg,
    _load_source_svg,
    _save_font_svg,
)


# ---------------------------------------------------------------------------
# Click command group
# ---------------------------------------------------------------------------

@click.group("font")
def font():
    """Create and manage Inkstitch embroidery fonts."""


@font.command("fonts")
@click.pass_context
def font_fonts(ctx):
    """List our custom fonts (~/.local/share/inkstitch-fonts or $INKSTITCH_CUSTOM_FONTS) and those shipped with Ink/Stitch."""
    from cli_anything_inkstitch.binary import discover
    from cli_anything_inkstitch.embroidery.lettering import list_fonts
    binary = discover(ctx.obj.get("binary_override"))
    fonts = list_fonts(binary)
    emit(ctx, {"fonts": fonts, "count": len(fonts)})


@font.command("batch")
@click.option("--font", "font_ref", default=None,
              help="Shipped Ink/Stitch font: its directory name (see `font fonts`) or its name.")
@click.option("--brand", "brand_name", default=None,
              help="Brand profile (`brand create`): its primary font and box are the "
                   "defaults for --font / --max-width-mm / --max-height-mm.")
@click.option("--names", "names_path", required=True, type=click.Path(exists=True, dir_okay=False),
              help="One name per line (.txt), or a .csv with a header row.")
@click.option("--column", default=None, help="CSV column holding the names (default: the first).")
@click.option("--max-width-mm", type=float, default=None, help="Widest a name may sew.")
@click.option("--max-height-mm", type=float, default=None, help="Tallest a name may sew.")
@click.option("--out-dir", required=True, type=click.Path(file_okay=False),
              help="Where the files go: NNN-<name>.<format>.")
@click.option("--formats", default="dst", show_default=True,
              help="Comma list of machine formats (any the engine writes) and/or svg.")
@click.option("--align", type=click.Choice(["left", "center", "right", "block", "letterspacing"]),
              default="center", show_default=True, help="Line alignment (multi-word names).")
@click.option("--trim", type=click.Choice(["off", "line", "word", "glyph"]), default="off",
              show_default=True, help="Trim after every line, word or letter.")
@click.option("--suggest", type=click.IntRange(0, 10), default=3, show_default=True,
              help="For each name that doesn't fit: this many shipped fonts that would, in "
                   "their own scale range (the first one measured by the engine); 0 = off.")
@click.option("--template", "template_path", default=None,
              type=click.Path(exists=True, dir_okay=False),
              help="A px-unit design SVG (a cap logo) each name is sewn into: centred under "
                   "the art, or along the design's own path labeled 'batch lettering'.")
@click.option("--gap-mm", type=float, default=4.0, show_default=True,
              help="With --template: art bottom to name top.")
@click.option("--height-by", type=click.Choice(["extent", "cap"]), default="extent",
              show_default=True,
              help="What --max-height-mm limits: each name's full sewn height (extent), or the "
                   "font's capital height (cap), so descenders don't shrink one name of a set.")
@click.pass_context
def font_batch(ctx, font_ref, brand_name, names_path, column, max_width_mm, max_height_mm,
               out_dir, formats, align, trim, suggest, template_path, gap_mm, height_by):
    """One file per name from a list, each fitted to a size box (P6-1).

    Ink/Stitch's own Batch Lettering renders the names
    (lib/extensions/batch_lettering.py); it takes one scale for the whole
    batch, so each name is first measured, then rendered at the largest
    whole-percent scale whose sewn size fits the box, inside the font's
    min/max scale. A name that fits only below the font's minimum is sewn at
    the minimum and reported (`fits: false`).

    With --template every file is the whole design plus the name (P6-8): the
    engine renders each name into the template along its 'batch lettering'
    path (added under the art when the design has none). Names are fitted
    alone first, so the box is the name's, not the design's.
    """
    from cli_anything_inkstitch.binary import require
    from cli_anything_inkstitch.embroidery import batch as bl
    from cli_anything_inkstitch.embroidery.lettering import list_fonts, resolve_font

    if brand_name:
        from cli_anything_inkstitch.commands.brand import _load as _load_brand
        prof = _load_brand(brand_name)
        font_ref = font_ref or prof["fonts"].get("primary")
        if max_width_mm is None and max_height_mm is None:
            max_width_mm = prof["box"].get("max_width_mm")
            max_height_mm = prof["box"].get("max_height_mm")
    if not font_ref:
        raise UserError("give --font (or a --brand with a primary font)")
    if max_width_mm is None and max_height_mm is None:
        raise UserError("give --max-width-mm and/or --max-height-mm")
    if any(v is not None and v <= 0 for v in (max_width_mm, max_height_mm)):
        raise UserError("--max-width-mm / --max-height-mm must be > 0")
    binary = require(ctx.obj.get("binary_override"))
    try:
        fdir = resolve_font(font_ref, binary)
    except FileNotFoundError:
        match = [f for f in list_fonts(binary) if f["name"] == font_ref and f["source"] == "shipped"]
        if not match:
            raise UserError(f"unknown font {font_ref!r} (see `font fonts`)") from None
        fdir = resolve_font(match[0]["font"], binary)
    meta = bl.font_meta(fdir)
    try:
        names = bl.read_names(names_path, column)
    except ValueError as exc:
        raise UserError(str(exc)) from exc
    if not names:
        raise UserError(f"no names in {names_path}")
    fmts = [f.strip().lower().lstrip(".") for f in formats.split(",") if f.strip()]
    if not fmts:
        raise UserError("--formats is empty")
    template = placement = None
    if template_path:
        if gap_mm < 0:
            raise UserError("--gap-mm must be >= 0")
        try:
            template, placement = bl.place_on_template(
                Path(template_path).read_text(encoding="utf-8"),
                max_w=max_width_mm, max_h=max_height_mm, gap_mm=gap_mm)
        except ValueError as exc:
            raise UserError(str(exc)) from exc
    from cli_anything_inkstitch.embroidery import font_fit as ff
    fonts = ff.catalog(binary)
    like = ff.load_meta(fdir)
    try:
        rows = bl.batch(binary, names, meta, max_w=max_width_mm, max_h=max_height_mm,
                        formats=fmts, align=align, trim=trim, template=template,
                        line_mm=placement["line_mm"] if placement else None,
                        height_by=height_by)
    except ValueError as exc:
        raise UserError(str(exc)) from exc
    for row in rows:
        miss = ff.missing_glyphs(like, row["name"]) if like else []
        if miss:
            row["missing_glyphs"] = miss
            row["fits"] = False
            row["warning"] = ((row.get("warning", "") + "; ") if row.get("warning") else "") + (
                f"the font has no {''.join(miss)!r}: the engine sews its default glyph in its place")
    # P6-2: for names that don't fit, suggest fonts that reach the box inside their own range,
    # and measure the best one for real (an estimate only ranks them).
    if suggest and like is not None:
        verify: dict[str, list[int]] = {}
        for i, row in enumerate(rows):
            if row["fits"]:
                continue
            sug = ff.suggest(fonts, row["name"], max_width_mm, max_height_mm, like=like, count=suggest)
            row["suggestions"] = sug
            if sug:
                verify.setdefault(sug[0]["font"], []).append(i)
        for fid, idx in verify.items():
            smeta = bl.font_meta(resolve_font(fid, binary))
            got = bl.batch(binary, [rows[i]["name"] for i in idx], smeta, max_w=max_width_mm,
                           max_h=max_height_mm, formats=["dst"], align=align, trim=trim,
                           height_by=height_by)
            for i, g in zip(idx, got):
                rows[i]["suggestions"][0]["verified"] = {
                    k: g[k] for k in ("scale_pct", "width_mm", "height_mm", "stitches", "fits")}
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    files_out, warnings = [], []
    for n, row in enumerate(rows, start=1):
        written = []
        for ext, data in sorted(row.pop("files").items()):
            path = out / f"{n:03d}-{bl.slug(row['name'])}.{ext}"
            path.write_bytes(data)
            written.append(str(path))
        row["files"] = written
        files_out.append(row)
        if row.get("warning"):
            warnings.append(f"{row['name']}: {row['warning']}")
    payload = {"font": meta["name"], "font_dir": meta["dir"],
               "scale_range_pct": [bl.clamp_pct(0, meta), bl.clamp_pct(10 ** 6, meta)],
               "max_width_mm": max_width_mm, "max_height_mm": max_height_mm,
               "names": files_out, "all_fit": all(r["fits"] for r in files_out),
               "warnings": warnings, "height_by": height_by}
    if template_path:
        payload["template"] = {"path": template_path, **placement}

    lines = []
    for r in files_out:
        lines.append(f"{r['name']}: {r['scale_pct']} %, {r['width_mm']:.1f} x {r['height_mm']:.1f}"
                     f" mm, {r['stitches']} st{'' if r['fits'] else '  (DOES NOT FIT)'}"
                     + (f" (capitals {r['cap_height_mm']:.1f} mm)" if "cap_height_mm" in r else "")
                     + (f"; with the design {r['design_width_mm']:.1f} x "
                        f"{r['design_height_mm']:.1f} mm, {r['design_stitches']} st"
                        if "design_stitches" in r else ""))
        if r.get("suggestions"):
            s = r["suggestions"][0]
            v = s.get("verified") or {}
            lines.append(f"  try {s['font']} ({s['name']}): about {s['est_scale_pct']} %"
                         + (f", measured {v['width_mm']:.1f} x {v['height_mm']:.1f} mm"
                            f"{'' if v.get('fits') else ' (still over)'}" if v else ""))
    emit(ctx, payload, human="\n".join(lines + [f"warning: {w}" for w in warnings]))


@font.command("suggest")
@click.option("--text", required=True, help="The text (one line).")
@click.option("--max-width-mm", type=float, default=None)
@click.option("--max-height-mm", type=float, default=None)
@click.option("--like", "like_ref", default=None,
              help="A shipped font whose style the suggestions should match (and whose own "
                   "range is checked first).")
@click.option("--count", type=click.IntRange(1, 50), default=5, show_default=True)
@click.pass_context
def font_suggest(ctx, text, max_width_mm, max_height_mm, like_ref, count):
    """Shipped fonts that sew TEXT inside a box within their scale range (P6-2).

    Estimated from font.json (advances, kerning, letter case, size); see
    embroidery/font_fit.py. `font batch` measures the best suggestion with the
    engine; this command is the quick look.
    """
    from cli_anything_inkstitch.binary import require
    from cli_anything_inkstitch.embroidery import font_fit as ff
    from cli_anything_inkstitch.embroidery.lettering import resolve_font

    if max_width_mm is None and max_height_mm is None:
        raise UserError("give --max-width-mm and/or --max-height-mm")
    binary = require(ctx.obj.get("binary_override"))
    fonts = ff.catalog(binary)
    like = None
    payload = {"text": text, "max_width_mm": max_width_mm, "max_height_mm": max_height_mm}
    if like_ref:
        try:
            like = ff.load_meta(resolve_font(like_ref, binary))
        except FileNotFoundError:
            like = next((m for m in fonts if m.get("name") == like_ref), None)
        if like is None:
            raise UserError(f"unknown font {like_ref!r}")
        c = ff.check(like, text, max_width_mm, max_height_mm)
        w, h = ff.estimate_mm(like, text, c["scale"])
        payload["like"] = {"font": like["_id"], "name": like.get("name"),
                           "range_pct": [round(float(like["min_scale"]) * 100),
                                         round(float(like["max_scale"]) * 100)],
                           **c, "est_width_mm": round(w, 1), "est_height_mm": round(h, 1)}
    payload["suggestions"] = ff.suggest(fonts, text, max_width_mm, max_height_mm, like=like,
                                        count=count)
    lines = []
    if like is not None:
        lk = payload["like"]
        lines.append(f"{lk['font']}: needs {lk['needed_scale'] * 100:.0f} %, range "
                     f"{lk['range_pct'][0]}-{lk['range_pct'][1]} % ({lk['limited_by']})"
                     + (f"; missing {''.join(lk['missing'])}" if lk["missing"] else ""))
    lines += [f"{s['font']} ({s['name']}): about {s['est_scale_pct']} %, "
              f"{s['est_width_mm']} x {s['est_height_mm']} mm" for s in payload["suggestions"]]
    emit(ctx, payload, human="\n".join(lines) or "no font fits")


@font.command("compose")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--font", "font_ref", required=True,
              help="Shipped font name (see `font fonts`) or a font directory.")
@click.option("--text", required=True, help="Text to place; \\n = new line.")
@click.option("--height-mm", type=float, default=None,
              help="Target letter height; scales geometry only — satin "
                   "params stay physical mm, which is why fonts carry "
                   "min/max scale limits (violations become warnings).")
@click.option("--at-mm", default=None,
              help="Baseline start 'x,y' in mm (default 10,10).")
@click.option("--tracking-em", type=float, default=0.0, show_default=True,
              help="Extra space between letters, in ems, on top of the font's own spacing.")
@click.option("--trim", "trim", type=click.Choice(["none", "glyph", "word", "line"]), default=None,
              help="Trim after every letter, word or line (default: the font's own 'trim' key, else none).")
@click.option("--color", default=None,
              help="Thread colour for all of the text, #rrggbb (default: the font's own; a font "
                   "that stores none sews black).")
@click.pass_context
def font_compose(ctx, project_path, font_ref, text, height_mm, at_mm,
                 tracking_em, trim, color):
    """Compose text from a pre-digitized Ink/Stitch font into the design.

    Glyphs are finished satin/stroke elements — this is layout, not
    digitization. Ink/Stitch itself lays out the text; without it, a font
    folder is laid out here from the same font.json metrics.
    Elements land in one labeled group, fully editable in the artifact
    editor like anything else.
    """
    from cli_anything_inkstitch.binary import discover
    from cli_anything_inkstitch.commands._helpers import open_project
    from cli_anything_inkstitch.embroidery.lettering import (
        PX_PER_MM,
        compose,
        load_font,
        load_meta,
        paint_glyphs,
        resolve_font,
    )
    from cli_anything_inkstitch.embroidery.lettering_engine import (
        compose_engine,
        insert_placement,
        is_shipped,
    )
    from cli_anything_inkstitch.svg.units import document_scale
    from cli_anything_inkstitch.history import (
        document_replace,
        make_entry,
        push,
    )
    if color is not None:
        from cli_anything_inkstitch.embroidery.simplify import norm_hex
        given, color = color, norm_hex(color)
        if color is None:
            raise UserError(f"--color must be #rrggbb, not {given!r}")
    binary = discover(ctx.obj.get("binary_override"))
    try:
        fdir = resolve_font(font_ref, binary)
    except FileNotFoundError as exc:
        raise UserError(str(exc)) from exc
    meta = load_meta(fdir)
    text = text.replace("\\n", "\n")
    if at_mm:
        try:
            ax, ay = (float(v) for v in at_mm.split(","))
        except ValueError as exc:
            raise UserError("--at-mm must be 'x,y' in mm") from exc
    else:
        ax = ay = 10.0
    where = {"height_mm": height_mm, "at_px": (ax * PX_PER_MM, ay * PX_PER_MM),
             "tracking_em": tracking_em, "trim": trim}
    routed = is_shipped(fdir, binary)
    if routed:
        placement = compose_engine(binary, fdir, text, **where)
    else:
        fobj = load_font(fdir)
        if not fobj.glyphs:
            raise UserError(f"{fdir} has no glyph layers")
        failed = None
        if binary:
            try:
                placement = compose_engine(binary, fdir, text, **where)
                routed = True
            except BinaryError as exc:
                failed = str(exc)
        if not routed:
            placement = compose(fobj, text, **where)
            if failed:
                placement.warnings.append(
                    "Ink/Stitch could not set this font, so it was laid out one letter at a time "
                    f"(no ligatures, trims or clips of the font's own): {failed[:300]}")
    if not placement.elements:
        raise UserError("nothing to place — no glyph in this font matched")
    if color:
        paint_glyphs(placement.elements, color)
    with open_project(ctx, project_path, mutate=True) as (proj, tree):
        root = tree.getroot()
        before_xml = etree.tostring(root).decode("utf-8")
        # a second compose on a reused SVG stacks another lettering group on the first (Thready 2026-11-17:
        # two MCKENZIEs = 4018 st). Warn so it isn't sewn twice; compose into a fresh SVG or delete the old group.
        existing = [g.get("id") for g in root.iter(f"{{{SVG_NS}}}g")
                    if (g.get("id") or "").startswith("lettering_")]
        if existing:
            placement.warnings.append(
                f"this SVG already has {len(existing)} composed lettering group(s) ({', '.join(existing)}); "
                "this adds another on top — compose into a fresh SVG or remove the old group to avoid stacking")
        group = etree.SubElement(root, f"{{{SVG_NS}}}g")
        gid = "lettering_" + secrets.token_hex(3)
        group.set("id", gid)
        # compose places geometry in px (1 user unit = 1 px). If the document declares a different user
        # unit (viewBox 0 0 150 60 at width 150mm => 1 uu = 1 mm), those px coordinates would render about
        # 3.78x too big (Thready 2026-11-17). Compensate at the group so the lettering is the right
        # PHYSICAL size whatever the document's unit.
        _scale = document_scale(root)
        if _scale is not None and (abs(_scale[0] - 1.0) > 1e-3 or abs(_scale[1] - 1.0) > 1e-3):
            _sx, _sy = _scale
            group.set("transform", "scale(%.8g,%.8g)" % (1.0 / _sx, 1.0 / _sy))
        group.set(f"{{{INKSCAPE_NS}}}label",
                  f"lettering: {text[:24]}" + ("…" if len(text) > 24 else ""))
        ids = insert_placement(tree, group, placement)
        push(proj.history, make_entry(
            command=f"font compose --font {font_ref} --text {text[:32]!r}",
            patch=document_replace(
                before_xml, etree.tostring(root).decode("utf-8"))))
        payload = {"group": gid, "elements": len(ids),
                   "font": meta.get("name") or fdir.name,
                   "width_mm": round(placement.width_px / PX_PER_MM, 2),
                   "warnings": placement.warnings}
        if meta.get("auto_satin") and not routed:   # the engine routes as it sets the text
            payload["note"] = ("this font expects routing: run "
                               f"`tools auto-satin --ids {','.join(ids[:1])},…`"
                               " over the group's elements for engine-order "
                               "stitching")
        emit(ctx, payload)


@font.command("init")
@click.option("--name", required=True, help="Human-readable font name.")
@click.option("--dir", "font_dir", required=True, type=click.Path(),
              help="Directory to create the font in (will be created).")
@click.option("--units-per-em", "units_per_em", type=float, default=400.0, show_default=True,
              help="Coordinate scale (design units per em).")
@click.option("--size", "size_mm", type=float, default=60.0, show_default=True,
              help="Approximate cap-height in millimetres.")
@click.option("--baseline-y", "baseline_y", type=float, default=None,
              help="SVG Y coordinate of the baseline (default: 0.85 × units-per-em).")
@click.option("--ascender-height", "ascender_height", type=float, default=None,
              help="Units above baseline for ascender (default: 0.95 × upe).")
@click.option("--descender-depth", "descender_depth", type=float, default=None,
              help="Units below baseline for descender (default: 0.2 × upe).")
@click.option("--caps-height", "caps_height", type=float, default=None,
              help="Units above baseline for cap-height (default: 0.85 × upe).")
@click.option("--xheight", "xheight", type=float, default=None,
              help="Units above baseline for x-height (default: 0.55 × upe).")
@click.pass_context
def font_init(ctx, name, font_dir, units_per_em, size_mm, baseline_y,
              ascender_height, descender_depth, caps_height, xheight):
    """Create a new empty Inkstitch font in FONT_DIR."""
    fdir = Path(font_dir)
    fdir.mkdir(parents=True, exist_ok=True)

    upe = units_per_em
    bl_y = baseline_y if baseline_y is not None else round(upe * 0.80)
    asc_h = ascender_height if ascender_height is not None else round(upe * 0.80)
    desc_d = descender_depth if descender_depth is not None else round(upe * 0.20)
    cap_h = caps_height if caps_height is not None else round(upe * 0.72)
    xh = xheight if xheight is not None else round(upe * 0.52)

    # SVG Y positions (Y increases downward)
    asc_svg_y = bl_y - asc_h
    desc_svg_y = bl_y + desc_d
    caps_svg_y = bl_y - cap_h
    xh_svg_y = bl_y - xh

    doc_height = desc_svg_y + max(50.0, upe * 0.1)

    tree = _build_font_svg(
        baseline_y=bl_y,
        ascender_y=asc_svg_y,
        descender_y=desc_svg_y,
        caps_y=caps_svg_y,
        xheight_y=xh_svg_y,
        doc_height=doc_height,
    )
    _save_font_svg(tree, fdir)

    leading = upe + desc_d + max(20.0, upe * 0.05)
    data = _default_font_json(name, upe, size_mm, leading)
    _save_font_json(fdir, data)

    emit(ctx, {
        "created": str(fdir),
        "units_per_em": upe,
        "baseline_y": bl_y,
        "ascender_y": asc_svg_y,
        "descender_y": desc_svg_y,
        "caps_y": caps_svg_y,
        "xheight_y": xh_svg_y,
    })


@font.command("add-glyph")
@click.option("--font-dir", "font_dir", required=True, type=click.Path(),
              help="Font directory (must contain ltr.svg — or legacy →.svg — and font.json).")
@click.option("--source-svg", "source_svg", required=True, type=click.Path(),
              help="SVG file containing the glyph artwork.")
@click.option("--char", "chars_csv", default=None,
              help="Character(s) to add, comma-separated. If omitted, auto-discovers by inkscape:label.")
@click.option("--source-id", "source_id", default=None,
              help="Element ID in source SVG. Required when --char specifies exactly one character.")
@click.option("--baseline-y", "baseline_y", type=float, default=None,
              help="Baseline SVG Y in the source file. Auto-detected from guide if omitted.")
@click.option("--advance", "advance", type=float, default=None,
              help="Horizontal advance (units). Defaults to glyph x-width.")
@click.option("--advance-padding", "advance_padding", type=float, default=0.0,
              help="Extra units added to auto-computed advance.")
@click.pass_context
def add_glyph(ctx, font_dir, source_svg, chars_csv, source_id, baseline_y, advance, advance_padding):
    """Add one or more glyphs from a source SVG into the font.

    Without --char, looks for elements whose inkscape:label is a single
    Unicode character and imports all of them.

    With --char and --source-id, imports a specific element as that character.
    """
    fdir = Path(font_dir)
    src_tree = _load_source_svg(source_svg)
    font_tree = _load_font_svg(fdir)
    font_data = _load_font_json(fdir)

    # Resolve source baseline
    src_baseline = baseline_y
    if src_baseline is None:
        src_baseline = _find_source_baseline_y(src_tree)
    if src_baseline is None:
        raise UserError(
            "Could not auto-detect baseline from source SVG. "
            "Add a guide labelled 'baseline' in Inkscape, or pass --baseline-y."
        )

    font_baseline = _get_font_baseline_y(font_tree)

    # Build list of (char, source_elem) to process
    pairs: list[tuple[str, object]] = []
    if chars_csv is not None:
        chars = [c.strip() for c in chars_csv.split(",") if c.strip()]
        if len(chars) == 1 and source_id is not None:
            elem = _find_elem_by_id(src_tree, source_id)
            if elem is None:
                raise UserError(f"no element with id={source_id!r} in {source_svg}")
            pairs = [(chars[0], elem)]
        elif source_id is not None:
            raise UserError("--source-id can only be used with exactly one --char value")
        else:
            # Chars provided but no source-id: look up by inkscape:label
            for char in chars:
                found = None
                for elem in src_tree.getroot().iter():
                    if not isinstance(elem.tag, str):
                        continue
                    if elem.get(f"{{{INKSCAPE_NS}}}label", "") == char:
                        found = elem
                        break
                if found is None:
                    raise UserError(f"no element with inkscape:label={char!r} in {source_svg}")
                pairs.append((char, found))
    else:
        # Auto-discover by inkscape:label
        pairs = _find_elems_by_label(src_tree)
        if not pairs:
            raise UserError(
                "No elements with single-character inkscape:label found. "
                "Label each glyph with its character in Inkscape, or use --char + --source-id."
            )

    font_root = font_tree.getroot()
    dy = font_baseline - src_baseline
    added = []

    for char, src_elem in pairs:
        layer_label = f"GlyphLayer-{char}"

        # Remove existing glyph layer for this char if present
        existing = font_root.xpath(
            ".//svg:g[@inkscape:label=$label]",
            namespaces={"svg": SVG_NS, "inkscape": INKSCAPE_NS},
            label=layer_label,
        )
        for old in existing:
            parent = old.getparent()
            if parent is not None:
                parent.remove(old)

        # Compute advance width
        if advance is not None:
            adv = advance
        else:
            min_x, max_x = _elem_x_range(src_elem)
            adv = round(max_x - min_x + advance_padding, 1)

        # Build GlyphLayer group
        layer = etree.SubElement(font_root, f"{{{SVG_NS}}}g")
        layer.set(f"{{{INKSCAPE_NS}}}groupmode", "layer")
        layer.set(f"{{{INKSCAPE_NS}}}label", layer_label)
        layer.set("style", "display:none")
        layer.set("id", f"g_{secrets.token_hex(4)}")
        if dy != 0.0:
            layer.set("transform", f"translate(0,{dy:.4f})")

        # Deep-copy source element's contents into the layer
        src_local = etree.QName(src_elem.tag).localname
        if src_local in ("g", "svg"):
            # Copy children of the group/svg
            for child in src_elem:
                layer.append(copy.deepcopy(child))
        else:
            # Single path or other element — copy it directly
            layer.append(copy.deepcopy(src_elem))

        # Update font.json
        font_data["horiz_adv_x"][char] = adv
        if char not in font_data.get("glyphs", []):
            font_data.setdefault("glyphs", []).append(char)

        added.append({"char": char, "advance": adv, "dy": round(dy, 4)})

    _save_font_svg(font_tree, fdir)
    _save_font_json(fdir, font_data)
    emit(ctx, {"added": added, "font_dir": str(fdir)})


@font.command("set-advance")
@click.option("--font-dir", "font_dir", required=True, type=click.Path())
@click.option("--char", "char", required=True, help="Character to update.")
@click.option("--value", "value", required=True, type=float, help="New advance width.")
@click.pass_context
def set_advance(ctx, font_dir, char, value):
    """Set the horizontal advance width for a character."""
    fdir = Path(font_dir)
    data = _load_font_json(fdir)
    data.setdefault("horiz_adv_x", {})[char] = value
    _save_font_json(fdir, data)
    emit(ctx, {"char": char, "advance": value})


@font.command("info")
@click.option("--font-dir", "font_dir", required=True, type=click.Path())
@click.pass_context
def font_info(ctx, font_dir):
    """Show font metadata and glyph count."""
    fdir = Path(font_dir)
    data = _load_font_json(fdir)
    glyph_count = len(data.get("glyphs", []))
    advance_count = len(data.get("horiz_adv_x", {}))
    emit(ctx, {
        "name": data.get("name"),
        "units_per_em": data.get("units_per_em"),
        "size_mm": data.get("size"),
        "leading": data.get("leading"),
        "glyph_count": glyph_count,
        "advance_count": advance_count,
        "glyphs": sorted(data.get("glyphs", [])),
    })


@font.command("remove-glyph")
@click.option("--font-dir", "font_dir", required=True, type=click.Path())
@click.option("--char", "char", required=True, help="Character to remove.")
@click.pass_context
def remove_glyph(ctx, font_dir, char):
    """Remove a glyph from the font."""
    fdir = Path(font_dir)
    font_tree = _load_font_svg(fdir)
    font_data = _load_font_json(fdir)
    font_root = font_tree.getroot()

    layer_label = f"GlyphLayer-{char}"
    removed_layers = 0
    existing = font_root.xpath(
        ".//svg:g[@inkscape:label=$label]",
        namespaces={"svg": SVG_NS, "inkscape": INKSCAPE_NS},
        label=layer_label,
    )
    for old in existing:
        parent = old.getparent()
        if parent is not None:
            parent.remove(old)
            removed_layers += 1

    font_data.get("horiz_adv_x", {}).pop(char, None)
    glyphs = font_data.get("glyphs", [])
    if char in glyphs:
        glyphs.remove(char)

    _save_font_svg(font_tree, fdir)
    _save_font_json(fdir, font_data)
    emit(ctx, {"removed": char, "layers_removed": removed_layers})


# ---------------------------------------------------------------------------
# Preview PNG generation (Pillow)
# ---------------------------------------------------------------------------

def _new_canvas(W: int, H: int, color=(255, 255, 255)):
    """White RGB canvas + draw handle. PIL clips out-of-bounds drawing safely."""
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (W, H), color)
    return img, ImageDraw.Draw(img)


def _glyph_advance(horiz_adv: dict, char: str, default_adv, glyph_xs) -> float:
    """The engine's advance for one glyph (`lib/lettering/font.py`
    `_render_glyph`): the glyph's own horiz_adv_x, else horiz_adv_x_default,
    else -- a font.json that leaves the default null, like the shipped
    small_font -- the glyph's width + min_x, i.e. its right edge. (P9-3d: a
    null default crashed render-test and adjust-advances.)"""
    if horiz_adv.get(char) is not None:
        return float(horiz_adv[char])
    if default_adv is not None:
        return float(default_adv)
    return float(max(glyph_xs)) if glyph_xs else 0.0


def _space_advance(font_data: dict) -> float:
    # lib/lettering/font.py: word_spacing = font_metadata('horiz_adv_x_space', 20)
    v = font_data.get("horiz_adv_x_space")
    return float(v) if v is not None else 20.0


def _path_polylines(d: str) -> list[list[tuple[float, float]]]:
    """Each subpath of `d` as a polyline: relative commands, curves and arcs
    (artifact/gate.py flatten_path). The old reader paired up every number in
    `d`, which only fit our own absolute `M x,y L ...` glyphs; the shipped
    fonts' relative curves came out as scribbles (P9-3d, small_font)."""
    from cli_anything_inkstitch.svg.path import flatten_path
    from cli_anything_inkstitch.svg.path import split_subpaths
    out = []
    for chunk in split_subpaths(d):   # re-anchors relative ``m`` subpaths
        pts = flatten_path(chunk)
        if len(pts) > 1:
            out.append(pts)
    return out


def _generate_preview_png(
    font_dir: Path,
    font_data: dict,
    font_tree: etree._ElementTree,
    override_chars: str | None = None,
) -> None:
    """Write preview.png (300×20 px) for Inkstitch lettering dialog.

    Renders the font name in the typeface.  Falls back to first available
    uppercase letters if the name characters aren't available.
    """
    W, H = 300, 20
    margin_y, margin_x = 2, 2

    glyphs_available = set(font_data.get("glyphs", []))

    if override_chars is not None:
        sample = list(override_chars)
    else:
        # Spell out the font name using available glyphs
        font_name = font_data.get("name", "")
        sample = []
        for c in font_name:
            if c == ' ':
                continue
            if c in glyphs_available:
                sample.append(c)
            elif c.upper() in glyphs_available:
                sample.append(c.upper())
            elif c.lower() in glyphs_available:
                sample.append(c.lower())
        # Fallback: first available uppercase letters
        if not sample:
            sample = [c for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if c in glyphs_available][:7]
        if not sample:
            sample = sorted(glyphs_available)[:7]

    img, draw = _new_canvas(W, H)

    if not sample:
        img.save(font_dir / "preview.png")
        return

    font_root = font_tree.getroot()
    horiz_adv = font_data.get("horiz_adv_x", {})
    default_adv = font_data.get("horiz_adv_x_default")

    # Collect line segments laid out side by side with advance-width spacing
    segments: list[tuple[float, float, float, float]] = []
    x_cursor = 0.0

    for char in sample:
        layer_label = f"GlyphLayer-{char}"
        layers = font_root.xpath(
            ".//svg:g[@inkscape:label=$label]",
            namespaces={"svg": SVG_NS, "inkscape": INKSCAPE_NS},
            label=layer_label,
        )
        if not layers:
            continue
        layer = layers[0]
        tdx, tdy = 0.0, 0.0
        m = re.match(r'translate\(\s*([^,]+)\s*,\s*([^)]+)\s*\)', layer.get("transform", ""))
        if m:
            tdx, tdy = float(m.group(1)), float(m.group(2))

        char_segs: list[tuple[float, float, float, float]] = []
        for path_el in layer.iter(f"{{{SVG_NS}}}path"):
            for pts in _path_polylines(path_el.get("d", "")):
                for i in range(len(pts) - 1):
                    char_segs.append((
                        pts[i][0] + tdx, pts[i][1] + tdy,
                        pts[i + 1][0] + tdx, pts[i + 1][1] + tdy,
                    ))

        if not char_segs:
            continue

        char_xs = [s[0] for s in char_segs] + [s[2] for s in char_segs]
        char_min_x = min(char_xs)
        ox = x_cursor - char_min_x
        for x0, y0, x1, y1 in char_segs:
            segments.append((x0 + ox, y0, x1 + ox, y1))

        # glyphs here are drawn from their own left edge, so the null-default
        # advance is the width
        x_cursor += _glyph_advance(horiz_adv, char, default_adv,
                                   [x - char_min_x for x in char_xs])

    if not segments:
        img.save(font_dir / "preview.png")
        return

    all_xs = [s[0] for s in segments] + [s[2] for s in segments]
    all_ys = [s[1] for s in segments] + [s[3] for s in segments]
    min_x, max_x = min(all_xs), max(all_xs)
    min_y, max_y = min(all_ys), max(all_ys)
    span_x = max_x - min_x or 1.0
    span_y = max_y - min_y or 1.0
    scale = min((W - 2 * margin_x) / span_x, (H - 2 * margin_y) / span_y)

    dark = (40, 40, 100)
    for x0, y0, x1, y1 in segments:
        px0 = int((x0 - min_x) * scale) + margin_x
        py0 = int((y0 - min_y) * scale) + margin_y
        px1 = int((x1 - min_x) * scale) + margin_x
        py1 = int((y1 - min_y) * scale) + margin_y
        draw.line([(px0, py0), (px1, py1)], fill=dark)

    img.save(font_dir / "preview.png")


@font.command("set-baseline")
@click.option("--font-dir", "font_dir", required=True, type=click.Path(exists=True),
              help="Font directory (must contain ltr.svg — or legacy →.svg — and font.json).")
@click.option("--char", "char", required=True,
              help="The glyph to adjust (single character, e.g. 'g').")
@click.option("--shift-mm", "shift_mm", required=True, type=float,
              help="How far to move the glyph in mm.  Positive values move the glyph "
                   "upward (reducing its baseline-to-bottom gap); negative values move "
                   "it downward.  Fractions are fine, e.g. --shift-mm -0.5.")
@click.pass_context
def font_set_baseline(ctx, font_dir, char, shift_mm):
    """Shift a single glyph up or down to correct its baseline alignment.

    Use this after 'font import' to fine-tune individual letters whose
    baselines are slightly off.  The shift is applied to the glyph's SVG
    transform and recorded in font.json under 'baseline_overrides' so the
    cumulative correction survives multiple 'set-baseline' calls.

    Positive --shift-mm values move the glyph upward (letter appears to rise);
    negative values move it downward.

    Example — move 'g' down by 1.5 mm:

        font set-baseline --font-dir ./MyFont --char g --shift-mm -1.5
    """
    import re as _re

    fdir = Path(font_dir)
    ch = char[0] if char else ""
    if not ch:
        raise UserError("--char must be a non-empty single character")

    font_data = _load_font_json(fdir)
    font_tree = _load_font_svg(fdir)
    font_root = font_tree.getroot()

    # Convert mm → SVG px (positive shift_mm = move up = negative SVG delta)
    shift_px = -(shift_mm / _SVG_MM_PER_PX)

    # Locate the glyph layer
    layer_label = f"GlyphLayer-{ch}"
    target_layer = None
    for el in font_root.iter(f"{{{SVG_NS}}}g"):
        if el.get(f"{{{INKSCAPE_NS}}}label") == layer_label:
            target_layer = el
            break

    if target_layer is None:
        raise UserError(
            f"Glyph layer '{layer_label}' not found in the font SVG.  "
            f"Available glyphs: {font_data.get('glyphs', [])}"
        )

    # Parse current transform (may be absent or not a translate)
    _TRANSLATE_RE = _re.compile(
        r'translate\(\s*([+-]?\d+(?:\.\d+)?)\s*,\s*([+-]?\d+(?:\.\d+)?)\s*\)'
    )
    current_transform = target_layer.get("transform", "")
    m = _TRANSLATE_RE.search(current_transform)
    if m:
        cur_tx = float(m.group(1))
        cur_ty = float(m.group(2))
        new_ty = cur_ty + shift_px
        new_transform = _TRANSLATE_RE.sub(
            f"translate({cur_tx:.4f},{new_ty:.4f})", current_transform
        )
    else:
        # No translate present — add one (leave any existing transform intact)
        new_ty = shift_px
        if current_transform.strip():
            new_transform = f"translate(0.0000,{new_ty:.4f}) {current_transform}"
        else:
            new_transform = f"translate(0.0000,{new_ty:.4f})"

    target_layer.set("transform", new_transform)

    # Persist to SVG
    _save_font_svg(font_tree, fdir)

    # Record the cumulative override in font.json so external tools know
    overrides = font_data.setdefault("baseline_overrides", {})
    prev_px = float(overrides.get(ch, 0.0))
    overrides[ch] = round(prev_px + shift_px, 4)
    _save_font_json(fdir, font_data)

    emit(ctx, {
        "char": ch,
        "shift_mm": shift_mm,
        "shift_px": round(-shift_px, 4),  # positive = moved up, matches UX expectation
        "cumulative_override_px": round(overrides[ch], 4),
        "new_transform": new_transform,
    })


@font.command("preview")
@click.option("--font-dir", "font_dir", required=True, type=click.Path(),
              help="Font directory (must contain ltr.svg — or legacy →.svg — and font.json).")
@click.option("--chars", "chars", default=None,
              help="Characters to include in preview (default: first 7 uppercase letters).")
@click.pass_context
def font_preview(ctx, font_dir, chars):
    """Regenerate preview.png for an existing font."""
    fdir = Path(font_dir)
    font_data = _load_font_json(fdir)
    font_tree = _load_font_svg(fdir)
    _generate_preview_png(fdir, font_data, font_tree, override_chars=chars or None)
    emit(ctx, {"preview_png": str(fdir / "preview.png")})


@font.command("render-test")
@click.option("--font-dir", "font_dir", required=True, type=click.Path())
@click.option("--phrase", "phrase", required=True,
              help="Text to render (spaces become gaps).")
@click.option("--output", "output", default=None, type=click.Path(),
              help="Output PNG path (default: <font-dir>/render_test.png).")
@click.option("--width", "img_width", type=int, default=1400, show_default=True)
@click.option("--height", "img_height", type=int, default=160, show_default=True)
@click.option("--guides/--no-guides", "show_guides", default=True, show_default=True,
              help="Draw vertical lines at each letter's advance boundary.")
@click.option("--baseline/--no-baseline", "show_baseline", default=True, show_default=True,
              help="Draw a red horizontal line at the baseline.")
@click.option("--xheight/--no-xheight", "show_xheight", default=True, show_default=True,
              help="Draw a green horizontal line at the x-height.")
@click.pass_context
def font_render_test(ctx, font_dir, phrase, output, img_width, img_height, show_guides,
                     show_baseline, show_xheight):
    """Render a phrase to a large PNG for visual advance-width inspection.

    Each letter's advance boundary is drawn as a faint vertical line so you
    can immediately see which letters have too much or too little space.
    """
    fdir = Path(font_dir)
    font_data = _load_font_json(fdir)
    font_tree = _load_font_svg(fdir)
    dest = Path(output) if output else fdir / "render_test.png"

    W, H = img_width, img_height
    margin_x, margin_y = 8, 8

    font_root = font_tree.getroot()
    horiz_adv = font_data.get("horiz_adv_x", {})
    default_adv = font_data.get("horiz_adv_x_default")
    space_adv = _space_advance(font_data)

    # Collect all stroke segments with x_cursor tracking
    segments: list[tuple[float, float, float, float]] = []
    advance_xs: list[float] = []   # advance boundary x positions (pre-scale)
    x_cursor = 0.0

    for char in phrase:
        if char == " ":
            x_cursor += float(space_adv)
            advance_xs.append(x_cursor)
            continue

        layer_label = f"GlyphLayer-{char}"
        layers = font_root.xpath(
            ".//svg:g[@inkscape:label=$label]",
            namespaces={"svg": SVG_NS, "inkscape": INKSCAPE_NS},
            label=layer_label,
        )
        if not layers:
            x_cursor += _glyph_advance(horiz_adv, char, default_adv, [])
            advance_xs.append(x_cursor)
            continue

        layer = layers[0]
        tdx, tdy = 0.0, 0.0
        m = re.match(r'translate\(\s*([^,]+)\s*,\s*([^)]+)\s*\)', layer.get("transform", ""))
        if m:
            tdx, tdy = float(m.group(1)), float(m.group(2))

        glyph_xs: list[float] = []
        for path_el in layer.iter(f"{{{SVG_NS}}}path"):
            for pts in _path_polylines(path_el.get("d", "")):
                glyph_xs += [p[0] + tdx for p in pts]
                for i in range(len(pts) - 1):
                    segments.append((
                        pts[i][0] + tdx + x_cursor,
                        pts[i][1] + tdy,
                        pts[i + 1][0] + tdx + x_cursor,
                        pts[i + 1][1] + tdy,
                    ))

        x_cursor += _glyph_advance(horiz_adv, char, default_adv, glyph_xs)
        advance_xs.append(x_cursor)

    img, draw = _new_canvas(W, H)

    if not segments:
        img.save(dest)
        emit(ctx, {"render_test": str(dest)})
        return

    all_xs = [s[0] for s in segments] + [s[2] for s in segments]
    all_ys = [s[1] for s in segments] + [s[3] for s in segments]
    min_x, max_x = min(all_xs), max(all_xs)
    min_y, max_y = min(all_ys), max(all_ys)
    span_x = max(max_x - min_x, 1.0)
    span_y = max(max_y - min_y, 1.0)
    scale = min((W - 2 * margin_x) / span_x, (H - 2 * margin_y) / span_y)

    def to_px(x, y):
        return (
            int((x - min_x) * scale) + margin_x,
            int((y - min_y) * scale) + margin_y,
        )

    # Draw advance boundary guides first (behind glyphs)
    if show_guides:
        guide_color = (200, 180, 255)   # soft purple
        for ax in advance_xs:
            gx = int((ax - min_x) * scale) + margin_x
            if 0 <= gx < W:
                draw.line([(gx, 0), (gx, H - 1)], fill=guide_color)

    # Draw baseline and x-height lines (behind glyph strokes)
    _baseline_y_val = font_data.get("baseline_y", 0)
    if _baseline_y_val:
        units_per_em_val = font_data.get("units_per_em", 400.0)
        if show_baseline:
            _, bl_py = to_px(min_x, _baseline_y_val)
            if 0 <= bl_py < H:
                draw.line([(0, bl_py), (W - 1, bl_py)], fill=(220, 60, 60))
        if show_xheight:
            xh_y = _baseline_y_val - units_per_em_val * 0.52
            _, xh_py = to_px(min_x, xh_y)
            if 0 <= xh_py < H:
                draw.line([(0, xh_py), (W - 1, xh_py)], fill=(60, 180, 60))

    # Draw strokes
    ink = (30, 30, 30)
    for x0, y0, x1, y1 in segments:
        px0, py0 = to_px(x0, y0)
        px1, py1 = to_px(x1, y1)
        draw.line([(px0, py0), (px1, py1)], fill=ink)

    img.save(dest)
    emit(ctx, {"render_test": str(dest)})


# ---------------------------------------------------------------------------
# font align — baseline and spacing for letters digitized one file at a time (P6-7)
# ---------------------------------------------------------------------------


def _run_align(fdir: Path, do_baseline: bool, do_spacing, gap_mm, closure, dry_run: bool) -> dict:
    """`font align` on a font directory; returns the payload."""
    from cli_anything_inkstitch.font_format import align as al

    meta = _load_font_json(fdir)
    tree = _load_font_svg(fdir)
    root = tree.getroot()
    if do_spacing is None:
        kw = meta.get("keywords") or []
        kw = " ".join(kw) if isinstance(kw, list) else str(kw)
        do_spacing = "script" not in kw.lower()
        spacing_note = None if do_spacing else "script font: spacing left as is (--spacing to force)"
    else:
        spacing_note = None
    baseline_y = _get_font_baseline_y(tree)
    plan, placed = al.plan_font(root, baseline_y, baseline=do_baseline, spacing=do_spacing,
                                gap_mm=gap_mm, closure=closure)
    if not placed:
        raise UserError(f"no GlyphLayer-* groups with paths in {font_svg_path(fdir).name}")
    old_kern = len(meta.get("kerning_pairs") or {})
    guides = {}
    if not dry_run:
        al.apply_plan(root, meta, plan)
        if do_baseline:
            guides = al.update_guides(root, plan, placed)
        _save_font_svg(tree, fdir)
        _save_font_json(fdir, meta)
    mm = lambda v: None if v is None else round(v / al.PX_PER_MM, 2)  # noqa: E731
    top = sorted(plan.kerning.items(), key=lambda kv: -kv[1])[:10]
    result = {
        "font_dir": str(fdir),
        "dry_run": bool(dry_run),
        "glyphs": len(placed),
        "bands_mm": {k: mm(v) for k, v in plan.bands.items()},
        "overshoot_mm": {k: mm(v) for k, v in plan.overshoot.items()},
        "baseline": ({c: {"rule": plan.rule[c], "moved_mm": mm(plan.dy[c])}
                      for c in sorted(plan.rule)} if do_baseline else None),
        "kept": plan.kept,
        "gap_mm": mm(plan.gap_px),
        "word_space_mm": mm(plan.space_px),
        "kerning_pairs": len(plan.kerning) if do_spacing else None,
        "kerning_pairs_replaced": old_kern if (do_spacing and plan.advance) else 0,
        "largest_kerning_mm": {k: mm(v) for k, v in top},
        "guides_mm_above_baseline": guides,
        "warnings": plan.warnings + ([spacing_note] if spacing_note else []),
    }
    return result


# -- split out (M-4 B7): command groups moved to sibling modules, re-exported here --
# Loaded at the end because they register on `font` and import staying names from this module.
from cli_anything_inkstitch.commands import font_check
from cli_anything_inkstitch.commands import font_imports

_SPLIT_MODULES = (font_check, font_imports)


def __getattr__(name):
    """Names moved to the split-out modules (back-compat re-export)."""
    for mod in _SPLIT_MODULES:
        if name in vars(mod):
            return vars(mod)[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
