"""font validate, adjust-advances, set-field and align (split from commands/font.py, M-4 B7).

Import these names through `cli_anything_inkstitch.commands.font` (it re-exports them); this module
is loaded by it, at its end."""
from __future__ import annotations
import json
from pathlib import Path
import click
from lxml import etree
from cli_anything_inkstitch.errors import UserError
from cli_anything_inkstitch.output import emit
from cli_anything_inkstitch.svg.attrs import INKSCAPE_NS
from cli_anything_inkstitch.font_format.metadata import (
    _load_font_json,
    _save_font_json,
)
from cli_anything_inkstitch.font_format.svg_build import (
    font_svg_path,
)
from cli_anything_inkstitch.commands.font import (
    _run_align,
    font,
)


_REQUIRED_FIELDS = [
    "name", "units_per_em", "leading", "size", "min_scale", "max_scale",
    "horiz_adv_x_default", "horiz_adv_x_space", "horiz_adv_x", "glyphs",
    "default_variant", "text_direction",
]


_RECOMMENDED_FIELDS = [
    "description", "keywords", "auto_satin", "reversible", "sortable",
    "letter_case", "default_glyph", "kerning_pairs",
]


def _validate_font(font_dir: Path) -> dict:
    errors = []
    warnings = []
    fdir = font_dir

    svg_path = font_svg_path(fdir)
    json_path = fdir / "font.json"
    preview_path = fdir / "preview.png"
    license_path = fdir / "LICENSE"

    # Check required files
    if not svg_path.exists():
        errors.append({"code": "missing_svg",
                       "message": "no variant SVG found (ltr.svg, or legacy →.svg)"})
    if not json_path.exists():
        errors.append({"code": "missing_json", "message": "font.json not found"})

    # Warnings for optional files
    if not preview_path.exists():
        warnings.append({"code": "missing_preview", "message": "preview.png not found"})
    if not license_path.exists():
        warnings.append({"code": "missing_license", "message": "LICENSE file not found"})

    # Can't do further checks if core files are missing
    if not json_path.exists() or not svg_path.exists():
        return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}

    # Load font.json
    try:
        with open(json_path, encoding="utf-8") as f:
            font_data = json.load(f)
    except Exception as e:
        errors.append({"code": "missing_json", "message": f"font.json parse error: {e}"})
        return {"valid": False, "errors": errors, "warnings": warnings}

    # Check required fields
    for field in _REQUIRED_FIELDS:
        if field not in font_data:
            errors.append({
                "code": "missing_field",
                "message": f"required field '{field}' absent from font.json",
            })

    # Check recommended fields
    for field in _RECOMMENDED_FIELDS:
        if field not in font_data:
            warnings.append({
                "code": "recommended_field",
                "message": f"recommended field '{field}' absent from font.json",
            })

    # Load SVG
    try:
        parser = etree.XMLParser(remove_blank_text=False, huge_tree=True)
        tree = etree.parse(str(svg_path), parser)
        svg_root = tree.getroot()
    except Exception as e:
        errors.append({"code": "missing_svg",
                       "message": f"{svg_path.name} parse error: {e}"})
        return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}

    # Build set of GlyphLayer chars present in SVG
    svg_glyph_chars: set[str] = set()
    svg_glyph_layers: dict[str, object] = {}
    for elem in svg_root.iter():
        if not isinstance(elem.tag, str):
            continue
        label = elem.get(f"{{{INKSCAPE_NS}}}label", "")
        if label.startswith("GlyphLayer-") and len(label) > len("GlyphLayer-"):
            char = label[len("GlyphLayer-"):]
            svg_glyph_chars.add(char)
            svg_glyph_layers[char] = elem

    glyphs_list = font_data.get("glyphs", [])

    # Check glyph_layer_missing: char in glyphs[] but no matching layer
    for char in glyphs_list:
        if char not in svg_glyph_chars:
            errors.append({
                "code": "glyph_layer_missing",
                "message": f"GlyphLayer-{char!r} not found in the font SVG",
            })

    # Check orphan_layer: layer exists but char not in glyphs[]
    glyphs_set = set(glyphs_list)
    for char in svg_glyph_chars:
        if char not in glyphs_set:
            warnings.append({
                "code": "orphan_layer",
                "message": f"GlyphLayer-{char!r} exists in SVG but '{char}' is not in glyphs[]",
            })

    # Check missing_advance: char in glyphs[] but no entry in horiz_adv_x
    horiz_adv = font_data.get("horiz_adv_x", {})
    for char in glyphs_list:
        if char not in horiz_adv:
            warnings.append({
                "code": "missing_advance",
                "message": f"no horiz_adv_x entry for '{char}' (will use default)",
            })

    # Per-glyph layer checks: path_no_style, unsupported_feature
    for char, layer_elem in svg_glyph_layers.items():
        for node in layer_elem.iter():
            if not isinstance(node.tag, str):
                continue
            local = etree.QName(node.tag).localname

            # unsupported_feature: <use> element
            if local == "use":
                errors.append({
                    "code": "unsupported_feature",
                    "message": f"<use> (clone) element found in GlyphLayer-{char}",
                })
            # unsupported_feature: inkscape:path-effect attribute
            if node.get(f"{{{INKSCAPE_NS}}}path-effect") is not None:
                errors.append({
                    "code": "unsupported_feature",
                    "message": f"inkscape:path-effect found in GlyphLayer-{char}",
                })
            # unsupported_feature: gradients
            if local in ("linearGradient", "radialGradient"):
                errors.append({
                    "code": "unsupported_feature",
                    "message": f"<{local}> found in GlyphLayer-{char}",
                })

            # path_no_style: path with no fill or stroke
            if local == "path":
                style_attr = node.get("style", "")
                fill_attr = node.get("fill")
                stroke_attr = node.get("stroke")
                has_fill_in_style = "fill" in style_attr
                has_stroke_in_style = "stroke" in style_attr
                has_style = has_fill_in_style or has_stroke_in_style
                has_standalone = fill_attr is not None or stroke_attr is not None
                if not has_style and not has_standalone:
                    errors.append({
                        "code": "path_no_style",
                        "message": (
                            f"path in GlyphLayer-{char} has neither fill nor stroke"
                        ),
                    })

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


