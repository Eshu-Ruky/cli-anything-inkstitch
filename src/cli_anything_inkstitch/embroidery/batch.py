"""Batch lettering: one machine file per name, each fitted to a size box (P6-1).

The lettering itself is the engine's: Ink/Stitch's Batch Lettering extension
(lib/extensions/batch_lettering.py BatchLettering) renders every text with
lib/lettering font.render_text and writes one file per text into a zip. It
takes ONE scale for the whole batch and clamps it to the font's
min_scale/max_scale (setup_scale), so it can't fit "BO" and "ALEXANDER" to
the same box. This module drives it twice:

1. measure: every name at one scale, decode each machine file's extents;
2. render: each name at the largest whole-percent scale that keeps the sewn
   design inside the box (names sharing a scale go in one engine call), and
   check the decoded extents again (pull compensation is physical mm, so
   size is only nearly proportional to scale: step down 1 % while over).

A name that only fits below the font's min_scale is sewn at min_scale and
reported as not fitting (the engine would clamp it anyway: satin params are
physical mm, so shrinking past the font's range packs the columns).

Engine contract (lib/extensions/batch_lettering.py __init__ / effect):
--text (texts joined by the separator; a literal "\\n" in the argument is a
newline), --separator (empty = newline), --font (font.json "name"),
--scale (int percent), --text-align left|center|right|block|letterspacing,
--trim off|line|word|glyph, --file-formats (comma list of pystitch
extensions or svg). Output: a zip on stdout, one file per non-empty text,
named f"{i:03d}-{alnum name[:8]}.{ext}" with i the text's index in --text
(generate_output_file), so files map back to names by that prefix.
"""

from __future__ import annotations

import csv
import io
import json
import math
import re
import tempfile
import zipfile
from pathlib import Path

from cli_anything_inkstitch.embroidery.lettering import _read_maybe_xz

# A blank px-unit document: the engine stitches everything in the SVG it is
# given, so the template must hold nothing but the lettering it adds.
BLANK_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" '
             'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
             'width="400mm" height="200mm" viewBox="0 0 1511.811 755.906">'
             '<g inkscape:groupmode="layer" id="layer1" inkscape:label="Layer 1"/></svg>')

ALIGNS = ("left", "center", "right", "block", "letterspacing")
TRIMS = ("off", "line", "word", "glyph")
FIT_SLACK_MM = 0.05          # decoded extents are 0.1 mm units: don't step down for rounding
CAP_REF = "H"                # a flat-topped, flat-footed capital: the cap height (P6-8b)
MAX_STEPS = 5                # 1 % steps down after a render that came out over the box


def font_meta(font_dir: Path) -> dict:
    """name, size and scale range from a font directory's font.json."""
    raw = _read_maybe_xz(Path(font_dir) / "font.json")
    if not raw:
        raise ValueError(f"{font_dir} has no font.json")
    meta = json.loads(raw)
    return {"dir": str(font_dir), "name": meta.get("name") or Path(font_dir).name,
            "size": meta.get("size"),
            "min_scale": float(meta.get("min_scale") or 0.0) or None,
            "max_scale": float(meta.get("max_scale") or 0.0) or None}


def read_names(path: str | Path, column: str | None = None) -> list[str]:
    """Names from a text file (one per line) or a CSV (a header row; the
    named column, else the first). Blank entries are dropped."""
    p = Path(path)
    text = p.read_text(encoding="utf-8-sig")
    if p.suffix.lower() == ".csv":
        rows = list(csv.reader(io.StringIO(text)))
        if not rows:
            return []
        header, body = rows[0], rows[1:]
        if column is None:
            idx = 0
        elif column in header:
            idx = header.index(column)
        else:
            raise ValueError(f"column {column!r} not in {header}")
        names = [r[idx] if idx < len(r) else "" for r in body]
    else:
        if column is not None:
            raise ValueError("--column only applies to a .csv file")
        names = text.splitlines()
    return [n.strip() for n in names if n.strip()]


