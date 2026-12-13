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
  on its outer rail only, past the column's end (Ruky's review of PR 44:
  Hatch feathers inward, but an inward taper pinched curved stems).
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
CAP_FEATHER_PERCENT = 25      # default feather: 0.5 of a 2.0 mm cap, past the end only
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


def cap_settings(spacing_mm: float = SPACING_MM,
                 feather_percent: float = CAP_FEATHER_PERCENT) -> dict[str, str]:
    """inkstitch:* values for an end cap: no underlay at all, the feather on
    the outer (second) rail past the end, no stitch shortening."""
    return {
        "satin_column": "True",
        "zigzag_spacing_mm": f"{spacing_mm:g}",
        "center_walk_underlay": "False",
        "contour_underlay": "False",
        "zigzag_underlay": "False",
        "pull_compensation_mm": "0",
        "short_stitch_distance_mm": "0",
        "random_width_decrease_percent": f"0 {feather_percent:g}",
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


def _frame(centre, s: float):
    """Point, unit tangent (along the centre line) and unit normal at arc
    length s of the centre line (a LineString)."""
    from shapely.geometry import Point
    L = centre.length
    s = min(max(s, 0.0), L)
    h = min(0.05 * L, 0.25) or 1e-6
    p = centre.interpolate(s)
    a = centre.interpolate(max(s - h, 0.0))
    b = centre.interpolate(min(s + h, L))
    t = _unit((b.x - a.x, b.y - a.y))
    return Point(p.x, p.y), t, (-t[1], t[0])


def _cross(rail, p, n, reach: float):
    """Where the normal line through p meets a rail: the hit nearest p."""
    from shapely.geometry import LineString, Point
    line = LineString([(p.x - n[0] * reach, p.y - n[1] * reach),
                       (p.x + n[0] * reach, p.y + n[1] * reach)])
    hit = LineString(rail).intersection(line)
    pts = [g for g in getattr(hit, "geoms", [hit]) if isinstance(g, Point)]
    if not pts:
        return None
    q = min(pts, key=lambda g: g.distance(p))
    return (q.x, q.y)


def end_caps(rail_a: list, rail_b: list, uu_per_mm: float, *,
             depth_mm: float = CAP_DEPTH_MM, overhang_mm: float = CAP_OVERHANG_MM,
             taper: float = 0.0) -> list[dict]:
    """The two ends of a satin and the cap satin for each.

    Each entry: ``end`` ("start" or "end", along rail A), ``width_mm``,
    ``outward`` (unit vector pointing out of the column), ``probe`` (a point
    just outside the end, to see whether another column continues there),
    ``feather_percent``, and ``rails`` (inner, outer) for the cap, or
    ``None`` with ``reason`` when the end needs no cap (closed rails, a
    pointed end).

    Everything is measured in the column's own frame (Ruky's review of PR
    44): the tangent T and normal N of its centre line, never global x/y. The
    cap runs along T from ``depth_mm`` inside the end to ``overhang_mm``
    past it. Its inner rail is the column's own full width at that depth
    (where the normal through the centre line meets both rails), so the cap
    never narrows the column; its outer rail is the end edge moved
    ``overhang_mm`` out along T. The feather (random shortening on the outer
    rail only) is sized so the stitch ends scatter between the end edge and
    the overhang, never inside the column. The first version tapered the
    inner rail 20 % and took both inner points at the same arc length along
    each rail; on the curved legs of a U that pinched the column just below
    the cap. ``taper`` stays for the old behaviour (0 = none).
    """
    from shapely.geometry import LineString

    from cli_anything_inkstitch.embroidery.wide_shapes import centre_line

    b = _orient(rail_a, rail_b)
    if _closed(rail_a, 0.05 * uu_per_mm) and _closed(b, 0.05 * uu_per_mm):
        return [{"end": e, "rails": None, "reason": "closed column, no ends"}
                for e in ("start", "end")]
    centre = LineString(centre_line(rail_a, b, n=96))
    L = centre.length
    depth = min(depth_mm * uu_per_mm, L / 3)
    o = overhang_mm * uu_per_mm
    out = []
    for end in ("start", "end"):
        pa, pb = (rail_a[0], b[0]) if end == "start" else (rail_a[-1], b[-1])
        s = depth if end == "start" else L - depth
        p, t, n = _frame(centre, s)
        inward = t if end == "start" else (-t[0], -t[1])
        reach = 2 * math.dist(pa, pb) + o
        qa, qb = _cross(rail_a, p, n, reach), _cross(b, p, n, reach)
        width_mm = math.dist(pa, pb) / uu_per_mm
        mid = ((pa[0] + pb[0]) / 2, (pa[1] + pb[1]) / 2)
        entry = {"end": end, "width_mm": round(width_mm, 2),
                 "outward": (-inward[0], -inward[1]),
                 "probe": (mid[0] - inward[0] * 0.3 * uu_per_mm,
                           mid[1] - inward[1] * 0.3 * uu_per_mm)}
        if width_mm < POINTED_END_MM:
            entry.update(rails=None, reason=f"pointed end ({width_mm:.1f} mm)")
            out.append(entry)
            continue
        if qa is None or qb is None:
            entry.update(rails=None, reason="no column frame at the cap depth")
            out.append(entry)
            continue
        outer = [(pa[0] - inward[0] * o, pa[1] - inward[1] * o),
                 (pb[0] - inward[0] * o, pb[1] - inward[1] * o)]
        inner = [qa, qb]
        if taper:
            inner = [(qa[0] + (qb[0] - qa[0]) * taper, qa[1] + (qb[1] - qa[1]) * taper),
                     (qb[0] + (qa[0] - qb[0]) * taper, qb[1] + (qa[1] - qb[1]) * taper)]
        span = (depth + o) / uu_per_mm
        entry["rails"] = (inner, outer)
        entry["feather_percent"] = round(100 * overhang_mm / span, 1) if span > 0 else 0.0
        out.append(entry)
    return out


def even_rungs(rail_a: list, rail_b: list, uu_per_mm: float, step_mm: float = 1.0) -> list:
    """Rungs square to the column's centre line every ``step_mm`` (Ruky's
    review of PR 44: a curved puff column's stitch angle must turn smoothly,
    C1, with no seam at the crown of an arch where foam can show).

    The engine pairs the rails by rungs and interpolates between them
    (lib/elements/satin_column.py rail_indices: a rung is a subpath that
    meets exactly two others, the rails). Rungs square to one smooth centre
    line give a stitch direction that turns continuously. A rung that would
    cross one already kept (the inside of a corner tighter than the column)
    is dropped, so at a sharp corner the engine turns the stitches itself
    over the gap: that is the hard angle change a corner needs."""
    from shapely.geometry import LineString

    from cli_anything_inkstitch.embroidery.wide_shapes import centre_line

    b = _orient(rail_a, rail_b)
    centre = LineString(centre_line(rail_a, b, n=max(32, int(LineString(rail_a).length
                                                            / (0.25 * uu_per_mm)))))
    L = centre.length
    step = step_mm * uu_per_mm
    ext = 0.1 * uu_per_mm
    la, lb = LineString(rail_a), LineString(b)
    kept, kept_lines = [], []
    s = 0.5 * step
    while s < L - 0.25 * step:
        p, _t, n = _frame(centre, s)
        reach = 3 * max(la.distance(lb), 1e-6) + 4 * step
        qa, qb = _cross(rail_a, p, n, reach), _cross(b, p, n, reach)
        s += step
        if qa is None or qb is None:
            continue
        v = _unit((qb[0] - qa[0], qb[1] - qa[1]))
        r = [(qa[0] - v[0] * ext, qa[1] - v[1] * ext), (qb[0] + v[0] * ext, qb[1] + v[1] * ext)]
        line = LineString(r)
        if line.intersection(la).geom_type != "Point" or \
                line.intersection(lb).geom_type != "Point":
            continue
        if any(line.intersects(k) for k in kept_lines):
            continue
        kept.append(r)
        kept_lines.append(line)
    return kept


def cap_d(rails) -> str:
    """Path data for a cap satin: the inner rail (the column's width at the
    cap depth), then the outer, feathered rail past the end, both running
    the same way, and one rung."""
    inner, outer = rails
    f = lambda p: f"{p[0]:.4f},{p[1]:.4f}"  # noqa: E731
    # one rung across the middle, a little past both rails, so the engine
    # pairs the rails without guessing ("Satin has no rungs" otherwise)
    mo = ((outer[0][0] + outer[1][0]) / 2, (outer[0][1] + outer[1][1]) / 2)
    mi = ((inner[0][0] + inner[1][0]) / 2, (inner[0][1] + inner[1][1]) / 2)
    v = (mi[0] - mo[0], mi[1] - mo[1])
    r0 = (mo[0] - 0.15 * v[0], mo[1] - 0.15 * v[1])
    r1 = (mi[0] + 0.15 * v[0], mi[1] + 0.15 * v[1])
    return (f"M {f(inner[0])} L {f(inner[1])} M {f(outer[0])} L {f(outer[1])} "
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
