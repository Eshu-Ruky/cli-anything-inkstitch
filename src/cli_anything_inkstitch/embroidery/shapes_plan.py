"""Filled artwork shapes as a plan of satins, fills and runs: every decision `tools shapes-to-satin`
makes before it writes anything (M-5b).

plan_artwork takes the shapes as outlines (mm, y up) with their fill colours and returns an
ArtworkPlan. No project, no SVG, no engine, so a plan can be tested from a list of points.
shapes_write.py turns the plan into elements."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from cli_anything_inkstitch.embroidery.fabric_presets import FABRICS, underlay_regions
from cli_anything_inkstitch.errors import UserError


@dataclass(frozen=True)
class PlanOptions:
    """The planning options of `tools shapes-to-satin`, with its defaults (its --help explains each)."""
    fabric: str = "standard"
    fallback: str = "fill"
    joints: str = "knockout"
    travel: str = "trim"
    one_column: bool = True
    end_style: str = "path"
    spread_turns: bool = True
    tidy_joins: bool = True
    joint_overlap_mm: float | None = None      # None: the fabric's
    one_pass: bool = True
    merge_colors_de: float | None = None       # None: shape_prep.MERGE_DE
    max_colors: int | None = None
    keep_order: bool = False
    keep_duplicates: bool = False
    wide_as_fill: bool = True
    trim_mm: float = 3.0                       # the document's collapse_len: a longer handoff is a jump


@dataclass
class ArtworkPlan:
    """Lists run over the shapes kept, in drawing order; `order` is the sewing order."""
    opts: PlanOptions
    ids: list[str]
    kept: list[int]                            # each shape's place in what was passed in
    dropped: list[int]                         # ...and the duplicates' places
    duplicates: list
    polys: list
    threads: object                            # shape_prep.ThreadPlan
    thread_of: list[str]
    order: list[int]
    order_splits: list
    outward: bool                              # sewn from the centre (or bottom centre) out
    hashes: list[str]
    spec_of: list[dict]                        # each shape's override
    knockouts: list
    planned: list                              # glyph_columns.PlannedLetter
    fill_of: list[bool]                        # not written as satin
    wide_of: list[str | None]                  # ...and why, for a shape too wide for it
    run_of: list                               # ...or the centre line to sew as a run
    region_of: list[int | None]                # underlay region, see underlay_regions
    region_w: dict[int, float]
    region_size: Counter
    one_pass: dict[int, dict] = field(default_factory=dict)


def _median_w(c) -> float:
    w = sorted(c.widths())
    return w[len(w) // 2] if w else 0.0


def _thin_shape(lt) -> bool:
    from cli_anything_inkstitch.trace import glyph_columns as gc
    return bool(lt.columns) and all(_median_w(c) < gc.MIN_SATIN_MM for c in lt.columns)


def _hairline_run(lt, spec: dict):
    """A shape that is a long drawn line thinner than MIN_SATIN_MM (a hairline arc): its centre
    line (mm), to sew as a bean stitch. Whether or not a satin plan came out of it: a 0.4 mm satin
    is a thread line and a fill can't sew it at all (Thready 11/15: apply the answer to every
    hairline). A shape with a good satin plan at least SATIN_MIN_WIDTH_MM wide stays satin: a thin
    letter is satin like the letters beside it. None otherwise; an override's stitch wins."""
    from cli_anything_inkstitch.limits import SATIN_MIN_WIDTH_MM
    from cli_anything_inkstitch.trace import glyph_columns as gc
    if spec.get("stitch") in ("fill", "satin"):
        return None
    if lt.columns and not _thin_shape(lt):
        return None
    width = gc.outline_width_mm(lt.contours)
    if width >= gc.MIN_SATIN_MM or (lt.ok and lt.columns and width >= SATIN_MIN_WIDTH_MM):
        return None
    line = gc.hairline_centre(lt.contours)
    if not line:
        return None
    length = sum(((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5 for a, b in zip(line, line[1:]))
    return line if length >= gc.HAIRLINE_RUN_MM else None


def _shape_warning(lt, chk: dict, as_fill: bool, run_line) -> str | None:
    """One line per shape about thin strokes at this size (Thready 11/15: one line, not one per
    column)."""
    from cli_anything_inkstitch.trace import glyph_columns as gc
    lim = f"{gc.MIN_SATIN_MM:g}"
    if run_line:
        w = gc.outline_width_mm(lt.contours)
        length = sum(((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5 for a, b in zip(run_line, run_line[1:]))
        return f"a hairline {w:.2f} mm wide, {length:.0f} mm long: sewn as a bean stitch"
    thin = chk.get("thin_columns") or []
    if not thin or as_fill:
        return None
    hair = [t for t in thin if t["hint"] == "hairline"]
    small = [t for t in thin if t["hint"] != "hairline"]
    parts = []
    if small:
        lo, hi = min(t["width_mm"] for t in small), max(t["width_mm"] for t in small)
        rng = f"{lo:.2f}" if abs(hi - lo) < 0.005 else f"{lo:.2f}-{hi:.2f}"
        parts.append(f"{len(small)} column{'s' if len(small) > 1 else ''} {rng} mm wide, under {lim} mm "
                     f"at this size: thicken the art or enlarge the design")
    if hair:
        parts.append(f"{len(hair)} hairline column{'s' if len(hair) > 1 else ''} "
                     f"({min(t['width_mm'] for t in hair):.2f} mm): sew as a running/bean stitch")
    msg = "; ".join(parts)
    if not lt.ok:
        msg += (f" (its plan failed, {chk.get('sewable_bare_pct')} % bare; kept as satin, since a stroke "
                f"this thin can't sew as a fill)")
    return msg


def _design_warnings(planned, fill_of, run_of, polys) -> list[str]:
    """One design-level line with the fix for small strokes: how much to enlarge the design so its
    typical thin (non-hairline) stroke reaches MIN_SATIN_MM (Thready 11/15)."""
    import statistics
    from cli_anything_inkstitch.trace import glyph_columns as gc

    small, shapes = [], 0
    for lt, f, r in zip(planned, fill_of, run_of):
        if r or not lt.columns or f:
            continue
        hair = {t["column"] for t in ((lt.check or {}).get("thin_columns") or []) if t["hint"] == "hairline"}
        ws = [w for k, c in enumerate(lt.columns) if k not in hair and (w := _median_w(c)) < gc.MIN_SATIN_MM]
        if ws:
            small += ws
            shapes += 1
    if not small:
        return []
    wm = statistics.median(small)
    k = gc.MIN_SATIN_MM / wm
    boxes = [q.bounds for q in polys if q is not None]
    width = (max(b[2] for b in boxes) - min(b[0] for b in boxes)) if boxes else 0
    return [f"small strokes ~{wm:.2f} mm wide in {shapes} shape{'s' if shapes > 1 else ''}: enlarge the design "
            f"about {k:.1f}x (to ~{width * k:.0f} mm wide) or thicken the art to {gc.MIN_SATIN_MM:g} mm"]


def _sews_as_fill(lt, spec: dict, fallback: str) -> bool:
    """Whether a planned shape is written as its fill: a failed plan under --fallback fill, no
    columns at all, or an override's stitch: fill / satin."""
    # a thin shape (every column under MIN_SATIN_MM) whose plan failed stays satin, with a warning:
    # tatami can't sew a 0.5 mm stroke at all (Thready, North Stars 11/15)
    as_fill = (not lt.ok and fallback == "fill" and not _thin_shape(lt)) or not lt.columns
    if spec.get("stitch") == "fill":
        as_fill = True
    elif spec.get("stitch") == "satin" and lt.columns:
        as_fill = False
    return as_fill


def _wide_fill_reason(lt, spec: dict) -> str | None:
    """Why a planned shape should sew as its fill rather than satin, or None.

    The rule `element describe` gives as width_advice (embroidery/wide_shapes.py advise): a column
    over 7 mm whose widest interior point is at least twice its narrowest is a fill, because a
    split satin's stitches would change length along it (a disc planned as one 17 mm column). An
    override's stitch: satin keeps the satin."""
    if spec.get("stitch") == "satin":
        return None
    from cli_anything_inkstitch.embroidery.wide_shapes import advise
    for c in lt.columns:
        w = c.widths()
        if not w:
            continue
        inner = sorted(w[1:-1]) if len(w) > 4 else sorted(w)
        adv = advise(sorted(w)[len(w) // 2], inner[0], inner[-1])
        if adv["choice"] == "fill":
            return adv["reason"]
    return None


_UNDERLAY_KEYS = {"center": "center_walk_underlay", "contour": "contour_underlay",
                  "edge": "contour_underlay", "zigzag": "zigzag_underlay"}


def _override_params(spec: dict, satin: bool) -> dict:
    """Stitch params a per-shape override sets (readers: lib/elements/satin_column.py and
    fill_stitch.py). underlay: "center", "contour" (or "edge"), "zigzag", joined with "+", or
    "none"; density_mm: satin spacing; pull_comp_mm; short_stitch_inset ("30 50", percent of the
    width, one value per level) and short_stitch_distance_mm (keep it below the satin spacing, or
    every stitch is shortened); angle: a fill's stitch angle (degrees)."""
    p = {}
    if satin:
        if "underlay" in spec:
            want = {_UNDERLAY_KEYS[u.strip()] for u in str(spec["underlay"]).split("+")
                    if u.strip() and u.strip() != "none"}
            for k in set(_UNDERLAY_KEYS.values()):
                p[k] = "true" if k in want else "false"
        if "density_mm" in spec:
            p["zigzag_spacing_mm"] = f"{float(spec['density_mm']):g}"
        if "pull_comp_mm" in spec:
            p["pull_compensation_mm"] = f"{float(spec['pull_comp_mm']):g}"
        if "short_stitch_inset" in spec:
            v = spec["short_stitch_inset"]
            p["short_stitch_inset"] = " ".join(f"{float(x):g}" for x in (v if isinstance(v, list) else str(v).split()))
        if "short_stitch_distance_mm" in spec:
            p["short_stitch_distance_mm"] = f"{float(spec['short_stitch_distance_mm']):g}"
    elif "angle" in spec:
        p["angle"] = f"{float(spec['angle']):g}"
    return p


OVERRIDE_KEYS = {"split", "seam", "rungs", "joint_overlap_mm", "underlay", "density_mm", "pull_comp_mm", "short_stitch_inset",
                 "short_stitch_distance_mm", "angle", "stitch", "reason"}


def _load_overrides(path) -> dict:
    import json as _json

    try:
        data = _json.loads(open(path, encoding="utf-8").read())
    except (OSError, ValueError) as exc:
        raise UserError(f"--overrides {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise UserError("--overrides: a JSON object of shape id (or sha:<hash>) → override")
    for key, spec in data.items():
        bad = set(spec) - OVERRIDE_KEYS if isinstance(spec, dict) else {"(not an object)"}
        if bad:
            raise UserError(f"--overrides {key}: unknown key(s) {', '.join(sorted(bad))}; "
                            f"known: {', '.join(sorted(OVERRIDE_KEYS))}")
        if spec.get("underlay") is not None:
            for u in str(spec["underlay"]).split("+"):
                if u.strip() not in set(_UNDERLAY_KEYS) | {"none"}:
                    raise UserError(f"--overrides {key}: underlay {u!r} (use center, contour, zigzag, none)")
        if spec.get("stitch") not in (None, "fill", "satin"):
            raise UserError(f"--overrides {key}: stitch is fill or satin")
        if spec.get("rungs") is not None:
            r = spec["rungs"]
            ok = isinstance(r, list) and all(
                isinstance(s, list) and len(s) == 2 and all(isinstance(q, list) and len(q) == 2 for q in s) for s in r)
            if not ok:
                raise UserError(f"--overrides {key}: rungs is a list of [[x1, y1], [x2, y2]] segments")
    return data


def geometry_hash(contours) -> str:
    """A shape's identity that survives renamed ids: its outline rounded to 0.1 mm, hashed."""
    import hashlib

    h = hashlib.sha1()
    for c in contours:
        for x, y in c:
            h.update(f"{round(x, 1):.1f},{round(y, 1):.1f};".encode())
        h.update(b"|")
    return h.hexdigest()[:12]


def _planner_overrides(spec: dict, from_doc) -> dict:
    """The part of a shape's override the column planner takes, its points in the planner's frame."""
    ov = {}
    if spec.get("split") == "none":
        ov["split"] = "none"
    elif isinstance(spec.get("split"), list):
        ov["split"] = [from_doc(tuple(map(float, q))) for q in spec["split"]]
    if spec.get("seam") is not None:
        ov["seam"] = from_doc(tuple(map(float, spec["seam"])))
    if spec.get("rungs"):
        ov["rungs"] = [tuple(from_doc(tuple(map(float, q))) for q in seg) for seg in spec["rungs"]]
    if spec.get("joint_overlap_mm") is not None:
        ov["joint_overlap_mm"] = float(spec["joint_overlap_mm"])
    return ov


def _sew_origin(polys, order: str):
    """Where an outward fabric starts: the design's centre, or the middle of its bottom edge."""
    boxes = [q.bounds for q in polys if q is not None]
    if not boxes:
        return None
    mid_x = (min(b[0] for b in boxes) + max(b[2] for b in boxes)) / 2
    low = min(b[1] for b in boxes)              # planner frame is y up: the bottom edge is the smallest y
    return mid_x, low if order == "bottom_out" else (low + max(b[3] for b in boxes)) / 2


def _identity(p):
    return p


def plan_artwork(shapes: list[tuple[str, str, list]], opts: PlanOptions = PlanOptions(),
                 overrides: dict | None = None, to_doc=_identity, from_doc=_identity) -> ArtworkPlan:
    """Plan [(id, fill, outline contours in mm, y up)], in drawing order.

    overrides: shape id (or sha:<geometry_hash>) -> override, its points in document mm; to_doc and
    from_doc go between the planner's frame and that one."""
    from cli_anything_inkstitch.trace import glyph_columns as gc
    from cli_anything_inkstitch.trace import shape_prep as sp

    kept, duplicates = list(range(len(shapes))), []
    if not opts.keep_duplicates:
        kept, duplicates = sp.dedupe([(i, c) for i, _f, c in shapes])
    dropped = sorted(set(range(len(shapes))) - set(kept))
    ids, fills, contours = ([shapes[k][n] for k in kept] for n in range(3))
    polys = [sp.outline_polygon(c) for c in contours]

    areas: dict[str, float] = {}
    for fill, poly in zip(fills, polys):
        areas[fill] = areas.get(fill, 0.0) + (poly.area if poly is not None else 0.0)
    max_de = sp.MERGE_DE if opts.merge_colors_de is None else opts.merge_colors_de
    threads = sp.merge_colors(areas, max_de=max_de, max_colors=opts.max_colors) if areas else sp.ThreadPlan({})
    thread_of = [threads.thread.get(fill, fill) for fill in fills]

    preset = FABRICS[opts.fabric]
    origin = _sew_origin(polys, preset["order"])
    outward = preset["order"] in ("centre_out", "bottom_out") and not opts.keep_order and origin is not None
    if opts.keep_order or len(ids) < 2:
        order, order_splits = list(range(len(ids))), []
    elif outward:
        order, order_splits = sp.centre_out_order(thread_of, polys, origin)
    else:
        order, order_splits = sp.thread_order(thread_of, polys)

    hashes = [geometry_hash([[to_doc(p) for p in c] for c in cs]) for cs in contours]
    overrides = overrides or {}
    spec_of = [overrides.get(i) or overrides.get(f"sha:{h}") or {} for i, h in zip(ids, hashes)]
    plan_ov = {i: ov for i, spec in zip(ids, spec_of) if (ov := _planner_overrides(spec, from_doc))}
    # same-thread overlaps (a V joint drawn as two strokes): the later one tucks under the first
    plan_contours, knockouts = sp.knockout_overlaps(contours, polys, thread_of, order, ids, joints=opts.joints)
    planned = gc.plan_shapes(list(zip(ids, plan_contours)), one_column=opts.one_column, overrides=plan_ov,
                             spread_turns_on=opts.spread_turns, tidy_joins_on=opts.tidy_joins,
                             end_style=opts.end_style,
                             joint_overlap_mm=preset["joint_overlap_mm"]
                             if opts.joint_overlap_mm is None else opts.joint_overlap_mm)
    if opts.travel == "trim":
        # Sew each shape's columns in an order that keeps travel off bare fabric, so a connected
        # shape runs end to end instead of filling one part, jumping, and filling the rest from the
        # other way (a mid-shape jump --travel trim would trim). Geometry is unchanged; only the sew
        # order. On an outward fabric (centre_out / bottom_out) the reorder may not undo that push
        # (Bob 11/16). --travel route orders via auto_satin itself, so it's skipped there.
        from cli_anything_inkstitch.trace.joins import apply_order
        for lt in planned:
            apply_order(lt, gc.route_order(lt, outward_from=origin if outward else None))

    fill_of = [_sews_as_fill(lt, spec, opts.fallback) for lt, spec in zip(planned, spec_of)]
    wide_of = [_wide_fill_reason(lt, spec) if opts.wide_as_fill and not f else None
               for lt, spec, f in zip(planned, spec_of, fill_of)]
    run_of = [_hairline_run(lt, spec) for lt, spec in zip(planned, spec_of)]
    # a run is not a satin either: one-pass etc. skip it
    fill_of = [f or bool(w) or bool(r) for f, w, r in zip(fill_of, wide_of, run_of)]
    # One underlay setting per design region (same thread, near each other): see underlay_regions.
    region_of, region_w = underlay_regions(planned, thread_of, fill_of)
    plan = ArtworkPlan(opts, ids, kept, dropped, duplicates, polys, threads, thread_of, order, order_splits,
                       outward, hashes, spec_of, knockouts, planned, fill_of, wide_of, run_of, region_of,
                       region_w, Counter(r for r in region_of if r is not None))
    if opts.one_pass and opts.travel != "route":
        _plan_passes(plan, origin if outward else None)
    return plan


def _plan_passes(plan: ArtworkPlan, outward_from) -> None:
    """One pass per satin, decided in SEWING order (thread order), so each shape's first column
    knows where the needle arrives from. A shape kept as fill ends somewhere we don't model."""
    from cli_anything_inkstitch.trace import glyph_columns as gc

    arrival = None
    for i in plan.order:
        if plan.fill_of[i]:
            arrival = None
            continue
        plan.one_pass[i] = gc.plan_one_pass(plan.planned[i], arrival=arrival,
                                            trim_handoffs=plan.opts.travel == "trim",
                                            trim_mm=plan.opts.trim_mm, outward_from=outward_from)
        arrival = plan.one_pass[i]["exit"]
