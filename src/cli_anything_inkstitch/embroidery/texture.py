"""Texture effects (P8-5): carving lines, emboss areas, hand-stitch look.

Carving and emboss use the engine's own "pattern" markers (Ink/Stitch's
version of a commercial "carving stamp": Wilcom/Bernina help, "Patterned
stitching" / carving stamps, "penetrations appear where stitches cross the
stamp's outline"). Readers:

* lib/marker.py get_marker_elements(node, "pattern"): a pattern is a SIBLING
  of the stitched element in the same ``svg:g`` ("./parent::svg:g/*"), whose
  style contains ``marker-start:url(#inkstitch-pattern-marker``. Every
  element in that group takes it, so a target that shares its group is
  wrapped in a group of its own first (as tools guide-fill does for guides).
  A marked element is not stitched itself (lib/elements/utils/nodes.py
  iterate_nodes skips has_marker nodes).
* lib/patterns.py apply_patterns, run on every element's stitch groups
  (lib/elements/element.py embroider):
  - a stroked pattern (_apply_stroke_patterns) adds a needle penetration
    wherever a stitch crosses it; ``inkstitch:pattern_interval`` (a list of
    ints, get_multiple_int_param) keeps every n-th crossing, and
    ``inkstitch:pattern_offset`` (int) skips the first crossings. That is a
    carving line: a row of penetrations cut into a fill or satin.
  - a filled pattern (_apply_fill_patterns) removes the points inside it,
    except row starts/ends, underlay, travel and satin stitches that are not
    split stitches: inside it a tatami's rows float from edge to edge, the
    emboss.

Hand stitch: Wilcom's "Hand stitch" effect randomises stitch length and
angle (docs.wilcom.com, EmbroideryStudio e4.5/28 "Hand stitch effect"; for
run stitches "mimic hand-made embroidery by increasing length to, say,
4.0 mm", Wilcom "Stitch length settings"). Engine readers:

* running stitch: lib/elements/stroke.py enable_random_stitch_length,
  random_stitch_length_jitter_percent, running_stitch_length_mm (the
  engine's stitch_curve_randomly). The engine has no angle jitter, so with
  ``angle_deg > 0`` the line is written as a manual stitch
  (stroke_method="manual_stitch": every node is a penetration, stroke.py
  paths/to_stitch_groups) whose points we place: lengths jittered, each
  point moved off the line by up to tan(angle) x length, never more than
  ``WOBBLE_MAX_MM``. A manual stitch drops lock stitches unless
  ``force_lock_stitches`` (stroke.py), so that is set.
* satin: lib/elements/satin_column.py random_width_increase_percent /
  random_width_decrease_percent (stitch length, each side) and
  random_zigzag_spacing_percent (spacing, which tilts each stitch).
* fills: lib/elements/fill_stitch.py enable_random_stitch_length,
  random_stitch_length_jitter_percent.
"""

from __future__ import annotations

import math
import random

PATTERN_STYLE = "marker-start:url(#inkstitch-pattern-marker)"
PATTERN_MARK = "marker-start:url(#inkstitch-pattern-marker"     # lib/marker.py has_marker
HAND_RUN_MM = 4.0           # Wilcom: about 4.0 mm mimics hand-made running stitch
LENGTH_JITTER = 25.0        # % ; starting point
ANGLE_DEG = 6.0             # starting point
WOBBLE_MAX_MM = 0.4
SATIN_SPACING_JITTER = 30.0  # % ; starting point
CARVE_SPACING_MM = 3.0       # starting point
LONG_FLOAT_MM = 7.0          # a float longer than this snags (Wilcom split length)
# Ruky's review of PR 44, item 3a: the emboss float guard. Over 8.0 mm warn in these words;
# 3.0-7.5 mm is the ideal range; --split-floats cuts floats to 7.5 mm at most.
FLOAT_MAX_MM = 8.0
FLOAT_IDEAL_MM = (3.0, 7.5)
FLOAT_WARNING = ("Embossed float exceeds 8.0 mm max safe satin length; risk of machine "
                 "auto-split or snagging")
SPLIT_START_MM = 5.0         # first split spacing tried; shrunk 1 mm a step until it holds
SPLIT_MIN_MM = 2.0


def zone_polygon(elem, root_matrix=None):
    """An emboss shape as a shapely polygon in root user units, or None."""
    from cli_anything_inkstitch.embroidery.coverage import _fill_area
    from cli_anything_inkstitch.svg.geometry import ctm_for, transform_d
    from cli_anything_inkstitch.svg.issue_owner import _shape_d
    d = _shape_d(elem)
    if not d:
        return None
    area = _fill_area(transform_d(d, ctm_for(elem)))
    return None if area is None or area.is_empty else area


