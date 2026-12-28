"""Set text in a font with Ink/Stitch's own lettering (AU-1; font folders too, AU-1a).

`font compose` used to copy glyph paths out of the font SVG itself. Against the
engine's Batch Lettering, 21 of the 140 shipped fonts then sewed differently and
9 did not load at all, all without an error. What was missed is what the engine
does while it renders a text (lib/lettering/font.py render_text): it keeps the
style of a glyph's groups, applies the page's viewBox, reads folder fonts, forces
letter case, joins ligatures and Arabic shapes, reverses right-to-left text,
carries commands, clips and markers, and upgrades params of old font files
(lib/update.py). So the engine renders the text here, and this module only
places the result in the design.

Engine contract (lib/extensions/batch_lettering.py): --file-formats=svg writes
the document with the lettering appended to the root, as
  <g inkstitch:lettering=…>          settings (generate_stitch_plan)
    <g transform="scale(…)">         the scale, clamped to the font's range
      <g inkstitch:letter-group="line"> <g …="word"> <g …="glyph">
(lib/lettering/font.py _render_line, _render_glyph), its first baseline at y = 0.
The scale is only that transform, so it is replaced by the exact one asked for.

Batch Lettering takes a font by name, from its own fonts and three folders of the
user's (lib/lettering/paths.py get_font_paths), not from a path. A font folder is
therefore copied, under a name nobody else has, into `~/.inkstitch/fonts` of a
temporary home that only that engine run sees; the user's own folders are not touched.
"""

from __future__ import annotations

import io
import json
import re
import secrets
import shutil
import tempfile
import unicodedata
import zipfile
from pathlib import Path

from lxml import etree

from cli_anything_inkstitch.svg.cascade import specified
from cli_anything_inkstitch.embroidery.lettering import (
    LABEL,
    PX_PER_MM,
    Placement,
    _variant_svgs,
    fit_scale,
    has_baseline,
    inherit_paint,
    load_font,
    load_meta,
    mark_trims,
    shipped_fonts_dir,
    trim_mode,
)
from cli_anything_inkstitch.svg.attrs import INKSTITCH_PREFIX, SVG_NS

LETTER_GROUP = f"{INKSTITCH_PREFIX}letter-group"
SEPARATOR = "\x1f"      # between texts; ours is one text, whose line breaks must stay in it
_URL = re.compile(r"url\(\s*['\"]?#([^)'\"]+)['\"]?\s*\)")


def is_shipped(font_dir: Path, binary: str | None) -> bool:
    shipped = shipped_fonts_dir(binary)
    return shipped is not None and Path(font_dir).resolve().parent == shipped.resolve()


def split_missing(meta: dict, text: str, names=None) -> tuple[str, list[str]]:
    """The text as the engine will read it, with a space for each character the font can't write.

    The engine sews the font's default glyph there instead, often a box, and says nothing
    (lib/lettering/font.py _get_word_glyphs). A character counts as present when any glyph name
    holds it: names can be ligatures or carry a shape ("ا.fina", font_variant.py get_next_glyph). `names`: the glyphs of a font whose font.json may not list them."""
    from cli_anything_inkstitch.embroidery.font_fit import cased
    text = unicodedata.normalize("NFC", cased(meta, text))
    have = {c for name in (meta.get("glyphs") if names is None else names) or []
            for c in unicodedata.normalize("NFC", name if len(name) == 1 else name.split(".")[0])}
    if not have:
        return text, []
    missing = sorted({c for c in text if not c.isspace() and c not in have})
    return "".join(" " if c in missing else c for c in text), missing


def _render(binary: str, font_name: str, text: str, spacing_mm: float, env: dict | None = None):
    from cli_anything_inkstitch.binary import run_extension_full
    from cli_anything_inkstitch.embroidery.batch import BLANK_SVG
    from cli_anything_inkstitch.engine_output import EngineOutputError, check_zip
    with tempfile.TemporaryDirectory() as tmp:
        svg = Path(tmp) / "blank.svg"
        svg.write_text(BLANK_SVG, encoding="utf-8")
        out, err = run_extension_full(
            binary, "batch_lettering", str(svg), capture_stdout=True, timeout=600, env=env,
            args={"text": text, "separator": SEPARATOR, "font": font_name, "scale": 100,
                  "letter_spacing": spacing_mm, "file-formats": "svg"})
    name = check_zip(out, ["svg"], err, extension="batch_lettering")[0]
    root = etree.fromstring(zipfile.ZipFile(io.BytesIO(out)).read(name),
                            etree.XMLParser(huge_tree=True))
    lettering = root.find(f"{{{SVG_NS}}}g[@{INKSTITCH_PREFIX}lettering]")
    if lettering is None or len(lettering) != 1:
        raise EngineOutputError("batch_lettering", "no lettering group in its SVG", err)
    return root, lettering


