"""Trim economy: keep a trim only where the jump would show (task #55).

The celtic patch shipped with 37 trims — one per satin — because
trim_after-everywhere is the safe default. Machines pay for it: each trim
is seconds of dwell and a thread-break opportunity. Digitizer practice is
to trim only when the connecting jump would lie across open fabric;
short walks, and walks that later stitching covers, stay untrimmed.

Engine contract (readers cited):
* trim decision — lib/elements/element.py trim_after,
  get_boolean_param('trim_after', False): a per-element attribute, so
  stripping it is a plain attribute edit.
* thread color — the engine takes it from fill/stroke paint, so a color
  CHANGE boundary always keeps its trim (the machine stops there anyway).

Jump endpoints are derived from the vector geometry (rail/path ends,
overridden by attached starting_point/ending_point commands — the same
precedence SatinColumn uses, lib/elements/satin_column.py start_point/
end_point). That approximation is fine for a keep/strip decision.
"""

from __future__ import annotations
from cli_anything_inkstitch.svg.attrs import engine_bool

import math
import re

from lxml import etree

from cli_anything_inkstitch.svg.attrs import INKSTITCH_NS as INK_NS  # noqa: E402,F401  one namespace constant


def _subpaths(d: str) -> list[str]:
    from cli_anything_inkstitch.svg.path import split_subpaths
    return split_subpaths(d)


def _flatten(sub: str):
    from cli_anything_inkstitch.svg.path import flatten_path
    return flatten_path(sub)


def _root_d(elem) -> str | None:
    """`elem`'s path data in root coordinates (its ancestors' and own transforms
    applied): the needle positions and command points this module compares
    are all root-space. Raw `d` inside a translated group measured every jump
    from the wrong place, so a needed trim could be stripped."""
    from cli_anything_inkstitch.svg.geometry import ctm_for, transform_d
    d = elem.get("d")
    if not d:
        return None
    return transform_d(d, ctm_for(elem))


def _satin_rails(subs):
    """The two subpaths the engine reads as rails (svg/units.py
    satin_rail_indices), flattened; not simply the first two."""
    from cli_anything_inkstitch.svg.units import satin_rail_indices
    flat = [_flatten(x) for x in subs]
    usable = [i for i, f in enumerate(flat) if len(f) > 1]
    if len(usable) < 2:
        return None, None
    i, j = satin_rail_indices([flat[k] for k in usable])
    return flat[usable[i]], flat[usable[j]]


def _thread_color(elem) -> str:
    style = elem.get("style") or ""
    m = re.search(r"stroke:\s*([^;]+)", style)
    if m and m.group(1).strip() not in ("none", ""):
        return m.group(1).strip().lower()
    for attr in ("stroke", "fill"):
        v = elem.get(attr)
        if v and v != "none":
            return v.lower()
    return ""


def _command_point(tree, elem, name: str):
    from cli_anything_inkstitch.svg.elements import (command_uses as _command_uses)
    for cmd in _command_uses(tree, elem):
        if cmd.get("command") == name and not cmd.get("legacy"):
            return (float(cmd["x"]), float(cmd["y"]))
    return None


def _entry_exit(tree, elem):
    """Approximate first/last needle positions of an element (root space)."""
    d = _root_d(elem)
    if not d:
        return None, None
    subs = _subpaths(d)
    pts = _flatten(subs[0])
    if not pts:
        return None, None
    entry = _command_point(tree, elem, "starting_point") or pts[0]
    exit_ = _command_point(tree, elem, "ending_point") or pts[-1]
    return entry, exit_


def _coverage_rings(elem):
    """Polygon rings later stitching covers the fabric with (root px space)."""
    d = _root_d(elem)
    if not d:
        return []
    is_satin = engine_bool(elem.get(f"{{{INK_NS}}}satin_column"))
    subs = _subpaths(d)
    if is_satin and len(subs) >= 2:
        a, b = _satin_rails(subs)
        if a and b:
            ring = a + list(reversed(b))
            return [ring + [ring[0]]]
        return []
    if elem.get("fill") not in (None, "none"):
        return [r + [r[0]] for r in (_flatten(s) for s in subs) if len(r) >= 3]
    return []                      # runs are hairlines — no cover credit


