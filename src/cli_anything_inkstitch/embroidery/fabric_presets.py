"""Satin fabric presets (FABRICS) and the satin params they produce (P7-1).
Fill presets and applying a fabric to a whole design live in fabric.py.

Pure logic, no Click: moved down from commands/tools.py (M-4 B2), which
re-exports every name for back-compat.
"""
from __future__ import annotations


# Fabric presets for satin columns: stitch spacing, pull compensation, and the underlay ladder by
# column width (the usual digitizing ladder, as ES's automatic underlay: a centre walk under thin
# columns, an edge walk (contour) above that, edge walk plus zigzag on wide ones). "standard" is the
# ladder text-to-satin has always used (the engine's default spacing). Stable woven fabric (twill,
# canvas) needs less underlay and pull compensation than fleece or knit, which stretch and sink.
#
# Short stitches (short_inset, short_dist_mm; reader lib/elements/satin_column.py _get_offset_px): where
# a rail's consecutive stitch ends land closer than short_dist_mm (the inside of a tight turn), every
# other one stops short by short_inset of the column's width ("30 50": 30 %, then 50 % for the next
# in a run), so thread doesn't pile up there. short_dist_mm must stay below the rail's normal spacing
# (about the satin spacing): above it every stitch is shortened and the whole column thins. None keeps
# the engine's default (15 %, 0.25 mm).
# joint_overlap_mm: how far a butting column's end runs under the column it meets (trace/joins.py
# KEEP_MM). 0.4 matches a commercial digitizer's 0.3-0.4 mm on twill; knit and fleece stretch and
# pull joints apart, so they tuck further (0.6: a starting point, not yet measured on a sew-out).
FABRICS = {
    #            spacing  pull  centre walk below  zigzag from (mm)
# contour_inset_mm: how far the edge walk sits inside each rail, about this much but never more than
# 25 % of the column per side (None: the engine's 0.4 mm). On stretch fabric an edge walk 0.4 mm in
# peeks out past the satin once the fabric relaxes (Bob 11/13, HIDAMOM v5 hoodie: "edge underlay
# can't be so close to the edge"); the hand-fixed HIDA v7 used 25 % per side, ~1 mm on 4 mm strands.
# order: "thread" sews each thread as one block, the fewest trims and colour changes (stable
# woven fabric barely moves, so registration holds); "centre_out" (stretch: knit, fleece) sews
# outward from the design's middle, each element finished before the next, satins sewn outward
# (shape_prep.centre_out_order); "bottom_out" (caps) is the same outward order from the middle of
# the design's bottom edge (the brim) instead of its centre.
# end_min_mm: a zigzag-underlaid satin's ends narrower than this are cut back to it (at most
# SATIN_END_MAX_CUT_MM along, simple locks there), so a point doesn't stack every pass on one spot;
# None sews to the tip.
    "standard": dict(spacing_mm=None, pull_comp_mm=0.2, center_below_mm=1.5, zigzag_from_mm=4.0,
                     short_inset=None, short_dist_mm=None, end_min_mm=None,
                     order="thread", contour_inset_mm=None, joint_overlap_mm=0.4),
    "twill":    dict(spacing_mm=0.4, pull_comp_mm=0.2, center_below_mm=2.0, zigzag_from_mm=5.0,
                     short_inset="30 50", short_dist_mm=0.25, end_min_mm=None,
                     order="thread", contour_inset_mm=None, joint_overlap_mm=0.4),
    "knit":     dict(spacing_mm=0.4, pull_comp_mm=0.3, center_below_mm=1.5, zigzag_from_mm=2.5,
                     short_inset="30 50", short_dist_mm=0.25, end_min_mm=0.8,
                     order="centre_out", contour_inset_mm=1.0, joint_overlap_mm=0.6),
    "fleece":   dict(spacing_mm=0.38, pull_comp_mm=0.3, center_below_mm=1.5, zigzag_from_mm=3.0,
                     short_inset="30 50", short_dist_mm=0.25, end_min_mm=None,
                     order="centre_out", contour_inset_mm=1.0, joint_overlap_mm=0.6),
    # towel / terry pile (P7-5): fleece's ladder with the top of the skill's pull-comp table
    # ("Towel / pile fabric: 0.5+, plus a topping"); sewn over a laydown (`tools laydown`).
    "towel":    dict(spacing_mm=0.38, pull_comp_mm=0.5, center_below_mm=1.5, zigzag_from_mm=3.0,
                     short_inset="30 50", short_dist_mm=0.25, end_min_mm=None,
                     order="centre_out", contour_inset_mm=1.0, joint_overlap_mm=0.6),
    # structured cap (front panel on a cap frame): firmer underlay and more pull compensation than
    # flat goods (the crown is stiff but curved, and only the brim edge is clamped), and sewn from
    # the bottom centre out, to the sides and up, so the crown is pushed away from the clamped brim
    # instead of bubbling between it and finished work (Ricoma, Bernina, cap digitizing guides).
    "cap":      dict(spacing_mm=0.4, pull_comp_mm=0.4, center_below_mm=1.5, zigzag_from_mm=2.5,
                     short_inset="30 50", short_dist_mm=0.25, end_min_mm=0.8,
                     order="bottom_out", contour_inset_mm=None, joint_overlap_mm=0.4),
}