def slug(name: str, limit: int = 32) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_")
    return s[:limit] or "name"


def clamp_pct(pct: float, meta: dict) -> int:
    lo = math.ceil(meta["min_scale"] * 100 - 1e-9) if meta.get("min_scale") else 1
    hi = math.floor(meta["max_scale"] * 100 + 1e-9) if meta.get("max_scale") else 10000
    return int(min(max(pct, lo), hi))


def run_engine(binary: str, texts: list[str], font_name: str, scale_pct: int,
               formats: list[str], align: str, trim: str,
               template: str | None = None) -> dict[int, dict[str, bytes]]:
    """One Batch Lettering call. Returns {index in texts: {ext: file bytes}}.

    `template`: an SVG (from place_on_template) the engine renders each name
    into, instead of the blank document."""
    from cli_anything_inkstitch.binary import run_extension_full
    from cli_anything_inkstitch.engine_output import check_zip
    if any("\n" in t for t in texts):
        raise ValueError("a name can't contain a line break")
    with tempfile.TemporaryDirectory() as tmp:
        svg = Path(tmp) / "blank.svg"
        svg.write_text(template or BLANK_SVG, encoding="utf-8")
        args = {"text": "\\n".join(texts), "separator": "", "font": font_name,
                "scale": int(scale_pct), "text-align": align, "trim": trim,
                "file-formats": ",".join(formats)}
        if template is not None:
            # TextAlongPath (lib/extensions/lettering_along_path.py): the name is
            # centred on the template's "batch lettering" path, its top on the line
            # (_get_baseline 'bottom' = the text hangs below the path).
            args["text-position"] = "center"
            args["vertical-text-position"] = "bottom"
        out, err = run_extension_full(binary, "batch_lettering", str(svg), args=args,
                                      capture_stdout=True, timeout=600)
    names = check_zip(out, formats, err, extension="batch_lettering")
    zf = zipfile.ZipFile(io.BytesIO(out))
    files: dict[int, dict[str, bytes]] = {}
    for n in names:
        m = re.match(r"(\d{3})-.*\.([A-Za-z0-9]+)$", n) or re.match(r"(\d{3})\.([A-Za-z0-9]+)$", n)
        if not m:
            continue
        data = zf.read(n)
        if m.group(2).lower() == "svg":
            data = bake_svg(data)
        files.setdefault(int(m.group(1)), {})[m.group(2).lower()] = data
    missing = [i for i in range(len(texts)) if i not in files]
    if missing:
        from cli_anything_inkstitch.engine_output import EngineOutputError
        raise EngineOutputError("batch_lettering",
                                f"no file for {', '.join(repr(texts[i]) for i in missing)}", err)
    return files


from cli_anything_inkstitch.svg.attrs import INKSCAPE_NS  # noqa: E402,F401  one namespace constant
from cli_anything_inkstitch.svg.attrs import SVG_NS  # noqa: E402,F401  one namespace constant
# The engine positions the lettering on the element labeled this
# (lib/extensions/batch_lettering.py generate_output_files:
# findone(".//*[@inkscape:label='batch lettering']")), then deletes it before
# stitching (generate_stitch_plan), so the line itself never sews.
POSITION_LABEL = "batch lettering"
LINE_SLACK_MM = 20.0         # auto line is the box width plus this: see place_on_template


