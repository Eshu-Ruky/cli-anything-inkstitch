"""Physical-constraint checks on a design (P2-3, `validate lint`).

What the machine and fabric can take, judged on the vectors and on the
engine's own stitch plan:

* satin_width  — satin columns narrower or wider than stitchable
                 (artifact/gate.py check_satin, the same thresholds the
                 editor gate uses: < 0.5 mm error, < 1 mm warning, > 8 mm
                 warning, > 12 mm error).
* stitch_long  — thread between two consecutive needle drops longer than
                 8 mm (warning: loose, snags) or 12 mm (error). Measured
                 inside each continuous plan section, so travel the engine
                 jumps is excluded but travel it stitches through (shorter
                 than collapse_len, CLAUDE.md 4a) is included.
* stitch_short — a run of SHORT_RUN or more consecutive stitches each under
                 SHORT_MM: the needle hammering one spot (thread breaks,
                 nests). The engine's half-stitch lock is a run of 4 short
                 steps when its reference stitch is 0.5-0.6 mm; that out-and-
                 back shape is not counted (_half_stitch_lock).
* tiny_object  — stroke or satin elements shorter than TINY_MM: too small
                 to sew as drawn. (Tiny fills are the engine's own "Small
                 Fill" warning, `validate run`.)
* text_small   — lettering groups made by `tools text-to-satin` (g id
                 textN) whose capital/digit height is under TEXT_MIN_MM.
* hoop         — the plan's extent beyond the project's hoop.
* machine_hoop / machine_stitch_record — with `document set-machine`: no hoop
                 of the machine holds the design (error; the payload's
                 `machine.smallest_hoop` names the one that does), and
                 stitches longer than one record of its file format
                 (embroidery/machines.py).
* cap_text_small / cap_text_underlay / cap_text_narrow — cap lettering
                 (P3-5, cap.py text_findings): taller minimum, center-walk
                 underlay on narrow columns, widening suggestions.
* cap_height / cap_width / cap_bill_gap — when the context names a cap
                 (`document set-context --cap-style/--cap-frame`), the plan's
                 extent against cap.py's tunable limits (warnings, P3-2).

P9-2d (thresholds from the shop limits file, limits.py):

* fill_small   — a fill narrower than smallest_fill everywhere (twice its
                 largest inscribed circle): too small to fill.
* fill_narrow  — an elongated fill narrower than narrowest_fill: it would
                 sew cleaner as a satin (`tools fill-to-satin`).
* gap_narrow   — a hole or notch in a fill narrower than narrowest_gap:
                 the fill closes it up when sewn (pull).
* covered      — a fill or satin entirely under later covering elements
                 (wasted stitches; overlap.py's coverage rules).
* jump_untrimmed — a needle-up move longer than longest_jump with no cut
                 before it (plan_audit.py, CSV command stream). The delivery
                 gate's untrimmed_travel is the stricter visible-float check
                 (see the note at engine_gate.py's thresholds, M-4d B5).
* piece_short  — thread between two cuts spanning less than shortest_piece.
* travel_in_sight (P9-2e) — a stitched-through connector or a travel run
                 lying on earlier stitching and not covered later
                 (plan_audit.py exposed_travel).

Drawn, but not sewn as drawn (AU-2; read from the SVG, `_source_findings`):

* not_sewn     — visible text or a picture: the engine sews neither.
* clone_color  — a clone whose own colour the engine does not read.
* sewn_twice   — template shapes outside <defs>, sewn in place as well as in
                 every clone.

Every finding carries `fix` and `by_hand` (P9-2f, fixes.py).
"""

from __future__ import annotations

import math
import re

from cli_anything_inkstitch import cap
from cli_anything_inkstitch.svg.path import flatten_path
from cli_anything_inkstitch.artifact.gate import _finding, check_satin, design_mm_per_unit
from cli_anything_inkstitch.limits import SATIN_MAX_WIDTH_MM, SATIN_WIDE_WARN_MM

