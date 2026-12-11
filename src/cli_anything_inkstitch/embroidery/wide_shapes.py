"""Satin, split satin or fill for a column of a given width (P4-3).

Used by `element describe` (`width_advice` on satin columns) and written out
in the digitizing skill, section 2. The thresholds are the ones the rest of
the tool already uses, not new numbers:

* under 0.5 mm: too narrow to satin (the gate's width_min error,
  artifact/gate.py SATIN_MIN_WIDTH_MM) -> a running or bean stitch line;
  0.5-1 mm still sews as satin but narrow (the gate's width_narrow warning;
  widen it with pull compensation);
* up to 7 mm: plain satin; `params auto-spacing` picks its spacing
  (embroidery/spacing.py WIDE_FROM_MM);
* over 7 mm: split the stitches (`params auto-split`, Wilcom's 7 mm "to
  preserve the satin effect", spacing.AUTO_SPLIT_MAX_MM), or fill;
* over 12 mm unsplit: machines cut the stitch (the gate's width_max error,
  SATIN_MAX_WIDTH_MM).

Fill wins over split satin when the width varies a lot along the column
(skill section 2: "Width varies a lot, or > 8 mm -> fill stitch"): a split
satin's stitch length changes with the width, the fill's rows do not. "A lot"
is the widest interior point at least twice the narrowest, which is our
reading of the skill, not a measured value.
"""

from __future__ import annotations

from cli_anything_inkstitch.artifact.gate import (SATIN_MAX_WIDTH_MM, SATIN_MIN_WIDTH_MM,
                                                  SATIN_NARROW_WARN_MM)
from cli_anything_inkstitch.embroidery.spacing import AUTO_SPLIT_MAX_MM

VARIES_RATIO = 2.0


def advise(median_mm: float, narrowest_mm: float, widest_mm: float,
           split_mm: float | None = None) -> dict:
    """{choice, reason, next} for a satin column measured at these widths."""
    varies = narrowest_mm > 0 and widest_mm / narrowest_mm >= VARIES_RATIO
    if widest_mm < SATIN_MIN_WIDTH_MM:
        return {"choice": "running_stitch",
                "reason": f"at most {widest_mm:.1f} mm wide: too narrow for a satin face",
                "next": "params set --stitch-type running_stitch (or bean_stitch) on a centre line"}
    if widest_mm <= AUTO_SPLIT_MAX_MM:
        narrow = median_mm < SATIN_NARROW_WARN_MM
        return {"choice": "satin",
                "reason": f"{median_mm:.1f} mm wide: a plain satin"
                          + (" (narrow: widen it with pull_compensation_mm)" if narrow else ""),
                "next": "params auto-spacing"}
    if split_mm and split_mm <= AUTO_SPLIT_MAX_MM and not varies:
        return {"choice": "split_satin",
                "reason": f"up to {widest_mm:.1f} mm wide and already split at {split_mm:g} mm",
                "next": "params auto-spacing"}
    if varies:
        return {"choice": "fill",
                "reason": (f"width runs {narrowest_mm:.1f}-{widest_mm:.1f} mm: a split satin's "
                           "stitches would change length along it; a fill's rows do not"),
                "next": "redraw it as a closed filled shape (the two rails joined; there is "
                        "no engine satin-to-fill tool), then params set --stitch-type auto_fill"}
    hard = widest_mm > SATIN_MAX_WIDTH_MM
    return {"choice": "split_satin",
            "reason": (f"{widest_mm:.1f} mm wide: "
                       + ("over 12 mm a machine cuts the stitch; " if hard else "")
                       + f"split at {AUTO_SPLIT_MAX_MM:g} mm to keep the satin look, "
                         "or use a fill"),
            "next": "params auto-split, then params auto-spacing"}