# ---------------------------------------------------------------------------
# font validate
# ---------------------------------------------------------------------------

@font.command("validate")
@click.option("--font-dir", "font_dir", required=True, type=click.Path(),
              help="Font directory to validate.")
@click.pass_context
def font_validate(ctx, font_dir):
    """Check a font directory and return a structured validation report."""
    fdir = Path(font_dir)
    report = _validate_font(fdir)
    emit(ctx, report)


# ---------------------------------------------------------------------------
# font adjust-advances
# ---------------------------------------------------------------------------

@font.command("adjust-advances")
@click.option("--font-dir", "font_dir", required=True, type=click.Path())
@click.option("--padding", "padding", type=float, default=0.0, show_default=True,
              help="Add this value (SVG px) to every advance.")
@click.option("--scale", "scale", type=float, default=1.0, show_default=True,
              help="Multiply every advance by this factor (applied before padding).")
@click.option("--chars", "chars_csv", default=None,
              help="Comma-separated characters to adjust. If omitted, adjusts all.")
@click.option("--dry-run", is_flag=True, help="Print what would change without writing.")
@click.pass_context
def font_adjust_advances(ctx, font_dir, padding, scale, chars_csv, dry_run):
    """Adjust horizontal advance widths for glyphs in a font."""
    fdir = Path(font_dir)
    font_data = _load_font_json(fdir)

    target_chars: set[str] | None = None
    if chars_csv is not None:
        target_chars = {c.strip() for c in chars_csv.split(",") if c.strip()}

    horiz_adv = font_data.get("horiz_adv_x", {})
    adjusted: dict[str, dict] = {}

    new_horiz_adv = dict(horiz_adv)
    for char, before_val in horiz_adv.items():
        if target_chars is not None and char not in target_chars:
            continue
        after_val = round(float(before_val) * scale + padding, 1)
        if after_val != before_val:
            adjusted[char] = {"before": before_val, "after": after_val}
        new_horiz_adv[char] = after_val

    # Also adjust defaults when no specific chars selected
    new_default = font_data.get("horiz_adv_x_default")
    new_space = font_data.get("horiz_adv_x_space")
    if target_chars is None:
        before_default = font_data.get("horiz_adv_x_default")
        before_space = font_data.get("horiz_adv_x_space")
        # a null default stays null: the engine then advances each glyph by its
        # own width (lib/lettering/font.py _render_glyph), which already scales
        # with the glyph; there is no number to pad (P9-3d)
        new_default = (None if before_default is None
                       else round(float(before_default) * scale + padding, 1))
        new_space = (None if before_space is None
                     else round(float(before_space) * scale + padding, 1))
        if new_default != before_default:
            adjusted["__default__"] = {"before": before_default, "after": new_default}
        if new_space != before_space:
            adjusted["__space__"] = {"before": before_space, "after": new_space}

    if not dry_run:
        font_data["horiz_adv_x"] = new_horiz_adv
        if target_chars is None:
            font_data["horiz_adv_x_default"] = new_default
            font_data["horiz_adv_x_space"] = new_space
        _save_font_json(fdir, font_data)

    emit(ctx, {"adjusted": adjusted, "dry_run": dry_run})