def _schema_known(schema, stitch_type: str, params: dict, skipped: set) -> dict:
    """A preset's params less any the loaded schema doesn't know (an older engine, or the built-in
    bootstrap schema when the engine source hasn't been mined): one unknown name would make the
    whole element's params fail, and it would sew as a plain stroke. Skipped names are collected
    in `skipped` for the report. Explicit overrides aren't filtered: an unknown one should fail."""
    known = set(((schema.get("stitch_types") or {}).get(stitch_type) or {}).get("params") or {})
    if not known:
        return params
    out = {}
    for k, v in params.items():
        if k in known:
            out[k] = v
        else:
            skipped.add(k)
    return out


def shape_band_width_mm(columns) -> float | None:
    """One representative width for a shape's columns, for the shape-level underlay-band choice.

    The median of each column's median width. Returns None when no column has width (so the
    caller falls back to per-column widths). Deciding the underlay band from this, rather than
    each column's own width, keeps the band consistent across one shape: two near-identical stems
    (e.g. an H's legs at 2.01 and 1.92 mm) straddling a FABRICS width threshold would otherwise get
    different underlay. The split-satin decision stays per column (a wide column snags regardless
    of its neighbours)."""
    import statistics

    meds = [sorted(w)[len(w) // 2] for w in (c.widths() for c in columns) if w]
    return statistics.median(meds) if meds else None


SATIN_END_MAX_CUT_MM = 0.6     # a pointed satin end is cut back at most this far (FABRICS end_min_mm)
UNDERLAY_REGION_GAP_MM = 6.0   # same-thread shapes this close form one design region (a knot's strands)
UNDERLAY_PEER_RATIO = 1.4      # widths within this factor are peers: a shape follows its region's
                               # underlay band, a column its shape's (and so its region's) zigzag


def _median_width(widths) -> float:
    return sorted(widths)[len(widths) // 2] if widths else 0.0


def underlay_regions(planned, threads, skip) -> tuple[list[int | None], dict[int, float]]:
    """Group satin shapes into design regions for the underlay choice, and each region's width.

    A region is shapes of the same thread whose outlines come within UNDERLAY_REGION_GAP_MM of each
    other (single link): the interlaced strands of one knot, a crown's points, a heart's lobes. Each
    strand is usually its own shape, so a per-shape or per-column underlay choice lets strands of
    near-identical width straddle a FABRICS threshold and sew differently (HIDA champ back: 5 of 24
    emblem strands got zigzag, 19 did not, and they read as different thicknesses). The region's
    width is the median of its columns' median widths. skip[i] true leaves shape i out (kept as
    fill, no columns). Returns (region index per shape or None, {region: width_mm})."""
    import statistics
    from cli_anything_inkstitch.trace import glyph_columns as gc

    idx = [i for i, lt in enumerate(planned) if not skip[i] and lt.columns]
    geo = {i: gc.glyph_polygon(planned[i].contours) for i in idx}
    idx = [i for i in idx if geo[i] is not None]
    parent = {i: i for i in idx}

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    gap = UNDERLAY_REGION_GAP_MM
    boxes = {i: geo[i].bounds for i in idx}
    for a_n, a in enumerate(idx):
        ax0, ay0, ax1, ay1 = boxes[a]
        for b in idx[a_n + 1:]:
            if threads[a] != threads[b]:
                continue
            bx0, by0, bx1, by1 = boxes[b]
            if bx0 > ax1 + gap or ax0 > bx1 + gap or by0 > ay1 + gap or ay0 > by1 + gap:
                continue
            if geo[a].distance(geo[b]) <= gap:
                parent[find(a)] = find(b)
    roots, region = {}, [None] * len(planned)
    for i in idx:
        region[i] = roots.setdefault(find(i), len(roots))
    width: dict[int, float] = {}
    for r in set(roots.values()):
        meds = [_median_width(c.widths()) for i in idx if region[i] == r
                for c in planned[i].columns if c.widths()]
        if meds:
            width[r] = statistics.median(meds)
    return region, width


# A contour underlay on a satin with a rail this short makes the engine fail the WHOLE design:
# do_contour_underlay (lib/elements/satin_column.py) re-steps each rail as a running stitch, a rail
# of a few hundredths of a millimetre comes back as one point, and _apply_push_comp_on_point_list
# builds a LineString from it ("point array must contain 0 or >1 elements"). Measured: 0.05 mm
# fails, 0.1 mm sews. Such a column gets the centre walk, which sews at any length.
CONTOUR_MIN_RAIL_MM = 0.3


def _lettering_satin_params(widths_mm: list[float], pull_comp_mm: float | None = None,
                            fabric: str = "standard", band_width_mm: float | None = None,
                            suppress_short_stitch: bool = False,
                            zigzag_width_mm: float | None = None,
                            shortest_rail_mm: float | None = None) -> dict:
    """Satin params for one planned column, from its median width and the fabric preset.

    Underlay by width (FABRICS): a centre walk below center_below_mm, an edge
    walk (contour) above it, edge walk plus zigzag from zigzag_from_mm. The
    centre-walk-vs-contour band is chosen from band_width_mm when given (a
    shape-level representative width, so every column of one shape agrees on
    that band; see shape_band_width_mm), else from this column's own median
    width. The zigzag reinforcement stays per column: it is an add-on for a
    genuinely wide column, so a shape of mixed widths doesn't zigzag its
    medium columns just because its representative width is wide. Columns
    wider than SPLIT_SATIN_MM get the engine's split satin
    (max_stitch_length_mm), because one long stitch snags, and that too stays
    a per-column decision. zigzag_width_mm, when given, decides the zigzag
    instead of the column's own width: shapes-to-satin passes its design
    region's width for a column of comparable width (underlay_regions), so
    look-alike strands of one knot all get zigzag or none do. pull_comp_mm
    overrides the preset's. shortest_rail_mm: the length of the column's
    shorter rail; under CONTOUR_MIN_RAIL_MM it never gets a contour. Every name
    here is checked against the mined schema by _apply_params_to_element
    (readers: lib/elements/satin_column.py zigzag_spacing_mm,
    pull_compensation_mm, center_walk_underlay, contour_underlay,
    zigzag_underlay, max_stitch_length_mm).
    """
    from cli_anything_inkstitch.trace.glyph_columns import SPLIT_SATIN_MM

    f = FABRICS[fabric]
    w = sorted(widths_mm)[len(widths_mm) // 2] if widths_mm else 0.0
    bw = w if band_width_mm is None else band_width_mm   # the centre/contour band width
    pc = f["pull_comp_mm"] if pull_comp_mm is None else pull_comp_mm
    if pull_comp_mm is None:
        # narrow columns on pile: no more than PILE_NARROW_COMP_MM a side (P7-9a)
        from cli_anything_inkstitch.embroidery import resize as _rz
        if fabric in _rz.PILE_FABRICS and w < _rz.PILE_NARROW_BELOW_MM:
            pc = min(pc, _rz.PILE_NARROW_COMP_MM)
    p = {"pull_compensation_mm": f"{pc:g}"}
    if f["spacing_mm"] is not None:
        sp_mm = f["spacing_mm"]
        from cli_anything_inkstitch.embroidery import resize as _rz
        if fabric in _rz.PILE_FABRICS and w < _rz.PILE_NARROW_BELOW_MM:
            sp_mm = max(sp_mm, _rz.PILE_NARROW_SPACING_MM)   # lighter small text on pile
        p["zigzag_spacing_mm"] = f"{sp_mm:g}"
    if f.get("short_inset") is not None:
        # A sharp inner-rail kink (a tail joining a ring) piles the short-stitch inset into two bare
        # wedges; the column reads better with it off, at the same density (see short_stitch_kink).
        p["short_stitch_inset"] = "0" if suppress_short_stitch else f["short_inset"]
        p["short_stitch_distance_mm"] = f"{f['short_dist_mm']:g}"
    no_contour = shortest_rail_mm is not None and shortest_rail_mm < CONTOUR_MIN_RAIL_MM
    if bw < f["center_below_mm"] or no_contour:
        p["center_walk_underlay"] = "true"
    else:
        p["contour_underlay"] = "true"
        if f["contour_inset_mm"] is not None:
            # readers: lib/elements/satin_column.py contour_underlay_inset_mm / _percent, summed per
            # side by lib/utils/geometry.py offset_points (clamped at the midpoint). 25 % per side
            # up to the target, a flat target above it, so it's ~target and never past a quarter.
            if w * 0.25 <= f["contour_inset_mm"]:
                p["contour_underlay_inset_mm"] = "0"
                p["contour_underlay_inset_percent"] = "25"
            else:
                p["contour_underlay_inset_mm"] = f"{f['contour_inset_mm']:g}"
                p["contour_underlay_inset_percent"] = "0"
        if (w if zigzag_width_mm is None else zigzag_width_mm) >= f["zigzag_from_mm"]:
            p["zigzag_underlay"] = "true"
    if max(widths_mm or [0.0]) > SPLIT_SATIN_MM:
        p["max_stitch_length_mm"] = f"{SPLIT_SATIN_MM:g}"
        if p.get("zigzag_underlay") == "true" and fabric != "standard":
            # the zigzag underlay crosses the column too and has its own limit (empty by default:
            # a 10 mm column's underlay sewed 10 mm stitches). "standard" keeps its old output.
            p["zigzag_underlay_max_stitch_length_mm"] = f"{SPLIT_SATIN_MM:g}"
    return p