def _point_in_rings(pt, rings) -> bool:
    x, y = pt
    inside = False
    for ring in rings:
        for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
            if (y1 > y) != (y2 > y):
                if x1 + (y - y1) / (y2 - y1) * (x2 - x1) > x:
                    inside = not inside
    return inside


def plan_trim_economy(tree, *, min_jump_mm: float = 2.0,
                      cover_fraction: float = 0.8,
                      samples: int = 9) -> list[dict]:
    """Decide keep/strip for every trim_after in stitch (document) order.

    Returns one record per trimmed element:
      {"id", "action": "keep"|"strip", "reason", "jump_mm"}
    """
    from cli_anything_inkstitch.svg.elements import (
        is_command_plumbing as _is_command_plumbing,
        is_command_use as _is_command_use,
    )

    def _in_nonrendered(e) -> bool:
        p = e.getparent()
        while p is not None:
            if isinstance(p.tag, str) and etree.QName(p.tag).localname in (
                    "defs", "symbol", "marker", "pattern", "clipPath", "mask"):
                return True
            p = p.getparent()
        return False

    root = tree.getroot()
    # design elements only: command markers/connectors have id+d too, and
    # counting them as neighbors made every satin look like a color change
    # to "" (caught on the celtic patch dry-run: 33 bogus keeps)
    seq = [e for e in root.iter()
           if isinstance(e.tag, str)
           and etree.QName(e.tag).localname in
               ("path", "polygon", "rect", "ellipse", "circle", "line")
           and e.get("id") and e.get("d")
           and not _is_command_use(e) and not _is_command_plumbing(e)
           and not _in_nonrendered(e)]
    from cli_anything_inkstitch.svg.units import mm_per_user_unit
    mm_per_uu = mm_per_user_unit(root)
    out = []
    for i, elem in enumerate(seq):
        if not engine_bool(elem.get(f"{{{INK_NS}}}trim_after")):
            continue
        rec = {"id": elem.get("id")}
        if i + 1 >= len(seq):
            rec.update(action="keep", reason="last element", jump_mm=None)
            out.append(rec)
            continue
        nxt = seq[i + 1]
        if _thread_color(nxt) != _thread_color(elem):
            rec.update(action="keep", reason="color change", jump_mm=None)
            out.append(rec)
            continue
        _entry, exit_ = _entry_exit(tree, elem)
        entry, _exit2 = _entry_exit(tree, nxt)
        if exit_ is None or entry is None:
            rec.update(action="keep", reason="no geometry", jump_mm=None)
            out.append(rec)
            continue
        # user units -> mm as the engine resolves them (svg/units.py): the
        # fixed px factor mis-measured every jump x3.78 in an mm-unit document
        jump_mm = math.dist(exit_, entry) * mm_per_uu
        rec["jump_mm"] = round(jump_mm, 2)
        if jump_mm <= min_jump_mm:
            rec.update(action="strip", reason=f"short jump ({jump_mm:.1f}mm)")
            out.append(rec)
            continue
        later_rings = []
        for later in seq[i + 1:]:
            later_rings.extend(_coverage_rings(later))
        covered = 0
        for k in range(1, samples + 1):
            t = k / (samples + 1)
            p = (exit_[0] + t * (entry[0] - exit_[0]),
                 exit_[1] + t * (entry[1] - exit_[1]))
            if _point_in_rings(p, later_rings):
                covered += 1
        if covered >= samples * cover_fraction:
            rec.update(action="strip",
                       reason=f"jump covered by later stitching "
                              f"({covered}/{samples} samples)")
        else:
            rec.update(action="keep",
                       reason=f"crosses open fabric "
                              f"({samples - covered}/{samples} exposed)")
        out.append(rec)
    return out


