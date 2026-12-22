"""Resize with recalculation (P6-6): which settings a new size changes.

Scaling the ELEMENTS (svg/units.py scale_design) already keeps the density:
every engine length param is in mm, so the engine lays the same row and
zigzag spacing over the bigger or smaller shape, with more or fewer stitches
(tools/svg_scale.py says the same for the .rde converter). Scaling a stitch
FILE is what wrecks density, and that is what this tool avoids.

What a new size does invalidate is every setting that was chosen FROM a size.
The rules below are the ones the tool already uses to choose them, not new
numbers:

* satin underlay, split and fabric spacing: the fabric ladder text-to-satin
  and shapes-to-satin apply (commands/tools.py FABRICS,
  ``_lettering_satin_params``): centre walk under thin columns, edge walk
  (contour) above, edge walk plus zigzag on wide ones, split over 7 mm.
  Readers: lib/elements/satin_column.py center_walk_underlay,
  contour_underlay, zigzag_underlay, contour_underlay_inset_mm/_percent,
  max_stitch_length_mm, zigzag_underlay_max_stitch_length_mm.
* satin spacing by width: ``params auto-spacing`` (embroidery/spacing.py,
  P4-1). Reader: SatinColumn.zigzag_spacing (zigzag_spacing_mm).
* satin pull compensation by width: the digitizing skill, section 6
  "Width-aware satin comp" (5-10 mm wide: add 0.1-0.2 mm; the low end is
  used). The skill's other band (1-2 mm: lower it to 0.05-0.1) is not
  applied: the cap lessons (cap.py MIN_COLUMN_MM, P3-5) need comp on narrow
  lettering to keep it readable, and the two disagree. Reader:
  SatinColumn.pull_compensation_px (pull_compensation_mm, "mm (each side)").
  ``pull_compensation_percent`` already follows the width; it is left alone.
* fill underlay: the skill, section 5: "Always for fills > 5 mm in any
  direction", skipped on tiny details. Reader: lib/elements/fill_stitch.py
  FillStitch.fill_underlay (default True).
* ripple line count: lib/elements/stroke.py Stroke.line_count is a count, not
  a distance, so a fixed count packs the lines closer when the shape shrinks.
  It is scaled with the design, keeping its parity: lib/stitches/
  ripple_stitch.py _line_count_adjust keeps the count's odd/even "so that
  the end point stays the same even if the design is resized". Skipped when
  min_line_dist_mm is set (it overrides the count, and is in mm already).

A setting is recalculated only when it FOLLOWS the rule at the old size (its
value is what the rule gives there, or the fabric preset's flat value), so a
value someone chose by hand survives a resize and is reported instead
(``overwrite`` recalculates it anyway). A satin with no underlay toggle at
all, and pull compensation that was never set, are not invented: they are
reported as unmanaged.
"""

from __future__ import annotations

from cli_anything_inkstitch.embroidery import spacing as sp

NS = "{http://inkstitch.org/namespace}"

UNDERLAY_TOGGLES = ("center_walk_underlay", "contour_underlay", "zigzag_underlay")
# engine defaults (satin_column.py): contour inset 0.4 mm each side, 0 %
INSET_DEFAULTS = {"contour_underlay_inset_mm": 0.4, "contour_underlay_inset_percent": 0.0}
SPLIT_KEYS = ("max_stitch_length_mm", "zigzag_underlay_max_stitch_length_mm")

# skill section 6 "Width-aware satin comp": 5-10 mm wide, add 0.1-0.2 mm (low end)
WIDE_COMP_FROM_MM = 5.0
WIDE_COMP_EXTRA_MM = 0.1

# skill section 5: underlay always for fills > 5 mm in any direction
FILL_UNDERLAY_FROM_MM = 5.0

ENGINE_SPACING_DEFAULT_MM = sp.ENGINE_DEFAULT_MM
EPS = 1e-6


def _fabrics() -> dict:
    from cli_anything_inkstitch.embroidery.fabric_presets import FABRICS
    return FABRICS


