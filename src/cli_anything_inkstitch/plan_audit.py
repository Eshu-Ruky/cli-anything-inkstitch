"""Checks on the engine's stitch plan that need more than one render (P9-2d, P9-2e).

Everything here measures engine output, so every number has a control with a
known answer in tests/test_lint_p92.py (CLAUDE.md rule 4a).

Command stream (P9-2d jump_untrimmed, piece_short)
--------------------------------------------------
The CSV export is the only engine output that carries TRIM
(``lib/output.py write_embroidery_file``: ``get_command`` maps a stitch's
jump / trim / color_change / stop flags; CSV is written with ``max_stitch`` /
``max_jump`` infinite and no explicit-trim post-processing, so the rows are
the plan's stitches one for one). Units are 0.1 mm from the design centre;
``artifact/engine_gate.py parse_csv_stream`` reads it.

* jump_untrimmed — reuses ``engine_gate.stream_stats``: a run of JUMP rows is
  one needle-up move, "cut" when a TRIM, COLOR_CHANGE or STOP came since the
  last stitch. Only needle-up moves exist in this list; travel the engine
  stitches through (shorter than collapse_len) is never a JUMP (rule 4a,
  first bullet) and is P9-2e's business.
* piece_short — the thread between two cuts. A piece starts at the design
  start or after a TRIM / COLOR_CHANGE / STOP and holds every STITCH up to
  the next cut. Its size is its *span*: the largest distance between two of
  its needle drops. Not the summed stitch length: a piece's own lock stitches
  go out and back (``lib/stitch_plan/lock_stitch.py``) and would add ~1-2 mm
  of thread to a 1 mm dot without making it any bigger.

Travel in sight (P9-2e)
-----------------------
Between two elements of one colour the engine either jumps or, when the gap
is at most collapse_len and neither a trim, ``force_lock_stitches`` nor a
``min_jump_stitch_length_mm`` asks for a jump, stitches straight from the
last stitch of one to the first stitch of the next with no lock stitches
(``lib/stitch_plan/stitch_plan.py stitch_groups_to_stitch_plan``). That
connector is a real stitch on top of the fabric, and in a JUMP / TRIM count
it is invisible.

The plan does not say where one element ends: the plan SVG splits only at
needle-up moves, the CSV has no element ids. So the design is rendered a
second time with every element set to ``trim_after`` True and ``ties`` Neither (the
"segmented" render). Those params are read only when the plan is assembled:

* ``trim_after`` — ``lib/elements/element.py embroider`` copies it onto the
  last StitchGroup, and ``stitch_groups_to_stitch_plan`` adds the trim;
* ``ties`` — ``EmbroideryElement.lock_stitches``,
  handed to the StitchGroup as ``lock_stitches`` and added by the plan, never
  part of ``stitch_group.stitches`` (the manual-stitch branch of
  ``lib/elements/stroke.py`` passes them the same way);

and an element's own stitches depend only on the previous StitchGroup's
stitches and the next element (``lib/extensions/base.py
elements_to_stitch_groups`` → ``embroider(last_stitch_group, next_element)``),
which those params do not change. So the segmented render has the same
stitches, each element's alone between two needle-up moves. Every boundary
there whose two ends are consecutive needle drops of one section in the real
plan is a stitched-through connector. ``tests/test_lint_p92.py`` checks the
premise: the segmented render's sections, concatenated, are the real plan's
stitches with only lock stitches missing.

A connector is *in sight* when part of it lies on stitching sewn before it
(any fill or satin earlier in stitch order, shrunk by ``ON_STITCHING_INSET_MM``
so stepping off an edge does not count) and that part is not under a
covering element sewn after it (grown by ``HIDDEN_GROW_MM``, half a thread
width). The travel runs that
``tools sequence --branch`` (``data-branch-travel``) and ``tools auto-run``
(``inkstitch:path_type`` ``*-underpath``, written by
``lib/stitches/auto_run.py``) lay are judged the same way, on the engine's
stitches for them.
"""

from __future__ import annotations

from cli_anything_inkstitch.stitch_stream import CUT_COMMANDS, POSITIONED

import math
from typing import Any

