"""Compose text from an Ink/Stitch font directory into stitchable elements.

Ink/Stitch fonts are PRE-DIGITIZED: every glyph layer contains finished
satin/stroke elements with their params. Lettering is therefore layout,
not digitization — copy glyph elements, kern, scale, place on a baseline.

Engine contract (readers cited — the format is the engine's, not ours):
* glyph layers — lib/lettering/font_variant.py: groups labeled
  "GlyphLayer-<char>" (NFC-normalized), one per character.
* baseline — lib/lettering/glyph.py _process_baseline: the SVG guide
  labeled "baseline" (we reuse font_format/svg_build._get_font_baseline_y).
* metrics — font.json: horiz_adv_x (per-char advance, falls back to
  horiz_adv_x_default, then to the glyph's right edge), horiz_adv_x_space,
  kerning_pairs (advance REDUCTION, SVG hkern semantics), leading (line
  height), size (mm at scale 1), min/max_scale
  (satin params are physical mm and do not scale with geometry — that is
  WHY fonts carry scale limits), default_variant.
* shipped fonts live under <binary>/../Resources/fonts/src, each file
  optionally .xz-compressed (font.json.xz, ltr.svg.xz).

Shipped fonts are NOT laid out here: the engine does that itself
(embroidery/lettering_engine.py), because it also handles ligatures,
right-to-left text, commands, clips, markers and the upgrade of old params.
This module composes the fonts the engine cannot look up by name: a font
folder, or a custom font. It lays out one character at a time.

Scaling multiplies geometry only. Params like zigzag_spacing_mm stay
physical — correct: density shouldn't change with letter size — which is
exactly what makes exceeding the font's scale range a real warning.
"""

from __future__ import annotations

import json
import lzma
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from lxml import etree

from cli_anything_inkstitch.errors import UserError
from cli_anything_inkstitch.svg.attrs import INKSCAPE_NS  # noqa: E402,F401  one namespace constant
from cli_anything_inkstitch.svg.attrs import SVG_NS  # noqa: E402,F401  one namespace constant
from cli_anything_inkstitch.svg.units import PIXELS_PER_MM as PX_PER_MM  # noqa: E402,F401  one scale authority
LABEL = f"{{{INKSCAPE_NS}}}label"


@dataclass
class Glyph:
    char: str
    elements: list          # etree elements, transforms baked, as-authored coords
    min_x: float
    width: float
    commands: int = 0       # attached commands this module does not carry over


@dataclass
class Font:
    name: str
    dir: Path
    meta: dict
    baseline_y: float
    glyphs: dict[str, Glyph] = field(default_factory=dict)

    @property
    def size_mm(self) -> float:
        return float(self.meta.get("size") or 10.0)

    @property
    def leading(self) -> float:
        return float(self.meta.get("leading") or self.meta.get("units_per_em") or 30.0)


def _read_maybe_xz(base: Path) -> bytes | None:
    if base.exists():
        return base.read_bytes()
    xz = base.with_name(base.name + ".xz")
    if xz.exists():
        return lzma.open(xz).read()
    return None


def shipped_fonts_dir(binary_path: str | None) -> Path | None:
    """The fonts the installed Ink/Stitch ships, where the engine itself looks.

    Engine reader: lib/lettering/paths.py (``get_bundled_dir("fonts")`` +
    ``src``), via lib/utils/paths.py ``get_bundled_dir``: in the frozen
    binary that is ``_MEIPASS/../fonts/src`` on Linux and Windows (the
    executable sits in ``<extension>/bin``, so ``<extension>/fonts/src``) and
    ``_MEIPASS/../Resources/fonts/src`` on macOS. Only the macOS shape used to
    be checked, so Linux listed 0 of the 140 shipped fonts (P1-9).
    """
    if not binary_path:
        return None
    exe = Path(binary_path).resolve()
    # Linux / Windows release layout: <extension>/bin/inkstitch -> <extension>/fonts/src
    cand = exe.parent.parent / "fonts" / "src"
    if cand.is_dir():
        return cand
    # macOS app bundle: …/Contents/MacOS/inkstitch -> …/Contents/Resources/fonts/src
    for up in exe.parents:
        cand = up / "Resources" / "fonts" / "src"
        if cand.is_dir():
            return cand
    return None