def apply_trim_economy(tree, plan: list[dict]) -> int:
    """Strip trim_after per plan; returns how many were removed."""
    root = tree.getroot()
    strip_ids = {r["id"] for r in plan if r["action"] == "strip"}
    removed = 0
    for e in root.iter():
        if e.get("id") in strip_ids:
            if e.attrib.pop(f"{{{INK_NS}}}trim_after", None) is not None:
                removed += 1
    return removed


# --- Lettering connectors (P7-9 review: "19 trims across 17 characters") ---
#
# A trim between two letters of one colour costs a tie-off, a tie-in, the
# trim itself and a short tail on the back. Lettering digitizers leave the
# connector between adjacent letters untrimmed when it is short: Wilcom's
# lettering advice raises "trim if next connector" to 3 mm or more
# (help.wilcom.com "Reducing the number of trims for lettering"); Eagle
# Digitizing trims only jumps over 2 mm. 3 mm is also the engine's own
# `collapse_len` default (lib/stitch_plan/stitch_plan.py
# stitch_groups_to_stitch_plan collapse_len, metadata collapse_len_mm): a
# connector under it is sewn as one stitch, not a jump, so the machine never
# sees a jump there to trim or leave hanging.
#
# Routing: the next letter starts at its point nearest the last stitch
# instead of its drawn start, and the engine walks under the column to the
# drawn start (satin_column.py start_point / _connect_stitch_group_with_point,
# start_at_nearest_point, default True; fill_stitch.py get_starting_point
# takes the previous stitch). shapes-to-satin turns start_at_nearest_point off
# after a trim so each column starts exactly where it was drawn; with the trim
# gone it goes back to the engine's nearest start.

LETTER_CONNECTOR_MM = 3.0


def _shape_of(elem):
    """The sewn area of a satin (rails ring) or fill, in root px (shapely)."""
    from shapely.geometry import Polygon

    from cli_anything_inkstitch.svg.geometry import ctm_for, transform_d
    d = elem.get("d")
    if not d:
        return None
    d = transform_d(d, ctm_for(elem))
    is_satin = engine_bool(elem.get(f"{{{INK_NS}}}satin_column"))
    subs = _subpaths(d)
    if is_satin and len(subs) >= 2:
        a, b = _satin_rails(subs)
        if not a or not b:
            return None
        if math.dist(a[0], b[0]) > math.dist(a[0], b[-1]):
            b = list(reversed(b))          # engine reverse_rails "automatic"
        poly = Polygon(a + list(reversed(b))).buffer(0)
        return poly if not poly.is_empty else None
    if _is_filled(elem):
        from cli_anything_inkstitch.embroidery.coverage import _fill_area
        g = _fill_area(d)
        return g if g is not None and not g.is_empty else None
    return None


def _is_filled(elem) -> bool:
    style = elem.get("style") or ""
    m = re.search(r"(?:^|;)\s*fill:\s*([^;]+)", style)
    fill = m.group(1).strip() if m else elem.get("fill")
    return bool(fill) and fill != "none"


def _satin_exit(elem):
    """Where a satin with a fixed end finishes: the end of its centre line
    (the midpoint of the rail ends; satin_column.py offset_center_line)."""
    from cli_anything_inkstitch.svg.geometry import ctm_for, transform_d
    d = transform_d(elem.get("d") or "", ctm_for(elem))
    subs = _subpaths(d)
    if len(subs) < 2:
        return None
    a, b = _flatten(subs[0]), _flatten(subs[1])
    if len(a) < 2 or len(b) < 2:
        return None
    if math.dist(a[0], b[0]) > math.dist(a[0], b[-1]):
        b = list(reversed(b))
    return ((a[-1][0] + b[-1][0]) / 2, (a[-1][1] + b[-1][1]) / 2)


def _end_is_fixed(elem) -> bool:
    return (elem.get(f"{{{INK_NS}}}end_at_nearest_point") or "").lower() == "false"