LONG_WARN_MM = SATIN_WIDE_WARN_MM       # 8
LONG_ERROR_MM = SATIN_MAX_WIDTH_MM      # 12
SHORT_MM = 0.3
SHORT_RUN = 4
TINY_MM = 1.0
# P1-10: ~4 mm cap height is about the floor for a satin face on a cap
# (tools/reference_designs.py _small_lettering); the digitization skill puts
# satin text below 5 mm as risky. Below 4 mm it is a warning.
TEXT_MIN_MM = 4.0
INK_LABEL = "{http://www.inkscape.org/namespaces/inkscape}label"
# fill_narrow: a fill at least this many times longer than wide (area / width
# over width) is a strip a satin could sew; a round 2 mm dot is not.
FILL_NARROW_ELONGATION = 3.0
# gap_narrow: what closing (grow then shrink by half the gap) fills in is a
# gap only when it is at least this fraction of gap² in area. A concave
# corner's fillet is (1 - pi/4) r² = 0.05 gap²; a slot as deep as it is
# wide is ~1 gap².
GAP_MIN_AREA_FRACTION = 0.5
# covered: what stays visible must be wider than this to count as showing
# (shared outlines leave float-precision slivers).
COVERED_EDGE_MM = 0.1
_SATIN_WIDTH_CHECKS = {"width_min", "width_narrow", "width_max", "width_wide"}


def _half_stitch_lock(pts, end: int, uu_per_mm: float) -> bool:
    """True when the 4 stitches ending at pts[end] are the engine's half-stitch
    lock: lib/stitch_plan/lock_stitch.py ``half_stitch = RelativeLock(...,
    "0 0.5 1 0.5 0")`` goes out and back along one stitch, each step half of
    a reference stitch clamped to 0.5-1.5 mm (``get_direction_and_length``),
    so a 0.5-0.6 mm reference makes four 0.25-0.3 mm steps. It is the
    default lock at both ends of every element; one is not a needle hammering.
    """
    if end < 4:
        return False
    s = end - 4
    tol = 0.05 * uu_per_mm
    return math.dist(pts[s], pts[end]) < tol and math.dist(pts[s + 1], pts[s + 3]) < tol


def _hammering(pts, run: int, end: int, uu_per_mm: float) -> int:
    """Short steps in the run ending at pts[end] that are not a lock.

    A half-stitch lock is four short steps by design; a run that ends (or
    starts) with one counts only the short steps besides it.  Without this,
    one 0.23 mm final stitch before the engine's end lock read as "5
    consecutive stitches under 0.3 mm" (P5-4 cap logo)."""
    eff = run
    if run >= 4 and _half_stitch_lock(pts, end, uu_per_mm):
        eff -= 4
    start = end - run
    if eff >= 4 and _half_stitch_lock(pts, start + 4, uu_per_mm):
        eff -= 4
    return eff


def _plan_findings(paths, uu_per_mm: float, error_mm: float = LONG_ERROR_MM) -> list[dict]:
    out = []
    longs, worst, worst_at = 0, 0.0, None
    shorts = []
    for pts in paths:
        run, run_at = 0, None
        for i, (a, b) in enumerate(zip(pts, pts[1:])):
            d = math.dist(a, b) / uu_per_mm
            if d > LONG_WARN_MM:
                longs += 1
                if d > worst:
                    worst, worst_at = d, [round(a[0] / uu_per_mm, 2), round(a[1] / uu_per_mm, 2)]
            if d < SHORT_MM:
                if run == 0:
                    run_at = [round(a[0] / uu_per_mm, 2), round(a[1] / uu_per_mm, 2)]
                run += 1
            else:
                if run >= SHORT_RUN and _hammering(pts, run, i, uu_per_mm) >= SHORT_RUN:
                    shorts.append((run, run_at))
                run = 0
        if run >= SHORT_RUN and _hammering(pts, run, len(pts) - 1, uu_per_mm) >= SHORT_RUN:
            shorts.append((run, run_at))
    if longs:
        sev = "error" if worst > error_mm else "warning"
        out.append(_finding(sev, "design", "stitch_long",
                            f"{longs} stitch(es) longer than {LONG_WARN_MM:g} mm, the longest "
                            f"{worst:.1f} mm near {worst_at} — loose stitches snag"
                            + (f"; over {error_mm:g} mm the machine cannot sew it as one stitch"
                               if sev == "error" else ""),
                            count=longs, longest_mm=round(worst, 2), at_mm=worst_at))
    for n, at in shorts:
        out.append(_finding("warning", "design", "stitch_short",
                            f"{n} consecutive stitches under {SHORT_MM:g} mm near {at} — the "
                            "needle hammers one spot (thread breaks, nests)",
                            count=n, at_mm=at))
    return out