def custom_fonts_dir() -> Path:
    """Our own fonts (e.g. ES-digitized client fonts from `font import-sheet`): $INKSTITCH_CUSTOM_FONTS, else
    ~/.local/share/inkstitch-fonts. Private by location: client fonts are often licensed type."""
    import os
    return Path(os.environ.get("INKSTITCH_CUSTOM_FONTS")
                or Path.home() / ".local" / "share" / "inkstitch-fonts")


def resolve_font(name_or_dir: str, binary_path: str | None = None) -> Path:
    p = Path(name_or_dir)
    if p.is_dir():
        return p
    custom = custom_fonts_dir()
    if (custom / name_or_dir).is_dir():
        return custom / name_or_dir
    shipped = shipped_fonts_dir(binary_path)
    if shipped and (shipped / name_or_dir).is_dir():
        return shipped / name_or_dir
    # The font's display name, as `font fonts` lists it and as the engine's
    # Batch Lettering takes it (lib/lettering/utils.py get_font_by_name matches
    # font.json "name"). Brands and --like used to need the directory name.
    for base in (custom, shipped):
        if base and Path(base).is_dir():
            hit = [f for f in _list_dir(Path(base), "") if f.get("name") == name_or_dir]
            if hit:
                return Path(base) / hit[0]["font"]
    raise FileNotFoundError(
        f"font {name_or_dir!r} is neither a directory nor a shipped font"
        + (f" (searched {shipped})" if shipped else " (no shipped fonts found)"))


def list_fonts(binary_path: str | None) -> list[dict]:
    out = []
    for source, base in (("custom", custom_fonts_dir()), ("shipped", shipped_fonts_dir(binary_path))):
        if base and Path(base).is_dir():
            out += _list_dir(Path(base), source)
    return out


def _list_dir(shipped: Path, source: str) -> list[dict]:
    out = []
    for d in sorted(shipped.iterdir()):
        raw = _read_maybe_xz(d / "font.json") if d.is_dir() else None
        if not raw:
            continue
        try:
            meta = json.loads(raw)
        except ValueError:
            continue
        out.append({"font": d.name, "name": meta.get("name"), "source": source,
                    "size_mm": meta.get("size"),
                    "glyphs": len(meta.get("glyphs") or []),
                    "scale": [meta.get("min_scale"), meta.get("max_scale")]})
    return out


def _compose_ctm(elem, stop):
    """Cumulative transform from `stop`'s children down to elem, baked order."""
    from cli_anything_inkstitch.svg.geometry import (
        IDENTITY,
        matrix_multiply,
        parse_transform,
    )
    chain = []
    cur = elem
    while cur is not None and cur is not stop:
        chain.append(cur)
        cur = cur.getparent()
    m = IDENTITY
    for node in reversed(chain):
        t = node.get("transform")
        if t:
            m = matrix_multiply(m, parse_transform(t))
    return m


def paint_glyphs(elements, color: str) -> None:
    """Give composed glyph paths one thread colour. The engine sews a fill in its fill colour and
    everything else in its stroke colour (lib/elements/satin_column.py and stroke.py `color`,
    fill_stitch.py `color`), so a glyph keeps the kind of paint it has; one with neither (many
    shipped satins) gets a stroke."""
    from cli_anything_inkstitch.svg.attrs import engine_bool, get_inkstitch
    from cli_anything_inkstitch.svg.elements import _style_dict, has_fill, has_stroke
    for el in elements:
        fill = has_fill(el) and not engine_bool(get_inkstitch(el, "satin_column"))
        stroke = has_stroke(el) or not fill
        style = _style_dict(el)
        style["fill"] = color if fill else "none"
        style["stroke"] = color if stroke else "none"
        el.set("style", ";".join(f"{k}:{v}" for k, v in style.items()))