def satin_size(advice: dict) -> dict:
    """What the ladder looks at, {"median", "widest", "shortest_rail"} in mm, from
    wide_shapes.satin_advice."""
    w = advice["width_mm"]
    return {"median": w["median"], "widest": w["widest"], "shortest_rail": advice["shortest_rail_mm"]}


def ladder(median_mm: float, widest_mm: float, fabric: str,
           shortest_rail_mm: float | None = None) -> dict:
    """The fabric ladder's satin params for a column of this width."""
    from cli_anything_inkstitch.embroidery.fabric_presets import _lettering_satin_params
    return _lettering_satin_params([median_mm, median_mm, widest_mm], fabric=fabric,
                                   shortest_rail_mm=shortest_rail_mm)


def _bool(v) -> bool:
    from cli_anything_inkstitch.svg.attrs import engine_bool
    return engine_bool(str(v).strip())


def _float(v, default=None):
    if v in (None, ""):
        return default
    try:
        parts = str(v).split()
        return float(parts[0]) if len(parts) == 1 else None
    except ValueError:
        return default


def _underlay_state(params: dict) -> tuple:
    """Effective underlay settings as the engine reads them (missing = default)."""
    out = [_bool(params.get(k)) for k in UNDERLAY_TOGGLES]
    if out[1]:   # the inset only matters with a contour underlay
        out += [round(_float(params.get(k), d) or 0.0, 4) for k, d in INSET_DEFAULTS.items()]
    return tuple(out)


# Narrow columns on pile (P7-9a, from Ruky's gate review): towel's 0.5 mm a
# side on the ~1 mm columns of 4-6 mm lettering doubled them and closed the
# counters of "EST 2026". Compensation grows with column width (Wilcom, "Push
# and pull compensation": ~0.15 mm at 2 mm, ~0.3 mm at 7 mm); below 2 mm the
# pile fabrics get no more than PILE_NARROW_COMP_MM a side (0.25 at first;
# Ruky's second review still saw the counters closing: Wilcom's 0.15). A starting number,
# not a measurement: P7-9a's towel sew-out decides it.
PILE_FABRICS = ("towel", "fleece")
PILE_NARROW_BELOW_MM = 2.0
PILE_NARROW_COMP_MM = 0.15
# ... and a lighter satin there: no closer than this (second review: "a lighter
# density/pull-comp pass on sub-6 mm text" so it doesn't blur into blobs on
# pile). Also a starting number for the P7-9a sew-out; the laydown under it
# keeps the pile from showing through the open zigzag.
PILE_NARROW_SPACING_MM = 0.5


def pull_comp_for(width_mm: float, fabric_pc_mm: float, fabric: str | None = None) -> float:
    extra = WIDE_COMP_EXTRA_MM if width_mm >= WIDE_COMP_FROM_MM else 0.0
    pc = fabric_pc_mm + extra
    if fabric in PILE_FABRICS and width_mm < PILE_NARROW_BELOW_MM:
        pc = min(pc, PILE_NARROW_COMP_MM)
    return round(pc, 3)


def fabric_spacing_base(fabric: str) -> float:
    base = _fabrics()[fabric]["spacing_mm"]
    return ENGINE_SPACING_DEFAULT_MM if base is None else base