def _tiny_findings(design: dict, scale: float) -> list[dict]:
    out = []
    for obj in design["objects"]:
        if obj["kind"] == "satin":
            lines = [flatten_path(r) for r in obj.get("rails") or []]
        elif obj["kind"] in ("stroke", "running", "run"):
            lines = [flatten_path(obj.get("d") or "")]
        else:
            continue
        lines = [ln for ln in lines if len(ln) >= 2]
        if not lines:
            continue
        length = max(sum(math.dist(a, b) for a, b in zip(ln, ln[1:])) for ln in lines) * scale
        if length < TINY_MM:
            out.append(_finding("warning", obj["id"], "tiny_object",
                                f"only {length:.2f} mm long — too small to sew as drawn "
                                "(delete it or enlarge it)", length_mm=round(length, 2)))
    return out


def lettering_heights(root, uu_per_mm: float) -> list[tuple]:
    """[(group, cap height mm)] for every lettering group that has capitals or
    digits: `tools text-to-satin` groups (g id textN) and the engine's own
    Lettering / Batch Lettering groups (g carrying inkstitch:lettering, written
    by lib/extensions/batch_lettering.py generate_stitch_plan and the Lettering
    GUI; letters are its inkstitch:letter-group="glyph" groups labeled with
    their character, lib/lettering/font.py). Without the second kind the cap
    small-text check never saw a name made by `font batch --template`."""
    from lxml import etree

    from cli_anything_inkstitch.svg.geometry import ctm_for, transform_d
    out = []
    for g in root.iter():
        if not isinstance(g.tag, str) or etree.QName(g.tag).localname != "g":
            continue
        if not (re.fullmatch(r"text\d+", g.get("id") or "")
                or g.get("{http://inkstitch.org/namespace}lettering") is not None):
            continue
        heights = []
        for letter in g.iter():
            if letter is g or not isinstance(letter.tag, str):
                continue
            if etree.QName(letter.tag).localname != "g":
                continue
            ch = letter.get(INK_LABEL) or ""
            if len(ch) != 1 or not (ch.isupper() or ch.isdigit()):
                continue
            ys = []
            for p in letter.iter():
                if isinstance(p.tag, str) and etree.QName(p.tag).localname == "path" and p.get("d"):
                    ys += [y for _x, y in flatten_path(transform_d(p.get("d"), ctm_for(p)))]
            if ys:
                heights.append((max(ys) - min(ys)) / uu_per_mm)
        if heights:
            out.append((g, max(heights)))
    return out


def _text_findings(root, uu_per_mm: float, min_mm: float = TEXT_MIN_MM) -> list[dict]:
    out = []
    for g, cap_h in lettering_heights(root, uu_per_mm):
        if cap_h < min_mm:
            out.append(_finding("warning", g.get("id"), "text_small",
                                f"lettering \"{g.get(INK_LABEL) or ''}\" is {cap_h:.1f} mm tall "
                                f"(under {min_mm:g} mm satin letters lose their shape)",
                                height_mm=round(cap_h, 2)))
    return out