PAINT_PROPS = ("fill", "fill-opacity", "fill-rule", "stroke", "stroke-width",
               "stroke-opacity", "stroke-dasharray")


def inherit_paint(el, source, stop) -> None:
    """Write onto `el` the paint that `source` inherits from its groups, up to and including `stop`.

    The engine keeps a glyph's groups with their style (lib/lettering/glyph.py _process_group copies
    each group), so its paths inherit it. 17 shipped fonts set `fill:none` only there: a path copied
    without it sews as a solid fill in the default black."""
    from cli_anything_inkstitch.svg.elements import _style_dict
    own = _style_dict(source)
    found = {}
    for prop in PAINT_PROPS:
        if own.get(prop) or source.get(prop):
            continue
        node = source
        while node is not stop:
            node = node.getparent()
            if node is None:
                break
            value = _style_dict(node).get(prop) or node.get(prop)
            if value:
                found[prop] = value
                break
    if found:
        el.set("style", ";".join(f"{k}:{v}" for k, v in {**own, **found}.items()))


def scale_stroke(el, factor: float) -> None:
    """Scale a declared stroke width with the geometry, as the engine reads it: declared width times
    the transform's scale (lib/elements/element.py stroke_width)."""
    from cli_anything_inkstitch.svg.elements import _style_dict
    from cli_anything_inkstitch.svg.units import _set_style, parse_doc_length_px
    declared = _style_dict(el).get("stroke-width") or el.get("stroke-width")
    px = parse_doc_length_px(declared) if declared else None
    if px is not None and abs(factor - 1.0) > 1e-9:
        _set_style(el, "stroke-width", f"{px * factor:.6g}")


def load_meta(font_dir: str | Path) -> dict:
    raw = _read_maybe_xz(Path(font_dir) / "font.json")
    return json.loads(raw) if raw else {}


def _variant_svgs(font_dir: Path, variant: str) -> list[bytes]:
    """The SVG(s) of one variant: `<variant>.svg`, or every SVG in a folder of that name (engine
    reader: lib/lettering/font_variant.py _get_variant_file_paths). The engine takes a folder's files in
    disk order (os.listdir), and a glyph in two of them from the last; by name here, so a font folder
    sews the same on every computer."""
    names = [variant, "→", "ltr", "rtl"]
    for name in names:
        raw = _read_maybe_xz(font_dir / f"{name}.svg")
        if raw:
            return [raw]
        folder = font_dir / name
        if folder.is_dir():
            files = sorted(f for f in folder.iterdir() if f.name.endswith((".svg", ".svg.xz")))
            if files:
                return [lzma.open(f).read() if f.name.endswith(".xz") else f.read_bytes()
                        for f in files]
    return []


def has_baseline(svg: bytes) -> bool:
    return b'inkscape:label="baseline"' in svg


def _flat_bottom(font: Font) -> float:
    """Where the letters stand, for a font that marks no baseline: the foot of a flat-footed capital,
    else the usual foot of its glyphs."""
    from statistics import median

    from cli_anything_inkstitch.svg.geometry import path_bbox
    feet = {c: max((b[3] for b in (path_bbox(e.get("d")) for e in g.elements) if b), default=0.0)
            for c, g in font.glyphs.items()}
    return next((feet[c] for c in "HEAIMNT" if c in feet), median(feet.values()) if feet else 0.0)


