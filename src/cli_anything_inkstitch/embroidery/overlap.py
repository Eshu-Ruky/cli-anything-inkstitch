"""Automatic overlaps where colours touch (P7-2) and knockouts of stitching
hidden under later layers (P7-3).

Layering. The engine sews in document order: ``lib/elements/utils/nodes.py
iterate_nodes`` is a postorder walk, so a later leaf is sewn later and lies
on top. "Under" below always means "sewn earlier".

Overlap (``plan_overlaps``). Fabric pulls a fill in along its rows, so two
colours drawn edge to edge open a line of bare fabric at the seam. Each fill
is grown under every LATER element of another colour that it touches, by
``margin`` into that element and never outside it (``A ∪ (A ⊕ m ∩ B)``), so
the grown edge is always covered by the thread sewn on top. A hairline gap
(up to ``touch_mm``, e.g. a trace's anti-aliasing seam) is closed too.

Knockout (``plan_knockouts``). A fill under a later element that covers it
sews thread nobody sees: stiffer, heavier, more needle holes. It is cut back
to what shows plus a ``margin`` band under the covering edge beside it
(``A ∩ (visible ⊕ m)``): the same underlap the overlap leaves, so overlap
then knockout keeps the seam closed, while a band under an edge with nothing
in view beside it (an outline sharing the fill's outer edge) goes too. An
element left with nothing visible is removed.

Margin. ``max(fabric joint_overlap_mm, 2 x pull compensation)``: the
fabric preset's tuck under a meeting column (commands/tools.py FABRICS
joint_overlap_mm, 0.4 woven/cap, 0.6 knit/fleece), which already equals
twice the preset's pull compensation on standard, twill, knit and fleece;
an element given more pull compensation than its preset (the cap preset's
0.4 mm, or one set by hand) pulls in further and tucks further.

What the engine reads. A fill's shape is its path, flattened, with the
LARGEST subpath as the shell and every other subpath a hole
(``lib/elements/fill_stitch.py FillStitch.original_shape``), not even-odd.
So a grown or knocked-out polygon is written as its exterior then its
interiors, and a result in several pieces becomes several path elements (one
path with two shells would read the smaller as a hole). Pull compensation is
``pull_compensation_mm`` (``FillStitch.pull_compensation_px`` /
``SatinColumn.pull_compensation_px``), split "a b" values taken at their
larger side. Coverage: a fill covers when its method lays parallel rows
(``row_spacing_mm`` is read for it, ``FillStitch.row_spacing`` select_items)
at most ``COVER_SPACING_MAX_MM`` apart; a satin when its
``zigzag_spacing_mm`` (``SatinColumn.zigzag_spacing``) is at most that.
Meander, tartan and cross-stitch fills, e-stitch and running stitches are
open: fabric shows through them, so nothing under them is knocked out.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from lxml import etree

from cli_anything_inkstitch.svg.attrs import INKSTITCH_NS as INK_NS  # noqa: E402,F401  one namespace constant
from cli_anything_inkstitch.svg.attrs import SVG_NS  # noqa: E402,F401  one namespace constant

# fill methods that lay parallel rows at row_spacing_mm (lib/elements/fill_stitch.py
# row_spacing select_items: tatami, contour, guided, circular, linear gradient, legacy).
# classify() returns "auto_fill" for a fill with no fill_method (the engine's default,
# tatami_fill) and "legacy_fill" for auto_fill="false".
ROW_FILLS = {"auto_fill", "tatami_fill", "contour_fill", "guided_fill", "circular_fill",
             "linear_gradient_fill", "legacy_fill"}
OPEN_FILLS = {"meander_fill", "tartan_fill", "cross_stitch"}
SATINS = {"satin_column"}
# the widest spacing that still hides what is under it: 0.6 mm is the edge of the usual row
# spacing range (coverage.py LOW_COVERAGE = thread width / 0.6), past which fabric shows between
# rows, and the top of the schema's usual satin zigzag_spacing range.
COVER_SPACING_MAX_MM = 0.6
ROW_SPACING_DEFAULT_MM = 0.25     # FillStitch.row_spacing default
ZIGZAG_SPACING_DEFAULT_MM = 0.4   # SatinColumn.zigzag_spacing default
TOUCH_MM = 0.2                    # a gap this narrow counts as touching (a trace seam)
KNOCKOUT_MIN_MM2 = 4.0            # smaller hidden areas are left alone (a choice, not measured)
FLATTEN = 24                      # points per curve when reading d (coverage.py uses the same)
SIMPLIFY_MM = 0.01                # written polygons are simplified this far


@dataclass
class Item:
    elem: object
    id: str
    order: int
    kind: str               # stitch type from classify()
    color: str
    area: object            # shapely geometry in root user units
    covers: bool
    editable: bool
    why_not: str | None = None
    pull_mm: float = 0.0


@dataclass
class Change:
    id: str
    action: str             # "grow" | "knockout" | "remove"
    before: object
    after: object           # shapely geometry (Polygon/MultiPolygon) or None for remove
    neighbours: list = field(default_factory=list)
    margin_mm: float = 0.0
    stitches: tuple | None = None     # (before, after) for this element alone, from the engine


def _local(e):
    return etree.QName(e.tag).localname if isinstance(e.tag, str) else None


def _first_float(v, default):
    if v in (None, ""):
        return default
    try:
        return max(float(x) for x in str(v).split())
    except ValueError:
        return default


def uu_per_mm(root) -> float:
    from cli_anything_inkstitch.svg.units import user_units_per_mm
    return user_units_per_mm(root)


def _leaves(root):
    """Embroiderable leaves in stitch order (sequence._leaves skips defs, metadata
    and command plumbing; hidden ones are skipped as iterate_nodes does)."""
    from cli_anything_inkstitch.embroidery.sequence import _leaves as leaves
    from cli_anything_inkstitch.svg.elements import _style_dict
    for child in root:
        for e in leaves(child):
            hidden = False
            for n in [e, *e.iterancestors()]:
                if not isinstance(n.tag, str):
                    continue
                st = _style_dict(n)
                if st.get("display") == "none" or n.get("display") == "none":
                    hidden = True
                    break
            if not hidden:
                yield e


def collect(root, ids=None) -> list[Item]:
    """Every sewn element with an area, in stitch order."""
    from cli_anything_inkstitch.embroidery.coverage import _fill_area, _satin_area
    from cli_anything_inkstitch.embroidery.laydown import is_laydown_id
    from cli_anything_inkstitch.embroidery.sequence import _paint
    from cli_anything_inkstitch.svg.elements import classify
    from cli_anything_inkstitch.svg.geometry import ctm_for, transform_d
    out = []
    for order, e in enumerate(_leaves(root)):
        if _local(e) != "path" or not e.get("d"):
            continue
        kind = classify(e)
        if kind in ROW_FILLS or kind in OPEN_FILLS:
            d = transform_d(e.get("d"), ctm_for(e))
            area = _fill_area(d)
            color = _paint(e, "fill")
            spacing = _first_float(e.get(f"{{{INK_NS}}}row_spacing_mm"), ROW_SPACING_DEFAULT_MM)
            covers = kind in ROW_FILLS and spacing <= COVER_SPACING_MAX_MM
        elif kind in SATINS:
            d = transform_d(e.get("d"), ctm_for(e))
            area = _satin_area(d)
            color = _paint(e, "stroke")
            spacing = _first_float(e.get(f"{{{INK_NS}}}zigzag_spacing_mm"),
                                   ZIGZAG_SPACING_DEFAULT_MM)
            covers = spacing <= COVER_SPACING_MAX_MM
        else:
            continue
        if area is None or area.is_empty:
            continue
        editable, why = kind in ROW_FILLS or kind in OPEN_FILLS, None
        if not editable:
            why = "satin columns are not reshaped; give it pull_compensation_mm instead"
        elif e.get("clip-path") or any(a.get("clip-path") for a in e.iterancestors()
                                       if isinstance(a.tag, str)):
            editable, why = False, "clipped (the engine sews the clip's intersection)"
        elif is_laydown_id(e.get("id")):
            # P7-9 gate: knockout would cut the laydown back to the margins it
            # shows in, and the design would sink into the pile again
            editable, why = False, "a laydown sews under the design on purpose (P7-5)"
        elif area.geom_type != "Polygon":
            editable, why = False, "already several pieces in one path"
        if ids and e.get("id") not in ids:
            editable, why = False, "not selected"
        pull = _first_float(e.get(f"{{{INK_NS}}}pull_compensation_mm"), 0.0)
        out.append(Item(elem=e, id=e.get("id") or "", order=order, kind=kind,
                        color=color, area=area, covers=covers, editable=editable,
                        why_not=why, pull_mm=pull))
    return out


def _stroke_mm(area, uu: float) -> float:
    """2 x area / perimeter: close to w for a stroke w wide of any length, w/2 for a square."""
    return 2 * area.area / area.length / uu


def leave_narrow_whole(items: list[Item], min_width_mm: float, uu: float) -> None:
    """Mark fills narrower than this as not to be cut: they are satin columns to be."""
    for it in items:
        if it.editable and _stroke_mm(it.area, uu) < min_width_mm:
            it.editable, it.why_not = False, f"narrower than {min_width_mm:g} mm: left whole"


def margin_for(item: Item, fabric: dict, override_mm: float | None = None) -> float:
    if override_mm is not None:
        return override_mm
    return max(fabric["joint_overlap_mm"], 2 * max(item.pull_mm, fabric["pull_comp_mm"]))


def _connected_to(base, extra, tol):
    """Pieces of `extra` that touch `base` (a growth must stay one shape with it)."""
    from shapely.ops import unary_union
    parts = getattr(extra, "geoms", [extra])
    keep = [p for p in parts if not p.is_empty and p.area > 0 and p.distance(base) <= tol]
    return unary_union(keep) if keep else None


def plan_overlaps(items: list[Item], fabric: dict, *, margin_mm: float | None = None,
                  touch_mm: float = TOUCH_MM, uu: float) -> tuple[list[Change], list[dict]]:
    """Grow each editable fill under the later elements of other colours it touches."""
    from shapely.ops import unary_union
    changes, skipped = [], []
    for i, a in enumerate(items):
        later = [b for b in items[i + 1:] if b.color != a.color]
        m = margin_for(a, fabric, margin_mm) * uu
        tol = touch_mm * uu
        touching = [b for b in later if a.area.distance(b.area) <= tol]
        if not touching:
            continue
        if not a.editable:
            skipped.append({"id": a.id, "touches": [b.id for b in touching], "why": a.why_not})
            continue
        grown_parts, names = [], []
        reach = a.area.buffer(m, join_style="round")
        for b in touching:
            gap = a.area.distance(b.area)
            target = b.area.buffer(gap + 1e-6 * uu, join_style="mitre") if gap > 0 else b.area
            piece = reach.intersection(target)
            piece = _connected_to(a.area, piece, gap + 1e-3 * uu)
            if piece is not None and piece.difference(a.area).area > (0.01 * uu) ** 2:
                grown_parts.append(piece)
                names.append(b.id)
        if not grown_parts:
            continue
        grown = unary_union([a.area, *grown_parts]).buffer(0)
        if grown.geom_type != "Polygon":
            # pieces that only touch at a point: keep the part holding the original
            grown = max(grown.geoms, key=lambda g: g.intersection(a.area).area)
        grown = grown.simplify(SIMPLIFY_MM * uu, preserve_topology=True)
        if grown.symmetric_difference(a.area).area < (0.01 * uu) ** 2:
            continue
        changes.append(Change(id=a.id, action="grow", before=a.area, after=grown,
                              neighbours=names, margin_mm=m / uu))
        a.area = grown          # a later element sees the grown shape
    return changes, skipped


def plan_knockouts(items: list[Item], fabric: dict, *, margin_mm: float | None = None,
                   min_area_mm2: float = KNOCKOUT_MIN_MM2, uu: float,
                   clamp: tuple[float, float] | None = None
                   ) -> tuple[list[Change], list[dict]]:
    """Cut each editable fill's area hidden under later covering elements."""
    from shapely.ops import unary_union
    changes, skipped = [], []
    eps = (0.05 * uu) ** 2
    for i, a in enumerate(items):
        over = [b for b in items[i + 1:] if b.covers and b.area.intersects(a.area)]
        if not over:
            continue
        cover = unary_union([b.area for b in over])
        visible = a.area.difference(cover)
        m = margin_for(a, fabric, margin_mm)
        if clamp is not None:
            m = min(max(m, clamp[0]), clamp[1])
        m *= uu
        if visible.area <= eps:
            if not a.editable:
                skipped.append({"id": a.id, "hidden_mm2": round(a.area.area / uu / uu, 2),
                                "under": [b.id for b in over], "why": a.why_not})
                continue
            changes.append(Change(id=a.id, action="remove", before=a.area, after=None,
                                  neighbours=[b.id for b in over], margin_mm=m / uu))
            continue
        # keep what shows plus the margin band under the covering edge next to it; an
        # underlap band with nothing in view beside it (a shared outer edge) goes too
        rest = a.area.intersection(visible.buffer(m, join_style="mitre", mitre_limit=2.0))
        rest = rest.buffer(0)
        cut = a.area.difference(rest)
        if cut.is_empty or cut.area < min_area_mm2 * uu * uu:
            continue
        if not a.editable:
            skipped.append({"id": a.id, "hidden_mm2": round(cut.area / uu / uu, 2),
                            "under": [b.id for b in over], "why": a.why_not})
            continue
        parts = [p for p in getattr(rest, "geoms", [rest])
                 if p.geom_type == "Polygon" and p.intersection(visible).area > eps]
        if not parts:
            continue
        after = unary_union(parts).simplify(SIMPLIFY_MM * uu, preserve_topology=True)
        changes.append(Change(id=a.id, action="knockout", before=a.area, after=after,
                              neighbours=[b.id for b in over], margin_mm=m / uu))
        a.area = after
    return changes, skipped