def recalc_satin(params: dict, old: dict, new: dict, *, fabric: str, overwrite: bool = False,
                 thread_weight: int = 40, percent: float = 100.0,
                 old_fabric: str | None = None, adopt_unset: bool = False) -> dict:
    """{"set": {name: value or None}, "kept": [...], "unmanaged": [...]} for one satin.

    ``old`` / ``new`` are satin_size dicts ("shortest_rail" may be left out). A None value in "set"
    removes the attribute (back to the engine default).

    ``old_fabric`` (P7-1 Auto Fabric): the fabric the old values were chosen
    for, when it differs from ``fabric`` (a fabric change rather than, or as
    well as, a size change). ``adopt_unset``: an underlay or pull
    compensation never set is taken over by the rule instead of being
    reported as unmanaged (Auto Fabric applies to every element).
    """
    out: dict = {"set": {}, "kept": [], "unmanaged": []}
    fo = old_fabric or fabric
    lo, ln = (ladder(w["median"], w["widest"], f, w.get("shortest_rail"))
              for w, f in ((old, fo), (new, fabric)))
    unset_underlay = not any(params.get(k) not in (None, "") for k in UNDERLAY_TOGGLES)

    # underlay: centre walk / contour / zigzag, and the contour inset
    if not overwrite and unset_underlay and not adopt_unset:
        out["unmanaged"].append("underlay")
    elif overwrite or unset_underlay or _underlay_state(params) == _underlay_state(lo):
        for k in UNDERLAY_TOGGLES:
            want = "true" if _bool(ln.get(k)) else "false"
            if params.get(k) is None and want == "false":
                continue
            if str(params.get(k)).lower() != want:
                out["set"][k] = want
        for k in INSET_DEFAULTS:
            if ln.get(k) is not None:
                if _float(params.get(k)) != _float(ln[k]):
                    out["set"][k] = ln[k]
            elif params.get(k) is not None and _float(params.get(k)) != INSET_DEFAULTS[k]:
                out["set"][k] = None
    elif _underlay_state(params) != _underlay_state(ln):
        out["kept"].append("underlay")

    # split: max_stitch_length_mm over the split width. The zigzag underlay's own
    # limit follows it, as `params auto-split` writes it (it crosses the column too)
    cur_split = _float(params.get(SPLIT_KEYS[0]))
    old_split, new_split = _float(lo.get(SPLIT_KEYS[0])), _float(ln.get(SPLIT_KEYS[0]))
    if overwrite or cur_split == old_split:
        if cur_split != new_split:
            if new_split is None:
                out["set"][SPLIT_KEYS[0]] = None
                if _float(params.get(SPLIT_KEYS[1])) == cur_split:
                    out["set"][SPLIT_KEYS[1]] = None
            else:
                out["set"][SPLIT_KEYS[0]] = f"{new_split:g}"
                zz = out["set"].get("zigzag_underlay", params.get("zigzag_underlay"))
                if _bool(zz) and params.get(SPLIT_KEYS[1]) in (None, ""):
                    out["set"][SPLIT_KEYS[1]] = f"{new_split:g}"
    elif cur_split != new_split:
        out["kept"].append("split")

    # spacing: the fabric's flat spacing, or auto-spacing's width rule, judged
    # on the stitch length the column sews (a split shortens it: spacing.sewn_length_mm)
    base = fabric_spacing_base(fabric)
    base_old = fabric_spacing_base(fo)
    cur = _float(params.get("zigzag_spacing_mm"), ENGINE_SPACING_DEFAULT_MM)
    method = params.get("split_method")
    rphase = _bool(params.get("random_split_phase"))
    jit = _float(params.get("random_split_jitter_percent"), 0.0) or 0.0
    split_after = (_float(out["set"][SPLIT_KEYS[0]]) if SPLIT_KEYS[0] in out["set"]
                   else cur_split)

    def rule(median, split, b=base, seam_rule=True, fab=fabric):
        sewn = sp.sewn_length_mm(median, split, method=method, random_phase=rphase,
                                 jitter_percent=jit)
        seam = seam_rule and sp.has_seam(median, split, method=method, random_phase=rphase,
                                         jitter_percent=jit)
        v = sp.spacing_for(sewn, base_mm=b, thread_weight=thread_weight, percent=percent,
                           seam=seam)
        if fab in PILE_FABRICS and median < PILE_NARROW_BELOW_MM:
            v = max(v, PILE_NARROW_SPACING_MM)
        return v
    rule_old = rule(old["median"], cur_split, base_old, fab=fo)
    # before P7-1a a seamed split column could be closed to the wide band
    rule_old_noseam = rule(old["median"], cur_split, base_old, seam_rule=False, fab=fo)
    # what params auto-spacing wrote for a split column (it judges min(width, split))
    rule_old_auto = sp.spacing_for(min(old["median"], cur_split) if cur_split else old["median"],
                                   base_mm=base_old, thread_weight=thread_weight, percent=percent)
    rule_new = rule(new["median"], split_after)
    if cur is not None and (overwrite or any(abs(cur - v) < EPS
                                             for v in (rule_old, rule_old_noseam, rule_old_auto,
                                                       base_old))):
        if abs(cur - rule_new) > EPS:
            out["set"]["zigzag_spacing_mm"] = f"{rule_new:g}"
    elif cur is None or abs(cur - rule_new) > EPS:
        out["kept"].append("spacing")

    # pull compensation by width
    fpc = _fabrics()[fabric]["pull_comp_mm"]
    fpc_old = _fabrics()[fo]["pull_comp_mm"]
    raw = params.get("pull_compensation_mm")
    pc = _float(raw)
    if raw in (None, "") and not overwrite and not adopt_unset:
        out["unmanaged"].append("pull_compensation")
    elif overwrite or raw in (None, "") or (
            pc is not None and (abs(pc - fpc_old) < EPS
                                or abs(pc - pull_comp_for(old["median"], fpc_old, fo)) < EPS)):
        want = pull_comp_for(new["median"], fpc, fabric)
        if pc is None or abs(pc - want) > EPS:
            out["set"]["pull_compensation_mm"] = f"{want:g}"
    elif pc is None or abs(pc - pull_comp_for(new["median"], fpc, fabric)) > EPS:
        out["kept"].append("pull_compensation")
    return out


