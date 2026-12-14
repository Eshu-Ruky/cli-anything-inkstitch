"""Branching (P7-4): hidden travel runs instead of trims.

Between two units of one colour the machine either trims (seconds of dwell,
a tail to tie in) or drags thread to the next unit. Commercial digitizers
"branch": they pick an order and lay a running-stitch travel from each unit
to the next *under stitching that is sewn later*, so the thread is buried and
no trim is needed. This module does that on top of the engine:

* a travel is a plain running-stitch stroke inserted, in document order,
  between the two units it connects. Stitch order is document order
  (lib/elements/utils/nodes.py iterate_nodes).
* its colour is the run's colour (stroke paint, node_to_elements), so no
  colour change is added; fill none.
* a Stroke's default stroke_method is running stitch
  (lib/elements/stroke.py stroke_method, get_param('stroke_method',
  'running_stitch')), so nothing else needs writing. The style copies the
  engine's own travel runs (lib/stitches/auto_run.py create_element:
  fill none, stroke-dasharray '3 0.5').
* the unit before the travel ends where the travel starts, and the unit
  after starts where it ends, because the engine already does that:
  FillStitch ends nearest the next element's first_stitch and starts
  nearest the previous stitch (lib/elements/fill_stitch.py
  get_ending_point / get_starting_point), SatinColumn the same with
  end_at_nearest_point / start_at_nearest_point, both default True
  (lib/elements/satin_column.py start_point / end_point). A Stroke's
  first_stitch is its first coordinate (lib/elements/stroke.py
  first_stitch). Elements with a starting_point / ending_point command, or
  with those satin params off, have a fixed entry/exit, and the travel goes
  to that point instead.
* the joins are under collapse_len, so the engine stitches through them
  instead of jumping, and adds no lock stitches there: ties are only added
  at a jump over collapse_len or a trim
  (lib/stitch_plan/stitch_plan.py stitch_groups_to_stitch_plan).
* the departing unit's trim goes (lib/elements/element.py trim_after); the
  travel records whether it had one, so stripping the travel restores it.

What counts as hidden: the travel is sewn after the unit before it and
before the unit after it, so only stitching from the next unit onward can
bury it. That is every fill and satin from that point to the end of the
document (running stitches are hairlines and hide nothing), shrunk by an
inset so the thread stays under the stitches rather than on their edge.
`same_color_only` limits it to the run's own colour: a dark travel under a
light fill can show through.

The travel is never laid over the unit it leaves (that one is already sewn)
except for a join of at most `gap_mm` where it steps off its edge.

Travel elements are marked with `data-branch-travel` (ours, the engine
never reads it); they are not `inkstitch:path_type="autorun-underpath"`
because `tools auto-run` strips every such element in the document
(commands/tools.py _strip_stale_underpaths), and a stripped branch travel
would leave two units joined by an untrimmed jump.
"""

from __future__ import annotations
from cli_anything_inkstitch.svg.attrs import engine_bool

import heapq
import math

from lxml import etree

from cli_anything_inkstitch.embroidery import sequence as seq

from cli_anything_inkstitch.svg.attrs import SVG_NS  # noqa: E402,F401  one namespace constant
from cli_anything_inkstitch.svg.attrs import INKSTITCH_NS as INK_NS  # noqa: E402,F401  one namespace constant
INKSCAPE_LABEL = "{http://www.inkscape.org/namespaces/inkscape}label"
MARK = "data-branch-travel"           # value: "trim" or "none" (the trim it replaced)
TRAVEL_ID = "branch_travel_"
TRIM = f"{{{INK_NS}}}trim_after"
SEARCH_STARTS_MAX = 12     # runs up to this size try every unit as the first


# --------------------------------------------------------------- geometry

def _subpaths_root(el, step_uu: float):
    """The element's subpaths as point lists in root user units."""
    import svgelements as se

    from cli_anything_inkstitch.svg.path import element_d as _element_d
    from cli_anything_inkstitch.svg.geometry import ctm_for
    d = _element_d(el)
    if not d:
        return []
    a, b, c, dd, e, f = ctm_for(el)
    path = se.Path(d, transform=se.Matrix(a, b, c, dd, e, f))
    path.reify()
    out = []
    for sp in path.as_subpaths():
        sp = se.Path(sp)
        if not len(sp):
            continue
        n = max(8, int(sp.length() / step_uu))
        pts = [(sp.point(i / n).x, sp.point(i / n).y) for i in range(n + 1)]
        out.append(pts)
    return out


