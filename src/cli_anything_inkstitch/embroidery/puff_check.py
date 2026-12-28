"""3D puff checks: will this design cut its foam cleanly and hide it?

``check_puff(project_file)`` reads a design and reports what is wrong with its
puff columns and where. It never writes: the engine runs on a private copy, so
a caller may run it in a loop (``artwork fix`` does).

Two kinds of check:

* **From the design** (no engine): column width, sharp corners, open ends
  without a cap, gaps and counters too small to tear the foam out of, stacked
  columns, puff settings that something changed, the foam stop, the order.
* **From the stitches**: the design's own command stream (the engine's CSV
  export, ``lib/output.py write_embroidery_file``) is measured, so a setting
  the engine ignores or a rule of ours that fails still shows up. The foam is
  cut where needle holes sit close together, so the outline of the puffed area
  is walked and every stretch without a line of holes is reported. Bare foam,
  holes punched inside a column, holes crowded into one spot and thread lying
  over loose foam are measured the same way.

Sources of the limits are next to each constant. "starting point" means nobody
publishes a number; a sew-out decides.

Coordinates are page millimetres from the top left of the viewBox, y down.
"""

from __future__ import annotations

import math
import re

from cli_anything_inkstitch.embroidery import puff as pf

SPACING_IDEAL_MAX_MM = 0.22   # Ruky's sew-out advice: 0.18-0.22 mm by thread weight
SPACING_MAX_MM = 0.30         # widest spacing used on foam anywhere (cap satin 0.25-0.30)
SPACING_MIN_MM = 0.16         # Hatch 0.16 is the tightest published
MIN_GAP_MM = 1.27             # Printful: at least 0.05 in (1.27 mm) between puffed parts
MIN_COUNTER_MM = 2.0          # starting point: closed foam can't be pulled out sideways,
                              # so it needs more room than an open gap
CORNER_TURN_DEG = 75.0        # turn within one column width: inner radius under about 1/4
                              # of the width, where the inner stitches pile up (geometry)
STACK_MM = 1.2                # joins run 0.8 mm into the stem (puff.JOIN_OVERLAP_MM)

HOLE_GAP_MM = 0.35            # needle holes further apart than this don't make a tear line:
                              # the loosest puff satin is 0.30 (caps), flat satin is 0.40
CUT_REACH_MM = 0.65           # the cut may sit this far from the edge: caps cut
                              # 0.5 mm past the end (puff.CAP_OVERHANG_MM)
UNCUT_MIN_MM = 0.5            # shorter uncut stretches are corners, not leaks
THREAD_MM = 0.4               # 40 wt thread width as sewn
BARE_MIN_MM2 = 0.5            # smallest bare patch worth naming
INNER_HOLES_MAX = 0.8         # needle holes per mm2 inside a column (good puff: under 0.3;
                              # a split column or a fill: over 1), centre run not counted
CROWD_RADIUS_MM = 0.4
CROWD_MAX = 28                # holes within CROWD_RADIUS_MM (calibrated, tests/test_puff_check.py)
LOOSE_THREAD_MM = 1.0         # thread this long over loose foam


def _finding(severity, obj, check, message, at=None, *, value=None, limit=None, unit="mm",
             fix=None):
    out = {"severity": severity, "object": obj, "check": check, "message": message,
           "source": "puff", "at": [round(at[0], 2), round(at[1], 2)] if at is not None else None}
    if value is not None:
        out["value"] = round(value, 2)
    if limit is not None:
        out["limit"] = limit
    if value is not None or limit is not None:
        out["unit"] = unit
    out["fix"] = fix or {"command": None, "auto": False, "note": ""}
    return out


def _note(text):
    return {"command": None, "auto": False, "note": text}


# ---- reading the design ----------------------------------------------------------

def _params(elem) -> dict:
    from cli_anything_inkstitch.svg.attrs import INKSTITCH_NS
    pre = f"{{{INKSTITCH_NS}}}"
    return {k[len(pre):]: v for k, v in elem.attrib.items() if k.startswith(pre)}


def _floats(value, default) -> list[float]:
    """Numbers as get_float_param / get_split_float_param (lib/elements/
    element.py) read them: the default when empty or not a number."""
    try:
        return [float(v) for v in str(value).split()] or [default]
    except ValueError:
        return [default]


def _page(root):
    """(user units -> page mm) as a function."""
    from cli_anything_inkstitch.svg.units import mm_per_user_unit
    k = mm_per_user_unit(root)
    vb = (root.get("viewBox") or "0 0").replace(",", " ").split()
    try:
        ox, oy = float(vb[0]), float(vb[1])
    except (ValueError, IndexError):
        ox = oy = 0.0
    return lambda p: ((p[0] - ox) * k, (p[1] - oy) * k)


def _rails_mm(elem, page):
    from cli_anything_inkstitch.svg.geometry import apply_matrix, ctm_for
    rails = pf.satin_rails(elem)
    if rails is None:
        return None
    m = ctm_for(elem)
    return [[page(apply_matrix(m, x, y)) for x, y in r] for r in rails]


