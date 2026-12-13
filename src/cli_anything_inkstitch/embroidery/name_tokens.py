"""Stitch settings from layer and object names (P9-2k, Illustrator handoff).

A designer who never opens Ink/Stitch names layers and objects, e.g.
`logo fill a=45 s=0.35`, `title satin`, `outline stroke.satin stroke.w=1.5`.
The token set is zigzag's (README "Illustrator", simpsoka/zigzag 89012b5);
no zigzag code is used, and zigzag's own stitch engine is not ours, so every
token below is translated to an Ink/Stitch param and checked against the
schema mined from the engine (CLAUDE.md rule 2): `validate_param` refuses a
param the stitch type does not have, so a token that does not apply to the
element's stitch type is refused, not dropped.

Names come from `inkscape:label`, else the `id` (Illustrator's "Object IDs:
Layer Names" export). Illustrator escapes characters as `_xHH_` (`_x3D_` is
`=`, `_x2E_` is `.`) and turns spaces into `_`; both are undone. A group's
tokens apply to everything inside it; an object's own tokens win.

Token -> engine (reader cited for each non-param write):

=========  ==================================================================
fill       stitch type auto_fill       contour  contour_fill
satin      satin_column                run      running_stitch
manual     manual_stitch
skip       the engine's `ignore_object` command (lib/commands.py COMMANDS;
           attached the way find_commands reads it, svg/commands.py)
a=45       angle                        (fills)
s=0.3      row_spacing_mm (fills), zigzag_spacing_mm (satin)
l=3        max_stitch_length_mm (fills), running_stitch_length_mm (run)
pc=0.2     pull_compensation_mm         (fills, satin)
w=3        satin width: the stroke width, in mm. The engine makes a satin of a
           single path as wide as its stroke (lib/elements/satin_column.py
           filtered_subpaths -> convert_path_to_satin(path, stroke_width));
           the width it reads is stroke-width x the node's full transform
           incl. the viewBox (lib/elements/element.py stroke_width,
           stroke_scale, lib/svg/path.py get_node_transform)
u=0 / u=1  fill_underlay (fills); u=0 turns all three satin underlays off
ul=a+b     satin underlays: center -> center_walk_underlay, contour ->
           contour_underlay, zigzag -> zigzag_underlay; the rest off; `none`
fu=rows    fill_underlay on; fu=none off. `walk` is refused: the engine's
           fill underlay is rows only (lib/elements/fill_stitch.py)
ss=0       short_stitch_distance_mm 0: satin_column.py
           inset_short_stitches_sawtooth returns early on a 0 distance
r=N        run passes: 1 plain, 2 `repeats` 2 (there and back), odd N>=3
           bean_stitch_repeats (N-1)/2 (each stitch sewn N times)
split=7    satin max_stitch_length_mm (auto split); split=0 removes it
           (satin_column.py max_stitch_length_px: `or None` = off)
t=e8a33c   thread colour: the fill or stroke colour in the style, which is
           what the engine reads (element.py fill_color / stroke_color)
stroke.X   any of the above for the stroke of an object that also has a fill
=========  ==================================================================

Refused, with the reason: `border`, `blanket`, `applique` (geometry
conversions; `tools` / `applique` commands do them), `o=` (sewing order:
`tools sequence`), `fu=walk`, and anything else with `=` or `stroke.`. A bare
word that is one letter off a stitch-type word (`satn`) is refused too; other
bare words are the object's name and are reported, not used.
"""

from __future__ import annotations

import difflib
import re

from lxml import etree

FILL_TYPES = {"fill": "auto_fill", "contour": "contour_fill"}
STROKE_TYPES = {"satin": "satin_column", "run": "running_stitch", "manual": "manual_stitch"}
TYPE_WORDS = {**FILL_TYPES, **STROKE_TYPES}
FLAG_WORDS = {"skip"}
REFUSED_WORDS = {
    "border": "satin along a fill's outline is a geometry conversion: use "
              "`tools convert-to-satin` / `tools shapes-to-satin`",
    "blanket": "the engine has no blanket stitch",
    "applique": "use the `applique` command group",
}
KEYS = {"a", "s", "l", "pc", "w", "u", "ul", "fu", "ss", "r", "split", "t"}
REFUSED_KEYS = {"o": "sewing order is the document order: use `tools sequence`"}
SATIN_UNDERLAYS = {"center": "center_walk_underlay", "contour": "contour_underlay",
                   "zigzag": "zigzag_underlay"}
