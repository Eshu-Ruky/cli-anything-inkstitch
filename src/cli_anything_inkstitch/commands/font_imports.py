"""font import, import-bx-pack and import-sheet (split from commands/font.py, M-4 B7).

Import these names through `cli_anything_inkstitch.commands.font` (it re-exports them); this module
is loaded by it, at its end."""
from __future__ import annotations
import contextlib
import io
import json
import re
import secrets
from pathlib import Path
import click
from lxml import etree
from cli_anything_inkstitch.errors import UserError
from cli_anything_inkstitch.output import emit
from cli_anything_inkstitch.svg.attrs import INKSCAPE_NS, SVG_NS
from cli_anything_inkstitch.embroidery.analysis import (
    _detect_exit_advance,
    _emb_to_svg_paths,
    _stitch_extents,
    _exit_advance_at_connection_y,
    _last_stitch_svg_y,
    _visual_baseline_y,
)
from cli_anything_inkstitch.embroidery.bx import (
    _BX_DESCENDER_MAX_BF,
    _BX_DESCENDER_MIN_BF,
    _extract_bx_connection_offsets,
)
from cli_anything_inkstitch.embroidery.files import (
    _DST_TO_SVG,
    _SVG_MM_PER_PX,
    _find_embroidery_files,
    _parse_char_from_stem,
    _read_embroidery,
)
from cli_anything_inkstitch.font_format.metadata import (
    _default_font_json,
    _load_font_json,
    _save_font_json,
)
from cli_anything_inkstitch.font_format.svg_build import (
    _build_font_svg,
    _load_font_svg,
    _save_font_svg,
)
from cli_anything_inkstitch.commands.font import (
    _generate_preview_png,
    _run_align,
    font,
)


@font.command("import")
@click.option("--name", required=True, help="Human-readable font name.")
@click.option("--source-dir", "source_dirs", required=True, multiple=True, type=click.Path(exists=True),
              help="Directory containing per-letter embroidery files (DST, PES, etc.). "
                   "May be specified multiple times to combine several directories.")
@click.option("--output-dir", "output_dir", required=True, type=click.Path(),
              help="Font output directory (will be created).")
@click.option("--ext", "pick_ext", default=None,
              help="File extension to prefer (e.g. 'dst'). Auto-selects DST if omitted.")
@click.option("--size-mm", "size_mm", type=float, default=None,
              help="Physical cap-height in mm. Computed from glyph height if omitted.")
@click.option("--stitch-length-mm", "stitch_length_mm", type=float, default=1.5, show_default=True,
              help="Running stitch length for re-rendering.")
@click.option("--baseline-from-bottom-mm", "baseline_from_bottom_mm", type=float, default=0.0,
              show_default=True,
              help="How far above the glyph bottom (in mm) to place the baseline. "
                   "Use a positive value for fonts with descenders (e.g. 3.0 for g, y, j).")
@click.option("--skip-alts", "skip_alts", is_flag=True, default=True,
              help="Skip alternate glyphs (Alt*, Swoosh*, etc.).")
@click.option("--script", "is_script", is_flag=True, default=False,
              help="Enable exit-connector detection for connecting script fonts. "
                   "Trims each letter's advance width to where the body ends so "
                   "letters overlap/connect rather than sitting monospaced.")
@click.option("--bx-file", "bx_file", default=None, type=click.Path(exists=True),
              help="Path to an Embrilliance BX font file.  When supplied, per-letter "
                   "connection Y offsets are extracted from the BX binary and used to "
                   "align each glyph individually (ascenders, descenders, x-height "
                   "letters all land on the correct baseline without guessing).")
@click.option("--advance-padding", "advance_padding", type=float, default=0.0, show_default=True,
              help="Extra SVG px added to every auto-computed advance width.  Use a small "
                   "positive value (e.g. 3–6) if connected-script letters feel too tight.")
@click.option("--per-char", "per_char", default="all",
              type=click.Choice(["all", "first", "last"], case_sensitive=False),
              show_default=True,
              help="When multiple source files resolve to the same character, "
                   "'first' keeps the alphabetically first stem, 'last' keeps the last, "
                   "'all' imports all (last one written wins).")
@click.option("--sortable", "sortable", is_flag=True, default=False,
              help="Mark the font as sortable (multicolor). Sets sortable=true in font.json "
                   "so Inkstitch shows the color-sort controls in the lettering dialog.")
@click.option("--description", "description", default="", show_default=False,
              help="Short description of the font written into font.json.")
@click.option("--keywords", "keywords", default="", show_default=False,
              help="Comma-separated keywords for the font (e.g. 'script,handwriting,latin').")
@click.option("--dry-run", is_flag=True, help="Parse filenames only; don't write anything.")
@click.option("--baseline-method", "baseline_method",
              type=click.Choice(["bbox-bottom", "last-stitch", "reference-letter", "origin"],
                                case_sensitive=False),
              default="bbox-bottom", show_default=True,
              help="How to determine each glyph's baseline when no BX file is supplied. "
                   "'bbox-bottom' (default) places the baseline at the visual bottom of each "
                   "glyph's stitch bounding box.  'last-stitch' uses the Y coordinate of the "
                   "last stitch — best for script fonts whose exit connector tip is the "
                   "natural connection point.  'reference-letter' normalises all glyphs "
                   "relative to a chosen letter so every glyph lands on a consistent baseline "
                   "regardless of individual height variation.  'origin' takes y=0 of each "
                   "source file as its baseline (files cut from one digitized sheet and zeroed on "
                   "that sheet's baseline: round letters keep their overshoot below it).")