from cli_anything_inkstitch.svg.attrs import INKSTITCH_NS as INK_NS  # noqa: E402,F401  one namespace constant
BRANCH_MARK = "data-branch-travel"          # embroidery/branching.py MARK
# Travel on earlier stitching: the earlier stitching is shrunk by this before
# the test, so the step off the element just sewn (the connector starts on
# its edge) is not "on top" of it. Satin pull compensation and fill edge
# stitches reach ~0.2-0.4 mm past the outline.
ON_STITCHING_INSET_MM = 0.4
# Hidden under later stitching: the covering shape is GROWN by this, half a
# 40 wt thread (~0.4 mm wide): the later element's edge penetrations sit on
# its outline and their thread lies half a width past it, so travel along the
# outline is under it. Found on cap_logo (P9-2e): the stem-to-bowl connector
# of the P runs exactly along the bowl column's end line, where the bowl's
# first zigzag lands; with no allowance it read as 0.8 mm in sight.
HIDDEN_GROW_MM = 0.2
# Shorter exposed pieces than this are not reported.
EXPOSED_MIN_MM = 0.5
# Two plan points are the same needle drop within this (plan coordinates are
# rounded to 0.001 user units by extract_stitch_blocks).
SAME_POINT_MM = 0.01
# How far an element's end lock can stop from its last stitch: lock paths are
# scaled to 0.5-1.5 mm steps (lock_stitch.py get_direction_and_length).
LOCK_REACH_MM = 2.0


# -- command stream ------------------------------------------------------------

def stream_pieces(stream: list[tuple[str, float, float]]) -> list[dict[str, Any]]:
    """Thread pieces between cuts: [{"stitches", "span_mm", "at": [x, y]}]."""
    pieces: list[list[tuple[float, float]]] = [[]]
    for cmd, x, y in stream:
        if cmd in CUT_COMMANDS:
            if pieces[-1]:
                pieces.append([])
        elif cmd == "STITCH":
            pieces[-1].append((x, y))
    out = []
    for pts in pieces:
        if not pts:
            continue
        out.append({"stitches": len(pts), "span_mm": round(_span(pts), 2),
                    "at": [round(pts[0][0], 2), round(pts[0][1], 2)]})
    return out


def _span(pts) -> float:
    if len(pts) < 2:
        return 0.0
    try:
        from shapely.geometry import MultiPoint
        hull = MultiPoint(pts).convex_hull
        ring = list(hull.exterior.coords) if hull.geom_type == "Polygon" else list(hull.coords)
    except ImportError:        # pragma: no cover - shapely missing
        ring = pts
    return max(math.dist(a, b) for i, a in enumerate(ring) for b in ring[i + 1:])


# -- segmented render ------------------------------------------------------------

def segmented_copy(root) -> int:
    """Set trim_after and ties on every embroiderable leaf of `root` (a copy).
    Values are encoded through the mined schema (rule 2): ties is a dropdown
    the engine reads with get_int_param, so "Neither" is stored as its index.
    Both are EmbroideryElement params, read the same for every element type;
    the running-stitch entry of the schema is used to encode them.
    ``force_lock_stitches`` is left alone: where it is set the real plan
    jumps at that boundary anyway (stitch_groups_to_stitch_plan add_lock), so
    there is no connector to find, and the schema mines it for no stitch type.
    Returns how many leaves were changed."""
    from cli_anything_inkstitch.embroidery.sequence import _leaves
    from cli_anything_inkstitch.schema.cache import load_schema
    from cli_anything_inkstitch.schema.validate import validate_param
    schema = load_schema()
    st = schema["stitch_types"]["running_stitch"]     # the three are EmbroideryElement params
    enc = {name: validate_param(st, name, value) for name, value in
           (("trim_after", "true"), ("ties", "Neither"))}
    n = 0
    for child in root:
        for e in _leaves(child):
            for name, value in enc.items():
                e.set(f"{{{INK_NS}}}{name}", value)
            n += 1
    return n


def _sections(blocks) -> list[list[tuple[float, float]]]:
    return [[(p[0], p[1]) for p in path] for b in blocks for path in b["paths"]]


def connectors(real_blocks, seg_blocks, uu_per_mm: float) -> list[dict[str, Any]]:
    """Stitched-through element boundaries.

    Each boundary of the segmented render (end of section k → start of k+1)
    that is a pair of consecutive needle drops inside one section of the real
    plan. Returns [{"k": k, "a": (x, y), "b": (x, y), "mm": length}]."""
    tol = SAME_POINT_MM * uu_per_mm
    real = _sections(real_blocks)
    index: dict[tuple[int, int], list[tuple[int, int]]] = {}

    def key(p):
        return (round(p[0] / tol), round(p[1] / tol))

    for si, sec in enumerate(real):
        for i in range(len(sec) - 1):
            index.setdefault(key(sec[i]), []).append((si, i))
    seg = _sections(seg_blocks)
    out = []
    for k in range(len(seg) - 1):
        a, b = seg[k][-1], seg[k + 1][0]
        hit = False
        kx, ky = key(a)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for si, i in index.get((kx + dx, ky + dy), []):
                    q0, q1 = real[si][i], real[si][i + 1]
                    if math.dist(q0, a) <= tol and math.dist(q1, b) <= tol:
                        hit = True
                        break
                if hit:
                    break
            if hit:
                break
        if hit:
            out.append({"k": k, "a": a, "b": b, "mm": math.dist(a, b) / uu_per_mm})
    return out