SHAPE_TAGS = {"path", "rect", "circle", "ellipse", "polygon", "polyline", "line"}
INK_LABEL = "{http://www.inkscape.org/namespaces/inkscape}label"
_ESC = re.compile(r"_x([0-9A-Fa-f]{2,4})_")
_HEX = re.compile(r"^#?([0-9A-Fa-f]{3}|[0-9A-Fa-f]{6})$")


class TokenError(ValueError):
    pass


def decode_name(name: str) -> str:
    """Undo Illustrator's `_xHH_` escapes (before splitting on `_`)."""
    return _ESC.sub(lambda m: chr(int(m.group(1), 16)), name)


def element_name(elem) -> str | None:
    return elem.get(INK_LABEL) or elem.get("id")


def parse_tokens(name: str | None) -> dict:
    """Tokens of one name: {"type", "skip", "params", "stroke": {...}, "words"}.

    Raises TokenError on a refused or unknown token.
    """
    out = {"type": None, "skip": False, "params": {}, "words": [],
           "stroke": {"type": None, "params": {}}}
    if not name:
        return out
    for tok in re.split(r"[\s_]+", decode_name(name)):
        if not tok:
            continue
        low = tok.lower()
        side = out
        if low.startswith("stroke."):
            side = out["stroke"]
            low = low[len("stroke."):]
            if not low:
                raise TokenError(f"{tok!r}: nothing after 'stroke.'")
        if "=" in low:
            key, _, value = low.partition("=")
            if key in REFUSED_KEYS:
                raise TokenError(f"{tok!r}: {REFUSED_KEYS[key]}")
            if key not in KEYS:
                raise TokenError(f"{tok!r}: unknown setting {key!r} "
                                 f"(known: {', '.join(sorted(KEYS))})")
            if not value:
                raise TokenError(f"{tok!r}: no value")
            side["params"][key] = value
        elif low in TYPE_WORDS:
            if side is out["stroke"] and low not in STROKE_TYPES:
                raise TokenError(f"{tok!r}: a stroke can be {', '.join(STROKE_TYPES)}")
            side["type"] = low
        elif low in FLAG_WORDS and side is out:
            out["skip"] = True
        elif low in REFUSED_WORDS:
            raise TokenError(f"{tok!r}: {REFUSED_WORDS[low]}")
        elif side is out["stroke"]:
            raise TokenError(f"{tok!r}: unknown stroke token")
        else:
            near = difflib.get_close_matches(low, [*TYPE_WORDS, *FLAG_WORDS, *REFUSED_WORDS],
                                             n=1, cutoff=0.75)
            if near and len(low) >= 3:
                raise TokenError(f"{tok!r}: unknown token (did you mean {near[0]!r}?)")
            out["words"].append(tok)
    return out


def _merge(parent: dict, own: dict) -> dict:
    """A child's tokens over its group's."""
    return {
        "type": own["type"] or parent["type"],
        "skip": own["skip"] or parent["skip"],
        "params": {**parent["params"], **own["params"]},
        "words": own["words"],
        "stroke": {"type": own["stroke"]["type"] or parent["stroke"]["type"],
                   "params": {**parent["stroke"]["params"], **own["stroke"]["params"]}},
    }


def _has_tokens(t: dict) -> bool:
    return bool(t["type"] or t["skip"] or t["params"] or t["stroke"]["type"]
                or t["stroke"]["params"])


def collect(root) -> tuple[list[tuple], list[dict]]:
    """(shape element, effective tokens) for every shape with tokens, and the
    errors found anywhere (with the name they are in)."""
    errors: list[dict] = []
    found: list[tuple] = []
    empty = parse_tokens(None)

    def walk(node, inherited):
        for child in node:
            if not isinstance(child.tag, str):
                continue
            local = etree.QName(child).localname
            if local in ("defs", "metadata", "title", "desc", "symbol", "clipPath", "mask"):
                continue
            label = child.get(INK_LABEL) or ""
            if label.startswith("Ink/Stitch Command") or (child.get("id") or "").startswith(
                    ("command_", "__inkstitch")):
                continue
            try:
                own = parse_tokens(element_name(child))
            except TokenError as e:
                errors.append({"id": child.get("id"), "name": element_name(child),
                               "error": str(e)})
                own = empty
            eff = _merge(inherited, own)
            if local == "g":
                walk(child, eff)
            elif local in SHAPE_TAGS and _has_tokens(eff):
                found.append((child, eff))
    walk(root, empty)
    return found, errors