def place_on_template(svg_text: str, *, max_w: float | None, max_h: float | None,
                      gap_mm: float) -> tuple[str, dict]:
    """Prepare a design (a cap logo) for the engine to render each name into.

    The engine's Batch Lettering stitches whatever document it is given and
    lays the name along a path labeled "batch lettering" with TextAlongPath
    (lib/extensions/lettering_along_path.py). If the design has no such path,
    a straight one is added, centred under the art, `gap_mm` below its bottom
    (the name's top sits on it: vertical position 'bottom'), before the art in
    document order so the name sews first (cap order: bottom up).

    Silent failure guarded here: get_start_position puts the name at
    (path length - name width) / 2, and a NEGATIVE distance makes shapely's
    interpolate count from the far end, so a name longer than the line sews
    its first letter at the right end, on top of the rest (seen on the cap
    gate: "McKenzie" became "cK..." with the M over the logo). The auto line
    is the box width + LINE_SLACK_MM, and the box is what every name is
    fitted to. A design's own path is checked the same way in batch().

    Needs a px-unit document (viewBox in px, svg/units.py document_scale 1):
    TextAlongPath measures glyphs in px and converts to the document unit, the
    path in user units. Returns (svg text, info) with info holding the line's
    length in mm ("line_mm") and whether it was added ("added").
    """
    from lxml import etree
    from cli_anything_inkstitch.svg.units import art_bbox, document_scale
    from cli_anything_inkstitch.svg.geometry import element_bbox_in_root

    root = etree.fromstring(svg_text.encode("utf-8"))
    scale = document_scale(root)
    if scale is not None and (abs(scale[0] - 1) > 0.01 or abs(scale[1] - 1) > 0.01):
        raise ValueError(f"the template is not a px-unit document (user unit = {scale[0]:.3f} px):"
                         " the engine's text-along-path mixes px and user units there")
    from cli_anything_inkstitch.svg.units import PIXELS_PER_MM
    mm = PIXELS_PER_MM                                # px per mm
    existing = root.xpath(f".//*[@inkscape:label='{POSITION_LABEL}']",
                          namespaces={"inkscape": INKSCAPE_NS})
    if existing:
        bb, _ = element_bbox_in_root(existing[0])
        line_mm = (max(bb[2] - bb[0], bb[3] - bb[1]) / mm) if bb else 0.0
        return svg_text, {"added": False, "line_mm": round(line_mm, 2), "length_is": "at least"}
    if max_w is None:
        raise ValueError("a template without a 'batch lettering' path needs --max-width-mm")
    art = art_bbox(etree.ElementTree(root))
    if art is None:
        raise ValueError("the template has no art to place the name under")
    cx = (art[0] + art[2]) / 2
    y = art[3] + gap_mm * mm
    half = (max_w + LINE_SLACK_MM) / 2 * mm
    # Sew the name FIRST: the engine puts the lettering where the path is
    # (generate_stitch_plan inserts it at the path's index), and on a cap the
    # bottom of the design sews first so the fabric is pushed up, away from
    # the bill (embroidery/sequence.py cap order, skill cap-digitizing). It
    # also joins the name to the design's first colour block when they share
    # a thread (the gate's navy name after the snow block cost a colour change).
    path = etree.Element(f"{{{SVG_NS}}}path")
    skip = {"metadata", "defs", "namedview", "style", "title", "desc", "script"}
    first_art = next((i for i, c in enumerate(root) if isinstance(c.tag, str)
                      and etree.QName(c.tag).localname not in skip), len(root))
    root.insert(first_art, path)
    path.set("id", "batch_lettering_line")
    path.set(f"{{{INKSCAPE_NS}}}label", POSITION_LABEL)
    path.set("style", "fill:none;stroke:#000000;stroke-width:0.26")
    path.set("d", f"M {cx - half:.3f},{y:.3f} L {cx + half:.3f},{y:.3f}")
    # grow the canvas so the name lands on it (the machine file doesn't care;
    # the SVG output is for people)
    need = y + (max_h if max_h else 30.0) * mm + 5 * mm
    vb = [float(v) for v in (root.get("viewBox") or "").replace(",", " ").split()] or None
    if vb and len(vb) == 4 and vb[1] + vb[3] < need:
        grow = need - (vb[1] + vb[3])
        root.set("viewBox", f"{vb[0]:g} {vb[1]:g} {vb[2]:g} {vb[3] + grow:.3f}")
        h = root.get("height")
        m = re.match(r"\s*([0-9.]+)\s*([a-z%]*)\s*$", h or "")
        if m and m.group(2) in ("", "px"):
            root.set("height", f"{float(m.group(1)) + grow:.3f}")
        elif m and m.group(2) == "mm":
            root.set("height", f"{float(m.group(1)) + grow / mm:.3f}mm")
    out = etree.tostring(root, encoding="unicode")
    return out, {"added": True, "line_mm": round(2 * half / mm, 2), "length_is": "exact",
                 "gap_mm": gap_mm}