def load_font(font_dir: str | Path) -> Font:
    from cli_anything_inkstitch.font_format.svg_build import _get_font_baseline_y
    from cli_anything_inkstitch.svg.units import document_scale
    font_dir = Path(font_dir)
    meta = load_meta(font_dir)
    svgs = _variant_svgs(font_dir, meta.get("default_variant") or "ltr")
    if not svgs:
        raise UserError(f"no variant SVG in {font_dir}")
    font = None
    for raw in svgs:
        tree = etree.ElementTree(etree.fromstring(raw, etree.XMLParser(huge_tree=True)))
        # The engine reads glyphs and the baseline guide in px, through the page's viewBox (lib/lettering/
        # font_variant.py _apply_transforms: composed_transform; lib/svg/guides.py InkscapeGuide._parse).
        sx, sy = document_scale(tree.getroot()) or (1.0, 1.0)
        baseline = _get_font_baseline_y(tree) * sy
        if font is None:
            font = Font(name=meta.get("name") or font_dir.name, dir=font_dir,
                        meta=meta, baseline_y=baseline)
        # each file of a folder font has its own page and baseline: bring them all to the first one's
        _load_glyphs(font, tree, (sx, 0.0, 0.0, sy, 0.0, font.baseline_y - baseline))
    if not any(has_baseline(raw) for raw in svgs):
        font.baseline_y = _flat_bottom(font)
    return font


def _load_glyphs(font: Font, tree, page) -> None:
    """Add a font SVG's glyphs to `font`; `page` takes its user units to px."""
    from cli_anything_inkstitch.svg.commands import CONNECTION_END
    from cli_anything_inkstitch.svg.geometry import matrix_multiply, path_bbox, transform_d
    for layer in tree.getroot().iter(f"{{{SVG_NS}}}g"):
        label = layer.get(LABEL) or ""
        if not label.startswith("GlyphLayer-"):
            continue
        char = unicodedata.normalize("NFC", label[len("GlyphLayer-"):])
        elements = []
        xs: list[float] = []
        commands = 0
        for node in layer.iter(f"{{{SVG_NS}}}path"):
            if not node.get("d"):
                continue
            if node.get(CONNECTION_END):    # a command's connector, not art (glyph.py _process_bbox)
                commands += 1
                continue
            copy = etree.fromstring(etree.tostring(node))
            inherit_paint(copy, node, layer)
            m = matrix_multiply(page, _compose_ctm(node, None))
            copy.set("d", transform_d(copy.get("d"), m))
            copy.attrib.pop("transform", None)
            scale_stroke(copy, abs(m[0] * m[3] - m[1] * m[2]) ** 0.5)
            bb = path_bbox(copy.get("d"))
            if bb is not None:
                xs.extend([bb[0], bb[2]])
            elements.append(copy)
        if not elements or not xs:
            continue
        font.glyphs[char] = Glyph(char=char, elements=elements, min_x=min(xs),
                                  width=max(xs) - min(xs), commands=commands)


@dataclass
class Placement:
    elements: list          # the sewn paths, in px, transforms baked
    warnings: list[str]
    width_px: float
    height_px: float
    dropped_commands: int
    nodes: list = field(default_factory=list)   # what to insert: groups holding `elements`, or `elements`
    defs: list = field(default_factory=list)    # clips, markers and symbols the nodes refer to


TRIM_MODES = ("none", "glyph", "word", "line")


def fit_scale(meta: dict, size_mm: float, height_mm: float | None) -> tuple[float, list[str]]:
    """(scale, warnings) for a letter height."""
    scale = 1.0 if height_mm is None else height_mm / size_mm
    warnings = []
    lo, hi = meta.get("min_scale"), meta.get("max_scale")
    if lo and scale < float(lo) - 1e-9:
        warnings.append(
            f"scale {scale:.2f} is below the font's minimum {lo} — satin "
            "params are physical mm and do not shrink with the letters; "
            "expect over-dense columns")
    if hi and scale > float(hi) + 1e-9:
        warnings.append(
            f"scale {scale:.2f} exceeds the font's maximum {hi} — columns "
            "get wide while density stays fixed; expect gappy satin")
    return scale, warnings


def trim_mode(meta: dict, trim: str | None) -> str:
    trim = (trim or meta.get("trim") or "none").lower()
    if trim not in TRIM_MODES:
        raise ValueError(f"trim must be one of {TRIM_MODES}, not {trim!r}")
    return trim


