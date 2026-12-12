"""3D puff (P8-1): satin columns sewn over foam.

Puff is dense satin stitching that traps a layer of foam under the thread.
The engine has no puff mode, so a puff column is an ordinary satin column
with puff settings, plus small "cap" satins that close its open ends, and a
machine stop before the first puff column so the operator can lay the foam.

Sources (digitizing guidance, not engine facts; the numbers are starting
points to confirm on a sew-out, see skills/3d-puff/SKILL.md):

* Wilcom, "Q&A from 3D Puff Embroidery Webinar"
  (wilcom.com/resources/blog/qa-from-3d-puff-embroidery-webinar): 3-4 mm
  dense embroidery foam, never thicker than 4 mm, never doubled; satin 3 mm
  minimum (2 mm can work but over-compresses the foam), about 10-12 mm
  maximum; no underlay, only minimal support; density 0.18 mm; no pull
  compensation; end caps extend about 0.5 mm past the end of the satin;
  stitch shortening with caution (it can open gaps).
* Hatch, "How to digitize for 3D puffy foam machine embroidery"
  (hatchembroidery.com/resources/blog/how-to-digitize-for-3d-puffy-foam-
  machine-embroidery): satin only; objects about 7 mm wide or narrower, auto
  split off; spacing 0.16 mm against a 0.36 mm default; underlay off; one
  centre run at 4 mm stitch length as tack-down; capping objects sit on the
  satin's edge, narrow further in and have a feathered edge pointing inward,
  same spacing, no underlay.
* Melco (DesignShop help 202056099, via search summary): cap the ends of
  satin columns; the puffed part must be the last section to sew.

Engine readers of what this module writes (lib/elements/satin_column.py
unless noted):

* ``zigzag_spacing_mm`` SatinColumn.zigzag_spacing: peak-to-peak, which is
  the distance between two penetrations on the same rail (measured: 0.18 mm
  between rail penetrations at 0.18). Wilcom's 0.18 against its 0.40
  default and Hatch's 0.16 against 0.36 are both 0.45 x the default, and the
  engine's default is 0.4, so 0.18 is the same density here.
* ``center_walk_underlay`` (+ ``_stitch_length_mm``, ``_repeats``): the
  tack-down run. Repeats 1 is one pass; for an odd count the engine sews the
  satin back the other way (center_walk_underlay_repeats tooltip), so the
  column ends where it began.
* ``contour_underlay`` / ``zigzag_underlay``: off.
* ``pull_compensation_mm`` / ``pull_compensation_percent``: 0.
* ``max_stitch_length_mm``: removed (no split; Hatch: auto split off).
* ``short_stitch_distance_mm``: SatinColumn._get_offset_px insets a
  penetration whenever it is closer than this to the previous one on the
  same rail. Its 0.25 default is above the 0.18 spacing, so every other
  stitch of a straight puff column would be pulled in 15 % (measured), a
  ragged edge where the foam shows. Set to 2/3 of the spacing, insets only
  happen where the inner side of a curve bunches the penetrations.
* ``random_width_decrease_percent`` (get_split_float_param, two values = one
  per rail, the second for the second subpath; measured): the cap's feather,
  on its inner rail only.
* ``stop_after`` / ``trim_after``: lib/elements/element.py
  EmbroideryElement.stop_after / trim_after, applied in
  lib/stitch_plan/stitch_plan.py stitch_groups_to_stitch_plan.
"""

from __future__ import annotations

import math

FOAM_MM = 3.0                 # Wilcom: 3-4 mm dense foam
FOAM_MAX_MM = 4.0             # Wilcom: avoid thicker, never double
SPACING_MM = 0.18             # Wilcom 0.18; Hatch 0.16 (both 0.45 x default)
TACK_STITCH_MM = 4.0          # Hatch: one centre run at 4 mm
MIN_WIDTH_MM = 3.0            # Wilcom: 3 mm minimum
HARD_MIN_WIDTH_MM = 2.0       # Wilcom: 2 mm can work, over-compresses the foam
MAX_WIDTH_MM = 7.0            # Hatch: about 7 mm or narrower
HARD_MAX_WIDTH_MM = 12.0      # Wilcom: about 10-12 mm, machine dependent
CAP_OVERHANG_MM = 0.5         # Wilcom: about 0.5 mm past the end of the satin
CAP_DEPTH_MM = 1.5            # starting point, no published number: needs a sew-out
CAP_TAPER = 0.2               # inner rail pulled in 20 % each side ("narrower further in")
CAP_FEATHER_PERCENT = 40      # random width decrease on the inner rail ("feathered")
POINTED_END_MM = 1.0          # an end narrower than this is a point, no cap


