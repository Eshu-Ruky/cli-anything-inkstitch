"""Auto Fabric (P7-1): one fabric choice sets every element's fabric settings.

A commercial digitizer's "Auto Fabric" picks underlay, density and
compensation for every object from the fabric, and again whenever the design
is resized. Here the choice lives in the project's design context
(``session.context["fabric"]``, next to material and stabilizer; the engine
never reads it, so it is not SVG metadata) and is applied element by element:

* satin columns: the fabric ladder (fabric_presets.py FABRICS,
  ``_lettering_satin_params``) at each column's own width, through the same
  rule ``document resize`` uses (embroidery/resize.py recalc_satin): underlay
  toggles and contour inset, split, spacing by width, pull compensation by
  width, plus the ladder's short-stitch settings. Readers:
  lib/elements/satin_column.py center_walk_underlay, contour_underlay,
  zigzag_underlay, contour_underlay_inset_mm/_percent, max_stitch_length_mm,
  zigzag_spacing_mm, pull_compensation_mm, short_stitch_inset,
  short_stitch_distance_mm.
* fills: ``FILL_FABRICS`` below. Readers: lib/elements/fill_stitch.py
  FillStitch.row_spacing ("row_spacing_mm", default 0.25),
  fill_underlay_angle (absolute degrees, a space-separated list is one
  underlay layer per angle; default the fill angle + 90),
  fill_underlay_row_spacing ("fill_underlay_row_spacing_mm", default 3 x the
  row spacing), pull_compensation_px ("pull_compensation_mm"). Underlay is
  sewn for every fill method except legacy_fill and cross_stitch
  (FillStitch.to_stitch_groups); row spacing and pull compensation are only
  given to tatami fills (pull_compensation_px is used by tatami_fill alone,
  skill section 6), other methods get the underlay settings only. The
  fill_underlay toggle stays with the size rule (resize.fill_underlay_for).
  A fill under 5 mm in any dimension keeps a single underlay (no cross-hatch
  angles or rows: skill section 12, ``SMALL_FILL_MM``). Every fill's underlay
  stops inside the outline (fill_underlay_inset, ``UNDERLAY_INSETS_MM``).
* running stitches: no fabric setting (P7-5 laydown handles pile fabrics).

Hand-set values survive. A value is replaced only when it is unset (the
engine default) or equals what the previous fabric would have given; any
other value is kept and reported, unless ``overwrite``. That makes the switch
reversible: twill -> fleece -> twill gives back the twill settings.
"""

from __future__ import annotations

from cli_anything_inkstitch.embroidery import resize as rz

# Fill settings per fabric: starting points from skills/embroidery-digitization
# SKILL.md, not engine facts. None (or absent) = the engine default.
#   section 13 recipes: patch on twill 0.25 rows, single underlay; t-shirt knit
#   0.3 rows, "45 -45" cross-hatch; fleece 0.35 rows, cross-hatch, 1.0 mm
#   underlay rows; towel as fleece (P7-5: it sews over a laydown). Section 6: tatami pull comp at the LOW end of the fabric
#   table (twill 0.1-0.2, knit 0.3-0.4, fleece 0.4-0.6, towel 0.5+), the engine's rebuild
#   already adds ~0.13 mm. "cap" = presets/cap-structured-fill.json.
#   Ruky's review of the P9-1 demo (2026-12-13): on standard fabric the 90 deg
#   underlay at 1.0-1.5 mm rows (the engine's default is 3 x the row spacing,
#   0.75 mm), 0.2-0.4 mm pull compensation, and travel stitches of 1.5-2.0 mm
#   (`running_stitch_length_mm`, default 2.5, the underpath/edge travel
#   tatami_fill sews between sections: FillStitch.do_tatami_fill and
#   do_underlay pass running_stitch_length to stitches/fill.py tatami_fill) so
#   travel follows curves closely. Measured on the demo (docs/evidence/
#   P9-1-review): underlay rows 0.75 -> 1.0 mm, longest travel stitch
#   4.0 -> 2.0 mm, rectangle 30.0 -> 30.6 mm along the rows. The travel length
#   is fabric-independent, so every fabric gets it. Running-stitch tolerance
#   stays the engine's 0.1 mm (inside Ruky's 0.1-0.2).
TRAVEL_MM = "2"
FILL_FABRICS: dict[str, dict] = {
    "standard": {"fill_underlay_row_spacing_mm": "1", "pull_compensation_mm": "0.2",
                 "running_stitch_length_mm": TRAVEL_MM},
    "twill": {"pull_compensation_mm": "0.1", "running_stitch_length_mm": TRAVEL_MM},
    "knit": {"row_spacing_mm": "0.3", "fill_underlay_angle": "45 -45",
             "pull_compensation_mm": "0.3", "running_stitch_length_mm": TRAVEL_MM},
    "fleece": {"row_spacing_mm": "0.35", "fill_underlay_angle": "45 -45",
               "fill_underlay_row_spacing_mm": "1", "pull_compensation_mm": "0.4",
               "running_stitch_length_mm": TRAVEL_MM},
    "towel": {"row_spacing_mm": "0.35", "fill_underlay_angle": "45 -45",
              "fill_underlay_row_spacing_mm": "1", "pull_compensation_mm": "0.5",
              "running_stitch_length_mm": TRAVEL_MM},
    "cap": {"fill_underlay_angle": "45 -45", "fill_underlay_row_spacing_mm": "1",
            "pull_compensation_mm": "0.15", "running_stitch_length_mm": TRAVEL_MM},
}
FILL_KEYS = ("row_spacing_mm", "fill_underlay_angle", "fill_underlay_row_spacing_mm",
             "fill_underlay_inset_mm", "pull_compensation_mm", "running_stitch_length_mm")