def _sides(elem, tok: dict, classify, has_fill, has_stroke) -> list[tuple]:
    """[(side, stitch_type, token params)] for one element: 'main' first."""
    t = tok["type"]
    filled = has_fill(elem)
    if t in STROKE_TYPES:
        main_type = STROKE_TYPES[t]
    elif t in FILL_TYPES:
        main_type = FILL_TYPES[t]
    elif filled:
        current = classify(elem)
        main_type = current if current not in STROKE_TYPES.values() else "auto_fill"
    else:
        main_type = classify(elem)
    sides = [("main", main_type, tok["params"], t is not None)]
    st = tok["stroke"]
    if st["type"] or st["params"]:
        if main_type in STROKE_TYPES.values():
            raise TokenError("stroke.* tokens are for an object that also has a fill; "
                             "this one sews as a stroke already: drop the 'stroke.'")
        if not has_stroke(elem):
            raise TokenError("stroke.* tokens but the object has no stroke")
        stype = STROKE_TYPES[st["type"]] if st["type"] else "running_stitch"
        sides.append(("stroke", stype, st["params"], st["type"] is not None))
    return sides


def _r_params(value: str) -> dict:
    try:
        n = int(value)
    except ValueError as e:
        raise TokenError(f"r={value}: a whole number of passes") from e
    if n == 1:
        return {"repeats": "1"}
    if n == 2:
        return {"repeats": "2"}
    if n >= 3 and n % 2 == 1:
        return {"bean_stitch_repeats": str((n - 1) // 2)}
    raise TokenError(f"r={value}: the engine sews 1, 2 (there and back) or an odd "
                     "number of passes (bean stitch)")


def to_params(stitch_type: str, raw: dict) -> tuple[dict, dict]:
    """Token params -> ({engine param: value}, {style property: token value}).

    Raises TokenError where a token has no meaning for the stitch type; the
    caller still runs every param through the schema's validate_param.
    """
    fill = stitch_type in ("auto_fill", "contour_fill", "legacy_fill") or \
        stitch_type.endswith("_fill")
    satin = stitch_type == "satin_column"
    run = stitch_type in ("running_stitch", "bean_stitch")
    params: dict[str, str] = {}
    style: dict[str, str] = {}

    def nope(key):
        raise TokenError(f"{key}={raw[key]} does not apply to {stitch_type}")

    for key, value in raw.items():
        if key == "a":
            params["angle"] = value if fill else nope(key)
        elif key == "s":
            params["row_spacing_mm" if fill else "zigzag_spacing_mm" if satin
                   else nope(key)] = value
        elif key == "l":
            params["max_stitch_length_mm" if fill else "running_stitch_length_mm" if run
                   else nope(key)] = value
        elif key == "pc":
            params["pull_compensation_mm" if (fill or satin) else nope(key)] = value
        elif key == "w":
            if not satin:
                nope(key)
            try:
                w = float(value)
            except ValueError as e:
                raise TokenError(f"w={value}: a width in mm") from e
            if w <= 0:
                raise TokenError(f"w={value}: a width in mm")
            style["width_mm"] = str(w)
        elif key == "u":
            if value not in ("0", "1"):
                raise TokenError(f"u={value}: 0 (off) or 1 (on)")
            if fill:
                params["fill_underlay"] = "False" if value == "0" else "True"
            elif satin:
                if value == "1":
                    raise TokenError("u=1 on a satin: name the passes with ul=")
                params.update({p: "False" for p in SATIN_UNDERLAYS.values()})
            else:
                nope(key)
        elif key == "ul":
            if not satin:
                nope(key)
            parts = [p for p in value.split("+") if p]
            unknown = [p for p in parts if p not in SATIN_UNDERLAYS and p != "none"]
            if unknown or not parts:
                raise TokenError(f"ul={value}: passes are none or "
                                 f"{'+'.join(SATIN_UNDERLAYS)}")
            params.update({name: "True" if short in parts else "False"
                           for short, name in SATIN_UNDERLAYS.items()})
        elif key == "fu":
            if not fill:
                nope(key)
            if value == "rows":
                params["fill_underlay"] = "True"
            elif value == "none":
                params["fill_underlay"] = "False"
            else:
                raise TokenError(f"fu={value}: the engine's fill underlay is rows only "
                                 "(fu=rows or fu=none)")
        elif key == "ss":
            if not satin:
                nope(key)
            if value != "0":
                raise TokenError(f"ss={value}: only ss=0 (short stitches off)")
            params["short_stitch_distance_mm"] = "0"
        elif key == "r":
            if not run:
                nope(key)
            params.update(_r_params(value))
        elif key == "split":
            if not satin:
                nope(key)
            params["max_stitch_length_mm"] = value      # "0" -> removed by the caller
        elif key == "t":
            m = _HEX.match(value)
            if not m:
                raise TokenError(f"t={value}: a hex colour like e8a33c")
            h = m.group(1)
            if len(h) == 3:
                h = "".join(c * 2 for c in h)
            style["color"] = "#" + h.lower()
    return params, style