def satin_settings(spacing_mm: float = SPACING_MM) -> dict[str, str]:
    """inkstitch:* values for a puff column ("" = remove the attribute)."""
    return {
        "zigzag_spacing_mm": f"{spacing_mm:g}",
        "center_walk_underlay": "True",
        "center_walk_underlay_stitch_length_mm": f"{TACK_STITCH_MM:g}",
        "center_walk_underlay_repeats": "1",
        "contour_underlay": "False",
        "zigzag_underlay": "False",
        "pull_compensation_mm": "0",
        "pull_compensation_percent": "0",
        "max_stitch_length_mm": "",
        "short_stitch_distance_mm": f"{round(spacing_mm * 2 / 3, 3):g}",
    }


def cap_settings(spacing_mm: float = SPACING_MM) -> dict[str, str]:
    """inkstitch:* values for an end cap: no underlay at all, the feather on
    the inner (second) rail, no stitch shortening (a cap is straight)."""
    return {
        "satin_column": "True",
        "zigzag_spacing_mm": f"{spacing_mm:g}",
        "center_walk_underlay": "False",
        "contour_underlay": "False",
        "zigzag_underlay": "False",
        "pull_compensation_mm": "0",
        "short_stitch_distance_mm": "0",
        "random_width_decrease_percent": f"0 {CAP_FEATHER_PERCENT:g}",
    }


def width_findings(narrowest_mm: float, widest_mm: float) -> list[dict]:
    """Warnings and errors for a column's width as a puff column."""
    out = []
    if narrowest_mm < HARD_MIN_WIDTH_MM:
        out.append({"severity": "error", "check": "too_narrow",
                    "message": f"{narrowest_mm:.1f} mm at its narrowest: under "
                               f"{HARD_MIN_WIDTH_MM:g} mm the satin crushes the foam flat; "
                               "sew this part flat or widen it"})
    elif narrowest_mm < MIN_WIDTH_MM:
        out.append({"severity": "warning", "check": "narrow",
                    "message": f"{narrowest_mm:.1f} mm at its narrowest: under "
                               f"{MIN_WIDTH_MM:g} mm puff over-compresses (Wilcom)"})
    if widest_mm > HARD_MAX_WIDTH_MM:
        out.append({"severity": "error", "check": "too_wide",
                    "message": f"{widest_mm:.1f} mm at its widest: over "
                               f"{HARD_MAX_WIDTH_MM:g} mm the stitches are too long to hold "
                               "the foam; sew it flat or split the shape"})
    elif widest_mm > MAX_WIDTH_MM:
        out.append({"severity": "warning", "check": "wide",
                    "message": f"{widest_mm:.1f} mm at its widest: over {MAX_WIDTH_MM:g} mm "
                               "long puff stitches can snag and the foam can bulge (Hatch); "
                               "the column is not split, which would cut the foam"})
    return out


# ---- end caps ------------------------------------------------------------------

def _orient(rail_a: list, rail_b: list) -> list:
    from cli_anything_inkstitch.embroidery.wide_shapes import _orient as o
    return o(rail_a, rail_b)


def _closed(rail: list, tol: float) -> bool:
    return math.dist(rail[0], rail[-1]) <= tol


def _unit(v):
    n = math.hypot(*v)
    return (v[0] / n, v[1] / n) if n > 1e-12 else (0.0, 0.0)