def fill_underlay_for(width_mm: float, height_mm: float) -> bool:
    return max(width_mm, height_mm) > FILL_UNDERLAY_FROM_MM


def recalc_fill(params: dict, old_wh: tuple[float, float], new_wh: tuple[float, float], *,
                overwrite: bool = False) -> dict:
    out: dict = {"set": {}, "kept": [], "unmanaged": []}
    cur = _bool(params.get("fill_underlay", "true"))   # FillStitch.fill_underlay default True
    if overwrite or cur == fill_underlay_for(*old_wh):
        want = fill_underlay_for(*new_wh)
        if want != cur:
            out["set"]["fill_underlay"] = "true" if want else "false"
    elif cur != fill_underlay_for(*new_wh):
        out["kept"].append("fill_underlay")
    return out


def recalc_ripple(params: dict, s: float) -> dict:
    out: dict = {"set": {}, "kept": [], "unmanaged": []}
    if (params.get("stroke_method") or "") != "ripple_stitch":
        return out
    if params.get("min_line_dist_mm") not in (None, ""):
        out["kept"].append("line_count (min_line_dist_mm sets it)")
        return out
    try:
        n = max(int(float(params.get("line_count") or 10)), 1)   # Stroke.line_count default 10
    except ValueError:
        out["kept"].append("line_count")
        return out
    target = n * s
    m = round(target)
    if m % 2 != n % 2:   # _line_count_adjust: the count's parity fixes the end point
        m = m + 1 if (m + 1 - target) <= (target - (m - 1)) else m - 1
    m = max(m, 1 if n % 2 else 2)
    if m != n:
        out["set"]["line_count"] = str(m)
    return out


def detect_fabric(satins: list[tuple[dict, dict]]) -> str:
    """The fabric preset whose ladder explains most satins' underlay at their
    current size ((params, satin_size) pairs); "standard" on a tie
    or when none match."""
    best, best_n = "standard", 0
    for name in _fabrics():
        n = 0
        for params, w in satins:
            if not any(params.get(k) for k in UNDERLAY_TOGGLES):
                continue
            lad = ladder(w["median"], w["widest"], name, w.get("shortest_rail"))
            if _underlay_state(params) == _underlay_state(lad):
                pc = _float(params.get("pull_compensation_mm"))
                n += 1 + (pc is not None and abs(pc - _fabrics()[name]["pull_comp_mm"]) < EPS)
        if n > best_n:
            best, best_n = name, n
    return best