def _fits(w: float, h: float, hw: float, hh: float) -> bool:
    return (w <= hw and h <= hh) or (w <= hh and h <= hw)


def _hoop_findings(points, uu_per_mm: float, hoop: dict | None, room_mm: float = 0.0,
                   machine_hoops: list | None = None) -> list[dict]:
    """The plan's extent against the project's hoop, `room_mm` (limits
    hoop_room) clear of the frame on every side. With the limits file's
    machine.hoops, also the smallest of them the design fits."""
    if not points:
        return []
    xs = [p[0] / uu_per_mm for p in points]
    ys = [p[1] / uu_per_mm for p in points]
    w, h = max(xs) - min(xs), max(ys) - min(ys)
    W, H = w + 2 * room_mm, h + 2 * room_mm
    room = f" with {room_mm:g} mm clear of the frame" if room_mm else ""
    out = []
    hw = hh = 0.0
    if hoop:
        hw, hh = float(hoop.get("width_mm") or 0), float(hoop.get("height_mm") or 0)
    if hw and hh and not _fits(W, H, hw, hh):
        out.append(_finding("error", "design", "hoop",
                            f"design is {w:.1f} × {h:.1f} mm; hoop \"{hoop.get('name')}\" is "
                            f"{hw:g} × {hh:g} mm{room}", design_mm=[round(w, 1), round(h, 1)],
                            hoop_mm=[hw, hh], room_mm=room_mm))
    if machine_hoops:
        fitting = sorted((hw_ * hh_, [hw_, hh_]) for hw_, hh_ in machine_hoops
                         if _fits(W, H, hw_, hh_))
        if not fitting:
            out.append(_finding("error", "design", "hoop_machine",
                                f"design is {w:.1f} × {h:.1f} mm{room}; it fits none of the "
                                f"machine's hoops ({', '.join(f'{a:g}×{b:g}' for a, b in machine_hoops)})",
                                design_mm=[round(w, 1), round(h, 1)], hoops_mm=machine_hoops,
                                room_mm=room_mm))
        else:
            # the fix for a project-hoop error names the smallest that fits
            for f in out:
                if f["check"] == "hoop":
                    f["smallest_machine_hoop_mm"] = fitting[0][1]
    return out


def _fill_findings(items, uu: float, lim: dict) -> list[dict]:
    """fill_small, fill_narrow and gap_narrow on the fills' stitched areas
    (overlap.collect: the engine's shell-and-holes reading of the path)."""
    import shapely
    from shapely.ops import unary_union

    from cli_anything_inkstitch.embroidery.overlap import OPEN_FILLS, ROW_FILLS
    out = []
    smallest, narrowest, gap = lim["smallest_fill"], lim["narrowest_fill"], lim["narrowest_gap"]
    for it in items:
        if it.kind not in ROW_FILLS and it.kind not in OPEN_FILLS:
            continue
        parts = [p for p in getattr(it.area, "geoms", [it.area])
                 if p.geom_type == "Polygon" and not p.is_empty]
        if not parts:
            continue
        widths = [2 * shapely.maximum_inscribed_circle(p, 0.01 * uu).length / uu for p in parts]
        widest = max(widths)
        if smallest and widest < smallest:
            out.append(_finding("warning", it.id, "fill_small",
                                f"fill is at most {widest:.2f} mm across (under {smallest:g} mm) "
                                "— too small to fill; sew it as a satin or a run, or delete it",
                                width_mm=round(widest, 2)))
        elif narrowest:
            for p, w in zip(parts, widths):
                length = p.area / uu / uu / w if w else 0
                if w < narrowest and length >= FILL_NARROW_ELONGATION * w:
                    out.append(_finding("warning", it.id, "fill_narrow",
                                        f"fill is {w:.2f} mm wide over {length:.0f} mm "
                                        f"(under {narrowest:g} mm) — it would sew cleaner "
                                        "as a satin column", width_mm=round(w, 2),
                                        length_mm=round(length, 1)))
                    break
        if gap:
            r = gap / 2 * uu
            closed = it.area.buffer(r, join_style="round").buffer(-r, join_style="round")
            shut = closed.difference(it.area)
            pieces = [g for g in getattr(shut, "geoms", [shut])
                      if g.geom_type == "Polygon" and g.area / uu / uu >= GAP_MIN_AREA_FRACTION * gap * gap]
            if pieces:
                big = unary_union(pieces)
                c = big.centroid
                out.append(_finding("warning", it.id, "gap_narrow",
                                    f"{len(pieces)} hole(s) or notch(es) in this fill narrower than "
                                    f"{gap:g} mm ({big.area / uu / uu:.1f} mm²) — the fill pulls "
                                    "in and closes them up when sewn",
                                    count=len(pieces), area_mm2=round(big.area / uu / uu, 2),
                                    at_mm=[round(c.x / uu, 2), round(c.y / uu, 2)]))
    return out