def _fill_poly(elem, page):
    """A puffed fill's area in page mm."""
    from shapely import transform

    from cli_anything_inkstitch.embroidery.coverage import _fill_area
    from cli_anything_inkstitch.svg.geometry import apply_matrix, ctm_for
    from cli_anything_inkstitch.svg.path import element_d
    m = ctm_for(elem)
    return transform(_fill_area(element_d(elem)),
                     lambda x, y: page(apply_matrix(m, x, y)), interleaved=False)


def _read(root, context: dict, ids):
    """The puff columns and what sews around them.

    A column is puffed when `tools puff` recorded it in the design context or
    it still has a puff end cap (an undo step can drop one without the other).
    An id asked for that is not puffed yet is "planned": only its shape is
    checked.
    """
    from cli_anything_inkstitch.cap import CAP_SUFFIX
    from cli_anything_inkstitch.svg.attrs import qname
    from cli_anything_inkstitch.svg.elements import classify

    order = pf.stitchables(root)
    by_id = {e.get("id"): e for e in order}
    caps = {i: i.split(CAP_SUFFIX)[0] for i in by_id if CAP_SUFFIX in i}
    known = {i for i in (context.get("puff") or {}).get("ids") or [] if i in by_id}
    known |= {c for c in caps.values() if c in by_id}
    wanted = [i for i in ids if i in by_id] if ids else [i for i in by_id if i in known]
    page = _page(root)
    cols = []
    for i in wanted:
        e = by_id[i]
        rails = _rails_mm(e, page) if classify(e) == "satin_column" else None
        cols.append({"id": i, "elem": e, "rails": rails, "params": _params(e),
                     "state": "puffed" if i in known else "planned"})
    from cli_anything_inkstitch.embroidery.puff_fill import fill_of
    under = {fill_of(i) for i in known} & set(by_id)      # fills sewn inside a puffed border
    parents = [by_id[i].getparent() for i in known]
    block = [e for e in order if e.get("id") in known or caps.get(e.get("id")) in known
             or e.get("id") in under
             or (e.get(qname("path_type")) == "satin-underpath"
                 and any(e.getparent() is p for p in parents))]
    return {"order": order, "block": block, "columns": cols, "known": known, "page": page,
            "caps": {i: _rails_mm(by_id[i], page) for i, c in caps.items() if c in known},
            "fills": {i: _fill_poly(by_id[i], page) for i in sorted(under)},
            "missing": [i for i in ids or [] if i not in by_id]}


# ---- checks on the shapes ----------------------------------------------------------

def _closed(rails) -> bool:
    return pf._closed(rails[0], 0.05)


def _width_samples(a, b):
    """The column's body as width samples, thin tips left out (puff.split_tips)."""
    return pf.split_tips(pf.width_profile(a, b), _closed([a, b]))[0]