def _is_satin(el) -> bool:
    return engine_bool(el.get(f"{{{INK_NS}}}satin_column"))


def coverage(el, uu_per_mm: float):
    """Shapely geometry the element's stitches cover, root user units."""
    from shapely.geometry import Polygon
    from shapely.validation import make_valid

    from cli_anything_inkstitch.svg.elements import has_fill, has_stroke
    subs = _subpaths_root(el, 0.3 * uu_per_mm)
    if not subs:
        return None
    if _is_satin(el) and has_stroke(el):
        if len(subs) < 2:
            return None
        from cli_anything_inkstitch.svg.units import engine_rail_indices as _engine_rail_indices
        i, j = _engine_rail_indices(subs)
        ring = subs[i] + list(reversed(subs[j]))
        if len(ring) < 3:
            return None
        g = make_valid(Polygon(ring))
        # a satin's rails can be drawn the same way round or not; the ring
        # above self-crosses when they are opposite, so try the other pairing
        alt = make_valid(Polygon(subs[i] + subs[j]))
        return max((g, alt), key=lambda p: p.area)
    if has_fill(el):
        geom = None
        for s in subs:
            if len(s) < 3:
                continue
            p = make_valid(Polygon(s))
            geom = p if geom is None else geom.symmetric_difference(p)   # even-odd holes
        return geom
    return None                     # running stitch: a hairline hides nothing


# ----------------------------------------------------------- entry / exit

def _command_point(tree, el, name):
    """A connected starting_point/ending_point marker's target, root uu: the
    <use> x/y through the use's own transforms (lib/commands.py
    BaseCommand.parse_command target_point, get_node_transform(self.use))."""
    from cli_anything_inkstitch.svg.commands import find_commands
    from cli_anything_inkstitch.svg.geometry import apply_matrix, ctm_for
    for cmd in find_commands(tree, el):
        if cmd["command"] == name:
            use = tree.getroot().find(f".//*[@id='{cmd['use_id']}']")
            m = ctm_for(use) if use is not None else ctm_for(el.getparent())
            return apply_matrix(m, cmd["x"], cmd["y"])
    return None


def _flex(el, which: str, tree) -> bool:
    """Does the engine pick this end nearest to its neighbour?"""
    from cli_anything_inkstitch.svg.elements import has_fill
    cmd = "starting_point" if which == "entry" else "ending_point"
    if _command_point(tree, el, cmd) is not None:
        return False
    if _is_satin(el):
        param = "start_at_nearest_point" if which == "entry" else "end_at_nearest_point"
        return (el.get(f"{{{INK_NS}}}{param}") or "true").lower() != "false"
    return bool(has_fill(el))


def _end(el, which: str, tree, uu_per_mm):
    """(flexible, polygon-or-None, fixed point-or-None) for a leaf."""
    cmd = "starting_point" if which == "entry" else "ending_point"
    pt = _command_point(tree, el, cmd)
    if pt is not None:
        return False, None, pt
    if _flex(el, which, tree):
        return True, coverage(el, uu_per_mm), None
    subs = _subpaths_root(el, 0.3 * uu_per_mm)
    if not subs:
        return False, None, None
    if _is_satin(el) and len(subs) >= 2:
        from cli_anything_inkstitch.svg.units import engine_rail_indices as _engine_rail_indices
        i, j = _engine_rail_indices(subs)
        k = 0 if which == "entry" else -1
        a, b = subs[i][k], subs[j][k]
        return False, None, ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    return False, None, (subs[0][0] if which == "entry" else subs[-1][-1])


# ---------------------------------------------------------------- routing

def _shortest_path(region, check, a, b):
    """Shortest polyline a -> b inside `region` (visibility graph over its
    vertices). Edges are tested against `check`, a slightly larger region.
    Returns a list of points, or None."""
    from shapely.geometry import LineString
    from shapely.prepared import prep
    pc = prep(check)

    def ok(p, q):
        return pc.covers(LineString([p, q]))

    if ok(a, b):
        return [a, b]
    polys = getattr(region, "geoms", [region])
    nodes = [a, b]
    for poly in polys:
        if poly.geom_type != "Polygon":
            continue
        for ring in [poly.exterior, *poly.interiors]:
            nodes.extend(list(ring.coords)[:-1])
    n = len(nodes)
    dist = {0: 0.0}
    prev = {}
    heap = [(0.0, 0)]
    done = set()
    while heap:
        d, i = heapq.heappop(heap)
        if i in done:
            continue
        done.add(i)
        if i == 1:
            break
        for j in range(n):
            if j in done:
                continue
            nd = d + math.dist(nodes[i], nodes[j])
            if nd < dist.get(j, math.inf) and ok(nodes[i], nodes[j]):
                dist[j] = nd
                prev[j] = i
                heapq.heappush(heap, (nd, j))
    if 1 not in done:
        return None
    path, k = [nodes[1]], 1
    while k != 0:
        k = prev[k]
        path.append(nodes[k])
    return list(reversed(path))


