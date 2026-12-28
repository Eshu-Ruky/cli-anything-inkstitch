"""Thread weight and needle size picked from the design (T-1).

Ink/Stitch has no notion of thread weight: it is ours, kept in the project
(``session["thread_plan"]``) and printed on the worksheet. What the engine
reads is the spacing it leads to:

* satins: lib/elements/satin_column.py SatinColumn.zigzag_spacing
  ("zigzag_spacing_mm", default 0.4);
* fills: lib/elements/fill_stitch.py FillStitch.row_spacing
  ("row_spacing_mm", default 0.25). Fill underlay rows follow it (default 3x).

One weight per thread colour: the operator loads a colour, so a colour is the
smallest thing that can have its own thread.

Sources (read 2026-12-27):

* Madeira USA, polyneoninfo.aspx and about-madeira-usa-embroidery-thread.aspx
  (density in tenths of a mm): #40 density 4.0, needle 65/9 or 75/11; #60
  density 3.5, needle 65/9 or 70/10, "small lettering down to 3mm tall"; #30
  rayon density 5.0, needle 75/11 or 80/12.
* AllStitch, "Embroidering with 60 weight thread": the smallest block letters
  in 40 weight are 6 to 7 mm tall, in 60 weight 3 mm; "always use a #65 needle
  and increase density".
* Amann, "How to create small embroidery designs with the right thread": 60
  weight, needle 65, stitch distance 0.30 to 0.35 mm.

These are for rayon and polyester; metallic thread needs its own needle.
"""

from __future__ import annotations

import re

STANDARD = 40
FINE = 60

DENSITY_MM = {30: 0.50, 40: 0.40, 60: 0.35}
NEEDLE = {30: "80/12", 40: "75/11", 60: "65/9"}

SMALL_TEXT_MM = 6.0      # AllStitch: 40 weight block letters stop at 6-7 mm
FINE_MIN_TEXT_MM = 3.0   # Madeira, AllStitch: 60 weight stops at 3 mm

# Letters nobody marked as lettering (a traced logo, lowercase only): parts of
# one colour that touch are one shape; a shape under DETAIL_HEIGHT_MM tall counts
# its parts narrower than DETAIL_WIDTH_MM (the digitizing skill, section 5: the
# columns of 4-6 mm lettering are about 1 mm). Three make a detail worth
# another thread: one or two are the tip or the dot of something larger. The
# height is under SMALL_TEXT_MM because the shape may be a lowercase letter: at
# 6 mm the "n" and "e" of 8 mm lettering counted, which 40 weight sews. The
# height, the three and the touch distance are our choice, not a source's.
DETAIL_HEIGHT_MM = 5.0
DETAIL_WIDTH_MM = 1.0
DETAIL_PARTS = 3
TOUCH_MM = 0.2

# A satin already closer than its floor (3D puff: 0.18-0.22) was set that way
# for another reason and is left alone. Satin: spacing.py MIN_MM.
FLOOR_MM = {"zigzag_spacing_mm": 0.3, "row_spacing_mm": 0.2}
DEFAULT_MM = {"zigzag_spacing_mm": 0.4, "row_spacing_mm": 0.25}
ATTR = {"satin": "zigzag_spacing_mm", "fill": "row_spacing_mm"}
# FillStitch.do_*_fill that lay rows of row_spacing; the others are not
# density fills, or space their stitches by other settings
ROW_FILLS = ("tatami_fill", "contour_fill", "guided_fill", "legacy_fill", "circular_fill")


def norm_color(value: str | None) -> str | None:
    from cli_anything_inkstitch.svg.colors import hex_to_rgb
    rgb = hex_to_rgb(value) if value else None
    return "#%02x%02x%02x" % rgb if rgb else None


def color_of(elem, kind: str) -> str | None:
    """The thread a satin or fill sews in (nodes.py node_to_elements: a satin
    from the stroke, a fill from the fill)."""
    from cli_anything_inkstitch.embroidery.sequence import _paint
    return norm_color(_paint(elem, "fill" if kind == "fill" else "stroke"))


def _column(a, b):
    """The area between two rails, which may run opposite ways."""
    from math import dist

    from shapely.geometry import MultiLineString, Polygon
    if dist(a[0], b[0]) + dist(a[-1], b[-1]) <= dist(a[0], b[-1]) + dist(a[-1], b[0]):
        b = b[::-1]
    # buffer(0) drops part of an outline that crosses itself; the rails keep it whole
    return Polygon([*a, *b]).buffer(0).union(MultiLineString([a, b]))