# -- which element each section belongs to -----------------------------------------

def leaf_footprints(root, uu: float) -> list[dict[str, Any]]:
    """Every embroiderable leaf in stitch order with a footprint (root user
    units): the stitched area of a fill or satin (embroidery/branching.py
    coverage), a hairline buffer for a stroke. `covers` as overlap.collect
    judges it (rows at most COVER_SPACING_MAX_MM apart)."""
    from shapely.geometry import LineString, Point

    from cli_anything_inkstitch.embroidery import overlap
    from cli_anything_inkstitch.embroidery.branching import _subpaths_root, coverage
    from cli_anything_inkstitch.svg.elements import classify
    items = {it.elem: it for it in overlap.collect(root)}
    out = []
    for order, e in enumerate(overlap._leaves(root)):
        it = items.get(e)
        area = it.area if it is not None else None
        if area is None:
            # an element whose geometry cannot be read gets no footprint; its
            # stitches then stay unattributed and lint says travel_unmeasured
            try:
                area = coverage(e, uu)
            except Exception:  # noqa: BLE001
                area = None
        line = None
        if area is None or area.is_empty:
            try:
                subs = _subpaths_root(e, 0.3 * uu)
            except Exception:  # noqa: BLE001 - see above
                subs = []
            parts = [LineString(s) if len(s) >= 2 else Point(s[0]) for s in subs if s]
            if parts:
                from shapely.ops import unary_union
                line = unary_union(parts)
                area = line.buffer(0.5 * uu)
        if area is None or area.is_empty:
            continue
        out.append({"elem": e, "id": e.get("id") or "", "order": order,
                    "kind": classify(e), "area": area,
                    "solid": it is not None,
                    "covers": bool(it is not None and it.covers),
                    "travel": _is_travel(e)})
    return out


def _is_travel(e) -> bool:
    return (e.get(BRANCH_MARK) is not None
            or (e.get(f"{{{INK_NS}}}path_type") or "").endswith("-underpath"))


def assign_sections(seg_blocks, leaves, uu: float) -> list[int | None]:
    """Leaf index (into `leaves`) for each segmented section, monotone in stitch
    order: a section belongs to the first leaf at or after the previous
    section's whose footprint (grown by 1 mm for pull compensation and
    locks) holds most of its needle drops. None when no leaf does."""
    import numpy as np
    import shapely
    grown = [lf["area"].buffer(1.0 * uu) for lf in leaves]
    out: list[int | None] = []
    cur = 0
    for sec in _sections(seg_blocks):
        pts = shapely.points(np.asarray(sec, dtype=float))
        found = None
        for j in range(cur, len(leaves)):
            inside = shapely.contains(grown[j], pts).mean() if len(sec) else 0
            if inside >= 0.8:
                found = j
                break
        out.append(found)
        if found is not None:
            cur = found
    return out


def exposed_travel(real_blocks, seg_blocks, root, uu: float, *,
                   leaves=None, owner=None) -> dict[str, Any]:
    """Connectors and travel runs that lie on earlier stitching in plain sight."""
    from shapely.geometry import LineString
    from shapely.ops import unary_union

    if leaves is None:
        leaves = leaf_footprints(root, uu)
    if owner is None:
        owner = assign_sections(seg_blocks, leaves, uu)
    seg = _sections(seg_blocks)
    joins = connectors(real_blocks, seg_blocks, uu)

    def judge(line, last_sewn: int, next_sewn: int):
        """Exposed length (mm) of `line`, sewn after leaves[..last_sewn] and
        before leaves[next_sewn..]."""
        before = [lf["area"] for lf in leaves[:last_sewn + 1] if lf["solid"]]
        if not before:
            return 0.0, None
        on = unary_union(before).buffer(-ON_STITCHING_INSET_MM * uu)
        if on.is_empty:
            return 0.0, None
        piece = line.intersection(on)
        if piece.is_empty:
            return 0.0, None
        after = [lf["area"] for lf in leaves[next_sewn:] if lf["covers"]]
        if after:
            hide = unary_union(after).buffer(HIDDEN_GROW_MM * uu)
            if not hide.is_empty:
                piece = piece.difference(hide)
        if piece.is_empty:
            return 0.0, None
        under = [lf["id"] for lf in leaves[:last_sewn + 1]
                 if lf["solid"] and lf["area"].intersects(piece)]
        return piece.length / uu, under

    found: list[dict[str, Any]] = []
    unattributed = 0
    for c in joins:
        k = c["k"]
        a_leaf, b_leaf = owner[k], owner[k + 1]
        if a_leaf is None or b_leaf is None:
            unattributed += 1
            continue
        line = LineString([c["a"], c["b"]])
        mm, under = judge(line, a_leaf, b_leaf)
        if mm >= EXPOSED_MIN_MM:
            found.append({"kind": "connector", "after": leaves[a_leaf]["id"],
                          "before": leaves[b_leaf]["id"], "exposed_mm": round(mm, 2),
                          "travel_mm": round(c["mm"], 2), "over": under,
                          "at": [round(c["a"][0] / uu, 2), round(c["a"][1] / uu, 2)]})
    for k, sec in enumerate(seg):
        j = owner[k]
        if j is None or not leaves[j]["travel"] or len(sec) < 2:
            continue
        mm, under = judge(LineString(sec), j - 1, j + 1)
        if mm >= EXPOSED_MIN_MM:
            found.append({"kind": "travel_run", "id": leaves[j]["id"],
                          "exposed_mm": round(mm, 2), "over": under,
                          "at": [round(sec[0][0] / uu, 2), round(sec[0][1] / uu, 2)]})
    return {"exposed": found, "connectors": len(joins),
            "unattributed": unattributed,
            "sections": len(seg), "attributed_sections": sum(o is not None for o in owner)}