MIN_TRAVEL_MM = 1.5


def _truncate(path, length):
    out, run = [path[0]], 0.0
    for p, q in zip(path, path[1:]):
        d = math.dist(p, q)
        if run + d >= length and d > 0:
            t = (length - run) / d
            out.append((p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])))
            return out
        out.append(q)
        run += d
    return out


def _point(geom_point):
    return (geom_point.x, geom_point.y)


def route(exit_end, entry_end, hidden, *, uu_per_mm, inset_mm, gap_mm,
          max_travel_mm):
    """Plan one travel. exit_end/entry_end: (flex, poly, point) from _end.
    hidden: shapely geometry of later stitching (root uu). Returns
    {"points": [...], "length_mm": float} or {"reason": str}."""
    from shapely.geometry import Point
    from shapely.ops import nearest_points

    if hidden is None or hidden.is_empty:
        return {"reason": "nothing sewn later to hide a travel under"}
    inset = inset_mm * uu_per_mm
    gap = gap_mm * uu_per_mm
    tol = 0.05 * uu_per_mm
    region = hidden.buffer(-inset).simplify(tol)
    check = hidden.buffer(-inset * 0.5) if inset > 0 else hidden.buffer(tol)
    if region.is_empty:
        return {"reason": "later stitching is too narrow to hide a travel"}

    def side(end, label):
        flex, poly, pt = end
        target = poly if flex else (Point(pt) if pt is not None else None)
        if target is None or target.is_empty:
            return None, f"no {label} geometry"
        on_region, on_target = nearest_points(region, target)
        if on_region.distance(on_target) > gap:
            return None, f"the {label} is {on_region.distance(on_target) / uu_per_mm:.1f} mm from hidden ground"
        return (target, on_region, on_target), None

    ex, why = side(exit_end, "exit")
    if ex is None:
        return {"reason": why}
    en, why = side(entry_end, "entry")
    if en is None:
        return {"reason": why}
    # pick the components: the exit's step-on point and the entry's must be
    # in the same piece of hidden ground
    comps = list(getattr(region, "geoms", [region]))

    def comp_of(p):
        best = min(comps, key=lambda c: c.distance(Point(p)))
        return best

    a_target, a_reg, a_on = ex
    b_target, b_reg, b_on = en
    ca = comp_of(_point(a_reg))
    if ca.distance(b_target) > gap:
        return {"reason": "no hidden ground joins the two units"}
    # re-pick the entry point inside the exit's component, nearest the exit
    if b_target.geom_type == "Point":
        b_reg = nearest_points(ca, b_target)[0]
        b_on = b_target
    else:
        inside = ca.intersection(b_target)
        if not inside.is_empty:
            b_reg = nearest_points(inside, a_reg)[0]
            b_on = b_reg
        else:
            b_reg, b_on = nearest_points(ca, b_target)
    path = _shortest_path(ca, check, _point(a_reg), _point(b_reg))
    if path is None:
        return {"reason": "no route through the hidden ground"}
    if path and sum(math.dist(p, q) for p, q in zip(path, path[1:])) < MIN_TRAVEL_MM * uu_per_mm \
            and b_target.geom_type != "Point":
        # the units overlap here: a travel of no length would leave the join
        # to the engine's defaults, so step into the next unit on purpose
        inside = ca.intersection(b_target)
        if not inside.is_empty:
            aim = _point(inside.representative_point())
            longer = _shortest_path(ca, check, _point(a_reg), aim)
            if longer:
                path = _truncate(longer, MIN_TRAVEL_MM * uu_per_mm)
                b_reg = Point(path[-1])
                b_on = b_reg
    pts = [_point(a_on)] + path + ([_point(b_on)] if b_on.distance(b_reg) > tol else [])
    # drop repeated points
    clean = [pts[0]]
    for p in pts[1:]:
        if math.dist(p, clean[-1]) > tol:
            clean.append(p)
    if len(clean) < 2:
        clean = [clean[0], clean[0]]
    length = sum(math.dist(p, q) for p, q in zip(clean, clean[1:])) / uu_per_mm
    if length > max_travel_mm:
        return {"reason": f"hidden route is {length:.0f} mm, over the {max_travel_mm:g} mm limit"}
    return {"points": clean, "length_mm": round(length, 2)}