@click.option("--stitch-mode", "stitch_mode", type=click.Choice(["manual", "running"]), default="manual",
              show_default=True,
              help="'manual' keeps every needle point of the source file (right for files digitized "
                   "in ES/Wilcom etc.: satins stay satins). 'running' re-stitches each path as a "
                   "running stitch at --stitch-length-mm (outline/redwork sources only).")
@click.option("--reference-letter", "reference_letter", default=None,
              help="Single character used as the baseline anchor when "
                   "--baseline-method=reference-letter.  All other glyphs are shifted so "
                   "their visual bottom aligns with this letter's visual bottom.  "
                   "Good choices: 'x' (x-height), 'H' (cap-height).")
@click.option("--align", "do_align", is_flag=True, default=False,
              help="After importing, run `font align`: every letter placed on the baseline by its "
                   "shape (descenders hung from the measured x-height, round letters centred) and, "
                   "unless --script, even spacing with kerning. For letters digitized one file at "
                   "a time with no shared origin. Its report is under `align`.")
@click.pass_context
def font_import(ctx, name, source_dirs, output_dir, pick_ext, size_mm, stitch_length_mm,
                baseline_from_bottom_mm, skip_alts, is_script, bx_file, advance_padding,
                per_char, sortable, description, keywords, dry_run,
                baseline_method, reference_letter, stitch_mode, do_align):
    """Create an Inkstitch font by importing per-letter embroidery files (DST, PES, etc.).

    Each file in SOURCE_DIR is matched to a character via its filename. Supported
    naming conventions: CapA/LowA/PunComma (Stitchtopia, TSS), A/a/0 (simple),
    a_low/A_cap, a-Star* (Star-DST), "Floral Alphabet A15".

    The baseline is placed at the bottom of each glyph's stitch bounding box plus
    --baseline-from-bottom-mm. For fonts with descenders (g, j, p, q, y), pass a
    positive value so those letters sit correctly relative to uppercase letters.

    If you have the matching Embrilliance BX file, pass it via --bx-file.  The
    per-letter connection Y coordinates are then read directly from the BX binary
    so each glyph is positioned precisely — no guessing required.

    """
    import pyembroidery

    sdirs = [Path(d) for d in source_dirs]
    odir = Path(output_dir)

    # --bx-file: extract per-letter connection Y from BX binary
    bx_offsets: dict[str, float] | None = None
    bx_y_min_baseline: float = 0.0  # most-positive y_min = x-height reference
    if bx_file:
        bx_offsets = _extract_bx_connection_offsets(bx_file)
        if bx_offsets:
            # y_min values are negative; the one closest to 0 is the x-height
            # baseline reference (e.g. -83 for Homerun 1in).
            bx_y_min_baseline = max(bx_offsets.values())  # e.g. -83.0

    # Determine extension preference (per first source dir, consistent across all)
    ext_filter = None
    if pick_ext:
        ext_filter = f".{pick_ext.lstrip('.').lower()}"
    else:
        # Prefer DST, then PES, then whatever's there
        all_files_flat = [p for sd in sdirs for p in sd.iterdir() if p.is_file()]
        for preferred in [".dst", ".pes", ".vp3", ".jef"]:
            if any(p.suffix.lower() == preferred for p in all_files_flat):
                ext_filter = preferred
                break

    # Collect files from all source dirs
    all_raw_files: list[Path] = []
    for sd in sdirs:
        all_raw_files.extend(_find_embroidery_files(sd, ext_filter))
    all_raw_files.sort(key=lambda p: p.name)

    if not all_raw_files:
        raise UserError(
            f"no embroidery files found in {[str(d) for d in sdirs]} "
            f"(ext filter: {ext_filter})"
        )

    # Parse characters from filenames
    ALT_RE = re.compile(r'Alt[A-Za-z]', re.IGNORECASE)
    parsed_all: list[tuple[str, Path]] = []
    skipped: list[str] = []
    for f in all_raw_files:
        stem = f.stem
        if skip_alts and ALT_RE.search(stem):
            skipped.append(stem)
            continue
        char = _parse_char_from_stem(stem)
        if char is None:
            skipped.append(stem)
            continue
        parsed_all.append((char, f))

    if not parsed_all:
        raise UserError(
            "could not parse any characters from filenames. "
            "Try --dry-run to see what's being detected."
        )

    # --per-char: when multiple files map to the same character, pick first/last/all
    from collections import defaultdict as _dd
    char_variants: dict[str, list[Path]] = _dd(list)
    for char, f in parsed_all:
        char_variants[char].append(f)

    parsed: list[tuple[str, Path]] = []
    duplicates: list[str] = []
    for char in sorted(char_variants):
        variants = sorted(char_variants[char], key=lambda p: p.name)
        if per_char == "first":
            chosen = variants[:1]
            dropped = variants[1:]
        elif per_char == "last":
            chosen = variants[-1:]
            dropped = variants[:-1]
        else:  # "all" — last written wins; add all in order
            chosen = variants
            dropped = []
        parsed.extend((char, f) for f in chosen)
        duplicates.extend(f.name for f in dropped)

    if dry_run:
        result = {"parsed": [{"char": c, "file": str(f.name)} for c, f in parsed],
                  "skipped": skipped,
                  "duplicates_dropped": duplicates}
        emit(ctx, result)
        return

    # Read all glyphs once, caching patterns to avoid double I/O.
    # Compute median height for calibration — robust against any single
    # outlier letter (unusually tall A, swash-heavy R, etc.).
    cached: dict[str, object] = {}   # char -> pattern
    heights_svg: list[float] = []
    for char, f in parsed:
        try:
            p = _read_embroidery(f)
            ex = p.extents()
            h = (ex[3] - ex[1]) * _DST_TO_SVG
            if h > 0:
                cached[char] = p
                heights_svg.append(h)
        except Exception:
            pass

    if not heights_svg:
        raise UserError("could not read any embroidery file to calibrate font metrics")

    heights_svg.sort()
    # Median: central tendency ignores tall swash/descender outliers and
    # short accent marks equally.
    height_svg = heights_svg[len(heights_svg) // 2]
    height_mm = height_svg * _SVG_MM_PER_PX

    actual_size_mm = size_mm if size_mm is not None else round(height_mm, 1)
    units_per_em = round(height_svg * 1.2)  # upe = glyph height + 20% margin
    leading = round(units_per_em * 1.2)

    # Font coordinate system:
    # baseline SVG_Y = height_svg + baseline_from_bottom_px
    baseline_from_bottom_px = (baseline_from_bottom_mm / _SVG_MM_PER_PX) if baseline_from_bottom_mm else 0
    baseline_svg_y = round(height_svg + baseline_from_bottom_px)

    # Resolve reference bottom for the 'reference-letter' baseline method.
    # This is the visual bottom of the reference letter in raw stitch SVG space
    # (before translation).  Every other glyph is shifted to the *same* raw
    # bottom level, so all glyphs land on a consistent baseline automatically.
    ref_svg_bottom: float | None = None
    import_warnings: list[str] = []
    if baseline_method == "reference-letter":
        if not reference_letter:
            msg = ("--baseline-method=reference-letter requires --reference-letter; "
                   "falling back to bbox-bottom.")
            import_warnings.append(msg)
            click.echo(f"Warning: {msg}", err=True)
            baseline_method = "bbox-bottom"
        else:
            ref_letter = reference_letter[0]  # take only first char if user typed more
            ref_pattern = cached.get(ref_letter)
            if ref_pattern is None:
                # May not have been in the cache if reading failed — try direct load
                ref_path = next((f for ch, f in parsed if ch == ref_letter), None)
                if ref_path:
                    try:
                        ref_pattern = _read_embroidery(ref_path)
                    except Exception:
                        pass
            if ref_pattern is not None:
                ref_svg_bottom = _visual_baseline_y(ref_pattern, height_svg)
            else:
                msg = (f"reference letter '{ref_letter}' not found or unreadable; "
                       "falling back to bbox-bottom.")
                import_warnings.append(msg)
                click.echo(f"Warning: {msg}", err=True)
                baseline_method = "bbox-bottom"

    # Initialize font
    asc_h = round(height_svg * 0.80)
    desc_d = round(height_svg * 0.20)
    cap_h = round(height_svg * 0.72)
    xh = round(height_svg * 0.52)

    # When BX data is present we may shift descender letters (g, p, y, z …)
    # down so their tops align with x-height.  The shifted letters have a
    # deeper descent: 2 × extra_bf × _DST_TO_SVG below baseline.  Pre-compute
    # the maximum such depth so we can size the canvas correctly.
    if bx_offsets:
        _max_shifted_extra_bf = max(
            (abs(y_min_bf) - abs(bx_y_min_baseline))
            for y_min_bf in bx_offsets.values()
            if _BX_DESCENDER_MIN_BF
            < (abs(y_min_bf) - abs(bx_y_min_baseline)) <= _BX_DESCENDER_MAX_BF
        ) if any(_BX_DESCENDER_MIN_BF
                 < (abs(v) - abs(bx_y_min_baseline)) <= _BX_DESCENDER_MAX_BF
                 for v in bx_offsets.values()) else 0
        if _max_shifted_extra_bf > 0:
            desc_d = max(desc_d,
                         round(2 * _max_shifted_extra_bf * _DST_TO_SVG) + 2)

    odir.mkdir(parents=True, exist_ok=True)
    font_tree = _build_font_svg(
        baseline_y=baseline_svg_y,
        ascender_y=baseline_svg_y - asc_h,
        descender_y=baseline_svg_y + desc_d,
        caps_y=baseline_svg_y - cap_h,
        xheight_y=baseline_svg_y - xh,
        doc_height=baseline_svg_y + desc_d + 20,
    )
    kw_list = [k.strip() for k in keywords.split(",") if k.strip()] if keywords else []
    font_data = _default_font_json(name, units_per_em, actual_size_mm, leading,
                                    description=description, keywords=kw_list)
    font_data["baseline_y"] = baseline_svg_y
    if stitch_mode == "manual":
        # the file's own stitches don't regenerate: density and pull comp are fixed for the size digitized
        font_data["min_scale"], font_data["max_scale"] = 0.9, 1.1
        font_data["trim"] = "glyph"           # digitizers trim after every letter; compose reads this default
    if sortable:
        font_data["sortable"] = True

    font_root = font_tree.getroot()
    added = []
    errors = []

    for char, emb_path in parsed:
        try:
            pattern = cached.get(char) or _read_embroidery(emb_path)

            # Use stitch-density analysis to find the letter body bounds.
            # This ignores swashes / connector strokes that extend beyond the
            # Visual baseline: height beyond calibration = swash or descender below baseline.
            svg_bottom = _visual_baseline_y(pattern, height_svg)

            ex = _stitch_extents(pattern)
            svg_min_x = ex[0] * _DST_TO_SVG
            svg_width = (ex[2] - ex[0]) * _DST_TO_SVG
            glyph_height_svg = (ex[3] - ex[1]) * _DST_TO_SVG

            # Compute the vertical translation (dy).
            # The goal: place each letter's connection stitch at baseline_svg_y.
            #
            # When BX data is available, we know exactly where each letter's
            # connection point lives in the raw stitch coordinate space.
            # Embrilliance stores every letter centered at (0, 0) in BF units;
            # in the EXP stitch file (pyembroidery Y-down) the raw Y of any
            # point at BF Y-up coordinate v is  +abs(v) * _DST_TO_SVG.
            #
            #   x-height letters (a, c, e …) and ascenders (b, h, k …):
            #     The foot of the letter IS the connection point.
            #     connection_raw_y = abs(y_min_bf) × _DST_TO_SVG
            #
            #   Letters with extra_bf > 46 fall into two sub-types:
            #
            #   (A) "Top-exit descenders" (g, p, q, y, z …):
            #     The exit connector ends near the TOP of the letter body
            #     (last stitch y_dst ≪ −bx_y_min_baseline).  The letter's
            #     upper body is centred on y_dst=0; the x-height connection
            #     runs through y_dst ≈ +bx_y_min_baseline, and the descender
            #     hangs below that.  To align the top with x-height we use:
            #       connection_raw_y = (abs(bx_y_min_baseline) − extra_bf)
            #                          × _DST_TO_SVG
            #     (may be negative, meaning the connection is above the local
            #     stitch origin, which is fine — translate_y just gets larger)
            #
            #   (B) "Dot / ascender descenders" (j …):
            #     The exit connector ends near the x-height baseline
            #     (last stitch y_dst ≈ −bx_y_min_baseline).  These letters
            #     have a DOT or ascender feature that legitimately extends
            #     above x-height.  Keep connection at bx_y_min_baseline level.
            #
            # Without BX data we fall back to the _visual_baseline_y heuristic.
            advance_y_for_adv: float | None = None   # override for advance calc
            if bx_offsets and char in bx_offsets:
                y_min_bf = bx_offsets[char]
                extra_bf = abs(y_min_bf) - abs(bx_y_min_baseline)
                if extra_bf > _BX_DESCENDER_MIN_BF:
                    # Determine sub-type by checking where the exit connector ends.
                    # In the EXP files the last stitch is the exit connector tip.
                    # If abs(last_y_dst) > abs(bx_y_min_baseline) + 20, the exit
                    # is near the letter TOP → sub-type (A), needs shift.
                    last_y_dst = next(
                        (y for x, y, cmd in reversed(pattern.stitches)
                         if cmd == pyembroidery.STITCH),
                        None
                    )
                    exit_near_top = (
                        last_y_dst is not None
                        and abs(last_y_dst) > abs(bx_y_min_baseline) + 20
                        # j (extra≈78) is above MAX: its top feature is legitimate
                        and extra_bf <= _BX_DESCENDER_MAX_BF
                    )
                    if exit_near_top:
                        # Sub-type (A): shift letter down so top aligns with x-height.
                        # connection_raw_y may be negative — that's intentional.
                        connection_raw_y = (
                            (abs(bx_y_min_baseline) - extra_bf) * _DST_TO_SVG
                        )
                        # Advance width is measured at the natural connection
                        # level (foot of x-height letters), not the shifted point.
                        advance_y_for_adv = abs(bx_y_min_baseline) * _DST_TO_SVG
                    else:
                        # Sub-type (B): dot/ascender letter — keep standard.
                        connection_raw_y = abs(bx_y_min_baseline) * _DST_TO_SVG
                else:
                    # X-height, ascender, 'f', or cap height: foot = connection
                    # (A–Z caps sit at extra_bf = 46, exactly the boundary)
                    connection_raw_y = abs(y_min_bf) * _DST_TO_SVG
                dy = baseline_svg_y - connection_raw_y - baseline_from_bottom_px
            else:
                # No BX data — use the selected baseline method.
                if baseline_method == "last-stitch":
                    _last_y = _last_stitch_svg_y(pattern)
                    svg_bottom_for_method = _last_y if _last_y is not None else svg_bottom
                elif baseline_method == "reference-letter" and ref_svg_bottom is not None:
                    # All glyphs share the same raw-space bottom as the reference
                    # letter.  Letters with descenders extend below this level
                    # naturally; x-height and ascender letters sit above it.
                    svg_bottom_for_method = ref_svg_bottom
                elif baseline_method == "origin":
                    svg_bottom_for_method = 0.0      # the source file's own y=0 is the baseline
                else:
                    # bbox-bottom (default) or fallback
                    svg_bottom_for_method = svg_bottom
                dy = baseline_svg_y - svg_bottom_for_method - baseline_from_bottom_px

            # Horizontal advance width.
            # For connecting scripts, trim to the body right (before the thin
            # exit connector) so letters overlap and connect.  For all other
            # fonts, use the full bounding-box width with a small gap.
            #
            # Exception: letters whose total height significantly exceeds the
            # median have a descender or swash that hangs below the body and
            # occupies horizontal space past the body exit.  Trimming those
            # would cause the next letter to collide with the descender.
            # With BX data we know exactly which letters have descenders, so
            # we can also detect them via the y_min threshold rather than the
            # heuristic height check.
            if bx_offsets and char in bx_offsets:
                # "True descender" = glyph extends BELOW the connection line —
                # see the extra_bf cluster table at _BX_DESCENDER_MIN_BF.
                has_descender = (
                    abs(bx_offsets[char]) - abs(bx_y_min_baseline)
                ) > _BX_DESCENDER_MIN_BF
            else:
                has_descender = glyph_height_svg > height_svg * 1.15

            if is_script:
                if bx_offsets and char in bx_offsets:
                    # BX path: use the rightmost stitch near the connection Y.
                    # For top-exit descenders (g, p, y …) advance_y_for_adv
                    # overrides connection_raw_y so we measure at the natural
                    # foot-of-x-height level rather than the shifted origin.
                    _adv_y = (advance_y_for_adv
                              if advance_y_for_adv is not None
                              else connection_raw_y)
                    exit_x = _exit_advance_at_connection_y(pattern, _adv_y)
                    adv = round((exit_x - svg_min_x) + 1.0 + advance_padding, 1)
                elif not has_descender:
                    vis_right = _detect_exit_advance(pattern)
                    adv = round((vis_right - svg_min_x) + 1.0 + advance_padding, 1)
                else:
                    adv = round(svg_width + 2.0 + advance_padding, 1)
            else:
                adv = round(svg_width + 2.0 + advance_padding, 1)

            # Build GlyphLayer
            layer = etree.SubElement(font_root, f"{{{SVG_NS}}}g")
            layer.set(f"{{{INKSCAPE_NS}}}groupmode", "layer")
            layer.set(f"{{{INKSCAPE_NS}}}label", f"GlyphLayer-{char}")
            layer.set("style", "display:none")
            layer.set("id", f"g_{secrets.token_hex(4)}")
            transform_parts = []
            if abs(svg_min_x) > 0.01 or abs(dy) > 0.01:
                dx = -svg_min_x
                transform_parts.append(f"translate({dx:.2f},{dy:.2f})")
            if transform_parts:
                layer.set("transform", " ".join(transform_parts))

            paths = _emb_to_svg_paths(pattern, stitch_length_mm=stitch_length_mm,
                                      manual=(stitch_mode == "manual"))
            for p in paths:
                layer.append(p)

            font_data["horiz_adv_x"][char] = adv
            if char not in font_data.get("glyphs", []):
                font_data.setdefault("glyphs", []).append(char)

            entry = {"char": char, "file": emb_path.name,
                     "stitches": sum(1 for x, y, c in pattern.stitches
                                     if c == pyembroidery.STITCH),
                     "advance": adv}
            if is_script:
                bbox_adv = round(svg_width + 1.0, 1)
                entry["connector_trim_px"] = round(bbox_adv - adv, 1) if bbox_adv > adv else 0
            added.append(entry)
        except Exception as e:
            errors.append({"file": emb_path.name, "error": str(e)})

    _save_font_svg(font_tree, odir)
    _save_font_json(odir, font_data)

    # Write a LICENSE placeholder if one doesn't already exist.
    license_path = odir / "LICENSE"
    if not license_path.exists():
        license_path.write_text(
            f"Font: {name}\n\n"
            "TODO: Add licensing information for this font.\n",
            encoding="utf-8",
        )

    preview_error = None
    try:
        _generate_preview_png(odir, font_data, font_tree)
    except Exception as e:
        preview_error = str(e)

    result: dict = {
        "font_dir": str(odir),
        "glyphs_added": len(added),
        "skipped_files": len(skipped) + len(errors),
        "size_mm": actual_size_mm,
        "units_per_em": units_per_em,
        "preview_png": str(odir / "preview.png") if not preview_error else None,
        "preview_error": preview_error,
        "added": added,
        "errors": errors if errors else None,
    }
    if bx_offsets is not None:
        result["bx_glyphs_calibrated"] = len(bx_offsets)
        result["bx_y_min_baseline_bf"] = bx_y_min_baseline
    else:
        result["baseline_method"] = baseline_method
        if baseline_method == "reference-letter" and reference_letter:
            result["reference_letter"] = reference_letter[0]
    if import_warnings:
        result["warnings"] = import_warnings
    if do_align:
        # baseline: a BX file already places every letter from Embrilliance's own data
        result["align"] = _run_align(odir, do_baseline=bx_offsets is None,
                                     do_spacing=not is_script, gap_mm=None, closure=None,
                                     dry_run=False)
        try:
            _generate_preview_png(odir, _load_font_json(odir), _load_font_svg(odir))
        except Exception as e:  # noqa: BLE001
            result["preview_error"] = str(e)
    emit(ctx, result)


# ---------------------------------------------------------------------------
# font import-bx-pack
# ---------------------------------------------------------------------------

def _extract_size_label(name: str) -> str | None:
    """Extract a size label like '1 inch' or '1.5 inch' from a name."""
    m = re.search(r'(\d+\.?\d*)\s*inch', name, flags=re.IGNORECASE)
    if m:
        return f"{m.group(1)} inch"
    return None


@font.command("import-bx-pack")
@click.option("--bx-dir", "bx_dir", required=True, type=click.Path(exists=True),
              help="Directory containing *.bx font files.")
@click.option("--exp-dir", "exp_dir", required=True, type=click.Path(exists=True),
              help="Directory containing per-size EXP subdirectories.")
@click.option("--output-dir", "output_dir", required=True, type=click.Path(),
              help="Root output directory; fonts are written to subdirs.")
@click.option("--name-prefix", "name_prefix", default=None,
              help="Font name prefix (default: derived from BX filename).")
@click.option("--advance-padding", "advance_padding", type=float, default=0.0,
              show_default=True, help="Extra SVG px added to every advance width.")
@click.option("--dry-run", is_flag=True, help="Print matched pairs without importing.")
@click.pass_context
def font_import_bx_pack(ctx, bx_dir, exp_dir, output_dir, name_prefix, advance_padding, dry_run):
    """Import a pack of BX font files (one per size) with matching EXP directories."""
    bx_path = Path(bx_dir)
    exp_path = Path(exp_dir)
    out_path = Path(output_dir)

    # Find all .bx files
    bx_files: list[Path] = sorted(bx_path.glob("*.bx"))

    # Build size → bx_file mapping
    bx_by_size: dict[str, Path] = {}
    derived_prefix: str | None = None
    for bf in bx_files:
        label = _extract_size_label(bf.stem)
        if label:
            bx_by_size[label] = bf
            if derived_prefix is None and name_prefix is None:
                # Strip the size part from the stem to get a base name
                stripped = re.sub(r'\s*\d+\.?\d*\s*inch', '', bf.stem,
                                  flags=re.IGNORECASE).strip()
                # Replace hyphens/underscores with spaces and clean up
                stripped = re.sub(r'[-_]+', ' ', stripped).strip()
                derived_prefix = stripped

    prefix = name_prefix if name_prefix is not None else (derived_prefix or "Font")

    # Find all EXP subdirectories
    exp_subdirs: dict[str, Path] = {}
    for item in exp_path.iterdir():
        if item.is_dir():
            label = item.name.strip()
            exp_subdirs[label] = item

    # Match BX files with EXP subdirs by size label
    matches: list[tuple[str, Path, Path]] = []
    for label, bf in sorted(bx_by_size.items()):
        if label in exp_subdirs:
            matches.append((label, bf, exp_subdirs[label]))

    if dry_run:
        pairs = [
            {"size": label, "bx_file": str(bf.name), "exp_dir": str(ed.name)}
            for label, bf, ed in matches
        ]
        emit(ctx, {"matched": pairs, "dry_run": True})
        return

    results = []
    for label, bf, ed in matches:
        font_name = f"{prefix} {label}"
        size_slug = label.replace(" ", "_")
        font_out = out_path / size_slug

        try:
            # font_import emits its own payload; keep it off stdout so --json
            # and MCP callers get ONE document (the batch's), as import_sheet does
            with contextlib.redirect_stdout(io.StringIO()):
                ctx.invoke(
                    font_import,
                    name=font_name,
                    source_dirs=(str(ed),),
                    output_dir=str(font_out),
                    pick_ext="exp",
                    size_mm=None,
                    stitch_length_mm=1.5,
                    baseline_from_bottom_mm=0.0,
                    skip_alts=True,
                    is_script=True,
                    bx_file=str(bf),
                    advance_padding=advance_padding,
                    description="",
                    keywords="script,handwriting,connected,running_stitch,latin",
                    dry_run=False,
                    stitch_mode="running",   # unchanged behaviour for BX packs (manual became import's default 11/17)
                )
            # the glyph count comes from the font.json it wrote
            fj = font_out / "font.json"
            glyphs_added = 0
            if fj.exists():
                with open(fj, encoding="utf-8") as f:
                    fd = json.load(f)
                glyphs_added = len(fd.get("glyphs", []))
            results.append({
                "size": label,
                "font_dir": str(font_out),
                "glyphs_added": glyphs_added,
                "errors": [],
            })
        except Exception as e:  # noqa: BLE001 - one size failing must not lose the others' results
            results.append({
                "size": label,
                "font_dir": str(font_out),
                "glyphs_added": 0,
                "errors": [f"{type(e).__name__}: {e}"],
            })

    emit(ctx, {"results": results, "dry_run": False})


_FLAT_BOTTOM = set("ABDEFHIKLMNPRTVWXYZ" "bdhiklmnprtxz" "1247")   # letters that sit ON the baseline (no overshoot)


# ---------------------------------------------------------------------------
# import-sheet: one digitized alphabet sheet (ES export) -> an Ink/Stitch font
# ---------------------------------------------------------------------------

def _split_sheet(pattern):
    """The sheet's letters: stitch pieces split at TRIMs (travel jumps before/after a piece dropped), a piece
    whose x-range overlaps the previous one joined to it (an ES K or Q sewn in two pieces)."""
    import pyembroidery
    pieces, cur = [], []
    for x, y, c in pattern.stitches:
        k = c & pyembroidery.COMMAND_MASK
        if k in (pyembroidery.TRIM, pyembroidery.COLOR_CHANGE, pyembroidery.END):
            pieces.append(cur); cur = []
            if k == pyembroidery.END:
                break
        elif k in (pyembroidery.STITCH, pyembroidery.JUMP):
            cur.append((x, y, k))
    pieces.append(cur)
    clean = []
    for pc in pieces:
        idx = [i for i, (_, _, k) in enumerate(pc) if k == pyembroidery.STITCH]
        if idx:
            clean.append(pc[idx[0]:idx[-1] + 1])
    letters = []
    for pc in clean:
        xs = [p[0] for p in pc if p[2] == pyembroidery.STITCH]
        ys = [p[1] for p in pc if p[2] == pyembroidery.STITCH]
        box = (min(xs), min(ys), max(xs), max(ys))
        if letters:
            pb = letters[-1]["box"]
            overlap = min(box[2], pb[2]) - max(box[0], pb[0])
            same_row = min(box[3], pb[3]) - max(box[1], pb[1]) > 0
            if same_row and overlap > 0.5 * min(box[2] - box[0], pb[2] - pb[0]):
                letters[-1]["pieces"].append(pc)
                letters[-1]["box"] = (min(box[0], pb[0]), min(box[1], pb[1]), max(box[2], pb[2]), max(box[3], pb[3]))
                continue
        letters.append({"pieces": [pc], "box": box})
    return letters


def _ttf_kern_pairs(tt, cmap):
    """Pair kerning from a TTF, as {(left_char, right_char): x_advance_in_ttf_units}. Reads GPOS format-1 pair
    adjustment (what a spacing library like letterfit writes) and the legacy kern table. Negative = tighter."""
    g2c = {v: k for k, v in cmap.items()}
    out = {}
    try:
        if "GPOS" in tt and tt["GPOS"].table.LookupList:
            for lk in tt["GPOS"].table.LookupList.Lookup:
                for st in lk.SubTable:
                    st = getattr(st, "ExtSubTable", st)
                    if getattr(st, "LookupType", None) == 2 and getattr(st, "Format", None) == 1 and st.PairSet:
                        cov = st.Coverage.glyphs
                        for i, ps in enumerate(st.PairSet):
                            g1 = cov[i]
                            for pvr in ps.PairValueRecord:
                                v = getattr(pvr.Value1, "XAdvance", 0) or 0
                                if v and g1 in g2c and pvr.SecondGlyph in g2c:
                                    out[(chr(g2c[g1]), chr(g2c[pvr.SecondGlyph]))] = v
    except Exception:
        pass
    try:
        if "kern" in tt:
            for st in tt["kern"].kernTables:
                for (l, r), v in st.kernTable.items():
                    if v and l in g2c and r in g2c:
                        out.setdefault((chr(g2c[l]), chr(g2c[r])), v)
    except Exception:
        pass
    return out


@font.command("import-sheet")
@click.option("--sheet", "sheet", required=True, type=click.Path(exists=True),
              help="One embroidery file holding the whole alphabet (e.g. an ES DST export), letters in reading "
                   "order, each ending in a trim.")
@click.option("--chars", "chars", required=True,
              help="The characters on the sheet in sewing order, e.g. ABCDEFGHIJKLMNOPQRSTUVWXYZ.")
@click.option("--name", required=True, help="Font name.")
@click.option("--output-dir", "output_dir", required=True, type=click.Path(), help="Font directory to write.")
@click.option("--size-mm", "size_mm", type=float, default=None,
              help="Cap height in mm (default: measured from the sheet's H, else the tallest flat letter).")
@click.option("--ttf", "ttf", type=click.Path(exists=True), default=None,
              help="The font the letters were digitized from: spacing = each letter's stitched width + the "
                   "TTF's side bearings (scaled to cap height), and the TTF's space width.")
@click.option("--description", default="", help="font.json description.")
@click.option("--keywords", default="", help="Comma-separated keywords.")
@click.option("--keep-split", "keep_split", type=click.Path(), default=None,
              help="Also keep the per-letter files (re-zeroed on the sheet's baseline) in this directory.")
@click.pass_context
def font_import_sheet(ctx, sheet, chars, name, output_dir, size_mm, ttf, description, keywords, keep_split):
    """One digitized alphabet sheet -> an Ink/Stitch font, stitch for stitch (Bobby 2026-11-17).

    Splits the sheet at its trims, groups letters into rows, takes each row's baseline from its flat-bottomed
    letters (round letters keep their overshoot below it), re-zeroes each letter on that baseline and imports
    them with --stitch-mode manual --baseline-method origin (every needle point kept, trims between letters,
    scale range 0.9-1.1). Add --ttf to space the letters like the type they were digitized from.
    """
    import contextlib
    import io
    import statistics
    import tempfile
    import pyembroidery

    pattern = _read_embroidery(Path(sheet))
    letters = _split_sheet(pattern)
    chars = chars.replace(" ", "")
    if len(letters) != len(chars):
        raise UserError(f"the sheet has {len(letters)} letters but --chars names {len(chars)}: "
                        f"{len(letters)} pieces after joining overlaps")
    # rows: consecutive letters whose vertical ranges overlap
    rows, row = [], [0]
    for i in range(1, len(letters)):
        a, b = letters[row[-1]]["box"], letters[i]["box"]
        if min(a[3], b[3]) - max(a[1], b[1]) > 0:
            row.append(i)
        else:
            rows.append(row); row = [i]
    rows.append(row)
    base = {}
    for r in rows:
        flat = [letters[i]["box"][3] for i in r if chars[i] in _FLAT_BOTTOM] or [letters[i]["box"][3] for i in r]
        b = statistics.median(flat)
        for i in r:
            base[i] = b
    if size_mm is None:
        hs = [(base[i] - letters[i]["box"][1]) / 10 for i in range(len(chars)) if chars[i] == "H"]
        hs = hs or [(base[i] - letters[i]["box"][1]) / 10 for i in range(len(chars)) if chars[i] in _FLAT_BOTTOM]
        size_mm = round(max(hs) if hs else 10.0, 2)
    work = Path(keep_split) if keep_split else Path(tempfile.mkdtemp(prefix="import_sheet_"))
    work.mkdir(parents=True, exist_ok=True)
    below = {}
    for i, ch in enumerate(chars):
        x0 = letters[i]["box"][0]
        out = pyembroidery.EmbPattern()
        for j, pc in enumerate(letters[i]["pieces"]):
            if j:
                out.add_command(pyembroidery.TRIM)
            for x, y, k in pc:
                out.add_stitch_absolute(k, x - x0, y - base[i])
        out.add_command(pyembroidery.END)
        stem = ch if ch.isalnum() else f"U{ord(ch):04X}"
        if ch.isalpha():
            stem = ("Cap" if ch.isupper() else "Low") + ch
        pyembroidery.write_dst(out, str(work / f"{stem}.dst"))
        below[ch] = round((letters[i]["box"][3] - base[i]) / 10, 2)
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            ctx.invoke(font_import, name=name, source_dirs=(str(work),), output_dir=output_dir,
                       size_mm=size_mm, description=description, keywords=keywords,
                       baseline_method="origin", stitch_mode="manual")
    finally:
        if not keep_split:          # the split letters were scratch: they leaked into /tmp
            import shutil
            shutil.rmtree(work, ignore_errors=True)
    odir = Path(output_dir)
    fj = json.loads((odir / "font.json").read_text(encoding="utf-8"))
    spaced = False
    if ttf:
        from fontTools.ttLib import TTFont
        from fontTools.pens.boundsPen import BoundsPen
        tt = TTFont(ttf); gs = tt.getGlyphSet(); cmap = tt.getBestCmap(); hm = tt["hmtx"]

        def bounds(c):
            bp = BoundsPen(gs); gs[cmap[ord(c)]].draw(bp); return bp.bounds
        hb = bounds("H") if ord("H") in cmap else None
        if hb:
            k = size_mm / (hb[3] - hb[1])                   # mm per font unit at this cap height
            known = [c for c in chars if ord(c) in cmap and bounds(c)]
            mean_lsb = statistics.mean(bounds(c)[0] for c in known) if known else 0
            for i, ch in enumerate(chars):
                if ord(ch) not in cmap or not bounds(ch):
                    continue
                b = bounds(ch); rsb = hm[cmap[ord(ch)]][0] - b[2]
                ink = (letters[i]["box"][2] - letters[i]["box"][0]) / 10
                fj["horiz_adv_x"][ch] = round((ink + (rsb + mean_lsb) * k) / _SVG_MM_PER_PX, 1)
            if 32 in cmap:
                fj["horiz_adv_x_space"] = round(hm[cmap[32]][0] * k / _SVG_MM_PER_PX, 1)
            # kerning from the TTF's own pairs (Bob 11/17: use a letter-spacing library, not copy ES) — pass the
            # optical letterfit TTF as --ttf and its GPOS pairs become kerning_pairs. px per TTF unit = k / mm-per-px;
            # kerning_pairs is an advance REDUCTION, so a negative (tightening) TTF kern becomes a positive value.
            px_per_unit = k / _SVG_MM_PER_PX
            gpos = _ttf_kern_pairs(tt, cmap)
            kp = {}
            for a in chars:
                for b in chars:
                    if ord(b) not in cmap or not bounds(b):
                        continue
                    # our cells bake each glyph at x=0 with a constant (mean) trailing space, so every pair gets the
                    # same base gap. kerning restores the right glyph's own left bearing (bounds[0] - mean) plus the
                    # spacing library's optical pair adjustment (letterfit GPOS), as an advance reduction.
                    adj = (bounds(b)[0] - mean_lsb) + gpos.get((a, b), 0)
                    r = round(-adj * px_per_unit, 2)
                    if r:
                        kp[a + b] = r
            fj["kerning_pairs"] = kp
            fj["kerning_source"] = Path(ttf).name
            spaced = True
    fj["source_sheet"] = Path(sheet).name
    (odir / "font.json").write_text(json.dumps(fj, indent=4, ensure_ascii=False), encoding="utf-8")
    emit(ctx, {"font_dir": str(odir), "glyphs": len(chars), "rows": len(rows), "size_mm": size_mm,
               "joined_pieces": {chars[i]: len(l["pieces"]) for i, l in enumerate(letters) if len(l["pieces"]) > 1},
               "below_baseline_mm": {c: v for c, v in below.items() if abs(v) >= 0.25},
               "spacing": "ttf side bearings" if spaced else "stitched width + 2 px",
               "split_dir": str(work) if keep_split else None})