# -- needle-up moves, tied to the plan --------------------------------------------

def stream_moves(stream: list[tuple[str, float, float]]) -> list[dict[str, Any]]:
    """Needle-up moves of the command stream after the entry jump, in order:
    [{"cut": bool, "mm": float}]. A move is a run of JUMP rows; it is cut
    when a TRIM, COLOR_CHANGE or STOP came since the last STITCH (as
    engine_gate.stream_stats judges it)."""
    moves: list[dict[str, Any]] = []
    prev = None
    cut = False
    in_jump = False
    first = True
    for cmd, x, y in stream:
        if cmd in CUT_COMMANDS:
            cut = True
        if cmd == "JUMP":
            if not in_jump:
                if first:
                    first = False
                    moves.append(None)            # the entry jump, dropped below
                else:
                    moves.append({"cut": cut, "mm": 0.0})
            if prev is not None and moves[-1] is not None:
                moves[-1]["mm"] += math.hypot(x - prev[0], y - prev[1])
            in_jump = True
        else:
            in_jump = False
            if cmd == "STITCH":
                cut = False
                first = False
        if cmd in POSITIONED:
            prev = (x, y)
    return [m for m in moves if m is not None]


def plan_gaps(real_blocks) -> list[dict[str, Any]]:
    """Needle-up gaps of the real plan in stitch order, the colour changes
    between blocks included (design_model._mark_cut walks them the same way):
    [{"a": end of the section before, "b": start of the next}]."""
    out = []
    prev_end = None
    for block in real_blocks:
        for path in block["paths"]:
            if prev_end is not None:
                out.append({"a": prev_end, "b": (path[0][0], path[0][1])})
            prev_end = (path[-1][0], path[-1][1])
    return out


def untrimmed_after(real_blocks, stream, seg_blocks, leaves, owner, uu: float):
    """For each uncut needle-up move: the element sewn before it, its length
    and where it starts (design mm). The CSV moves and the plan's gaps are
    walked in step and must agree in length within 0.1 mm, else the
    attribution is dropped (returns None) rather than guessed."""
    moves = stream_moves(stream)
    gaps = plan_gaps(real_blocks)
    if len(moves) != len(gaps):
        return None
    for m, g in zip(moves, gaps):
        if abs(m["mm"] - math.dist(g["a"], g["b"]) / uu) > 0.1:
            return None
    sec_ends = [sec[-1] for sec in _sections(seg_blocks)]
    out = []
    for m, g in zip(moves, gaps):
        if m["cut"]:
            continue
        # the real section ends with the element's end lock, which for the
        # default half-stitch lock returns to the last stitch and for other
        # lock styles stops within about a lock's length of it
        k, best = None, LOCK_REACH_MM * uu
        for i, e in enumerate(sec_ends):
            d = math.dist(e, g["a"])
            if d <= best:
                k, best = i, d
        j = owner[k] if k is not None and k < len(owner) else None
        out.append({"mm": round(m["mm"], 2), "after": leaves[j]["id"] if j is not None else None,
                    "at": [round(g["a"][0] / uu, 2), round(g["a"][1] / uu, 2)]})
    return out


def audit(real_blocks, seg_blocks, stream, root, uu: float) -> dict[str, Any]:
    """exposed_travel plus the uncut needle-up moves tied to their elements."""
    leaves = leaf_footprints(root, uu)
    owner = assign_sections(seg_blocks, leaves, uu)
    out = exposed_travel(real_blocks, seg_blocks, root, uu, leaves=leaves, owner=owner)
    out["untrimmed"] = untrimmed_after(real_blocks, stream, seg_blocks, leaves, owner, uu)
    return out
