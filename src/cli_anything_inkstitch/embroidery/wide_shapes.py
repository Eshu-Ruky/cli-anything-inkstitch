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

from cli_anything_inkstitch.svg.attrs import engine_bool
from cli_anything_inkstitch.limits import (SATIN_MAX_WIDTH_MM, SATIN_MIN_WIDTH_MM,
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
    from cli_anything_inkstitch.svg.path import flatten_path
    from cli_anything_inkstitch.svg.polyline import (
        point_to_poly_dist,
        poly_length,
        sample_poly,
    )
    from cli_anything_inkstitch.svg.units import satin_parts
    flat = [flatten_path(x) for x in satin_parts(elem.get("d") or "")[0]]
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
    out["shortest_rail_mm"] = round(min(poly_length(f) for f in flat) * mm_per_uu, 3)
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
# phase sequence r * 0.618 mod 1 never lines up. It spreads the cuts best
# (nearest cut 1.08 mm), but a staggered cut can fall anywhere, right up to a
# rail: on wide_shape 91 of 752 pieces were under 1.5 mm, the shortest 0.11 mm,
# two needle holes side by side on the column's edge every few rows. The
# engine drops no short piece there (_get_split_points_staggered only skips
# cuts inside a short-stitch inset). `params auto-split` still offers it.
SPLIT_STAGGERS = 1.618

# So `tools wide-satins` uses the default split with jitter instead: each row
# is cut into n equal parts and every cut moves by up to jitter / n of the
# row (split_segment_even_n, a new random draw per row). Measured on the same
# band (docs/evidence/P7-9d/NOTES.md), n = 4 parts:
#   jitter 33 %: shortest piece 1.24 mm, at the edge 2.36, longest 5.75
#   jitter 40 %: shortest 0.81 (one piece under 1 mm of 908), edge 2.10, longest 6.24
#   jitter 50 %: 25 pieces under 1 mm
# with nearest cut 0.37-0.41 mm (the seam 0.15). 40 % leaves the cut zones
# round 1/4, 1/2 and 3/4 of the row only 0.7 mm apart, so the cuts cover the
# face almost evenly with no stripe, and keeps every edge piece over 2 mm.
SPLIT_JITTER_PERCENT = 40.0

# split settings this split replaces: the staggered method's, and the random
# phase (a stale random_split_phase also switches short-stitch insets off the
# split length, SatinColumn.inset_short_stitches_sawtooth)
_REPLACED = ("split_staggers", "random_split_phase", "min_random_split_length_mm")


def split_parts(widest_mm: float, max_mm: float = AUTO_SPLIT_MAX_MM,
                jitter_percent: float = SPLIT_JITTER_PERCENT) -> int:
    """Fewest equal parts whose longest jittered piece, width / n * (1 + 2j),
    stays within ``max_mm`` (at least 2)."""
    import math
    j = jitter_percent / 100.0
    return max(2, math.ceil(widest_mm * (1 + 2 * j) / max_mm))


def split_settings(widest_mm: float, max_mm: float, zigzag_underlay: bool) -> dict:
    """Engine params for a jittered split without a seam or edge micro-stitches.

    Read in lib/elements/satin_column.py: max_stitch_length_mm
    (max_stitch_length_px), split_method (split_method -> get_split_points ->
    _get_split_points_default -> running_stitch.split_segment_even_dist, which
    cuts a row of length d into ceil(d / length) parts), random_split_jitter_percent
    (random_split_jitter: "stitch position if [random phase is] disabled"),
    zigzag_underlay_max_stitch_length_mm (zigzag_underlay_max_stitch_length).
    The split length is the widest row over (n - 0.5), so rows from about
    15 % narrower to 15 % wider than the widest are all cut into the same n
    parts. A value of "" removes the attribute. All strings.
    """
    n = split_parts(widest_mm, max_mm)
    length = widest_mm / (n - 0.5)
    out = {"max_stitch_length_mm": f"{length:.2f}", "split_method": "default",
           "random_split_jitter_percent": f"{SPLIT_JITTER_PERCENT:g}"}
    if zigzag_underlay:
        out["zigzag_underlay_max_stitch_length_mm"] = f"{min(length, max_mm):.2f}"
    out.update({k: "" for k in _REPLACED})
    return out


def plan_wide_satin(params: dict, median_mm: float, narrowest_mm: float, widest_mm: float,
                    *, max_mm: float = AUTO_SPLIT_MAX_MM, to: str = "auto") -> dict:
    """What `tools wide-satins` does to one satin: {action, reason}.

    action is None (leave it), "split" (jittered split, split_settings) or
    "fill" (redraw as a guided fill). Only a column that sews stitches longer
    than ``max_mm``, whose split lines up into a seam, or whose split can cut
    beside a rail (staggered, simple, random phase) is touched; which way
    it goes is advise()'s satin-or-fill rule unless ``to`` forces it.
    """
    from cli_anything_inkstitch.embroidery.spacing import has_seam, sewn_length_mm
    try:
        split = float(params.get("max_stitch_length_mm") or 0) or None
    except ValueError:
        split = None
    method = params.get("split_method") or "default"
    rphase = engine_bool(params.get("random_split_phase"))
    try:
        jit = float(params.get("random_split_jitter_percent") or 0)
    except ValueError:
        jit = 0.0
    sewn = sewn_length_mm(widest_mm, split, method=method, random_phase=rphase,
                          jitter_percent=jit)
    seam = has_seam(widest_mm, split, method=method, random_phase=rphase, jitter_percent=jit)
    # staggered, simple and random-phase cuts are placed at a distance from
    # the rail, so one can land right beside it (an edge micro-stitch; the
    # random phase only drops cuts within min_stitch_len, 0.1 mm). Only the
    # default method's parts keep a floor at the edge.
    cut = split is not None and widest_mm > split
    edge = cut and not seam and (method != "default" or rphase)
    if sewn <= max_mm and not seam and not edge:
        why = (f"{widest_mm:.1f} mm wide, sews at most {sewn:.1f} mm without a seam"
               if split else f"{widest_mm:.1f} mm wide: no split needed")
        return {"action": None, "reason": why}
    if seam:
        problem = (f"split at {split:g} mm in line ({method}): "
                   "the cuts line up into a seam")
    elif sewn > max_mm:
        problem = f"{widest_mm:.1f} mm wide and sews {sewn:.1f} mm stitches"
    else:
        problem = (f"split at {split:g} mm ({method}{', random phase' if rphase else ''}): "
                   "cuts can land beside the rail, a short stitch on the edge")
    if to == "auto":
        to = "fill" if advise(median_mm, narrowest_mm, widest_mm)["choice"] == "fill" else "split"
    if to == "fill":
        return {"action": "fill", "reason": problem + (
            f"; width runs {narrowest_mm:.1f}-{widest_mm:.1f} mm, so a guided fill along "
            "its centre line" if widest_mm >= VARIES_RATIO * narrowest_mm else
            "; redrawn as a guided fill along its centre line")}
    n = split_parts(widest_mm, max_mm)
    return {"action": "split", "reason": problem + (
        f"; split in {n} parts, each cut moved at random by up to "
        f"{SPLIT_JITTER_PERCENT:g} % of a part every row")}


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