def plan_letter_connectors(tree, *, max_connector_mm: float = LETTER_CONNECTOR_MM,
                           mm_per_px: float = 25.4 / 96.0) -> list[dict]:
    """For every trim between two same-colour satins/fills, the connector the
    engine would sew if the next one started at its nearest point.

    Only pairs whose exit is known exactly are considered: a satin whose end
    is fixed (end_at_nearest_point off, the shapes-to-satin one-pass default)
    or carries an ending_point command. Records:
      {"id", "next", "action": "route"|"keep", "connector_mm", "reason"}
    """
    from shapely.geometry import Point

    from cli_anything_inkstitch.embroidery.sequence import is_laydown

    plan_ids = {r["id"]: r for r in plan_trim_economy(tree, min_jump_mm=0.0)}
    root = tree.getroot()
    elems = {e.get("id"): e for e in root.iter() if isinstance(e.tag, str) and e.get("id")}
    seq_ids = [e.get("id") for e in root.iter()
               if isinstance(e.tag, str) and e.get("id") in plan_ids]
    out = []
    # successor of each trimmed element in stitch order: rebuild like plan_trim_economy
    order = [e for e in root.iter() if isinstance(e.tag, str) and e.get("id") and e.get("d")
             and etree.QName(e.tag).localname == "path"]
    pos = {e.get("id"): i for i, e in enumerate(order)}
    for tid in seq_ids:
        rec = plan_ids[tid]
        elem = elems[tid]
        i = pos.get(tid)
        nxt = None
        if i is not None:
            for cand in order[i + 1:]:
                if cand.get("id") in plan_ids or _shape_of(cand) is not None \
                        or engine_bool(cand.get(f"{{{INK_NS}}}satin_column")):
                    nxt = cand
                    break
                if (cand.get("style") or "").find("stroke") >= 0:
                    nxt = cand
                    break
        row = {"id": tid, "next": nxt.get("id") if nxt is not None else None}
        if rec.get("reason") == "color change" or nxt is None:
            row.update(action="keep", connector_mm=None, reason=rec.get("reason") or "last element")
        elif is_laydown(elem) or is_laydown(nxt):
            row.update(action="keep", connector_mm=None, reason="laydown")
        elif _thread_color(nxt) != _thread_color(elem):
            row.update(action="keep", connector_mm=None, reason="color change")
        else:
            is_satin = engine_bool(elem.get(f"{{{INK_NS}}}satin_column"))
            exit_ = _command_point(tree, elem, "ending_point")
            if exit_ is None and is_satin and _end_is_fixed(elem):
                exit_ = _satin_exit(elem)
            shape = _shape_of(nxt)
            if exit_ is None:
                row.update(action="keep", connector_mm=None,
                           reason="exit not fixed (the engine picks it)")
            elif shape is None:
                row.update(action="keep", connector_mm=None,
                           reason="next is not a satin or fill")
            elif _command_point(tree, nxt, "starting_point") is not None:
                row.update(action="keep", connector_mm=None,
                           reason="next has a starting point command")
            else:
                gap = shape.distance(Point(exit_)) * mm_per_px
                row["connector_mm"] = round(gap, 2)
                if gap <= max_connector_mm:
                    row.update(action="route",
                               reason=f"next starts {gap:.1f} mm away (≤ {max_connector_mm:g} mm)")
                else:
                    row.update(action="keep",
                               reason=f"next is {gap:.1f} mm away (> {max_connector_mm:g} mm)")
        out.append(row)
    return out


def apply_letter_connectors(tree, plan: list[dict]) -> int:
    """Strip the trim and let the next element start at its nearest point."""
    root = tree.getroot()
    elems = {e.get("id"): e for e in root.iter() if isinstance(e.tag, str) and e.get("id")}
    n = 0
    for r in plan:
        if r["action"] != "route":
            continue
        e, nxt = elems.get(r["id"]), elems.get(r["next"])
        if e is None or nxt is None:
            continue
        e.attrib.pop(f"{{{INK_NS}}}trim_after", None)
        # engine default is True (satin_column.py start_at_nearest_point)
        nxt.attrib.pop(f"{{{INK_NS}}}start_at_nearest_point", None)
        n += 1
    return n