def _parts(elem, kind: str, mm: float) -> list[tuple]:
    """[(shape in mm, width in mm)] of one element."""
    from shapely.affinity import scale

    if kind == "fill":
        from cli_anything_inkstitch.embroidery.fabric import _fill_geometry
        area = _fill_geometry(elem)
        polys = [] if area is None else [
            scale(g, mm, mm, origin=(0, 0)) for g in getattr(area, "geoms", [area])
            if g.geom_type == "Polygon" and g.length > 0]
        # a strip's width is twice its area over its outline; a disc's is its radius
        return [(g, 2 * g.area / g.length) for g in polys]
    from cli_anything_inkstitch.embroidery.wide_shapes import satin_advice
    from cli_anything_inkstitch.svg.path import flatten_path
    from cli_anything_inkstitch.svg.units import satin_parts
    a = satin_advice(elem, mm)
    if a is None:
        return []
    rails = [flatten_path(r) for r in satin_parts(elem.get("d") or "")[0]]
    return [(scale(_column(*rails), mm, mm, origin=(0, 0)), a["width_mm"]["median"])]


def _detail_parts(parts: list[tuple]) -> int:
    """How many narrow parts sit in shapes under DETAIL_HEIGHT_MM tall."""
    from shapely.ops import unary_union
    if len(parts) < DETAIL_PARTS or not any(w < DETAIL_WIDTH_MM for _g, w in parts):
        return 0
    grown = [g.buffer(TOUCH_MM / 2) for g, _w in parts]
    whole = unary_union(grown)
    small = [g for g in getattr(whole, "geoms", [whole])
             if g.bounds[3] - g.bounds[1] - TOUCH_MM < DETAIL_HEIGHT_MM]
    return sum(1 for g, (_s, w) in zip(grown, parts) if w < DETAIL_WIDTH_MM
               and any(s.intersects(g) for s in small))


def baked(tree):
    """A copy of the document with its transforms baked in, to measure on
    (satin widths read raw `d`: CLAUDE.md rule 5)."""
    import copy

    from cli_anything_inkstitch.svg.units import scale_design
    work = copy.deepcopy(tree)
    scale_design(work, 1.0)
    return work


def pick(work) -> dict[str, dict]:
    """{colour: {"weight", "reason", "smallest_text_mm"?}} for every colour a
    satin or fill of the (baked) document sews in."""
    from cli_anything_inkstitch.embroidery.sequence import is_laydown
    from cli_anything_inkstitch.lint import lettering_heights
    from cli_anything_inkstitch.svg.elements import sewn_elements
    from cli_anything_inkstitch.svg.units import mm_per_user_unit

    root = work.getroot()
    mm = mm_per_user_unit(root)
    height_of = {e: h for g, h in lettering_heights(root, 1 / mm) for e in g.iter()}
    text: dict[str, float] = {}
    parts: dict[str, list] = {}
    for elem, kind in sewn_elements(root):
        if kind not in ATTR:
            continue
        color = color_of(elem, kind)
        if color is None:
            continue
        parts.setdefault(color, [])
        if is_laydown(elem):
            continue
        if elem in height_of:
            text[color] = min(text.get(color, 1e9), height_of[elem])
        else:
            parts[color] += _parts(elem, kind, mm)
    out = {}
    for color, pieces in parts.items():
        h = text.get(color)
        n = _detail_parts(pieces)
        if h is not None and h < SMALL_TEXT_MM:
            r = {"weight": FINE, "reason": f"lettering {h:.1f} mm tall"}
        elif n >= DETAIL_PARTS:
            r = {"weight": FINE, "reason": f"{n} parts under {DETAIL_WIDTH_MM:g} mm wide in "
                                           f"shapes under {DETAIL_HEIGHT_MM:g} mm tall"}
        else:
            r = {"weight": STANDARD, "reason": "no small lettering or fine detail"}
        if h is not None:
            r["smallest_text_mm"] = round(h, 1)
        out[color] = r
    return out


def advise(work, choice: str | int = "auto") -> dict[str, dict]:
    picked = pick(work)
    if choice == "auto":
        return picked
    return {c: {**r, "weight": int(choice), "reason": "set by hand"} for c, r in picked.items()}