def mark_trims(placed: list, ends: dict[str, list[int]], trim: str) -> None:
    """trim_after on the last path of each letter, word or line; nothing follows the last one."""
    from cli_anything_inkstitch.svg.attrs import INKSTITCH_PREFIX
    if trim == "none":
        return
    for i in set(ends[trim]) - {len(placed) - 1}:
        placed[i].set(f"{INKSTITCH_PREFIX}trim_after", "true")


def compose(font: Font, text: str, *, height_mm: float | None = None,
            at_px: tuple[float, float] = (0.0, 0.0),
            tracking_em: float = 0.0, trim: str | None = None) -> Placement:
    """Lay out `text` (\\n = new line) starting its baseline at `at_px`.

    tracking_em: extra space between letters, on top of the font's own spacing.
    trim: 'glyph' trims after every letter, 'word' after each word, 'line' after each line, 'none' never
    (Ink/Stitch's trim_after on the last element of each). None = the font's own "trim" key, else 'none'.
    ES-digitized fonts trim after every letter (2026-11-17: their jumps between letters were left untrimmed)."""
    from cli_anything_inkstitch.embroidery.font_fit import cased
    from cli_anything_inkstitch.svg.geometry import transform_d
    meta = font.meta
    scale, warnings = fit_scale(meta, font.size_mm, height_mm)
    trim = trim_mode(meta, trim)
    upe = float(meta.get("units_per_em") or 30.0)
    tracking = tracking_em * upe
    adv_map = meta.get("horiz_adv_x") or {}
    adv_default = meta.get("horiz_adv_x_default")
    kern = meta.get("kerning_pairs") or {}
    space_adv = float(meta.get("horiz_adv_x_space", 20))    # font.py word_spacing

    placed = []
    ends = {"glyph": [], "word": [], "line": []}   # index of each unit's last placed element
    missing: set[str] = set()
    max_x = 0.0
    dropped = 0
    lines = unicodedata.normalize("NFC", cased(meta, text)).split("\n")
    for line, chars in enumerate(lines):
        pen_x = 0.0
        for word in chars.strip().split(" "):
            prev_char = None
            for ch in word:
                glyph = font.glyphs.get(ch)
                if glyph is None:
                    missing.add(ch)
                    pen_x += space_adv
                    prev_char = None
                    continue
                # Engine layout (lib/lettering/font.py Font._render_glyph): kerning key "a b", legacy "ab";
                # min_x is the left side bearing, dropped for a word's first glyph, and the pen moves by
                # advance - min_x. `font align` writes fonts in that model.
                if prev_char is not None:
                    k = kern.get(f"{prev_char} {ch}")
                    pen_x += glyph.min_x + tracking - float(kern.get(prev_char + ch, 0.0) if k is None else k)
                # bake: translate within the font, then scale, then move to at_px
                m = (scale, 0.0, 0.0, scale, at_px[0] + (pen_x - glyph.min_x) * scale,
                     at_px[1] + (line * font.leading - font.baseline_y) * scale)
                for el in glyph.elements:
                    copy = etree.fromstring(etree.tostring(el))
                    copy.set("d", transform_d(copy.get("d"), m))
                    scale_stroke(copy, scale)
                    placed.append(copy)
                ends["glyph"].append(len(placed) - 1)
                dropped += glyph.commands
                max_x = max(max_x, pen_x + glyph.width)
                right_edge = glyph.width + glyph.min_x if adv_default is None else float(adv_default)
                pen_x += float(adv_map.get(ch, right_edge)) - glyph.min_x
                prev_char = ch
            if placed:
                ends["word"].append(len(placed) - 1)
            pen_x += space_adv
        if placed:
            ends["line"].append(len(placed) - 1)
    mark_trims(placed, ends, trim)
    if missing:
        warnings.append("glyphs not in this font (skipped): "
                        + "".join(sorted(missing)))
    if dropped:
        warnings.append(f"{dropped} command(s) attached to the font's letters were not carried over")
    return Placement(elements=placed, warnings=warnings,
                     width_px=max_x * scale,
                     height_px=((len(lines) - 1) * font.leading + upe) * scale,
                     dropped_commands=dropped, nodes=placed)