def _covered_findings(items, uu: float) -> list[dict]:
    """Fills and satins wholly under later covering elements (overlap.py's
    rules for what covers). Deliberate under-layers are left alone: a
    laydown (P7-5) and raised-satin padding (P8-4, id ..._raise_pad..)."""
    from shapely.ops import unary_union

    from cli_anything_inkstitch.embroidery.laydown import is_laydown_id
    out = []
    shrink = COVERED_EDGE_MM * uu
    for i, a in enumerate(items):
        if is_laydown_id(a.id) or "_raise_pad" in a.id:
            continue
        over = [b for b in items[i + 1:] if b.covers and b.area.intersects(a.area)]
        if not over:
            continue
        visible = a.area.difference(unary_union([b.area for b in over]))
        if visible.is_empty or visible.buffer(-shrink).is_empty:
            out.append(_finding("warning", a.id, "covered",
                                f"entirely hidden under {', '.join(b.id for b in over)}, sewn "
                                "later — its stitches add stiffness and thread and show nowhere",
                                under=[b.id for b in over],
                                area_mm2=round(a.area.area / uu / uu, 2)))
    return out


def _stream_findings(stream, lim: dict, tied: list | None) -> list[dict]:
    """jump_untrimmed and piece_short. `tied` is plan_audit.untrimmed_after:
    the same uncut moves with the element sewn before each and a design-frame
    position; when it could not be tied (None) the CSV's own moves are
    reported, positioned from the design centre."""
    from cli_anything_inkstitch.artifact.engine_gate import stream_stats
    from cli_anything_inkstitch.plan_audit import stream_pieces
    out = []
    longest = lim["longest_jump"]
    if tied is not None:
        for m in tied:
            if m["mm"] > longest:
                out.append(_finding("warning", m["after"] or "design", "jump_untrimmed",
                                    f"{m['mm']} mm needle-up move with no trim before it (over "
                                    f"{longest:g} mm) after {m['after'] or 'an element'} — loose "
                                    f"thread on the fabric (from {m['at']} mm)",
                                    mm=m["mm"], after=m["after"], at_mm=m["at"]))
    else:
        for m in stream_stats(stream)["untrimmed_moves"]:
            if m["mm"] > longest:
                out.append(_finding("warning", "design", "jump_untrimmed",
                                    f"{m['mm']} mm needle-up move with no trim before it (over "
                                    f"{longest:g} mm) — loose thread on the fabric; near "
                                    f"{m['at']} mm from the design centre",
                                    mm=m["mm"], after=None, at_centre_mm=m["at"]))
    short = lim["shortest_piece"]
    if short:
        for pc in stream_pieces(stream):
            if pc["span_mm"] < short:
                out.append(_finding("warning", "design", "piece_short",
                                    f"thread between two cuts spans only {pc['span_mm']} mm "
                                    f"(under {short:g} mm) near {pc['at']} mm from the design "
                                    "centre — a trimmer can miss a piece this short",
                                    span_mm=pc["span_mm"], stitches=pc["stitches"],
                                    at_centre_mm=pc["at"]))
    return out


