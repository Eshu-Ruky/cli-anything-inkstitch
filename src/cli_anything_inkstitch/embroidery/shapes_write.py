"""The SVG half of `tools shapes-to-satin`: a shapes_plan.ArtworkPlan written onto the page (M-5b).

write_plan replaces each planned shape by a group of satins, its own fill or a run, with the
stitch params each sews with, then moves the groups into the plan's sewing order."""

from __future__ import annotations

from dataclasses import dataclass, field

from lxml import etree

from cli_anything_inkstitch.embroidery.fabric_presets import (
    FABRICS, SATIN_END_MAX_CUT_MM, UNDERLAY_PEER_RATIO, _lettering_satin_params, _median_width,
    _schema_known, shape_band_width_mm,
)
from cli_anything_inkstitch.embroidery.shapes_plan import ArtworkPlan, _override_params, _shape_warning
from cli_anything_inkstitch.errors import UserError
from cli_anything_inkstitch.params_write import _apply_params_to_element
from cli_anything_inkstitch.svg.attrs import INKSCAPE_NS, SVG_NS, engine_bool, qname
from cli_anything_inkstitch.svg.curvefit import uu_tolerance


@dataclass
class Written:
    """What write_plan wrote. groups and report are in sewing order."""
    groups: list[str] = field(default_factory=list)            # the shapes' group ids
    report: list[dict] = field(default_factory=list)
    cases: list[dict] = field(default_factory=list)            # the overrides applied, and what came of them
    to_route: list[list[str]] = field(default_factory=list)    # satins to send through auto_satin, per shape
    trims_added: int = 0
    tips_cut: int = 0
    param_errors: list[dict] = field(default_factory=list)
    skipped: set = field(default_factory=set)                  # params the loaded schema doesn't know


def _ancestor_matrix(el):
    """The composed transform of el's ancestors (not el's own), svgelements Matrix."""
    import svgelements as se

    m = se.Matrix()
    e = el.getparent()
    while e is not None and isinstance(e.tag, str):
        if e.get("transform"):
            m = m * se.Matrix(e.get("transform"))
        e = e.getparent()
    return m


def _outline_attr(contours, to_doc, tol_mm: float = 0.05) -> str:
    """Contours as 'x,y x,y ...;x,y ...' in document mm, simplified to tol_mm."""
    from shapely.geometry import LinearRing

    rings = []
    for c in contours:
        if len(c) < 3:
            continue
        r = LinearRing([to_doc(p) for p in c]).simplify(tol_mm)
        rings.append(" ".join(f"{x:.2f},{y:.2f}" for x, y in list(r.coords)[:-1]))
    return ";".join(rings)


def write_plan(plan: ArtworkPlan, elements: list, root, schema, uu_per_mm: float, to_doc, *,
               pull_comp_mm: float | None = None, keep_curves: bool = True) -> Written:
    """Write the plan in place of `elements` (the plan's shapes, in its own order)."""
    return _Writer(plan, root, schema, uu_per_mm, to_doc, pull_comp_mm, keep_curves).write(elements)