# ---------------------------------------------------------- the document

def strip(root) -> int:
    """Remove earlier branch travels and put back the trims they replaced."""
    n = 0
    for el in list(root.iter()):
        if not isinstance(el.tag, str) or el.get(MARK) is None:
            continue
        parent = el.getparent()
        prev = el.getprevious()
        while prev is not None and (not isinstance(prev.tag, str) or prev.get(MARK) is not None):
            prev = prev.getprevious()
        if el.get(MARK) == "trim" and prev is not None:
            seq._set_trim(prev, True)
        parent.remove(el)
        n += 1
    return n


def _inverse(m):
    a, b, c, d, e, f = m
    det = a * d - b * c
    return (d / det, -b / det, -c / det, a / det,
            (c * f - d * e) / det, (b * e - a * f) / det)


def _write_travel(after_unit, points, color, had_trim, k, taken):
    from cli_anything_inkstitch.svg.geometry import apply_matrix, ctm_for
    parent = after_unit.getparent()
    inv = _inverse(ctm_for(parent))
    local = [apply_matrix(inv, x, y) for x, y in points]
    d = "M " + " L ".join(f"{x:.3f},{y:.3f}" for x, y in local)
    i = k
    while f"{TRAVEL_ID}{i}" in taken:
        i += 1
    tid = f"{TRAVEL_ID}{i}"
    taken.add(tid)
    node = etree.Element(f"{{{SVG_NS}}}path")
    node.set("id", tid)
    node.set(INKSCAPE_LABEL, f"Branch travel {i}")
    node.set("d", d)
    node.set("style", f"fill:none;stroke:{color};stroke-width:0.26458;stroke-dasharray:3 0.5")
    node.set(MARK, "trim" if had_trim else "none")
    after_unit.addnext(node)
    return tid


def _uu_per_mm(root) -> float:
    from cli_anything_inkstitch.svg.units import user_units_per_mm
    return user_units_per_mm(root)


def _unit_ends(unit, tree, uu):
    leaves = list(seq._leaves(unit))
    if not leaves:
        return None, None
    return _end(leaves[-1], "exit", tree, uu), _end(leaves[0], "entry", tree, uu)