def end_caps(rail_a: list, rail_b: list, uu_per_mm: float, *,
             depth_mm: float = CAP_DEPTH_MM, overhang_mm: float = CAP_OVERHANG_MM,
             taper: float = CAP_TAPER) -> list[dict]:
    """The two ends of a satin and the cap satin for each.

    Each entry: ``end`` ("start" or "end", along rail A), ``width_mm``,
    ``outward`` (unit vector pointing out of the column), ``probe`` (a point
    just outside the end, to see whether another column continues there),
    and ``rails`` (outer, inner) for the cap, or ``None`` with ``reason``
    when the end needs no cap (closed rails, a pointed end).

    The cap's rails both run across the column, so its stitches run along
    the column and cut the foam on the end edge: the outer rail is the end
    edge moved ``overhang_mm`` outward, the inner rail lies ``depth_mm`` in
    along the rails and is pulled in by ``taper`` at both sides.
    """
    from shapely.geometry import LineString

    b = _orient(rail_a, rail_b)
    if _closed(rail_a, 0.05 * uu_per_mm) and _closed(b, 0.05 * uu_per_mm):
        return [{"end": e, "rails": None, "reason": "closed column, no ends"}
                for e in ("start", "end")]
    out = []
    la, lb = LineString(rail_a), LineString(b)
    depth = depth_mm * uu_per_mm
    for end in ("start", "end"):
        if end == "start":
            pa, pb = rail_a[0], b[0]
            d_a, d_b = min(depth, la.length / 3), min(depth, lb.length / 3)
            qa, qb = la.interpolate(d_a), lb.interpolate(d_b)
        else:
            pa, pb = rail_a[-1], b[-1]
            d_a, d_b = min(depth, la.length / 3), min(depth, lb.length / 3)
            qa, qb = la.interpolate(la.length - d_a), lb.interpolate(lb.length - d_b)
        qa, qb = (qa.x, qa.y), (qb.x, qb.y)
        width_mm = math.dist(pa, pb) / uu_per_mm
        mid = ((pa[0] + pb[0]) / 2, (pa[1] + pb[1]) / 2)
        inner_mid = ((qa[0] + qb[0]) / 2, (qa[1] + qb[1]) / 2)
        n = _unit((inner_mid[0] - mid[0], inner_mid[1] - mid[1]))   # inward
        entry = {"end": end, "width_mm": round(width_mm, 2),
                 "outward": (-n[0], -n[1]),
                 "probe": (mid[0] - n[0] * 0.3 * uu_per_mm, mid[1] - n[1] * 0.3 * uu_per_mm)}
        if width_mm < POINTED_END_MM:
            entry.update(rails=None, reason=f"pointed end ({width_mm:.1f} mm)")
            out.append(entry)
            continue
        o = overhang_mm * uu_per_mm
        outer = [(pa[0] - n[0] * o, pa[1] - n[1] * o), (pb[0] - n[0] * o, pb[1] - n[1] * o)]
        inner = [(qa[0] + (qb[0] - qa[0]) * taper, qa[1] + (qb[1] - qa[1]) * taper),
                 (qb[0] + (qa[0] - qb[0]) * taper, qb[1] + (qa[1] - qb[1]) * taper)]
        entry["rails"] = (outer, inner)
        out.append(entry)
    return out


def cap_d(rails) -> str:
    """Path data for a cap satin: the outer rail, then the inner (feathered)
    rail, both running the same way."""
    outer, inner = rails
    f = lambda p: f"{p[0]:.4f},{p[1]:.4f}"  # noqa: E731
    # one rung across the middle, a little past both rails, so the engine
    # pairs the rails without guessing ("Satin has no rungs" otherwise)
    mo = ((outer[0][0] + outer[1][0]) / 2, (outer[0][1] + outer[1][1]) / 2)
    mi = ((inner[0][0] + inner[1][0]) / 2, (inner[0][1] + inner[1][1]) / 2)
    v = (mi[0] - mo[0], mi[1] - mo[1])
    r0 = (mo[0] - 0.15 * v[0], mo[1] - 0.15 * v[1])
    r1 = (mi[0] + 0.15 * v[0], mi[1] + 0.15 * v[1])
    return (f"M {f(outer[0])} L {f(outer[1])} M {f(inner[0])} L {f(inner[1])} "
            f"M {f(r0)} L {f(r1)}")


def joined(probe, outlines) -> bool:
    """True when the point just past an end lies on another puff column, so
    the end continues into it and needs no cap."""
    from shapely.geometry import Point
    p = Point(probe)
    return any(poly.buffer(1e-9).contains(p) for poly in outlines)


def outline_polygon(rail_a: list, rail_b: list):
    from shapely.geometry import Polygon
    from cli_anything_inkstitch.embroidery.wide_shapes import satin_outline
    poly = Polygon(satin_outline(rail_a, rail_b))
    return poly if poly.is_valid else poly.buffer(0)