def _travel_findings(result: dict) -> list[dict]:
    out = []
    for e in result["exposed"]:
        if e["kind"] == "connector":
            out.append(_finding("warning", e["before"], "travel_in_sight",
                                f"the engine stitches straight from {e['after']} to {e['before']} "
                                f"({e['travel_mm']} mm, under collapse_len) and {e['exposed_mm']} mm "
                                f"of that thread lies on {', '.join(e['over'])}, sewn earlier, with "
                                f"nothing sewn over it later (near {e['at']} mm)",
                                after=e["after"], exposed_mm=e["exposed_mm"],
                                travel_mm=e["travel_mm"], over=e["over"], at_mm=e["at"]))
        else:
            out.append(_finding("warning", e["id"], "travel_in_sight",
                                f"travel run {e['id']} lies on {', '.join(e['over'])} for "
                                f"{e['exposed_mm']} mm, in sight: nothing sewn later covers it "
                                f"(near {e['at']} mm)", exposed_mm=e["exposed_mm"],
                                over=e["over"], at_mm=e["at"]))
    if result.get("unattributed"):
        out.append(_finding("warning", "design", "travel_unmeasured",
                            f"{result['unattributed']} stitched-through connector(s) could not "
                            "be tied to the elements either side, so they were not judged"))
    return out


def _engine_plans(project_file: str):
    """(real plan SVG, CSV command stream text, segmented plan SVG), all from one
    snapshot of the design (plan_audit.py says what the segmented render is)."""
    from lxml import etree

    from cli_anything_inkstitch.artifact.design_model import _render_plan, engine_snapshot
    from cli_anything_inkstitch.binary import run_extension
    from cli_anything_inkstitch.engine_output import EngineOutputError
    from cli_anything_inkstitch.plan_audit import segmented_copy
    with engine_snapshot(project_file) as (binary, path):
        plan = _render_plan(binary, path, None)
        csv = run_extension(binary, "output", path, args={"format": "csv"},
                            capture_stdout=True) or b""
        if not csv.strip():
            raise EngineOutputError("output", "wrote no CSV command stream")
        tree = etree.parse(path)
        segmented_copy(tree.getroot())
        tree.write(path)
        seg = _render_plan(binary, path, None)
    return plan, csv.decode("utf-8", "replace"), seg


def _source_findings(root) -> list[dict]:
    """not_sewn, clone_color and sewn_twice: what the SVG shows and the engine
    sews differently, or not at all."""
    from lxml import etree

    from cli_anything_inkstitch.svg.attrs import NONRENDERED_CONTAINERS, in_nonrendered_container
    from cli_anything_inkstitch.svg.elements import is_command_plumbing, is_command_use
    from cli_anything_inkstitch.trace.shape_prep import hidden
    out = []
    for e in root.iter():
        if not isinstance(e.tag, str):
            continue
        tag = etree.QName(e).localname
        name = e.get("id") or f"<{tag}>"
        if tag in NONRENDERED_CONTAINERS:
            if _sewn_in_place(e):
                out.append(_finding("warning", name, "sewn_twice",
                                    f"the shapes inside this <{tag}> are sewn where they were "
                                    "defined, as well as wherever they are used, because it is "
                                    "not inside <defs>"))
            continue
        if tag not in ("text", "image", "use") or in_nonrendered_container(e) or hidden(e):
            continue
        if tag == "use":
            if not is_command_use(e) and not is_command_plumbing(e):
                out += _clone_color_findings(root, e, name)
            continue
        # lib/elements/utils/nodes.py: a TextObject / ImageObject, which only
        # troubleshoot sees (iterate_nodes collects NOT_EMBROIDERABLE_TAGS for it alone)
        what = "text" if tag == "text" else "a picture"
        out.append(_finding("warning", name, "not_sewn",
                            f"this is {what}; Ink/Stitch sews only shapes, so it will be "
                            "missing from the stitch file"))
    return out