def bake_svg(data: bytes) -> bytes:
    """Fold the engine's transforms into the SVG it wrote (CLAUDE.md rule 5).

    Batch Lettering leaves each glyph as a group under scale(font scale) and
    the TextAlongPath placement matrix (lib/extensions/lettering_along_path.py
    transform_glyphs), so every satin's raw `d` is in unscaled font units.
    Our raw-d readers (lint's satin widths, the editor) then misread them:
    on the gate's 36 % script name lint reported 20 mm satin stitches where
    the decoded file's longest stitch was 3.1 mm. svg/units.py scale_design at
    1.0 bakes the transforms while keeping what the engine reads from them
    (stroke width x stroke_scale, command marker targets); the stitch plan is
    unchanged (tests/test_batch_lettering.py TestTemplate)."""
    from lxml import etree
    from cli_anything_inkstitch.svg.units import scale_design
    tree = etree.ElementTree(etree.fromstring(data))
    scale_design(tree, 1.0)
    return etree.tostring(tree.getroot(), xml_declaration=True, encoding="UTF-8")


def extents_mm(data: bytes, ext: str) -> dict:
    """Decoded size and stitch count of one machine file."""
    from cli_anything_inkstitch.engine_output import decode_machine_file
    with tempfile.NamedTemporaryFile(suffix="." + ext, delete=False) as f:
        f.write(data)
        path = f.name
    try:
        d = decode_machine_file(path, ext)
    finally:
        Path(path).unlink(missing_ok=True)
    bb = d.get("bounding_box") or {}
    return {"width_mm": bb.get("width_mm", 0.0), "height_mm": bb.get("height_mm", 0.0),
            "stitches": d.get("stitches", 0)}


def fits(ext: dict, max_w: float | None, max_h: float | None) -> bool:
    return ((max_w is None or ext["width_mm"] <= max_w + FIT_SLACK_MM)
            and (max_h is None or ext["height_mm"] <= max_h + FIT_SLACK_MM))