# lib/lettering/font_variant.py FontVariant.VARIANT_TYPES and LEGACY_VARIANT_TYPES
VARIANT_NAMES = {"ltr", "rtl", "ttb", "btt", "→", "←", "↓", "↑"}


def _not_the_font(folder: str, names: list[str]) -> list[str]:
    """copytree's `ignore`: a font folder can sit among anything, so take its SVGs only."""
    return [n for n in names if not n.endswith((".svg", ".svg.xz"))
            and not (n in VARIANT_NAMES and (Path(folder) / n).is_dir())]


def _render_folder(binary: str, font_dir: Path, meta: dict, text: str, spacing_mm: float):
    """_render for a font the engine has not got: see the module docstring."""
    from cli_anything_inkstitch.engine_output import EngineOutputError
    name = "cli-" + secrets.token_hex(8)
    with tempfile.TemporaryDirectory() as home:
        copy = Path(home) / ".inkstitch" / "fonts" / name
        shutil.copytree(font_dir, copy, ignore=_not_the_font)
        # the engine reads font.json before font.json.xz (lib/lettering/font.py _load_metadata)
        (copy / "font.json").write_text(json.dumps({**meta, "name": name}), encoding="utf-8")
        # os.path.expanduser: HOME, on Windows USERPROFILE
        root, lettering = _render(binary, name, text, spacing_mm,
                                  env={"HOME": home, "USERPROFILE": home})
    # The engine drops a glyph it cannot read, a guide without `orientation` or a path without `d`,
    # and says nothing (lib/lettering/font_variant.py _load_glyphs: except AttributeError: pass)
    sewn = {c for g in lettering.iter(f"{{{SVG_NS}}}g") if g.get(LETTER_GROUP) == "glyph"
            for c in unicodedata.normalize("NFC", g.get(LABEL) or "")}
    lost = sorted({c for c in text if not c.isspace()} - sewn)
    if lost:
        raise EngineOutputError("batch_lettering", f"left out {''.join(lost)}")
    return root, lettering


def _own_clips(root, lettering) -> list:
    """Give every clipped node a clip of its own, in document px. The engine reads a clip in the space
    of the node that uses it, which baking the transforms changes. It overwrites the clip's own
    transform with that node's (lib/svg/clip.py _clip_paths), so what it left there is not ours to keep."""
    from cli_anything_inkstitch.svg.geometry import ctm_for, matrix_multiply, parse_transform
    from cli_anything_inkstitch.svg.units import _set_style
    clips = {c.get("id"): c for c in root.iter(f"{{{SVG_NS}}}clipPath")}
    out = []
    for node in lettering.iter(f"{{{SVG_NS}}}g", f"{{{SVG_NS}}}path"):
        if not (node.get("clip-path") or "clip-path" in (node.get("style") or "")):
            continue
        ref = _URL.search(specified(node, "clip-path") or "")
        if not ref or ref.group(1) not in clips:
            continue
        clip = etree.fromstring(etree.tostring(clips[ref.group(1)]))
        clip.set("id", "let_clip_" + secrets.token_hex(3))
        clip.attrib.pop("transform", None)
        m = ctm_for(node)
        for child in clip.iterchildren(etree.Element):
            child.set("transform", "matrix(%s)" % ",".join(
                f"{v:.10g}" for v in matrix_multiply(m, parse_transform(child.get("transform")))))
        _set_style(node, "clip-path", f"url(#{clip.get('id')})")
        out.append(clip)
    return out