def branch(tree, *, reorder: bool, inset_mm=0.5, gap_mm=1.0, max_travel_mm=60.0,
           same_color_only=False, cap_changes=None) -> dict:
    """Insert hidden travels inside every single-colour run.

    reorder: pick the order inside each run greedily (nearest unit that a
    hidden travel reaches first, else nearest). With `cap_changes` the cap
    order already applied is kept as it is.
    Returns {"stripped", "travels": [...], "kept_trims": [...], "runs"}."""
    from shapely.ops import unary_union

    root = tree.getroot()
    stripped = strip(root)
    uu = _uu_per_mm(root)
    cover_cache: dict = {}

    def cov(leaf):
        if leaf not in cover_cache:
            try:
                cover_cache[leaf] = coverage(leaf, uu)
            except Exception:
                cover_cache[leaf] = None
        return cover_cache[leaf]

    def unit_cover(u):
        gs = [cov(lf) for lf in seq._leaves(u)]
        gs = [g for g in gs if g is not None and not g.is_empty]
        return unary_union(gs) if gs else None

    taken = {e.get("id") for e in root.iter() if isinstance(e.tag, str) and e.get("id")}
    travels, kept, runs_out = [], [], []
    k = 1
    for parent, color, units in _runs(root):
        all_leaves = [lf for c in root for lf in seq._leaves(c)]
        run_leaves = {id(lf) for u in units for lf in seq._leaves(u)}
        last_run_leaf = max(i for i, lf in enumerate(all_leaves) if id(lf) in run_leaves)

        def later_ok(lf):
            return not same_color_only or color in seq.paints(lf)
        after = [cov(lf) for lf in all_leaves[last_run_leaf + 1:] if later_ok(lf)]
        after = unary_union([g for g in after if g is not None and not g.is_empty]) \
            if any(g is not None for g in after) else None
        ucov = {id(u): unit_cover(u) for u in units}

        def hidden_for(rest):
            gs = [ucov[id(u)] for u in rest if ucov[id(u)] is not None]
            if after is not None and not after.is_empty:
                gs.append(after)
            return unary_union(gs) if gs else None

        order = list(units)
        trims_before = [seq._trimmed(u) for u in units]
        plans = []
        if reorder and len(units) > 2:
            ends = {id(u): _unit_ends(u, tree, uu) for u in units}
            area = {id(u): (ucov[id(u)].area if ucov[id(u)] is not None else 0.0) for u in units}

            def greedy(first):
                """Nearest hidden-reachable next; among those the smallest
                cover first, so the units that hide travel are kept for later
                (a sun disc after its rays). Returns (order, travels, length)."""
                order_, left = [first], [u for u in units if u is not first]
                n_hidden, total = 0, 0.0
                while left:
                    cur = order_[-1]
                    hidden = hidden_for(left)    # sewn after the travel: all of left
                    cands = sorted(left, key=lambda u: _gap(ucov[id(cur)], ucov[id(u)]))
                    best = None
                    for u in cands[:6]:
                        r = route(ends[id(cur)][0], ends[id(u)][1], hidden, uu_per_mm=uu,
                                  inset_mm=inset_mm, gap_mm=gap_mm, max_travel_mm=max_travel_mm)
                        if "points" in r:
                            key = (_size_class(area[id(u)]), r["length_mm"])
                            if best is None or key < best[0]:
                                best = (key, u, r)
                    if best:
                        nxt = best[1]
                        n_hidden += 1
                        total += best[2]["length_mm"]
                    else:
                        nxt = cands[0]
                    left.remove(nxt)
                    order_.append(nxt)
                return order_, n_hidden, total

            # every start for a small run, the designer's first otherwise
            starts = units if len(units) <= SEARCH_STARTS_MAX else units[:1]
            best_run = None
            for first in starts:
                o, n_h, tot = greedy(first)
                key = (-n_h, tot, units.index(first))
                if best_run is None or key < best_run[0]:
                    best_run = (key, o)
            order = best_run[1]
            if order != units:
                slots = [parent.index(u) for u in units]
                for u in units:
                    parent.remove(u)
                for slot, u in sorted(zip(slots, order), key=lambda t: t[0]):
                    parent.insert(slot, u)
                # the run's boundary keeps its trim; every new neighbour trims
                # (sequence.apply's safe default) until a travel replaces it
                for i, u in enumerate(order):
                    seq._set_trim(u, trims_before[-1] if i == len(order) - 1 else True)
        for i in range(len(order) - 1):
            a, b = order[i], order[i + 1]
            ex, _ = _unit_ends(a, tree, uu)
            _, en = _unit_ends(b, tree, uu)
            r = route(ex, en, hidden_for(order[i + 1:]), uu_per_mm=uu,
                      inset_mm=inset_mm, gap_mm=gap_mm, max_travel_mm=max_travel_mm)
            plans.append((a, b, r))
        for a, b, r in plans:
            rec = {"from": a.get("id"), "to": b.get("id")}
            if "points" in r:
                had = seq._trimmed(a)
                seq._set_trim(a, False)
                rec.update(travel=_write_travel(a, r["points"], color, had, k, taken),
                           length_mm=r["length_mm"], replaced_trim=had)
                k += 1
                travels.append(rec)
            else:
                rec.update(reason=r["reason"], trimmed=seq._trimmed(a))
                kept.append(rec)
        runs_out.append({"color": color, "order": [u.get("id") for u in order],
                         "reordered": order != units})
    return {"stripped": stripped, "travels": travels, "not_branched": kept,
            "runs": runs_out}


def _size_class(area: float) -> int:
    """Coarse size bucket (factor 2): rays of one sun are one class even
    though their areas differ in the last digits."""
    return -10**6 if area <= 0 else int(math.floor(math.log2(area)))


def _gap(a, b):
    if a is None or b is None:
        return math.inf
    return a.distance(b)


def _runs(root):
    """Every run (parent, colour, units) of 2+ single-colour siblings,
    inner runs first, travels excluded (see sequence.runs)."""
    return [r for r in seq.runs(root) if len(r[2]) > 1]