class _Writer:
    def __init__(self, plan, root, schema, uu_per_mm, to_doc, pull_comp_mm, keep_curves):
        from cli_anything_inkstitch.trace import glyph_columns as gc

        self.plan, self.root, self.schema, self.uu_per_mm, self.to_doc = plan, root, schema, uu_per_mm, to_doc
        self.pull_comp_mm, self.keep_curves = pull_comp_mm, keep_curves
        self.tx = gc.make_transform(uu_per_mm, 0.0, 0.0)
        self.stroke_w = f"{0.1 * uu_per_mm:.3f}"
        self.out = Written()

    def write(self, elements) -> Written:
        plan, out = self.plan, self.out
        made = [self._shape(i, el) for i, el in enumerate(elements)]     # [(group, its old parents' matrix)]
        if plan.order != sorted(plan.order):
            self._group_by_thread(made)
            out.report = [out.report[i] for i in plan.order]
        out.groups = [made[i][0].get("id") for i in plan.order]
        for case in out.cases:
            r = next(x for x in out.report if x["shape"] == case["shape"])
            case["result"] = {k: r.get(k) for k in ("stitch", "columns", "hard_seams", "fans",
                                                    "sewable_bare_pct", "sewable_bare_mm2", "outside_mm2", "plan_ok")}
        return out

    def _shape(self, i: int, el):
        from cli_anything_inkstitch.trace import glyph_columns as gc

        plan, out, lt = self.plan, self.out, self.plan.planned[i]
        as_fill, spec = plan.fill_of[i], plan.spec_of[i]
        g = etree.Element(f"{{{SVG_NS}}}g")
        g.set("id", f"{el.get('id')}_sat")
        g.set(f"{{{INKSCAPE_NS}}}label", el.get(f"{{{INKSCAPE_NS}}}label") or el.get("id"))
        # the shape's outline (document mm), for tools review's seam check: the shape itself is
        # replaced by its columns. A plain data- attribute: the engine reads only inkstitch:*.
        g.set("data-outline-mm", _outline_attr(lt.contours, self.to_doc))
        if as_fill and plan.run_of[i]:
            made = [self._run(g, i, el)]
        elif as_fill:
            made = [self._fill(g, i, el)]
        else:
            made = self._satins(g, i, el)
        anc = _ancestor_matrix(el)
        el.getparent().replace(el, g)
        if not as_fill and not anc.is_identity():
            # satin rails are in the root frame (_path_contours_mm applied every transform);
            # left inside the transformed parent, the group undoes the parent's transform
            inv = ~anc
            g.set("transform", f"matrix({inv.a:.10g},{inv.b:.10g},{inv.c:.10g},{inv.d:.10g},{inv.e:.10g},{inv.f:.10g})")
        for p, st, extra in made:
            if st is None:
                continue
            try:
                _apply_params_to_element(p, st, extra, self.schema, force=True)
            except UserError as exc:
                out.param_errors.append({"id": p.get("id"), "error": str(exc)})
        if spec:
            out.cases.append({"shape": el.get("id"), "hash": plan.hashes[i],
                              "override": {k: v for k, v in spec.items() if k != "reason"},
                              "reason": spec.get("reason", ""),
                              "outline_mm": [[[round(x, 3), round(y, 3)] for x, y in (self.to_doc(p) for p in c)]
                                             for c in lt.contours]})
        satins = [p.get("id") for p, st, _ in made if st == "satin_column"]
        if plan.opts.travel == "route" and len(satins) >= 2 and gc.exposed_travel_mm(lt) > gc.EXPOSED_TRAVEL_MM:
            out.to_route.append(satins)
        out.report.append(_shape_report(plan, i, g.get("id")))
        return g, anc

    def _run(self, g, i: int, el):
        """A hairline: a bean stitch on its centre line (readers: lib/elements/stroke.py
        running_stitch_length_mm, bean_stitch_repeats)."""
        p = etree.SubElement(g, f"{{{SVG_NS}}}path")
        p.set("id", f"{el.get('id')}_run")
        p.set("d", "M " + " ".join(f"{x:.3f},{y:.3f}" for x, y in (self.tx(q) for q in self.plan.run_of[i])))
        p.set("style", f"fill:none;stroke:{self.plan.thread_of[i]};stroke-width:{self.stroke_w}")
        return p, "running_stitch", _schema_known(
            self.schema, "running_stitch", {"running_stitch_length_mm": "1.8", "bean_stitch_repeats": "1"},
            self.out.skipped)

    def _fill(self, g, i: int, el):
        cp = el.__copy__()
        style = (cp.get("style") or "").rstrip(";")
        cp.set("style", (style + ";" if style else "") + f"fill:{self.plan.thread_of[i]}")
        g.append(cp)
        params = _override_params(self.plan.spec_of[i], False)
        return g[-1], "auto_fill" if params else None, params

    def _satins(self, g, i: int, el) -> list[tuple]:
        """One path per column, with its params: [(path, "satin_column", params)]."""
        from cli_anything_inkstitch.trace import column_checks as cc
        from cli_anything_inkstitch.trace import glyph_columns as gc

        plan, out, schema = self.plan, self.out, self.schema
        lt, op, fabric = plan.planned[i], plan.one_pass.get(i), plan.opts.fabric
        if op is not None:
            hops = set(op["trim_after"])
        else:
            hops = {k for k, mm in gc.exposed_hops(lt) if mm > gc.EXPOSED_TRAVEL_MM} \
                if plan.opts.travel == "trim" else set()
        shape_w, band_w, region_zz = self._underlay_widths(i)
        concavities = lt.check.get("concavities") or []
        acute_cols = _acute_columns(lt)
        made = []
        for k, c in enumerate(lt.columns):
            p = etree.SubElement(g, f"{{{SVG_NS}}}path")
            p.set("id", f"{el.get('id')}_c{k}")
            p.set("style", f"fill:none;stroke:{plan.thread_of[i]};stroke-width:{self.stroke_w}")
            kink = k not in acute_cols and cc.short_stitch_kink(list(zip(c.left, c.right)), concavities)
            extra = _schema_known(schema, "satin_column",
                                  _lettering_satin_params(
                                      c.widths(), self.pull_comp_mm, fabric, band_w, suppress_short_stitch=kink,
                                      zigzag_width_mm=region_zz
                                      if region_zz is not None and _peer(_median_width(c.widths()), shape_w)
                                      and _median_width(c.widths()) >= FABRICS[fabric]["center_below_mm"]
                                      else None,
                                      shortest_rail_mm=min(c.rail_lengths())),
                                  out.skipped)
            # Points stack zigzag + edge walk + top layer + lock on one spot: cut a zigzagged
            # column's pointed ends back (FABRICS end_min_mm). Thin text keeps its points.
            cut_s = cut_e = False
            if FABRICS[fabric]["end_min_mm"] and extra.get("zigzag_underlay") == "true":
                cut_s, cut_e = gc.end_at_min_width(c, FABRICS[fabric]["end_min_mm"], SATIN_END_MAX_CUT_MM)
                out.tips_cut += cut_s + cut_e
            p.set("d", gc.satin_d_curves(c, self.tx, uu_tolerance(self.uu_per_mm)) if self.keep_curves
                  else gc.satin_d(c, self.tx))
            if op is not None:
                # readers: lib/elements/satin_column.py end_at_nearest_point (end_point,
                # _split_top_layer: on, the top layer is split in two passes meeting
                # mid-column) and start_at_nearest_point (start_point / first_stitch: off,
                # the column starts at its first rail point instead of a hidden entry run)
                one = {"end_at_nearest_point": "false"}
                if k in op["start_exact"]:
                    one["start_at_nearest_point"] = "false"
                extra.update(_schema_known(schema, "satin_column", one, out.skipped))
            # a cut point gets a simple lock: the default tack sews more stitches on that spot
            # (readers: lib/elements/element.py lock_start / lock_end, lib/stitches/lock_stitch)
            locks = ({"lock_start": "simple"} if cut_s else {}) | ({"lock_end": "simple"} if cut_e else {})
            if locks:
                extra.update(_schema_known(schema, "satin_column", locks, out.skipped))
            extra.update(_override_params(plan.spec_of[i], True))
            if k in hops:            # reader: lib/elements/element.py trim_after
                extra["trim_after"] = "true"
                out.trims_added += 1
            made.append((p, "satin_column", extra))
        return made

    def _underlay_widths(self, i: int) -> tuple:
        """(the shape's width, the width its underlay is chosen by, its region's zigzag width or None)"""
        plan, region = self.plan, self.plan.region_of[i]
        shape_w = shape_band_width_mm(plan.planned[i].columns)   # one underlay band for the whole shape
        rw = plan.region_w.get(region) if region is not None else None
        band_w = rw if shape_w is not None and _peer(shape_w, rw) else shape_w   # ...and region
        # A region of several shapes (a knot's strands) sews one zigzag choice; inside one
        # shape a column much narrower than the shape's own width (a crossbar beside a wide
        # stem) still decides for itself, and one too thin for an edge walk never zigzags.
        return shape_w, band_w, rw if rw is not None and plan.region_size[region] > 1 else None

    def _group_by_thread(self, made) -> None:
        """Sew by thread: the groups move, in the new order, into one container where the first
        of them was. Satin rails are written in the root frame (the planner applied every
        ancestor transform); a fill kept as fill is in its old parent's frame, so its group
        takes that parent chain's transform with it."""
        plan = self.plan
        top = made[0][0]
        while top.getparent() is not None and top.getparent() is not self.root:
            top = top.getparent()
        box = etree.Element(f"{{{SVG_NS}}}g")
        box.set("id", "shapes_by_thread")
        box.set(f"{{{INKSCAPE_NS}}}label",
                {"centre_out": "Shapes, sewn centre-out", "bottom_out": "Shapes, sewn bottom-centre out"}
                .get(FABRICS[plan.opts.fabric]["order"], "Shapes, sewn by thread") if plan.outward
                else "Shapes, sewn by thread")
        top.addprevious(box)
        for i in plan.order:
            g, m = made[i]
            if not plan.fill_of[i]:
                g.attrib.pop("transform", None)        # root frame: the box is at the root
            elif not m.is_identity():
                g.set("transform", f"matrix({m.a:g},{m.b:g},{m.c:g},{m.d:g},{m.e:g},{m.f:g})")
            box.append(g)