_PROTECTED_FIELDS = {"horiz_adv_x", "glyphs"}


# ---------------------------------------------------------------------------
# font set-field
# ---------------------------------------------------------------------------

@font.command("set-field")
@click.option("--font-dir", "font_dir", required=True, type=click.Path())
@click.option("--key", "key", required=True, help="Top-level key in font.json to set.")
@click.option("--value", "value", required=True,
              help="Value to set (parsed as JSON; falls back to plain string).")
@click.pass_context
def font_set_field(ctx, font_dir, key, value):
    """Set a single top-level key in font.json."""
    if key in _PROTECTED_FIELDS:
        raise UserError(
            f"'{key}' cannot be set via set-field (use a dedicated command)."
        )
    fdir = Path(font_dir)
    font_data = _load_font_json(fdir)

    # Parse value as JSON; fall back to plain string
    try:
        parsed_value = json.loads(value)
    except (json.JSONDecodeError, ValueError):
        parsed_value = value

    before = font_data.get(key)
    font_data[key] = parsed_value
    _save_font_json(fdir, font_data)
    emit(ctx, {"key": key, "before": before, "after": parsed_value})


# font align: the logic is font._run_align (font import --align runs it too).
@font.command("align")
@click.option("--font-dir", "font_dir", required=True, type=click.Path(exists=True, file_okay=False),
              help="Font directory (font.json + ltr.svg), e.g. from `font import`.")
@click.option("--baseline/--no-baseline", "do_baseline", default=True, show_default=True,
              help="Put every letter on the baseline by its shape: flat feet on the line, flat "
                   "tops on the measured cap/x-height line, round letters centred on their band, "
                   "descenders hung from the x-height.")
@click.option("--spacing/--no-spacing", "do_spacing", default=None,
              help="Set side bearings, advances, word space and kerning pairs. "
                   "Default on, off for fonts with a 'script' keyword (joined letters).")
@click.option("--gap-mm", "gap_mm", type=float, default=None,
              help="Gap between letter boxes. Default: the shipped fonts' median, "
                   "0.097 × cap height.")
@click.option("--kern-closure", "closure", type=float, default=None,
              help="Share of the extra room two facing letters leave (A|V, T|o) that kerning "
                   "takes back, 0-1. Default: the shipped fonts' median 0.459; 0 = no kerning.")
@click.option("--dry-run", is_flag=True, help="Report the plan; write nothing.")
@click.pass_context
def font_align(ctx, font_dir, do_baseline, do_spacing, gap_mm, closure, dry_run):
    """Align a font built from separate letter files: one baseline, even spacing, kerning.

    Every height is measured from the font's own letters (H/E/... for caps,
    x/z/n/... for x-height, h/k/l for ascenders), so nothing assumes a
    proportion. Letters the rules don't know (symbols, marks below) are kept
    where they were and listed under `kept`. Run it again after adding glyphs.
    """
    if closure is not None and not 0 <= closure <= 1:
        raise UserError("--kern-closure must be between 0 and 1")
    emit(ctx, _run_align(Path(font_dir), do_baseline, do_spacing, gap_mm, closure, dry_run))