# How far a fill's underlay stops inside the outline. Reader:
# lib/elements/fill_stitch.py FillStitch.fill_underlay_inset
# ("fill_underlay_inset_mm", default 0), used by underlay_shape. At 0 the
# underlay turns on the outline itself and half its thread lies outside the top
# rows: 4-5 mm² on a 20 mm square, 0.25 at 0.2 mm, 0.02 at 0.4 (docs/evidence/
# K-1). 0.4 is also the engine's own default for a satin's contour underlay.
# Tried in order: an inset that cuts the shape in two at a thin neck makes the
# engine carry the underlay across as one long loose thread.
UNDERLAY_INSETS_MM = ("0.4", "0.2")
# running_stitch_length_mm is read by the tatami path (above); other fill
# methods are left alone rather than assumed to read it the same way
TATAMI_ONLY = ("row_spacing_mm", "pull_compensation_mm", "running_stitch_length_mm")
NO_UNDERLAY_METHODS = ("legacy_fill", "cross_stitch")
SHORT_KEYS = ("short_stitch_inset", "short_stitch_distance_mm")


def fabrics() -> list[str]:
    return list(rz._fabrics())


def _same(a, b) -> bool:
    if a in (None, "") or b in (None, ""):
        return a in (None, "") and b in (None, "")
    try:
        xa = [float(x) for x in str(a).replace(",", " ").split()]
        xb = [float(x) for x in str(b).replace(",", " ").split()]
        return len(xa) == len(xb) and all(abs(p - q) < rz.EPS for p, q in zip(xa, xb))
    except ValueError:
        return str(a).strip() == str(b).strip()


def recalc_keyed(params: dict, old_want: dict, new_want: dict, keys, *,
                 overwrite: bool = False) -> dict:
    """Move each key from the old preset's value to the new one's, where the
    element follows the old preset (or leaves the key unset)."""
    out: dict = {"set": {}, "kept": [], "unmanaged": []}
    for k in keys:
        cur, ow, nw = params.get(k), old_want.get(k), new_want.get(k)
        follows = overwrite or cur in (None, "") or _same(cur, ow)
        if follows:
            if nw in (None, ""):
                if cur not in (None, ""):
                    out["set"][k] = None
            elif not _same(cur, nw):
                out["set"][k] = str(nw)
        elif not _same(cur, nw):
            out["kept"].append(k)
    return out


def fill_method(params: dict) -> str:
    # FillStitch.fill_method: get_param('fill_method', 'tatami_fill')
    return params.get("fill_method") or "tatami_fill"


# skill section 12: anything under 5 mm in any dimension is a small detail, and
# small fills take a single underlay row, not a cross-hatch. P7-9 gate: towel's
# cross-hatch on small_lettering's 4.9 x 6.0 mm "B", over a laydown, stacked a
# cell to 40/mm² (24 without the fabric).
SMALL_FILL_MM = 5.0
CROSS_HATCH_KEYS = ("fill_underlay_angle", "fill_underlay_row_spacing_mm")


def underlay_inset_for(area, mm_per_uu: float) -> str | None:
    """The widest inset that keeps every polygon of ``area`` (user units) in one
    piece, or None. An inset that empties a polygon is fine: the engine then
    sews the underlay on the full shape (FillStitch.shrink_or_grow_shape)."""
    polys = [g for g in getattr(area, "geoms", [area]) if g.geom_type == "Polygon"]
    for inset in UNDERLAY_INSETS_MM:
        shrunk = (g.buffer(-float(inset) / mm_per_uu) for g in polys)
        if all(len(getattr(g, "geoms", [g])) <= 1 for g in shrunk):
            return inset
    return None


def _preset(fabric: str, small: bool, inset: str | None) -> dict:
    p = {**FILL_FABRICS.get(fabric, {}), "fill_underlay_inset_mm": inset}
    if small:
        for k in CROSS_HATCH_KEYS:
            p.pop(k, None)
    return p