def warnings_for(advice: dict[str, dict]) -> list[str]:
    out = []
    for color, r in advice.items():
        h = r.get("smallest_text_mm")
        if h is None:
            continue
        if h < FINE_MIN_TEXT_MM:
            out.append(f"{color}: lettering {h:g} mm tall is too small even for 60 weight thread; "
                       f"make it at least {FINE_MIN_TEXT_MM:g} mm tall")
        elif h < SMALL_TEXT_MM and r["weight"] < FINE:
            out.append(f"{color}: lettering {h:g} mm tall needs 60 weight thread, not {r['weight']}")
    return out


def stated_weight(session: dict) -> int | None:
    """A weight the user wrote in `set-context --thread` ("60wt polyester")."""
    m = re.search(r"\b(30|40|60)\s*-?\s*(?:wt|weight)\b",
                  str((session.get("context") or {}).get("thread") or ""), re.I)
    return int(m[1]) if m else None


def choice_of(session: dict) -> str | int:
    """What decides the weights: the last `document set-thread-weight`, else a
    weight the user stated, else the design."""
    plan = session.get("thread_plan")
    return plan["choice"] if plan else stated_weight(session) or "auto"


def needle_for(weights) -> str:
    """One needle for the whole design: the finest thread's. Madeira lists 65/9
    for 40 weight as well as 60, so a mixed design needs no needle change."""
    return NEEDLE[max(weights, default=STANDARD)]


# ---- spacing ---------------------------------------------------------------

def _num(v, default: float) -> float | None:
    if v in (None, ""):
        return default
    try:
        return float(v)
    except ValueError:
        return None


def spacing_change(attr: str, value, weight: int) -> str | None:
    """``value`` (chosen for 40 weight) for another weight, or None to leave it.

    The spacing scales with the maker's densities, so the coverage chosen for
    this element (by a fabric, a width rule or by hand) stays what it was."""
    cur = _num(value, DEFAULT_MM[attr])
    if cur is None or weight == STANDARD or cur <= FLOOR_MM[attr]:
        return None
    new = max(cur * DENSITY_MM[weight] / DENSITY_MM[STANDARD], FLOOR_MM[attr])
    return f"{round(new, 2):g}"


def _same(a, b, attr: str) -> bool:
    x, y = _num(a, DEFAULT_MM[attr]), _num(b, DEFAULT_MM[attr])
    return x is not None and y is not None and abs(x - y) < 1e-6


def spacing_plan(root, advice: dict[str, dict], plan: dict | None) -> dict[str, dict]:
    """{id: {"attr", "base", "now", "new", "weight"}} for every satin and row
    fill whose spacing depends on the weight. ``base`` is the 40 weight value:
    what ``plan`` (the last one) recorded, unless it was changed since."""
    from cli_anything_inkstitch.embroidery.sequence import is_laydown
    from cli_anything_inkstitch.svg.attrs import qname
    from cli_anything_inkstitch.svg.elements import sewn_elements

    last = (plan or {}).get("spacing") or {}
    out = {}
    for elem, kind in sewn_elements(root):
        attr = ATTR.get(kind)
        if attr is None or is_laydown(elem):
            continue
        if kind == "fill" and ((elem.get(qname("fill_method")) or "tatami_fill") not in ROW_FILLS
                               or elem.get(qname("end_row_spacing_mm"))):
            continue          # a gradient's rows are meant to open
        color = color_of(elem, kind)
        if color not in advice:
            continue
        now, sid = elem.get(qname(attr)), elem.get("id")
        was = last.get(sid)
        base = was["base"] if was and _same(now, was["new"], attr) else now
        weight = advice[color]["weight"]
        new = spacing_change(attr, base, weight)
        out[sid] = {"attr": attr, "base": base, "now": now,
                    "new": base if new is None else new, "weight": weight}
    return out


def unplanned(rows: dict[str, dict]) -> list[str]:
    """Elements whose spacing does not suit their weight."""
    return [sid for sid, r in rows.items() if not _same(r["now"], r["new"], r["attr"])]


def sheet_advice(tree, session: dict) -> dict:
    """What the worksheet prints: weights, reasons, needle, warnings."""
    choice = choice_of(session)
    advice = advise(baked(tree), choice)
    warnings = warnings_for(advice)
    todo = unplanned(spacing_plan(tree.getroot(), advice, session.get("thread_plan")))
    if todo:
        warnings.append(f"{len(todo)} element(s) are not spaced for the thread weight on this "
                        "sheet: run `document set-thread-weight`, then export again")
    return {"choice": choice, "colors": advice, "warnings": warnings,
            "density_planned": not todo}