def _invert(m):
    from cli_anything_inkstitch.svg.geometry import invert_matrix
    return invert_matrix(m)


def polygon_d(poly, matrix=None) -> str:
    """Exterior first, then holes: the order FillStitch.original_shape reads
    (largest subpath = shell, the rest holes)."""
    from cli_anything_inkstitch.svg.geometry import apply_matrix

    def ring(coords):
        pts = list(coords)[:-1]
        if matrix is not None:
            pts = [apply_matrix(matrix, x, y) for x, y in pts]
        return "M " + " L ".join(f"{x:.4f},{y:.4f}" for x, y in pts) + " Z"
    return " ".join([ring(poly.exterior.coords), *(ring(r.coords) for r in poly.interiors)])


def thicken(root, ids, *, min_mm: float, max_grow_mm: float, write: bool = True) -> dict:
    """Grow the named fills by one shared amount until their typical stroke is min_mm wide.

    The middle shape's _stroke_mm speaks for all (a full stop measures half its width).
    Shapes under 0.5 mm² (dots) are not measured, but they grow with the rest.
    """
    from cli_anything_inkstitch.svg.geometry import ctm_for
    uu = uu_per_mm(root)
    wanted = set(ids)
    items = [it for it in collect(root) if it.id in wanted and it.kind not in SATINS]
    strokes = sorted(_stroke_mm(it.area, uu) for it in items
                     if it.area.area >= 0.5 * uu * uu)
    out = {"stroke_mm": round(strokes[len(strokes) // 2], 2) if strokes else None, "grow_mm": 0.0,
           "changed": [], "skipped": sorted(wanted - {it.id for it in items})}
    if not strokes or strokes[len(strokes) // 2] >= min_mm:
        return out
    grow = min(max_grow_mm, (min_mm - strokes[len(strokes) // 2]) / 2)
    out["grow_mm"] = round(grow, 3)
    for it in items:
        inv = _invert(ctm_for(it.elem))
        if inv is None:
            out["skipped"].append(it.id)
            continue
        if write:
            area = it.area.buffer(grow * uu, join_style="round").simplify(SIMPLIFY_MM * uu / 2)
            it.elem.set("d", " ".join(polygon_d(p, inv) for p in getattr(area, "geoms", [area])))
            it.elem.set("fill-rule", "evenodd")
        out["changed"].append(it.id)
    return out


def apply(root, items: list[Item], changes: list[Change]) -> list[dict]:
    """Write the changes into the SVG; returns per-element reports."""
    from cli_anything_inkstitch.svg.geometry import ctm_for
    by_id = {it.id: it for it in items}
    uu = uu_per_mm(root)
    reports = []
    for ch in changes:
        it = by_id[ch.id]
        e = it.elem
        rep = {"id": ch.id, "action": ch.action, "margin_mm": round(ch.margin_mm, 3),
               "neighbours": ch.neighbours,
               "area_before_mm2": round(ch.before.area / uu / uu, 2)}
        if ch.stitches:
            rep["stitches_before"], rep["stitches_after"] = ch.stitches
        if ch.action == "remove":
            e.getparent().remove(e)
            rep["area_after_mm2"] = 0.0
            reports.append(rep)
            continue
        inv = _invert(ctm_for(e))
        if inv is None:
            rep["skipped"] = "its transform can't be inverted"
            reports.append(rep)
            continue
        parts = sorted(getattr(ch.after, "geoms", [ch.after]), key=lambda p: p.area,
                       reverse=True)
        e.set("d", polygon_d(parts[0], inv))
        new_ids = []
        prev = e
        for k, p in enumerate(parts[1:], start=1):
            twin = etree.fromstring(etree.tostring(e))
            twin.tail = None
            nid = f"{ch.id}_part{k}"
            twin.set("id", nid)
            twin.set("d", polygon_d(p, inv))
            prev.addnext(twin)
            prev = twin
            new_ids.append(nid)
        if new_ids:
            rep["split_into"] = [ch.id, *new_ids]
        rep["area_after_mm2"] = round(ch.after.area / uu / uu, 2)
        reports.append(rep)
    return reports


def describe(changes: list[Change], uu: float) -> list[dict]:
    out = []
    for c in changes:
        d = {"id": c.id, "action": c.action, "margin_mm": round(c.margin_mm, 3),
             "neighbours": c.neighbours,
             "area_before_mm2": round(c.before.area / uu / uu, 2),
             "area_after_mm2": round((c.after.area if c.after is not None else 0) / uu / uu, 2),
             "pieces": len(getattr(c.after, "geoms", [c.after])) if c.after is not None else 0}
        if c.stitches:
            d["stitches_before"], d["stitches_after"] = c.stitches
        out.append(d)
    return out


def _engine_stitches(binary: str, svg_bytes: bytes, ids: list[str]) -> int:
    """Stitches the engine plans for these elements alone (stitch_plan_preview with ids)."""
    import tempfile
    from pathlib import Path

    from cli_anything_inkstitch.artifact.design_model import (
        _render_plan,
        extract_stitch_blocks,
    )
    with tempfile.TemporaryDirectory(prefix="inkstitch-knockout-") as td:
        path = Path(td) / "design.svg"
        path.write_bytes(svg_bytes)
        return extract_stitch_blocks(_render_plan(binary, str(path), ids))["total_stitches"]


def verify_knockouts(binary: str, root, items: list[Item], changes: list[Change]
                     ) -> tuple[list[Change], list[Change]]:
    """Keep a knockout only if the engine sews fewer stitches for that element.

    A cut from a fill's edge saves its rows; a hole inside a fill makes the
    engine break rows and travel round the hole, and below some size that costs
    more than the hidden rows it saves (the SUMMIT mountain's two snow-cap holes,
    32 mm², added 58 stitches: docs/evidence/P7-3). The engine decides, per
    element, on the document with only that change applied. Removals always save.
    """
    import dataclasses
    base = etree.tostring(root)
    by_id = {it.id: it for it in items}
    kept, rejected = [], []
    for ch in changes:
        if ch.action == "remove":
            kept.append(ch)
            continue
        before_n = _engine_stitches(binary, base, [ch.id])
        trial = etree.fromstring(base)
        el = next(e for e in trial.iter() if isinstance(e.tag, str) and e.get("id") == ch.id)
        rep = apply(trial, [dataclasses.replace(by_id[ch.id], elem=el)], [ch])[0]
        after_n = _engine_stitches(binary, etree.tostring(trial), rep.get("split_into", [ch.id]))
        ch.stitches = (before_n, after_n)
        (kept if after_n < before_n else rejected).append(ch)
    return kept, rejected


def fabric_preset(name: str) -> dict:
    from cli_anything_inkstitch.embroidery.fabric_presets import FABRICS
    return FABRICS[name]


# --- automatic knockout at export (Ruky's review of PR 44, item 3b) ---------------------------
# Ruky's rule: wherever a top fill covers an underlying fill, the underlying fill is trimmed
# with a 0.5-0.8 mm underlap, unless the design says overlay. Ruky chose (2026-12-13) to run
# it at export and preview time on a copy, so the design itself keeps its full shapes.
EXPORT_MARGIN_MM = (0.5, 0.8)
# our own flag, never read by the engine: "true" on a fill keeps it out of the automatic
# knockout both ways (it isn't trimmed, and nothing under it is)
OVERLAY_ATTR = "data-cli-overlay"


def _is_overlay(e) -> bool:
    return str(e.get(OVERLAY_ATTR) or "").strip().lower() in ("true", "1", "yes")


def export_knockouts(root, fabric: dict) -> dict:
    """Trim, in place, every fill under a later covering fill (fills only:
    a satin over a fill is left as it is, Ruky's rule names fills).

    The underlap is the overlap margin (``margin_for``) held to 0.5-0.8 mm.
    A cut that would open a hole inside a fill is left out: the engine
    breaks rows and travels round a hole, which can sew more than the hidden
    rows save (P7-3); ``tools auto-knockout --verify`` decides those with the
    engine. Returns a report: changes, left (with why)."""
    uu = uu_per_mm(root)
    items = collect(root)
    for it in items:
        if it.kind in SATINS:
            it.covers = False
        if _is_overlay(it.elem):
            it.covers = False
            it.editable, it.why_not = False, f"{OVERLAY_ATTR}=true"
    changes, skipped = plan_knockouts(items, fabric, uu=uu, clamp=EXPORT_MARGIN_MM)
    kept, left = [], [dict(s) for s in skipped]
    for ch in changes:
        holes_before = len(getattr(ch.before, "interiors", []))
        parts = getattr(ch.after, "geoms", [ch.after]) if ch.after is not None else []
        if ch.action == "knockout" and sum(len(p.interiors) for p in parts) > holes_before:
            left.append({"id": ch.id, "under": ch.neighbours,
                         "why": "the cut would be a hole inside the fill (more travel); "
                                "run tools auto-knockout --verify to let the engine decide"})
            continue
        kept.append(ch)
    reports = apply(root, items, kept)
    return {"changes": reports, "left": left}