def _peer(w, rw) -> bool:
    return rw is not None and bool(w) and 1 / UNDERLAY_PEER_RATIO <= w / rw <= UNDERLAY_PEER_RATIO


def _acute_columns(lt) -> set[int]:
    """Columns that fill to an acute-V point. They keep their short stitches (that tip is handled
    by the fill, not a kink); the suppression is for a ring/bowl with a tail-join kink."""
    from cli_anything_inkstitch.trace import joins

    out: set[int] = set()
    for a in range(len(lt.columns)):
        for b in range(a + 1, len(lt.columns)):
            if joins._acute_v(lt.columns[a], lt.columns[b]):
                out |= {a, b}
    return out


def _shape_report(plan: ArtworkPlan, i: int, group: str) -> dict:
    from cli_anything_inkstitch.trace import glyph_columns as gc

    lt, spec, as_fill, op = plan.planned[i], plan.spec_of[i], plan.fill_of[i], plan.one_pass.get(i)
    chk, region = lt.check or {}, plan.region_of[i]
    sr = gc.seam_report(lt) if lt.columns and not as_fill else {"hard_seams": 0, "fans": 0}
    warn = _shape_warning(lt, chk, as_fill, plan.run_of[i])
    return {"shape": lt.char, "group": group, "thread": plan.thread_of[i], "hash": plan.hashes[i],
            **({"override": sorted(k for k in spec if k != "reason")} if spec else {}),
            "hard_seams": sr["hard_seams"], "fans": sr["fans"],
            **({"joined_strokes": chk["joined_strokes"]} if chk.get("joined_strokes") else {}),
            **({"spread_turns": chk["spread_turns"]} if chk.get("spread_turns") else {}),
            **({"joins_trimmed": len(chk["joins_trimmed"])} if chk.get("joins_trimmed") else {}),
            **({"wedges_closed": len(chk["wedges_closed"])} if chk.get("wedges_closed") else {}),
            **({"joint_ends_flattened": len(chk["joint_ends_flattened"])}
               if chk.get("joint_ends_flattened") else {}),
            **({"sew_order_changed": True} if chk.get("sew_order_changed") else {}),
            **({"squared_tucked_ends": len(chk["squared_tucked_ends"])}
               if chk.get("squared_tucked_ends") else {}),
            **({"rungs_placed": chk["rungs_placed"]} if "rungs_placed" in chk else {}),
            **({"one_pass": {"reversed": len(op["reversed"]), "trims_inside": len(op["trim_after"]),
                             "longest_entry_run_mm": round(max(op["hidden_runs"] or [0.0]), 1)}}
               if op is not None and not as_fill else {}),
            **({"underlay_region": region,
                "region_width_mm": round(plan.region_w[region], 2),
                "column_widths_mm": [round(_median_width(c.widths()), 2) for c in lt.columns]}
               if region is not None and region in plan.region_w else {}),
            **({"warning": warn} if warn else {}),
            **({"wide_as_fill": plan.wide_of[i]} if plan.wide_of[i] else {}),
            "stitch": "run" if plan.run_of[i] else ("fill" if as_fill else "satin"),
            "columns": 0 if as_fill else len(lt.columns), "plan_ok": lt.ok,
            **({"error": lt.error} if lt.error else {}),
            **{k: chk[k] for k in ("sewable_bare_pct", "sewable_bare_mm2", "outside_pct", "outside_mm2", "overlap_mm2",
                                   "crossed_pairs") if k in chk}}


def trim_between_shapes(root, written: Written, schema) -> None:
    """A trim after each shape's last sewn element (found after auto_satin, which re-orders them)."""
    sat, ptype = qname("satin_column"), qname("path_type")
    for gid in written.groups:
        g = next((e for e in root.iter() if e.get("id") == gid), None)
        if g is None:
            continue
        sewn = [e for e in g.iter(f"{{{SVG_NS}}}path")
                if not e.get(ptype) and (engine_bool(e.get(sat))
                                         or "fill:none" not in (e.get("style") or ""))]
        if sewn:
            try:
                _apply_params_to_element(sewn[-1], None, {"trim_after": "true"}, schema, force=True)
            except UserError as exc:
                written.param_errors.append({"id": sewn[-1].get("id"), "error": str(exc)})