def longest_float(paths, zone, min_inside: float) -> float:
    """The longest stitch the engine planned through ``zone``: consecutive
    needle points of one stitch path whose segment runs at least
    ``min_inside`` inside the zone. Same units as the points (root user
    units). A jump starts a new path in the plan, so travel never counts."""
    from shapely.geometry import LineString
    from shapely.prepared import prep
    pz = prep(zone)
    best = 0.0
    for path in paths:
        for a, b in zip(path, path[1:]):
            if a == b:
                continue
            seg = LineString([a, b])
            if not pz.intersects(seg):
                continue
            if seg.intersection(zone).length >= min_inside:
                best = max(best, seg.length)
    return best


def split_lines(zone, angle_deg: float, piece: float, margin: float) -> list:
    """Lines square to the fill rows (``angle_deg``, the engine's fill angle)
    ``piece`` apart, cut to the zone grown by ``margin``: as a stroke pattern
    they put a penetration in every float that crosses them."""
    grown = zone.buffer(margin)
    return clip_lines(carve_lines(grown.bounds, angle_deg + 90.0, piece, 0.0), grown)


def carve_lines(bbox, angle_deg: float, spacing: float, margin: float) -> list:
    """Parallel lines at ``angle_deg`` (0 = along x, counter-clockwise as the
    engine's fill angle), ``spacing`` apart, covering ``bbox`` (x0, y0, x1,
    y1) grown by ``margin``. In the bbox's units."""
    x0, y0, x1, y1 = bbox
    x0, y0, x1, y1 = x0 - margin, y0 - margin, x1 + margin, y1 + margin
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    r = math.hypot(x1 - x0, y1 - y0) / 2
    a = math.radians(angle_deg)
    # SVG y points down: a counter-clockwise angle on screen is -a in user space
    d = (math.cos(a), -math.sin(a))
    n = (-d[1], d[0])
    lines = []
    k = math.ceil(r / spacing)
    for i in range(-k, k + 1):
        ox, oy = cx + n[0] * i * spacing, cy + n[1] * i * spacing
        p = (ox - d[0] * r, oy - d[1] * r)
        q = (ox + d[0] * r, oy + d[1] * r)
        lines.append([p, q])
    return lines


def clip_lines(lines: list, poly) -> list:
    """Lines cut to ``poly`` (a shapely polygon in the same units)."""
    from shapely.geometry import LineString, MultiLineString
    out = []
    for line in lines:
        g = LineString(line).intersection(poly)
        parts = list(g.geoms) if isinstance(g, MultiLineString) else [g]
        out += [[tuple(c) for c in p.coords] for p in parts
                if isinstance(p, LineString) and p.length > 0]
    return out


def lines_d(lines: list) -> str:
    return " ".join("M " + " L ".join(f"{x:.4f},{y:.4f}" for x, y in ln) for ln in lines)


def hand_stitch_points(line: list, length: float, jitter_pct: float, angle_deg: float,
                       wobble_max: float, seed: str) -> list:
    """Needle points along a polyline for a hand-stitched run (user units):
    each stitch ``length`` ± ``jitter_pct`` %, each point off the line by up
    to tan(angle) x the stitch, capped at ``wobble_max``. The first and last
    points stay on the line's ends. Deterministic for a seed."""
    from shapely.geometry import LineString
    ln = LineString(line)
    total = ln.length
    if total <= 0:
        return [tuple(line[0])]
    rnd = random.Random(seed)
    dists, at = [0.0], 0.0
    while True:
        step = length * (1 + (rnd.random() * 2 - 1) * jitter_pct / 100)
        at += max(step, 0.2 * length)
        if at >= total - 0.3 * length:
            break
        dists.append(at)
    dists.append(total)
    pts = []
    for i, s in enumerate(dists):
        p = ln.interpolate(s)
        if i in (0, len(dists) - 1):
            pts.append((p.x, p.y))
            continue
        q = ln.interpolate(min(s + 1e-3 * length, total))
        o = ln.interpolate(max(s - 1e-3 * length, 0))
        dx, dy = q.x - o.x, q.y - o.y
        nrm = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / nrm, dx / nrm
        off = (rnd.random() * 2 - 1) * min(math.tan(math.radians(angle_deg)) * length,
                                           wobble_max)
        pts.append((p.x + nx * off, p.y + ny * off))
    return pts


def satin_hand_settings(length_jitter: float, spacing_jitter: float) -> dict[str, str]:
    half = length_jitter / 2
    return {
        "random_width_increase_percent": f"{half:g}",
        "random_width_decrease_percent": f"{half:g}",
        "random_zigzag_spacing_percent": f"{spacing_jitter:g}",
        "max_stitch_length_mm": "",          # Wilcom: with satin, turn auto split off
    }


def fill_hand_settings(length_jitter: float) -> dict[str, str]:
    return {"enable_random_stitch_length": "True",
            "random_stitch_length_jitter_percent": f"{length_jitter:g}"}


def run_hand_settings(length_mm: float, length_jitter: float) -> dict[str, str]:
    return {"running_stitch_length_mm": f"{length_mm:g}",
            "enable_random_stitch_length": "True",
            "random_stitch_length_jitter_percent": f"{length_jitter:g}"}