def _where(body, width):
    """The middle of the longest stretch that is at least as bad as ``width``."""
    best, run = [], []
    for s in body:
        run = run + [s] if abs(s[1] - width) < 0.15 else []
        best = max(best, run, key=len)
    return best[len(best) // 2][2] if best else min(body, key=lambda s: abs(s[1] - width))[2]


def _width_checks(col) -> list[dict]:
    a, b = col["rails"]
    body, tips = pf.split_tips(pf.width_profile(a, b), _closed(col["rails"]))
    narrow, wide = pf.sustained_widths(body)
    i, out = col["id"], []
    if narrow < pf.HARD_MIN_WIDTH_MM - 0.02:
        out.append(_finding("error", i, "too_narrow",
                            f"{narrow:.1f} mm wide here, under {pf.HARD_MIN_WIDTH_MM:g} mm: the "
                            "stitches crush the foam flat", _where(body, narrow), value=narrow,
                            limit=pf.HARD_MIN_WIDTH_MM,
                            fix=_note("widen it, or sew this part flat")))
        slim = narrow
    else:
        # a slanted end passes through 2-3 mm on its way to the point
        body3 = pf.split_tips(pf.width_profile(a, b), _closed(col["rails"]), pf.MIN_WIDTH_MM)[0]
        slim = pf.sustained_widths(body3)[0] if body3 else narrow
    if pf.HARD_MIN_WIDTH_MM - 0.02 <= slim < pf.MIN_WIDTH_MM - 0.02 <= pf.MIN_WIDTH_MM:
        narrow = slim
        out.append(_finding("warning", i, "narrow",
                            f"{narrow:.1f} mm wide here, under the {pf.MIN_WIDTH_MM:g} mm that "
                            "keeps foam standing up", _where(body, narrow), value=narrow,
                            limit=pf.MIN_WIDTH_MM, fix=_note("widen it to 3 mm or more")))
    for limit, sev, check, why, note in (
            (pf.HARD_MAX_WIDTH_MM, "error", "too_wide",
             "far too wide for one puff column", "split the shape into columns or sew it flat"),
            (pf.SPLIT_FROM_MM, "warning", "wide_split",
             "wide enough that the stitches must be split, which puts needle holes through "
             "the foam", "split the shape into narrower columns for a cleaner raise"),
            (pf.MAX_WIDTH_MM, "warning", "wide",
             "long loose stitches here can snag and let the foam bulge",
             "7 mm or narrower is safest")):
        if wide > limit + 0.02:
            out.append(_finding(sev, i, check, f"{wide:.1f} mm wide here: {why}",
                                _where(body, wide), value=wide, limit=limit, fix=_note(note)))
            break
    return out


def _corner_checks(col) -> list[dict]:
    """A centre line that turns CORNER_TURN_DEG within one column width."""
    from shapely.geometry import LineString

    from cli_anything_inkstitch.embroidery.wide_shapes import centre_line
    a, b = col["rails"]
    if len(a) < 3 and len(b) < 3:
        return []
    line = LineString(centre_line(a, b, n=240))
    L = line.length
    width = sorted(s[1] for s in _width_samples(a, pf._orient(a, b)))
    if not width or L < 1:
        return []
    w = width[len(width) // 2]
    closed = math.dist(line.coords[0], line.coords[-1]) < 0.05
    out, best, last_s = [], None, None

    def direction(s, h=0.15):
        if closed:
            s %= L
        p, q = line.interpolate(max(s - h, 0)), line.interpolate(min(s + h, L))
        return math.atan2(q.y - p.y, q.x - p.x)
    s = 0.0 if closed else w / 2 + 0.15
    end = L if closed else L - w / 2 - 0.15
    hits = []
    while s <= end:
        d = abs(math.degrees(direction(s + w / 2) - direction(s - w / 2))) % 360
        d = min(d, 360 - d)
        if d >= CORNER_TURN_DEG:
            hits.append((s, d))
        s += 0.25
    for s, d in [*hits, (math.inf, 0)]:
        if last_s is not None and s - last_s > w:
            p = line.interpolate(best[0])
            out.append(_finding(
                "warning", col["id"], "sharp_corner",
                f"the column turns {best[1]:.0f} degrees within its own width: needle holes pile "
                "up inside the corner and spread apart outside it, where foam shows",
                (p.x, p.y), value=best[1], limit=CORNER_TURN_DEG, unit="degrees",
                fix=_note("round the corner, or cut the column in two there and let one half "
                          "run over the end of the other")))
            best = None
        if d and (best is None or d > best[1]):
            best = (s, d)
        last_s = s
    return out


def _inscribed(poly) -> tuple[float, tuple]:
    """(diameter of the largest circle that fits, its centre)."""
    from shapely import maximum_inscribed_circle
    r = maximum_inscribed_circle(poly, tolerance=0.02)
    return 2 * r.length, tuple(r.coords[0])


def _spacing_checks(cols, caps, fills, cap_owner) -> list[dict]:
    """Foam trapped between puffed parts, and puff stacked on puff."""
    from shapely.geometry import LineString, Polygon
    from shapely.ops import nearest_points, unary_union
    polys = {c["id"]: c["poly"] for c in cols}
    # a cap cuts the foam 0.5 mm past the column, so it takes part of the gap
    full = {i: unary_union([p.buffer(0.01)] + [pf.outline_polygon(*r).buffer(0.01)
                                               for k, r in caps.items() if r and cap_owner(k) == i])
            for i, p in polys.items()}
    out = []
    ids = list(polys)
    covered = unary_union([*full.values(), *fills.values()])
    for k, i in enumerate(ids):
        for j in ids[k + 1:]:
            d = full[i].distance(full[j])
            if 0 < d < MIN_GAP_MM - 0.02:
                p, q = nearest_points(full[i], full[j])
                if covered.contains(LineString([p, q]).interpolate(0.5, normalized=True)):
                    continue                     # a third column fills the gap
                out.append(_finding(
                    "warning", i, "narrow_gap",
                    f"only {d:.2f} mm between {i} and {j}: a strip of foam this thin breaks "
                    "instead of tearing out", ((p.x + q.x) / 2, (p.y + q.y) / 2), value=d,
                    limit=MIN_GAP_MM,
                    fix=_note("move them apart, or let one run about 0.8 mm into the other")))
            both = polys[i].intersection(polys[j])
            for g in getattr(both, "geoms", [both]):
                if g.geom_type != "Polygon" or g.area < 0.5:
                    continue
                size, at = _inscribed(g)
                if size > STACK_MM:
                    out.append(_finding(
                        "warning", i, "stacked",
                        f"{i} and {j} sew over each other here: the second pass flattens the "
                        "foam and doubles the thread", at, value=size, limit=STACK_MM,
                        fix=_note("cut one column so it ends about 0.8 mm inside the other")))
    for g in _pieces(covered):
        for ring in g.interiors:
            hole = Polygon(ring)
            size, at = _inscribed(hole)
            if 0.05 < size < MIN_COUNTER_MM:
                near = min(polys, key=lambda i: polys[i].distance(hole))
                out.append(_finding(
                    "warning", near, "small_counter",
                    f"a closed hole only {size:.1f} mm across: the foam inside it can't be "
                    "pulled out", at, value=size, limit=MIN_COUNTER_MM,
                    fix=_note("open the hole up, close it completely, or sew this letter flat")))
    return out


def _pieces(geom):
    return [g for g in getattr(geom, "geoms", [geom]) if g.geom_type == "Polygon"]


def _end_checks(cols, cap_ids, refit) -> list[dict]:
    """Open ends of puffed columns with neither a cap nor a join."""
    from shapely.geometry import Point

    from cli_anything_inkstitch.cap import CAP_SUFFIX
    out = []
    polys = {c["id"]: c["poly"] for c in cols}
    for c in cols:
        if c["state"] != "puffed":
            continue
        for end in pf.end_caps(c["rails"][0], c["rails"][1], 1.0):
            if (f"{c['id']}{CAP_SUFFIX}{end['end']}" in cap_ids or "probe" not in end
                    or any(p.distance(Point(end["probe"])) < 0.3
                           for i, p in polys.items() if i != c["id"])
                    or c["poly"].contains(Point(end["probe"]))):      # ends on itself: a 9
                continue
            c.setdefault("open_ends", []).append(end)
            if end["width_mm"] < pf.POINTED_END_MM:
                continue
            out.append(_finding(
                "error", c["id"], "open_end",
                f"the {end['end']} of this column ({end['width_mm']:.1f} mm wide) has no cap and "
                "doesn't run into another column: foam will stick out", end["probe"],
                value=end["width_mm"], limit=pf.POINTED_END_MM, fix=refit))
    return out


def _setting_checks(col, refit) -> list[dict]:
    """Puff settings something else changed. Defaults and readers:
    lib/elements/satin_column.py (see puff.py)."""
    from cli_anything_inkstitch.svg.attrs import engine_bool
    p, i = col["params"], col["id"]
    at = col["poly"].representative_point()
    at = (at.x, at.y)
    out = []
    spacing = _floats(p.get("zigzag_spacing_mm"), 0.4)[0]
    if spacing > SPACING_IDEAL_MAX_MM + 1e-6:
        bad = spacing > SPACING_MAX_MM + 1e-6
        out.append(_finding("error" if bad else "warning", i, "spacing_too_open",
                            f"stitches are {spacing:g} mm apart; on foam they need 0.18 to 0.22 mm "
                            "to cut and cover it", at, value=spacing, limit=SPACING_IDEAL_MAX_MM,
                            fix=refit if bad else _note("0.18 to 0.22 mm, by thread weight")))
    elif spacing < SPACING_MIN_MM - 1e-6:
        out.append(_finding("warning", i, "spacing_too_tight",
                            f"stitches are {spacing:g} mm apart: thread breaks get likely and the "
                            "foam can be cut right through", at, value=spacing,
                            limit=SPACING_MIN_MM, fix=_note("0.18 mm is the usual puff spacing")))
    on = [n for n in ("contour_underlay", "zigzag_underlay") if engine_bool(p.get(n))]
    if on:
        out.append(_finding("error", i, "underlay_on",
                            f"{' and '.join(n.replace('_', ' ') for n in on)} is on: it flattens "
                            "the foam before the top stitches cover it", at, fix=refit))
    if not engine_bool(p.get("center_walk_underlay")):
        out.append(_finding("warning", i, "no_tack_down",
                            "no centre run: nothing holds the foam before the dense stitches start",
                            at, fix=refit))
    pull = max(abs(v) for k in ("pull_compensation_mm", "pull_compensation_percent")
               for v in _floats(p.get(k), 0.0))
    if pull > 1e-6:
        out.append(_finding("warning", i, "pull_compensation_on",
                            "pull compensation is on: foam already holds the column at its width, "
                            "so it sews too wide", at, fix=refit))
    split = _floats(p.get("max_stitch_length_mm"), 0.0)[0]
    widest = max((s[1] for s in _width_samples(col["rails"][0], pf._orient(*col["rails"]))),
                 default=0)
    if 0 < split < widest and widest <= pf.SPLIT_FROM_MM:
        out.append(_finding("error", i, "split_on",
                            f"long stitches are split at {split:g} mm: needle holes across the "
                            "middle cut the foam apart", at, value=split, limit=round(widest, 2),
                            fix=refit))
    return out


def _order_checks(d, refit) -> tuple[list[dict], bool]:
    """The foam stop and what sews after the puff. Second value: the puff is
    one block behind a stop, so its stitches can be told apart in the plan."""
    from cli_anything_inkstitch.cap import CAP_SUFFIX
    from cli_anything_inkstitch.embroidery.sequence import stops_after
    order, block = d["order"], d["block"]
    in_block = {id(e) for e in block}
    first = next(k for k, e in enumerate(order) if id(e) in in_block)
    last = max(k for k, e in enumerate(order) if id(e) in in_block)
    before, during = order[:first], order[first:last + 1]
    out = []
    ready = True
    if before and not any(stops_after(e) for e in before[-1:]):
        ready = False
        out.append(_finding("error", before[-1].get("id"), "foam_stop_missing",
                            "the machine doesn't stop before the puff, so there is no moment to "
                            "lay the foam", fix=refit))
    late = [e for e in during if id(e) not in in_block]
    if late:
        ready = False
    stopped = stops_after(order[last])
    after = order[last + 1:]
    for e in late + ([] if stopped else after):
        out.append(_finding("error", e.get("id"), "flat_over_foam",
                            f"{e.get('id')} is flat but sews after the foam is down, so it "
                            "stitches loose foam into the design", fix=refit))
    if stopped and after:
        out.append(_finding("info", after[0].get("id"), "flat_after_puff",
                            f"{len(after)} flat part(s) sew after the puff: tear the foam away at "
                            "the stop first", fix=_note("sewing the puff last is safer")))
    place = {e.get("id"): k for k, e in enumerate(order)}
    for cap in d["caps"]:
        col = re.split(re.escape(CAP_SUFFIX), cap)[0]
        if place[cap] > place.get(col, math.inf):
            out.append(_finding("warning", cap, "cap_over_column",
                                f"this end cap sews after {col}: it should be tucked under the "
                                "column's end, not lie on top", fix=refit))
    for e in block[:-1]:
        if stops_after(e):
            out.append(_finding("warning", e.get("id"), "stop_inside_puff",
                                "the machine stops in the middle of the puff", fix=_note(
                                    "remove this stop unless you mean to add more foam here")))
    return out, ready


def _left_flat(d, cols) -> list[dict]:
    """Flat satin pieces that touch a puffed one of the same letter: tools
    puff leaves a piece flat when it is too thin, and the letter then rises in
    parts."""
    from cli_anything_inkstitch.svg.elements import classify
    in_block = {id(e) for e in d["block"]}
    out = []
    for e in d["order"]:
        if id(e) in in_block or classify(e) != "satin_column":
            continue
        kin = [c for c in cols if c["elem"].getparent() is e.getparent()]
        rails = _rails_mm(e, d["page"]) if kin else None
        if not rails:
            continue
        poly = pf.outline_polygon(*rails)
        near = [c["id"] for c in kin if c["poly"].distance(poly) < 0.3]
        if near and poly.area > 1.0:
            p = poly.representative_point()
            out.append(_finding(
                "warning", e.get("id"), "left_flat",
                f"this piece is flat but touches raised column {near[0]}: the shape will stand "
                "up in parts", (p.x, p.y),
                fix=_note("widen the piece so it can be puffed, or sew the whole shape flat")))
    return out


# ---- checks on the stitches ----------------------------------------------------------

def _stream(project_file, d, ready, binary):
    """The puff's own commands in page mm: [(command, x, y)].

    The engine exports coordinates from the design's "origin" command or else
    the middle of its stitches (lib/output.py get_origin). The private copy
    gets an origin command on the page corner, so the CSV is in page mm.
    """
    import tempfile
    from pathlib import Path

    from lxml import etree

    from cli_anything_inkstitch.artifact.design_model import _open_locked
    from cli_anything_inkstitch.artifact.engine_gate import render_lock
    from cli_anything_inkstitch.binary import require, run_extension_full
    from cli_anything_inkstitch.embroidery.sequence import stops_after
    from cli_anything_inkstitch.engine_output import EngineOutputError
    from cli_anything_inkstitch.stitch_stream import from_csv
    from cli_anything_inkstitch.svg.commands import ensure_symbol

    with _open_locked(project_file) as (proj, tree):     # load_svg stamps the version in memory
        binary = require(binary, proj.session)
        copy = etree.ElementTree(etree.fromstring(etree.tostring(tree)))
    root = copy.getroot()
    href = "{http://www.w3.org/1999/xlink}href"
    svg = "{http://www.w3.org/2000/svg}"
    for u in list(root.iter(f"{svg}use")):
        if (u.get(href) or u.get("href") or "") in ("#inkstitch_origin", "#inkstitch_stop_position"):
            u.getparent().remove(u)
    ensure_symbol(copy, "origin")
    vb = (root.get("viewBox") or "0 0").replace(",", " ").split()
    use = etree.SubElement(root, f"{svg}use")
    use.set(href, "#inkstitch_origin")
    use.set("x", vb[0])
    use.set("y", vb[1])
    in_block = {id(e) for e in d["block"]}
    stops = 0
    for e in d["order"]:
        if id(e) in in_block:
            break
        stops += stops_after(e)
    # behind its stop the puff is read out of the whole design's plan, where
    # it starts at the point nearest the last flat stitch; without one, alone
    ids = None if ready else [e.get("id") for e in d["block"]]
    with tempfile.TemporaryDirectory(prefix="puff-check-") as td:
        path = Path(td) / "design.svg"
        copy.write(str(path), encoding="utf-8", xml_declaration=True)
        with render_lock():
            out, err = run_extension_full(binary, "output", str(path), args={"format": "csv"},
                                          ids=ids, capture_stdout=True)
    recs = from_csv((out or b"").decode("utf-8", "replace"))
    if not any(r[0] == "STITCH" for r in recs):
        raise EngineOutputError("output", "wrote no stitches", err)
    if ids is None and stops:
        at = [k for k, r in enumerate(recs) if r[0] == "STOP"]
        if len(at) < stops:
            raise EngineOutputError("output", "the foam stop did not reach the stitch file", err)
        recs = recs[at[stops - 1] + 1:]
    last = d["block"][-1]
    if ids is None and stops_after(last):
        inner = sum(bool(stops_after(e)) for e in d["block"])
        at = [k for k, r in enumerate(recs) if r[0] == "STOP"]
        if len(at) >= inner:
            recs = recs[:at[inner - 1]]
    return recs


def _threads(recs):
    """(needle holes, sewn segments, untrimmed moves) of a command stream."""
    from cli_anything_inkstitch.stitch_stream import CUT_COMMANDS
    holes, sewn, loose = [], [], []
    prev, jumped = None, False
    for cmd, x, y in recs:
        if cmd == "STITCH":
            if prev is not None and prev != (x, y):
                (loose if jumped else sewn).append((prev, (x, y)))
            prev, jumped = (x, y), False
            holes.append(prev)
        elif cmd == "JUMP":
            jumped = True
        elif cmd in CUT_COMMANDS:
            prev, jumped = None, False
    return holes, sewn, loose


def cut_lines(holes, gap=HOLE_GAP_MM):
    """Segments between needle holes close enough together to tear along."""
    import numpy as np
    import shapely
    pts = np.unique(np.round(np.asarray(holes, float), 3), axis=0)
    if len(pts) < 2:
        return shapely.linestrings(np.empty((0, 2, 2)))
    geo = shapely.points(pts)
    i, j = shapely.STRtree(geo).query(geo, predicate="dwithin", distance=gap)
    keep = i < j
    return shapely.linestrings(np.stack([pts[i[keep]], pts[j[keep]]], axis=1))


def uncut_edges(area, holes, step=0.2) -> list[tuple[float, tuple]]:
    """[(length, middle)] of each stretch of the puffed area's outline with no
    tear line within CUT_REACH_MM: there the foam under the column still hangs
    on to the foam outside it."""
    import numpy as np
    import shapely
    lines = cut_lines(holes)
    tree = shapely.STRtree(lines)
    out = []
    for poly in _pieces(area):
        for ring in [poly.exterior, *poly.interiors]:
            n = max(int(ring.length / step), 8)
            at = shapely.line_interpolate_point(ring, np.linspace(0, ring.length, n, endpoint=False))
            cut = np.zeros(n, bool)
            if len(lines):
                cut[np.unique(tree.query(at, predicate="dwithin", distance=CUT_REACH_MM)[0])] = True
            if cut.all():
                continue
            if not cut.any():
                out.append((ring.length, (at[0].x, at[0].y)))
                continue
            start = int(np.argmax(cut))           # begin on a cut point: no run wraps
            run = []
            for k in [*(range(start, start + n)), start]:
                if not cut[k % n]:
                    run.append(k % n)
                elif run:
                    length = len(run) * ring.length / n
                    if length >= UNCUT_MIN_MM:
                        p = at[run[len(run) // 2]]
                        out.append((length, (p.x, p.y)))
                    run = []
    return out


def _stitch_checks(d, cols, recs, shape_findings) -> list[dict]:
    import numpy as np
    import shapely
    from shapely.ops import unary_union

    holes, sewn, loose = _threads(recs)
    out = []
    polys = {c["id"]: c["poly"] for c in cols}
    area = unary_union([p.buffer(0.02) for p in polys.values()]).buffer(-0.02)

    def owner(p):
        from shapely.geometry import Point
        return min(polys, key=lambda i: polys[i].distance(Point(p)))

    # 1. is the foam cut all the way round?
    told = [(f["object"], f["at"], f.get("value") or 0) for f in shape_findings
            if f["check"] == "open_end"]
    for c in cols:
        c["uncut_mm"] = 0.0
        w = sorted(x[1] for x in _width_samples(c["rails"][0], pf._orient(*c["rails"])))
        c["width"] = w[len(w) // 2] if w else 0.0
    by_id = {c["id"]: c for c in cols}
    grouped = {}
    for length, p in uncut_edges(area, holes):
        i = owner(p)
        by_id[i]["uncut_mm"] = round(by_id[i]["uncut_mm"] + length, 2)
        if any(o == i and math.dist(p, at) <= w for o, at, w in told):
            continue                            # already reported as an open end
        grouped.setdefault(i, []).append((length, p))
    for i, runs in grouped.items():
        length, p = max(runs)
        total = sum(r[0] for r in runs)
        more = f" ({len(runs)} places, {total:.1f} mm in all)" if len(runs) > 1 else ""
        out.append(_finding(
            "error" if length >= 1.0 else "warning", i, "foam_not_cut",
            f"{length:.1f} mm of the edge here has no close line of needle holes{more}: the foam "
            "won't tear off and will show", p, value=length, limit=UNCUT_MIN_MM,
            fix=_note("tighten the spacing, round the corner, or close the end here")))

    segs = shapely.linestrings(np.asarray(sewn, float)) if sewn else np.empty(0, object)
    tree = shapely.STRtree(segs)
    hole_pts = shapely.points(np.unique(np.round(np.asarray(holes, float), 3), axis=0))
    hole_tree = shapely.STRtree(hole_pts)
    for c in cols:
        poly, i = c["poly"], c["id"]
        # 2. bare foam inside the column (0.15 mm rim: the stitch ends themselves)
        near = segs[tree.query(poly, predicate="intersects")] if len(segs) else segs
        bare = poly.buffer(-0.15).difference(
            shapely.union_all(shapely.buffer(near, THREAD_MM / 2, quad_segs=2)))
        patches = [g for g in _pieces(bare) if g.area >= BARE_MIN_MM2]
        c["bare_mm2"] = round(sum(g.area for g in patches), 2)
        if patches:
            g = max(patches, key=lambda x: x.area)
            q = g.representative_point()
            out.append(_finding(
                "error", i, "foam_shows",
                f"{c['bare_mm2']:.1f} mm² of this column has no thread over the foam",
                (q.x, q.y), value=c["bare_mm2"], limit=BARE_MIN_MM2, unit="mm2",
                fix=_note("tighten the spacing, or fix the column's rails or rungs here")))
        # 3. needle holes through the middle of the column
        others = [p.buffer(0.6) for k, p in polys.items() if k != i]
        caps = [pf.outline_polygon(*r).buffer(0.4) for k, r in d["caps"].items()
                if r and k.startswith(f"{i}_")]
        # stitch shortening on a curve pulls holes in 15 % of the width
        # (short_stitch_inset, lib/elements/satin_column.py): not the middle
        rim = max(0.6, 0.2 * c["width"])
        inside = poly.buffer(-rim).difference(unary_union(others + caps))
        if inside.area >= 2.0:
            # the centre run and the ties belong there: a hole each 4 mm and
            # a few at the ends (a 2.4 mm column read as riddled without this)
            length = shapely.LineString(c["rails"][0]).length
            n = max(0, len(hole_tree.query(inside, predicate="contains"))
                    - round(1.3 * length / pf.TACK_STITCH_MM) - 8)
            c["inner_holes_per_mm2"] = round(n / inside.area, 2)
            wide = any(f["check"] == "wide_split" and f["object"] == i for f in shape_findings)
            if n / inside.area > INNER_HOLES_MAX and not wide:
                q = inside.representative_point()
                out.append(_finding(
                    "error", i, "foam_perforated",
                    f"{n / inside.area:.1f} needle holes per mm² through the middle of the column: "
                    "they flatten the foam", (q.x, q.y), value=n / inside.area,
                    limit=INNER_HOLES_MAX, unit="holes/mm2",
                    fix=_note("turn off underlay and split stitches; keep other stitching off "
                              "this column")))
        # 4. holes crowded into one spot (inside of a tight corner)
        own = hole_tree.query(poly.buffer(0.1), predicate="intersects")
        if len(own):
            pts = hole_pts[own]
            hit = hole_tree.query(pts, predicate="dwithin", distance=CROWD_RADIUS_MM)[0]
            count = np.bincount(hit, minlength=len(pts))
            c["most_crowded"] = int(count.max())
            if count.max() > CROWD_MAX:
                q = pts[int(count.argmax())]
                out.append(_finding(
                    "warning", i, "holes_crowded",
                    f"{int(count.max())} needle holes within {CROWD_RADIUS_MM:g} mm of one spot: "
                    "the thread can break or the fabric tear", (q.x, q.y),
                    value=int(count.max()), limit=CROWD_MAX, unit="holes",
                    fix=_note("round the corner or cut the column in two there")))
    # a fill between the borders covers its foam too; its holes are the price
    # of a shape this wide, so they are not judged as a column's are
    for i, poly in d["fills"].items():
        near = [shapely.LineString(s) for s in sewn]
        bare = poly.buffer(-0.2).difference(
            shapely.union_all(shapely.buffer(near, THREAD_MM / 2, quad_segs=2)))
        patches = [g for g in _pieces(bare) if g.area >= BARE_MIN_MM2]
        if patches:
            g = max(patches, key=lambda x: x.area)
            q = g.representative_point()
            out.append(_finding(
                "error", i, "foam_shows",
                f"{sum(p.area for p in patches):.1f} mm² of this fill has no thread over the foam",
                (q.x, q.y), value=sum(p.area for p in patches), limit=BARE_MIN_MM2, unit="mm2",
                fix=_note("tighten the row spacing")))
    # 5. thread lying on, or sewn into, foam that has to come off
    clear = unary_union([area, *d["fills"].values()]).buffer(CUT_REACH_MM + 0.1)
    for kind, group in (("sewn", sewn), ("loose", loose)):
        runs, bad = [], None
        for a, b in group:
            rest = shapely.LineString([a, b]).difference(clear)
            if rest.length <= 1e-6:
                bad = None
                continue
            if bad is not None and bad[2] == a:
                bad[0] += rest.length
                bad[2] = b
            else:
                bad = [rest.length, rest.interpolate(0.5, normalized=True), b]
                runs.append(bad)
        runs = [r for r in runs if r[0] >= LOOSE_THREAD_MM]
        if runs:
            length, p, _ = max(runs, key=lambda r: r[0])
            what = ("stitches run across foam that has to be torn away, and pin it down"
                    if kind == "sewn" else "an untrimmed thread crosses the loose foam")
            out.append(_finding(
                "warning", owner((p.x, p.y)), f"travel_{kind}_over_foam",
                f"{what}: {length:.1f} mm here" + (f", {len(runs)} places" if len(runs) > 1 else ""),
                (p.x, p.y), value=length, limit=LOOSE_THREAD_MM,
                fix=_note("trim before this move, or sew the columns in another order")))
    return out


# ---- the whole check ---------------------------------------------------------------

def check_puff(project_file: str, *, ids=None, binary=None, stitches: bool = True) -> dict:
    """Every puff check on a design. ``ids`` limits it to some columns, and may
    name satin columns that are not puffed yet (their shape is checked).

    ``{"applies", "ok", "columns", "findings", "stitches_checked"}``. ``ok``
    is false when any finding is an error. No puff: ``applies`` is false.
    """
    from cli_anything_inkstitch.artifact.design_model import _open_locked
    from cli_anything_inkstitch.cap import CAP_SUFFIX
    from cli_anything_inkstitch.errors import CLIError, UserError

    with _open_locked(project_file) as (proj, tree):
        context = dict((proj.session.get("context") or {}))
        d = _read(tree.getroot(), context, ids)
    if d["missing"]:
        raise UserError(f"unknown id(s): {', '.join(d['missing'])}")
    if not d["columns"]:
        return {"applies": False, "ok": True, "columns": [], "findings": [],
                "stitches_checked": False}
    prev = context.get("puff") or {}
    findings = []
    cols = [c for c in d["columns"] if c["rails"]]
    for c in d["columns"]:
        if not c["rails"]:
            findings.append(_finding(
                "error", c["id"], "not_satin",
                "puff needs a satin column with two rails: a fill has no edge of needle holes to "
                "cut the foam", fix=_note("turn the shape into satin columns, or sew it flat")))
    for c in cols:
        c["poly"] = pf.outline_polygon(*c["rails"])
    shape = []
    for c in cols:
        shape += _width_checks(c) + _corner_checks(c)

    # one repair fits every setting, end and order problem: run puff again on
    # all its columns (a part of them would lose its joins to the rest)
    blocked = {f["object"] for f in shape if f["check"] in ("too_narrow", "too_wide")}
    good = [i for i in (e.get("id") for e in d["order"]) if i in d["known"] and i not in blocked]
    cmd = "tools puff --ids " + ",".join(good)
    if prev.get("foam_mm"):
        cmd += f" --foam-mm {prev['foam_mm']:g}"
    if prev.get("spacing_mm"):
        cmd += f" --spacing-mm {prev['spacing_mm']:g}"
    if prev.get("cap_depth_mm"):
        cmd += f" --cap-depth-mm {prev['cap_depth_mm']:g}"
    refit = {"command": cmd if good else None, "auto": bool(good) and not blocked,
             "note": "runs puff again on every puff column: settings, caps, order and stop"}

    cap_ids = set(d["caps"])
    shape += _spacing_checks(cols, d["caps"], d["fills"], lambda k: re.split(re.escape(CAP_SUFFIX), k)[0])
    shape += _end_checks(cols, cap_ids, refit)
    findings += shape
    puffed = [c for c in cols if c["state"] == "puffed"]
    ready = False
    if d["known"]:
        for c in puffed:
            findings += _setting_checks(c, refit)
        if not ids:
            findings += _left_flat(d, puffed)
        order, ready = _order_checks(d, refit)
        findings += order
        foam = prev.get("foam_mm") or 0
        if foam > pf.FOAM_MAX_MM:
            findings.append(_finding("warning", "design", "foam_too_thick",
                                     f"{foam:g} mm foam: the needle bends and the satin can't "
                                     "close over it", value=foam, limit=pf.FOAM_MAX_MM,
                                     fix=_note("3 mm dense foam, 4 mm at most")))
    checked = False
    if stitches and puffed:
        # neighbours not asked for still cut foam and cover joins
        every = puffed
        if ids:
            with _open_locked(project_file) as (_p, tree):
                rest = _read(tree.getroot(), context, None)["columns"]
            every = puffed + [dict(c, poly=pf.outline_polygon(*c["rails"])) for c in rest
                              if c["rails"] and c["id"] not in {x["id"] for x in puffed}]
        try:
            got = _stitch_checks(d, every, _stream(project_file, d, ready, binary), shape)
            keep = {c["id"] for c in puffed}
            findings += [f for f in got if f["object"] in keep | set(d["fills"])]
            checked = True
        except CLIError as e:
            findings.append(_finding("warning", "design", "stitches_not_checked",
                                     f"only the shapes were checked; Ink/Stitch could not run: {e}"))
    rank = {"error": 0, "warning": 1, "info": 2}
    findings.sort(key=lambda f: rank[f["severity"]])
    keys = ("id", "state", "uncut_mm", "bare_mm2", "inner_holes_per_mm2", "most_crowded")
    columns = []
    for c in d["columns"]:
        row = {k: c[k] for k in keys if k in c}
        if c["rails"]:
            w = [s[1] for s in _width_samples(c["rails"][0], pf._orient(*c["rails"]))]
            if w:
                row["narrowest_mm"], row["widest_mm"] = round(min(w), 2), round(max(w), 2)
        columns.append(row)
    return {"applies": True, "ok": not any(f["severity"] == "error" for f in findings),
            "columns": columns, "findings": findings, "stitches_checked": checked}