def satin_advice(elem, mm_per_uu: float) -> dict | None:
    """advise() for one satin element (its two rails), or None without them.

    Widths are nearest-rail distances over the interior, as artifact/gate.py
    check_satin and `params auto-spacing` measure them; a split satin is judged
    by its split length (gate.split_length_mm).
    """
    from cli_anything_inkstitch.artifact.design_model import split_subpaths
    from cli_anything_inkstitch.artifact.gate import (flatten_path, point_to_poly_dist,
                                                      sample_poly)
    subs = split_subpaths(elem.get("d") or "")
    flat = [flatten_path(x) for x in subs[:2]]
    if len(flat) != 2 or any(len(f) < 2 for f in flat):
        return None
    widths = sorted(point_to_poly_dist(p, flat[1]) * mm_per_uu for p in sample_poly(flat[0], 24))
    inner = sorted(widths[1:-1]) if len(widths) > 4 else widths
    try:
        split = float(elem.get("{http://inkstitch.org/namespace}max_stitch_length_mm") or 0) or None
    except ValueError:
        split = None
    out = advise(widths[len(widths) // 2], inner[0], inner[-1], split)
    out["width_mm"] = {"median": round(widths[len(widths) // 2], 2),
                       "narrowest": round(inner[0], 2), "widest": round(inner[-1], 2)}
    return out


# ---- P7-9d: wide satins without a straight seam ---------------------------
#
# A satin wider than the split length sews its stitches in pieces. Where the
# pieces end decides whether a seam shows. The engine cuts every row from
# rail A (lib/elements/satin_column.py _get_split_points_staggered, from_end
# swaps the rails on the way back), so:
#
# * split_method "default" (no random phase) cuts each row into equal parts
#   (split_segment_even_dist): the cuts sit at the same fractions in every row,
#   a straight seam along the column (wide_shape's wide_split);
# * "simple" is "staggered" with one stagger: every row cut at the same
#   distance from rail A, a straight seam too;
# * "staggered" moves row r's cuts by (r / split_staggers mod 1) * split length
#   (lib/stitches/running_stitch.py split_segment_stagger_phase). With the
#   engine default of 4 the pattern repeats every 4 rows: dotted lines along
#   the column, a cut every 0.7 mm at the same place (measured, wide_shape);
# * the default method with random_split_phase scatters cuts but clumps them:
#   10 % of cuts have a neighbour within 0.27 mm.
#
# A split_staggers of the golden ratio is the most irrational step, so the
# phase sequence r * 0.618 mod 1 never lines up (the same reason sunflower
# seeds and low-discrepancy sequences use it). Measured on wide_shape's 14 mm
# band split at 7, underlay off, engine CSV (docs/evidence/P7-9d/NOTES.md):
# nearest cut to each cut, median, 0.17 mm (equal), 0.15 (simple), 0.70
# (staggered 4), 0.88 (2.5), 0.59 (random phase), 1.08 mm (1.618): the
# widest and most even spread of any setting tried.
SPLIT_STAGGERS = 1.618

# split settings that belong to the default method only
# (select_items=[('split_method', 'default')]); a stale random_split_phase
# also switches short-stitch insets off the split length
# (SatinColumn.inset_short_stitches_sawtooth), so a re-split clears them
_DEFAULT_ONLY = ("random_split_phase", "random_split_jitter_percent",
                 "min_random_split_length_mm")


def split_settings(max_mm: float, zigzag_underlay: bool) -> dict:
    """Engine params for a staggered split without a seam (all strings).

    Read in lib/elements/satin_column.py: max_stitch_length_mm
    (max_stitch_length_px), split_method (split_method -> get_split_points),
    split_staggers (split_staggers), zigzag_underlay_max_stitch_length_mm
    (zigzag_underlay_max_stitch_length). A value of "" removes the attribute.
    """
    out = {"max_stitch_length_mm": f"{max_mm:g}", "split_method": "staggered",
           "split_staggers": f"{SPLIT_STAGGERS:g}"}
    if zigzag_underlay:
        out["zigzag_underlay_max_stitch_length_mm"] = f"{max_mm:g}"
    out.update({k: "" for k in _DEFAULT_ONLY})
    return out


def plan_wide_satin(params: dict, median_mm: float, narrowest_mm: float, widest_mm: float,
                    *, max_mm: float = AUTO_SPLIT_MAX_MM, to: str = "auto") -> dict:
    """What `tools wide-satins` does to one satin: {action, reason}.

    action is None (leave it), "split" (staggered split, split_settings) or
    "fill" (redraw as a guided fill). Only a column that sews stitches longer
    than ``max_mm`` or whose split lines up into a seam is touched; which way
    it goes is advise()'s satin-or-fill rule unless ``to`` forces it.
    """
    from cli_anything_inkstitch.embroidery.spacing import has_seam, sewn_length_mm
    try:
        split = float(params.get("max_stitch_length_mm") or 0) or None
    except ValueError:
        split = None
    method = params.get("split_method") or "default"
    rphase = str(params.get("random_split_phase", "")).lower() == "true"
    sewn = sewn_length_mm(widest_mm, split, method=method, random_phase=rphase)
    seam = has_seam(widest_mm, split, method=method, random_phase=rphase)
    if sewn <= max_mm and not seam:
        why = (f"{widest_mm:.1f} mm wide, sews at most {sewn:.1f} mm without a seam"
               if split else f"{widest_mm:.1f} mm wide: no split needed")
        return {"action": None, "reason": why}
    problem = (f"split at {split:g} mm in line ({method}{', random phase' if rphase else ''}): "
               "the cuts line up into a seam" if seam else
               f"{widest_mm:.1f} mm wide and sews {sewn:.1f} mm stitches")
    if to == "auto":
        to = "fill" if advise(median_mm, narrowest_mm, widest_mm)["choice"] == "fill" else "split"
    if to == "fill":
        return {"action": "fill", "reason": problem + (
            f"; width runs {narrowest_mm:.1f}-{widest_mm:.1f} mm, so a guided fill along "
            "its centre line" if widest_mm >= VARIES_RATIO * narrowest_mm else
            "; redrawn as a guided fill along its centre line")}
    return {"action": "split", "reason": problem + (
        f"; staggered split at {max_mm:g} mm, cuts moved by the golden ratio each row")}


def _orient(rail_a: list, rail_b: list) -> list:
    """rail_b running the same way as rail_a (the engine's 'automatic'
    reverse_rails picks whichever pairing is closer, satin_column.py
    _get_rails_to_reverse)."""
    import math
    same = math.dist(rail_a[0], rail_b[0]) + math.dist(rail_a[-1], rail_b[-1])
    flip = math.dist(rail_a[0], rail_b[-1]) + math.dist(rail_a[-1], rail_b[0])
    return list(reversed(rail_b)) if flip < same else list(rail_b)


def satin_outline(rail_a: list, rail_b: list) -> list:
    """The area between two rails as one closed ring (rail A, then rail B back)."""
    return list(rail_a) + list(reversed(_orient(rail_a, rail_b)))


def centre_line(rail_a: list, rail_b: list, n: int = 48) -> list:
    """Midpoints of the two rails at equal arc-length fractions: the column's
    own centre line, the guide for a guided fill that keeps the column's flow."""
    from shapely.geometry import LineString
    a, b = LineString(rail_a), LineString(_orient(rail_a, rail_b))
    out = []
    for i in range(n + 1):
        p, q = a.interpolate(i / n, normalized=True), b.interpolate(i / n, normalized=True)
        out.append(((p.x + q.x) / 2, (p.y + q.y) / 2))
    return out