def _sewn_in_place(container) -> bool:
    """A <symbol>, <marker> or <pattern> whose shapes the engine walks into:
    lib/elements/utils/nodes.py iterate_nodes stops only at SVG_DEFS_TAG,
    SVG_MASK_TAG and SVG_CLIPPATH_TAG (and at display:none)."""
    from lxml import etree

    from cli_anything_inkstitch.svg.elements import SHAPE_TAGS, has_fill, has_stroke
    from cli_anything_inkstitch.trace.shape_prep import hidden
    skipped = {"defs", "mask", "clipPath"}
    for node in [container, *container.iterancestors()]:
        if etree.QName(node).localname in skipped:
            return False
    # a command's own symbol: its artwork is no design (lib/commands.py is_command_symbol)
    if (container.get("id") or "").startswith("inkstitch_") or hidden(container):
        return False
    return any(isinstance(s.tag, str) and etree.QName(s).localname in SHAPE_TAGS
               and (has_fill(s) or has_stroke(s)) and not hidden(s)
               for s in container.iter())


def _clone_color_findings(root, use, name: str) -> list[dict]:
    """A clone drawn in its own colour but sewn in another. A renderer passes
    the <use>'s fill and stroke down to a source that sets none; the engine
    passes only its `style` attribute (lib/elements/clone.py Clone.resolve_clone:
    ``cloned_node.style = self.node.style + cloned_node.style``) and what the
    clone's own parents set, so a fill="..." attribute or a class is lost."""
    from lxml import etree

    from cli_anything_inkstitch.svg.cascade import own_style, specified
    from cli_anything_inkstitch.svg.elements import SHAPE_TAGS
    from cli_anything_inkstitch.trace.shape_prep import normalize_color
    href = use.get("{http://www.w3.org/1999/xlink}href") or use.get("href") or ""
    source = next((e for e in root.iter() if href == f"#{e.get('id')}"), None)
    if source is None:
        return []
    for shape in source.iter():
        if not isinstance(shape.tag, str) or etree.QName(shape).localname not in SHAPE_TAGS:
            continue
        for prop, initial in (("fill", "#000000"), ("stroke", None)):
            if specified(shape, prop, within=source) is not None:
                continue
            drawn = normalize_color(specified(use, prop, initial))
            sewn = normalize_color(own_style(use, prop)
                                   or specified(use.getparent(), prop, initial))
            if drawn != sewn:
                how = f"sewn in {sewn}" if sewn else "not sewn"
                return [_finding("warning", name, "clone_color",
                                 f"this copy's {prop} is drawn in {drawn or 'no colour'} but "
                                 f"{how}: Ink/Stitch reads a copy's colour only from its style",
                                 drawn=drawn, sewn=sewn)]
    return []