def compose_engine(binary: str, font_dir: Path, text: str, *, height_mm: float | None = None,
                    at_px: tuple[float, float] = (0.0, 0.0),
                    tracking_em: float = 0.0, trim: str | None = None) -> Placement:
    """lettering.compose, rendered by the engine: a font it ships, or a font folder."""
    from cli_anything_inkstitch.svg.commands import CONNECTION_END
    from cli_anything_inkstitch.svg.geometry import path_bbox
    from cli_anything_inkstitch.svg.units import scale_design
    meta = load_meta(font_dir)
    scale, warnings = fit_scale(meta, float(meta.get("size") or 10.0), height_mm)
    trim = trim_mode(meta, trim)
    folder = None if is_shipped(font_dir, binary) else load_font(font_dir)
    text, missing = split_missing(meta, text, folder and folder.glyphs)
    if missing:
        warnings.append("glyphs not in this font (skipped): " + "".join(missing))
    empty = Placement(elements=[], warnings=warnings, width_px=0.0, height_px=0.0, dropped_commands=0)
    if not text.strip():
        return empty
    spacing = tracking_em * float(meta.get("units_per_em") or 30.0) / PX_PER_MM
    root, lettering = (_render_folder(binary, Path(font_dir), meta, text, spacing) if folder
                       else _render(binary, meta["name"], text, spacing))
    # 4 shipped fonts mark no baseline; the engine then takes the page's top for it (glyph.py
    # _process_baseline) and the letters land a page too low
    svgs = _variant_svgs(Path(font_dir), meta.get("default_variant") or "ltr")
    drop = 0.0 if any(has_baseline(svg) for svg in svgs) else (folder or load_font(font_dir)).baseline_y
    lettering.set("transform", f"translate({at_px[0]:.10g},{at_px[1] - drop * scale:.10g}) scale({scale:.10g})")
    lettering[0].attrib.pop("transform", None)
    defs = _own_clips(root, lettering)
    for path in lettering.iter(f"{{{SVG_NS}}}path"):
        inherit_paint(path, path, lettering)
    # bakes the transforms and keeps what the engine reads from them: stroke widths, command targets
    scale_design(etree.ElementTree(root), 1.0)

    lines = list(lettering[0])
    elements, ends = [], {"glyph": [], "word": [], "line": []}
    for line in lines:
        for node in line.iter(f"{{{SVG_NS}}}path"):
            # command connectors and pattern or guide lines are not sewn (lib/marker.py has_marker)
            if node.get(CONNECTION_END) or "marker-start:url(#inkstitch-" in (node.get("style") or ""):
                continue
            unit = node.getparent()
            units = {}
            while unit is not lettering[0]:
                units.setdefault(unit.get(LETTER_GROUP), unit)
                unit = unit.getparent()
            for kind, group in units.items():
                if kind in ends:
                    if ends[kind] and ends[kind][-1][0] is group:
                        ends[kind].pop()
                    ends[kind].append((group, len(elements)))
            elements.append(node)
    if not elements:
        return empty
    mark_trims(elements, {k: [i for _, i in v] for k, v in ends.items()}, trim)
    boxes = [b for b in (path_bbox(e.get("d")) for e in elements) if b]
    used = {ref for line in lines for n in line.iter() if isinstance(n.tag, str)
            for value in n.attrib.values() for ref in [*_URL.findall(value), value.lstrip("#")]}
    for d in root.iterchildren(f"{{{SVG_NS}}}defs"):
        defs += [n for n in d.iterchildren(etree.Element) if n.get("id") in used]
    return Placement(elements=elements, warnings=warnings,
                     width_px=max(b[2] for b in boxes) - min(b[0] for b in boxes),
                     height_px=max(b[3] for b in boxes) - min(b[1] for b in boxes),
                     dropped_commands=0, nodes=lines, defs=defs)


def insert_placement(tree, group, placement: Placement) -> list[str]:
    """Put a placement into `group` with ids that are new to the document. Returns the sewn paths' ids."""
    from cli_anything_inkstitch.svg.commands import _defs
    sewn = set(map(id, placement.elements))
    renamed = {}
    nodes = [n for top in placement.nodes for n in top.iter() if isinstance(n.tag, str)]
    for node in nodes:
        new = ("let_" if id(node) in sewn else "letpart_") + secrets.token_hex(3)
        if node.get("id"):
            renamed[f"#{node.get('id')}"] = f"#{new}"
        node.set("id", new)
    for node in nodes:
        for key, value in node.attrib.items():      # connector ends: "#id"
            if value in renamed:
                node.set(key, renamed[value])
    group.extend(placement.nodes)
    if placement.defs:
        defs = _defs(tree)
        have = {n.get("id") for n in defs}
        defs.extend(d for d in placement.defs if d.get("id") not in have)
    return [el.get("id") for el in placement.elements]