def batch(binary: str, names: list[str], meta: dict, *, max_w: float | None,
          max_h: float | None, formats: list[str], align: str = "center",
          trim: str = "off", template: str | None = None,
          line_mm: float | None = None, height_by: str = "extent") -> list[dict]:
    """Fit and render every name. Returns one row per name:
    {name, scale_pct, fits, width_mm, height_mm, stitches, files: {ext: bytes}, warning?}.

    With `template` (place_on_template's SVG) each name is still measured and
    fitted alone, then rendered once more into the template at its final
    scale: those files hold the design plus the name, and the row gains
    design_width_mm / design_height_mm / design_stitches from that render.
    `line_mm` is the positioning path's length: a name wider than it would
    wrap (see place_on_template), so that is an error, not a warning.

    `height_by="cap"` holds the font's capital height (CAP_REF sewn alone,
    in the same engine call) to `max_h` instead of each name's full height,
    so descenders and accents don't shrink one name of a set: every name the
    width doesn't limit gets the same scale. Rows then carry
    `cap_height_mm`, and the fit check uses it for height (P6-8b: "Jo Ann"
    sewed at 51 % beside 64 % set-mates because its J hangs below the line).
    """
    if max_w is None and max_h is None:
        raise ValueError("give a maximum width or height")
    if height_by not in ("extent", "cap"):
        raise ValueError(f"height_by must be extent or cap, not {height_by!r}")
    by_cap = height_by == "cap" and max_h is not None
    probe_fmt = "dst"
    want = list(dict.fromkeys([*formats, probe_fmt]))
    s0 = clamp_pct(100, meta)
    extra = [CAP_REF] if by_cap else []
    measured = run_engine(binary, [*names, *extra], meta["name"], s0, [probe_fmt], align, trim)
    cap0 = extents_mm(measured[len(names)][probe_fmt], probe_fmt)["height_mm"] if by_cap else None
    target: dict[int, int] = {}
    over_min: dict[int, float] = {}
    for i in range(len(names)):
        e = extents_mm(measured[i][probe_fmt], probe_fmt)
        h = cap0 if by_cap else e["height_mm"]
        k = min((max_w / e["width_mm"]) if max_w and e["width_mm"] else math.inf,
                (max_h / h) if max_h and h else math.inf)
        pct = math.floor(s0 * k + 1e-9)
        target[i] = clamp_pct(pct, meta)
        if target[i] > pct:
            over_min[i] = pct
    rows: dict[int, dict] = {}
    pending = dict(target)
    for _step in range(MAX_STEPS + 1):
        if not pending:
            break
        by_scale: dict[int, list[int]] = {}
        for i, pct in pending.items():
            by_scale.setdefault(pct, []).append(i)
        nxt = {}
        for pct, idx in sorted(by_scale.items()):
            files = run_engine(binary, [names[i] for i in idx] + extra, meta["name"], pct, want,
                               align, trim)
            cap = (extents_mm(files[len(idx)][probe_fmt], probe_fmt)["height_mm"]
                   if by_cap else None)
            for j, i in enumerate(idx):
                e = extents_mm(files[j][probe_fmt], probe_fmt)
                ok = fits({**e, "height_mm": cap} if by_cap else e, max_w, max_h)
                rows[i] = {"name": names[i], "scale_pct": pct, "fits": ok, **e,
                           "files": {k: v for k, v in files[j].items() if k in formats}}
                if by_cap:
                    rows[i]["cap_height_mm"] = cap
                lo = clamp_pct(0, meta)
                if not ok and i not in over_min and pct - 1 >= lo:
                    nxt[i] = pct - 1            # pull comp made it a hair big: one step down
        pending = nxt
    for i, pct in over_min.items():
        rows[i]["fits"] = False
        rows[i]["warning"] = (
            f"fits only at {max(pct, 0)} %, below the font's minimum "
            f"{clamp_pct(0, meta)} %: sewn at the minimum, "
            f"{rows[i]['width_mm']:.1f} × {rows[i]['height_mm']:.1f} mm")
    if template is not None:
        for i, r in rows.items():
            if line_mm is not None and r["width_mm"] > line_mm:
                raise ValueError(f"{r['name']!r} sews {r['width_mm']:.1f} mm wide, longer than the "
                                 f"template's {line_mm:.1f} mm 'batch lettering' path: the engine "
                                 "would wrap it from the path's far end")
        by_scale = {}
        for i, r in rows.items():
            by_scale.setdefault(r["scale_pct"], []).append(i)
        for pct, idx in sorted(by_scale.items()):
            files = run_engine(binary, [names[i] for i in idx], meta["name"], pct, want, align,
                               trim, template=template)
            for j, i in enumerate(idx):
                e = extents_mm(files[j][probe_fmt], probe_fmt)
                rows[i]["design_width_mm"] = e["width_mm"]
                rows[i]["design_height_mm"] = e["height_mm"]
                rows[i]["design_stitches"] = e["stitches"]
                rows[i]["files"] = {k: v for k, v in files[j].items() if k in formats}
    for i, r in rows.items():
        if not r["fits"] and "warning" not in r:
            r["warning"] = (f"{r['width_mm']:.1f} × {r['height_mm']:.1f} mm is over the box "
                            f"after {MAX_STEPS} steps down")
    return [rows[i] for i in range(len(names))]