def lint(project_file: str, limits_path: str | None = None) -> dict:
    """All checks. `ok` is False only on error-severity findings.

    Thresholds come from the shop limits file (limits.py): `limits_path`,
    else the one stored in the project (`document set-limits`), else the
    usual values."""
    from lxml import etree

    from cli_anything_inkstitch import limits as LIM
    from cli_anything_inkstitch import plan_audit
    from cli_anything_inkstitch.artifact.design_model import (
        _uu_per_mm, extract_stitch_blocks, read_design)
    from cli_anything_inkstitch.artifact.engine_gate import parse_csv_stream
    from cli_anything_inkstitch.embroidery import overlap
    from cli_anything_inkstitch.fixes import attach_fixes
    from cli_anything_inkstitch.project import ProjectFile

    proj = ProjectFile.load(project_file)
    parsed = LIM.load(limits_path) if limits_path else proj.session.get("limits")
    eff = LIM.effective(parsed)
    lim, mach = eff["limits"], eff["machine"]
    root = etree.parse(proj.svg_path).getroot()
    uu = _uu_per_mm(root)
    design = read_design(project_file)
    scale = design_mm_per_unit(design)

    findings = []
    for obj in design["objects"]:
        if obj["kind"] == "satin":
            # check_satin judges a split satin by its split length (P2-8);
            # stitch_long below judges the real plan lengths
            findings += [f for f in check_satin(obj, scale, narrow_mm=lim["narrowest_satin"],
                                                wide_mm=lim["widest_satin"],
                                                max_mm=mach["longest_stitch"])
                         if f["check"] in _SATIN_WIDTH_CHECKS]
    findings += _source_findings(root)
    findings += _tiny_findings(design, scale)
    findings += _text_findings(root, uu, lim["smallest_letters"])
    items = overlap.collect(root)
    ouu = overlap.uu_per_mm(root)
    findings += _fill_findings(items, ouu, lim)
    findings += _covered_findings(items, ouu)

    plan_svg, csv_text, seg_svg = _engine_plans(project_file)
    blocks = extract_stitch_blocks(plan_svg)["blocks"]
    paths = [p["points"] if isinstance(p, dict) else p for b in blocks for p in b["paths"]]
    findings += _plan_findings(paths, uu, mach["longest_stitch"])
    stream = parse_csv_stream(csv_text)
    seg_blocks = extract_stitch_blocks(seg_svg)["blocks"]
    travel = plan_audit.audit(blocks, seg_blocks, stream, root, uu)
    findings += _stream_findings(stream, lim, travel["untrimmed"])
    findings += _travel_findings(travel)
    pts = [q for p in paths for q in p]
    findings += _hoop_findings(pts, uu, proj.session.get("hoop"), lim["hoop_room"],
                               mach.get("hoops"))
    machine_summary = None
    if proj.session.get("machine"):
        # P9-2i machine profile (document set-machine); the limits file's
        # machine block (P9-2c) is checked by _hoop_findings / stitch_long
        from cli_anything_inkstitch.embroidery.machines import lint_findings
        lengths = [math.dist(a, b) / uu for p in paths for a, b in zip(p, p[1:])]
        dw = (max(q[0] for q in pts) - min(q[0] for q in pts)) / uu if pts else None
        dh = (max(q[1] for q in pts) - min(q[1] for q in pts)) / uu if pts else None
        mf, machine_summary = lint_findings(proj.session["machine"], dw, dh, lengths, _finding)
        findings += mf
    context = proj.session.get("context") or {}
    if pts:
        xs = [q[0] / uu for q in pts]
        ys = [q[1] / uu for q in pts]
        findings += cap.findings(max(xs) - min(xs), max(ys) - min(ys), context, _finding)
    findings += cap.text_findings(root, design, scale, uu, context, _finding)
    attach_fixes(findings, project_file=project_file, design=design, limits=eff,
                 hoop=proj.session.get("hoop"))

    errors = [f for f in findings if f["severity"] == "error"]
    warnings = [f for f in findings if f["severity"] == "warning"]
    out = {"ok": not errors, "errors": errors, "warnings": warnings,
           "checked_objects": len(design["objects"]),
           "hoop": proj.session.get("hoop"), "cap": cap.limits(context),
           "limits": {**eff, "name": (parsed or {}).get("name"),
                      "source": (parsed or {}).get("source") if parsed else None},
           "travel": {k: travel[k] for k in ("connectors", "sections",
                                              "attributed_sections", "unattributed")},
           **({"machine": machine_summary} if machine_summary else {})}
    if parsed:
        if parsed.get("clamped"):
            out["limits_clamped"] = parsed["clamped"]
        if parsed.get("ignored"):
            out["limits_ignored"] = parsed["ignored"]
        nc = LIM.not_checked(parsed)
        if nc:
            out["limits_not_checked"] = nc
    return out