def recalc_fill(params: dict, fabric: str, old_fabric: str, *, overwrite: bool = False,
                size_mm: tuple[float, float] | None = None,
                inset_mm: str | None = UNDERLAY_INSETS_MM[0]) -> dict:
    method = fill_method(params)
    if method in NO_UNDERLAY_METHODS:
        return {"set": {}, "kept": [], "unmanaged": [f"fill_method {method}"]}
    keys = FILL_KEYS if method == "tatami_fill" else tuple(k for k in FILL_KEYS
                                                         if k not in TATAMI_ONLY)
    small = size_mm is not None and min(size_mm) < SMALL_FILL_MM
    # the old fabric's value is matched either way, so a fill that shrank under
    # 5 mm (or was set before this rule) still counts as following it
    cur = params.get("fill_underlay_inset_mm")
    # either of our insets counts as ours: the shape may have been edited since
    old_inset = cur if any(_same(cur, i) for i in UNDERLAY_INSETS_MM) else inset_mm
    out = recalc_keyed(params, _preset(old_fabric, False, old_inset),
                       _preset(fabric, small, inset_mm), keys, overwrite=overwrite)
    if small:
        out["small_fill"] = True
    return out


def recalc_satin(params: dict, width: dict, fabric: str, old_fabric: str, *,
                 overwrite: bool = False, thread_weight: int = 40,
                 percent: float = 100.0) -> dict:
    """Satin settings for ``fabric`` at the column's own size (rz.satin_size)."""
    out = rz.recalc_satin(params, width, width, fabric=fabric, old_fabric=old_fabric,
                          overwrite=overwrite, thread_weight=thread_weight, percent=percent,
                          adopt_unset=True)
    lo, ln = (rz.ladder(width["median"], width["widest"], f, width.get("shortest_rail"))
              for f in (old_fabric, fabric))
    short = recalc_keyed(params, lo, ln, SHORT_KEYS, overwrite=overwrite)
    out["set"].update(short["set"])
    out["kept"] += short["kept"]
    return out


def _fill_geometry(elem):
    """The fill's area (shapely, root user units), or None. Not svg/geometry.py
    path_bbox: it takes an SVG arc to its endpoint only, so a circle drawn as
    two `A` commands measured 0 mm tall and every disc counted as a small fill
    (P7-9 gate). transform_d normalises arcs to curves first (as P7-8 found)."""
    from cli_anything_inkstitch.embroidery.coverage import _fill_area
    from cli_anything_inkstitch.svg.geometry import ctm_for, transform_d
    d = elem.get("d")
    if not d:
        return None
    g = _fill_area(transform_d(d, ctm_for(elem)))
    return None if g is None or g.is_empty else g


# how resize.recalc_satin names what it kept
LADDER_NAMES = {"spacing": "zigzag_spacing_mm", "pull_compensation": "pull_compensation_mm"}


def _learned(r: dict, given: dict, ours: set, want: dict, overwrite: bool) -> None:
    """Lay the learned defaults (embroidery/learned.py) over one element's
    result. A hand-set value is kept, as everywhere here."""
    kept = {LADDER_NAMES.get(k, k) for k in r["kept"]}
    for k, v in want.items():
        if overwrite or k not in kept:
            r["set"][k] = v
    for k in ours - set(r["set"]):
        r["set"][k] = None                       # its default was rolled back
    for k in [k for k in want if k in r["set"] and _same(r["set"][k], given.get(k))]:
        del r["set"][k]                          # still in force: nothing changes


def apply(targets, fabric: str, old_fabric: str, mm_per_uu: float, *,
          overwrite: bool = False, thread_weight: int = 40, percent: float = 100.0) -> dict:
    """Recalculate every target ((elem, kind, params) triples) for ``fabric``.

    Returns {"results": [(elem, result)], "counts": {kind: n}}; nothing is
    written here.
    """
    from cli_anything_inkstitch.embroidery.wide_shapes import satin_advice

    from cli_anything_inkstitch.embroidery import learned
    changes = learned.load()
    results, counts = [], {"satin": 0, "fill": 0, "run": 0, "skipped": 0}
    for elem, kind, params in targets:
        width = None
        # a value a learned default gave is ours to move, not hand-set
        ours = {k for k, v in params.items() if changes and learned.is_ours(k, v, changes)}
        given, params = params, {k: v for k, v in params.items() if k not in ours}
        if kind == "satin":
            a = satin_advice(elem, mm_per_uu)
            if a is None:
                counts["skipped"] += 1
                continue
            w = rz.satin_size(a)
            width = w["median"]
            r = recalc_satin(params, w, fabric, old_fabric, overwrite=overwrite,
                             thread_weight=thread_weight, percent=percent)
        elif kind == "fill":
            kw = {}
            area = _fill_geometry(elem)
            if area is not None:
                x0, y0, x1, y1 = area.bounds
                kw = {"size_mm": ((x1 - x0) * mm_per_uu, (y1 - y0) * mm_per_uu),
                      "inset_mm": underlay_inset_for(area, mm_per_uu)}
            r = recalc_fill(params, fabric, old_fabric, overwrite=overwrite, **kw)
        elif kind == "run":
            counts["run"] += 1
            continue
        else:
            continue
        counts[kind] += 1
        if changes:
            _learned(r, given, ours, learned.params_for(fabric, kind, width, changes),
                     overwrite)
        results.append((elem, r))
    return {"results": results, "counts": counts}
