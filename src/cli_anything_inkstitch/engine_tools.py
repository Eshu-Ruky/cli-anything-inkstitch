"""THE engine-tool post-processing pipeline (M-4 B3).

Every caller that swaps an engine extension's output into the document
(`tools ...` through commands/tools.py run_tool_core, the editor's
convert_element) goes through ``rewrite_from_engine``: bake the engine's
px-space correction transforms (CLAUDE.md rule 5), repair auto_satin's cut
columns, refuse silently-rescaled output (_SCALE_GUARD), refuse a
fill_to_satin that consumed its input without a satin, give engine satins
ids and attribute paints, colour satin travel, and refit the satin rails and
running strokes the tool produced (the user's own geometry passes through).
The editor's copy used to skip the satin normalising, so a converted satin
came back id-less and invisible in the editor. No Click."""
from __future__ import annotations

import copy
import re as _re

from lxml import etree

from cli_anything_inkstitch.errors import UserError
from cli_anything_inkstitch.svg.attrs import engine_bool

# engine extensions whose output contains satin columns worth simplifying
_SATIN_PRODUCERS = {"auto_satin", "stroke_to_satin", "fill_to_satin"}

# engine extensions whose output contains running-stitch strokes sampled as
# dense polylines (lib/extensions/fill_to_stroke.py centerline_element,
# lib/extensions/satin_to_stroke.py stroke_element: shapely coords → M/L)
_STROKE_PRODUCERS = {"fill_to_stroke", "satin_to_stroke"}


def _fit_tolerance(tree) -> float:
    """svg/curvefit.py FIT_TOL_MM in this document's user units."""
    from cli_anything_inkstitch.svg.units import user_units_per_mm as _uu_per_mm
    from cli_anything_inkstitch.svg.curvefit import uu_tolerance
    return uu_tolerance(_uu_per_mm(tree.getroot()))


def _fit_new_strokes(extension_name: str, before_xml: str,
                     new_tree) -> dict | None:
    """Refit NEW/CHANGED running-stitch strokes as beziers.

    Same guard as _simplify_new_satin_rails: elements whose d is unchanged
    from the pre-tool document are user geometry and pass through. Only
    pure M/L subpaths are refit, and only for strokes whose stitch method
    follows the path rather than its nodes: the engine's
    Stroke.stroke_method (lib/elements/stroke.py, default
    "running_stitch"); "manual_stitch" turns every node into a needle
    penetration, so its nodes are not ours to move.
    """
    if extension_name not in _STROKE_PRODUCERS:
        return None
    from cli_anything_inkstitch.svg.curvefit import fit_d_polylines
    tol = _fit_tolerance(new_tree)
    ink = "{http://inkstitch.org/namespace}"
    before_root = etree.fromstring(before_xml.encode("utf-8"))
    before_d = {e.get("id"): e.get("d") for e in before_root.iter()
                if e.get("id") and e.get("d")}
    total_before = total_after = changed = 0
    for el in new_tree.getroot().iter():
        if not isinstance(el.tag, str) or not el.get("d"):
            continue
        if etree.QName(el.tag).localname != "path":
            continue
        if engine_bool(el.get(ink + "satin_column")):
            continue
        if el.get(ink + "stroke_method", "running_stitch") != "running_stitch":
            continue
        eid = el.get("id")
        if eid and before_d.get(eid) == el.get("d"):
            continue
        new_d, nb, na = fit_d_polylines(el.get("d"), tol)
        if na < nb:
            el.set("d", new_d)
            changed += 1
            total_before += nb
            total_after += na
    if not changed:
        return None
    return {"elements": changed, "nodes_before": total_before,
            "nodes_after": total_after}


def _simplify_new_satin_rails(extension_name: str, before_xml: str,
                              new_tree) -> dict | None:
    """Curve-fit rails of satins the tool created or rewrote.

    Only elements whose d is new or changed vs the pre-tool document are
    touched — user-authored satins the tool ignored pass through untouched.
    Full contract in trace/satinize.py simplify_satin_d (bezier rails and
    rung subpaths are never modified).
    """
    if extension_name not in _SATIN_PRODUCERS:
        return None
    from cli_anything_inkstitch.trace.satinize import simplify_satin_d
    tol = _fit_tolerance(new_tree)
    ink_satin = "{http://inkstitch.org/namespace}satin_column"
    before_root = etree.fromstring(before_xml.encode("utf-8"))
    before_d = {e.get("id"): e.get("d") for e in before_root.iter()
                if e.get("id") and e.get("d")}
    total_before = total_after = changed = 0
    for el in new_tree.getroot().iter():
        if not isinstance(el.tag, str):
            continue
        if not engine_bool(el.get(ink_satin)) or not el.get("d"):
            continue
        eid = el.get("id")
        if eid and before_d.get(eid) == el.get("d"):
            continue                     # untouched by the tool — hands off
        new_d, nb, na = simplify_satin_d(el.get("d"), tolerance=tol)
        if na < nb:
            el.set("d", new_d)
            changed += 1
            total_before += nb
            total_after += na
    if not changed:
        return None
    return {"elements": changed, "rail_nodes_before": total_before,
            "rail_nodes_after": total_after}


# Scale-preservation contract per tool: allowed relative span deviation for
# svg/units.py check_scale_drift (that module documents the measured engine
# px-space write bug this refuses).
#
#   strict — routing tools rewrite every element but must keep the art's
#            scale exactly (5% span tolerance covers stitch-path jitter).
#   loose  — centerline-ish converters keep spans within a stroke/band
#            width, so only a multiplicative rescale (>1.5×) is refused.
#   None   — the span comparison is meaningless: cleanup removes elements,
#            and stroke_to_satin legitimately collapses a zigzag run's span
#            to the satin band around its spine (measured 20 → 6.6 units on
#            a plain wavy stroke).
_SCALE_GUARD = {
    "auto_run": 0.05,
    "auto_satin": 0.05,
    "stroke_to_satin": None,
    "satin_to_stroke": 0.5,
    "flip": 0.5,
    "break_apart": 0.5,
    "cleanup": None,
}


def _normalize_new_satins(extension_name: str, new_tree) -> int:
    """Give engine-emitted satins an id and attribute paints.

    fill_to_satin emits satin columns with NO id and their colors buried
    in a style attribute (measured on v3.3.0; the celtic v9 build fixed
    this by hand and the lesson was nearly lost: the artifact editor's
    design payload SKIPS id-less elements, so the satin exists, stitches,
    and exports — but is invisible and uneditable in the editor). Assign
    fsat_N ids and lift stroke/fill out of style (style wins the SVG
    cascade, so the stale declarations must go).
    """
    if extension_name not in _SATIN_PRODUCERS:
        return 0
    ink_sat = "{http://inkstitch.org/namespace}satin_column"
    root = new_tree.getroot()
    taken = {e.get("id") for e in root.iter() if e.get("id")}
    n = 0
    fixed = 0
    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        if not engine_bool(el.get(ink_sat)):
            continue
        changed = False
        if not el.get("id"):
            while True:
                n += 1
                if f"fsat_{n}" not in taken:
                    break
            el.set("id", f"fsat_{n}")
            taken.add(f"fsat_{n}")
            changed = True
        style = el.get("style") or ""
        for prop in ("stroke", "fill"):
            m = _re.search(rf"(?:^|;)\s*{prop}\s*:\s*([^;]+)", style)
            if m and not el.get(prop):
                el.set(prop, m.group(1).strip())
                changed = True
        if changed and style:
            kept = [s for s in style.split(";") if s.strip()
                    and not s.strip().startswith(("stroke:", "fill:"))]
            if kept:
                el.set("style", ";".join(kept))
            else:
                el.attrib.pop("style", None)
        fixed += 1 if changed else 0
    return fixed


def _color_satin_underpaths(extension_name: str, new_tree) -> int:
    """Give auto_satin's travel strokes the stroke colour of the satins they run under.

    auto_satin builds each travel stroke's style from its source satin's `style` attribute only
    (lib/stitches/auto_satin.py RunningStitch.to_element). Once _normalize_new_satins has lifted a
    satin's colour out of `style` into a `stroke` attribute (any earlier engine tool run on the same
    document: text-to-satin routes one letter at a time), the next run's travel strokes come out with
    no stroke colour at all, and the engine never sews a path without one
    (lib/elements/utils/nodes.py node_to_elements: Stroke only when stroke_color is set). Their travel
    then sews as a jump instead of a running stitch under the satins (measured: a 9.4 mm untrimmed
    jump across a routed 'a'). The colour is taken from a satin in the same parent group (one
    auto_satin run routes one group of one colour). Returns how many strokes were coloured."""
    if extension_name != "auto_satin":
        return 0
    ptype = "{http://inkstitch.org/namespace}path_type"
    ink_sat = "{http://inkstitch.org/namespace}satin_column"

    def colour(el):
        m = _re.search(r"(?:^|;)\s*stroke\s*:\s*([^;]+)", el.get("style") or "")
        c = (m.group(1).strip() if m else None) or el.get("stroke")
        return None if c in (None, "", "none") else c

    n = 0
    for el in new_tree.getroot().iter():
        if not isinstance(el.tag, str) or el.get(ptype) != "satin-underpath" or colour(el):
            continue
        parent = el.getparent()
        sib = next((colour(s) for s in (parent if parent is not None else [])
                    if isinstance(s.tag, str) and engine_bool(s.get(ink_sat)) and colour(s)), None)
        if sib:
            el.set("stroke", sib)
            n += 1
    return n


def _satin_count(node) -> int:
    ink_sat = "{http://inkstitch.org/namespace}satin_column"
    return sum(1 for e in node.iter()
               if isinstance(e.tag, str) and engine_bool(e.get(ink_sat)))


CUT_JUMP_MM = 0.3       # shortest gap in a cut line that is jumped, not cut


def _finish_cut_lines(tree) -> dict:
    """The lines Cutwork segmentation made, given what it leaves out.

    * An id: ``CutworkSegmentation._prepare_element`` writes none, so nothing
      could address, list or undo-track them.
    * ``min_jump_stitch_length_mm`` (``lib/elements/element.py
      EmbroideryElement.min_jump_stitch_length``, used by ``lib/stitch_plan/
      stitch_plan.py`` in place of the document's 3 mm collapse_len): without it
      the needle *cuts* across every gap under 3 mm between two lines of the
      same needle, which removes the bridges that hold the cut-out in place.
    * No ``cutwork_needle``. Its only reader, ``lib/elements/stroke.py color``,
      makes a ThreadColor of it, which ``lib/elements/element.py
      _save_cached_stitch_groups`` replaces with black ("not isinstance(...,
      Color)"): the needles then share one colour and the machine never stops
      between them. The line's own colour is the needle's, and that stays.
    """
    from cli_anything_inkstitch.svg.attrs import del_inkstitch, get_inkstitch, set_inkstitch
    root = tree.getroot()
    taken = {e.get("id") for e in root.iter() if isinstance(e.tag, str)}
    counts: dict[str, int] = {}
    for e in root.iter():
        needle = get_inkstitch(e, "cutwork_needle") if isinstance(e.tag, str) else None
        if not needle or e.get("id"):
            continue
        while True:
            counts[needle] = counts.get(needle, 0) + 1
            name = f"cut_needle{needle}_{counts[needle]}"
            if name not in taken:
                break
        e.set("id", name)
        taken.add(name)
        set_inkstitch(e, "min_jump_stitch_length_mm", f"{CUT_JUMP_MM:g}")
        del_inkstitch(e, "cutwork_needle")
    return {"cut_lines": sum(counts.values())} if counts else {}


def rewrite_from_engine(extension_name: str, given_tree, stdout: bytes, *,
                        before_xml: str, before_bbox=None):
    """The document an engine extension returned, made safe to save.

    ``given_tree`` is the document the engine was run on, ``before_xml`` the
    document before any of this run's edits (the guard for "the tool made
    this"), ``before_bbox`` its art bbox (default: of ``given_tree``).
    Returns ``(new_tree, payload, baked)``: payload holds what was repaired
    or refit (route_repair, normalized_satins, colored_underpaths,
    simplified_rails, fitted_strokes). Raises UserError / ScaleDriftError
    when the output must not reach the document.
    """
    from cli_anything_inkstitch.svg.attrs import ensure_inkstitch_namespace
    from cli_anything_inkstitch.svg.units import art_bbox, bake_transforms, check_scale_drift
    payload: dict = {}
    if before_bbox is None:
        before_bbox = art_bbox(given_tree)
    new_tree = etree.ElementTree(etree.fromstring(stdout))
    ensure_inkstitch_namespace(new_tree)
    # engine tools may leave their px-space correction transform as an
    # attribute (svg/units.py has the measured details) — bake it so raw
    # path data equals effective geometry for every downstream reader
    baked = bake_transforms(new_tree)
    if extension_name == "auto_satin":
        # auto_satin's satin cut drops a column's end piece or leaves a rung read as a rail
        # (lib/elements/satin_column.py SatinColumn.split / _add_rung / rail_indices); rewrite
        # those pieces from their source columns, keeping the engine's route (P1-26g)
        from cli_anything_inkstitch.svg.route_repair import repair_routed_satins
        from cli_anything_inkstitch.svg.units import mm_per_user_unit
        given = copy.deepcopy(given_tree)
        bake_transforms(given)
        fixed = repair_routed_satins(given, new_tree,
                                     0.1 / mm_per_user_unit(new_tree.getroot()))
        if any(fixed.get(k) for k in ("rebuilt", "extended", "unrepaired")):
            payload["route_repair"] = fixed
    if extension_name == "cutwork_segmentation":
        payload.update(_finish_cut_lines(new_tree))
    # refuse silently-rescaled output before it reaches the document
    tol = _SCALE_GUARD.get(extension_name, 0.5)
    if tol is not None:
        check_scale_drift(extension_name, before_bbox, art_bbox(new_tree), tol)
    # fill_to_satin fails SILENT when rungs mis-section a fill: it consumes the
    # fill and its rungs and emits NOTHING (measured on an arc-band whose rungs
    # came from degenerate geometry)
    if extension_name == "fill_to_satin":
        if _satin_count(new_tree.getroot()) <= _satin_count(
                etree.fromstring(before_xml.encode("utf-8"))):
            raise UserError(
                "fill_to_satin consumed the selection without emitting "
                "a satin — the rungs did not section the fill (each "
                "rung must cross the fill boundary exactly twice and "
                "the sections must chain). Nothing was changed; check "
                "the rung placement and retry.")
    for key, n in (("normalized_satins", _normalize_new_satins(extension_name, new_tree)),
                   ("colored_underpaths", _color_satin_underpaths(extension_name, new_tree)),
                   ("simplified_rails", _simplify_new_satin_rails(extension_name, before_xml,
                                                                  new_tree)),
                   ("fitted_strokes", _fit_new_strokes(extension_name, before_xml, new_tree))):
        if n:
            payload[key] = n
    return new_tree, payload, baked


ROUTE_WORKERS = 4       # engine processes at once: each is a whole Ink/Stitch, about 0.2 GB


def route_groups(binary: str, svg_path: str, tree, groups: dict[str, list[str]]):
    """Route each group's satins with the engine's auto_satin, several groups at once.

    ``groups``: {group id: the ids of the satins in it}; one engine run per
    group, so routing never reaches from one letter into the next. ``tree`` is
    the document at ``svg_path``. Returns the document with every group routed.

    A run changes only the group it was given: auto_satin puts its new elements
    beside the last one selected (lib/stitches/auto_satin.py auto_satin,
    ``parent = elements[-1].node.getparent()``) and removes the originals. So
    the runs all read the same file, and each routed group is taken from its
    own run. A group the engine had nothing to do for stays as it was.
    """
    import os
    from concurrent.futures import ThreadPoolExecutor

    from cli_anything_inkstitch.binary import run_extension_full
    from cli_anything_inkstitch.svg.units import art_bbox

    before_xml = etree.tostring(tree.getroot()).decode("utf-8")
    before_bbox = art_bbox(tree)

    def run(ids):
        return run_extension_full(binary, "auto_satin", svg_path, ids=ids, capture_stdout=True,
                                  args={"trim": "false", "preserve_order": "false",
                                        "keep_originals": "false"})[0]

    with ThreadPoolExecutor(min(ROUTE_WORKERS, os.cpu_count() or 1)) as pool:
        outputs = list(pool.map(run, groups.values()))
    routed = None
    for gid, stdout in zip(groups, outputs):
        if not stdout:
            continue
        new_tree, _payload, _baked = rewrite_from_engine(
            "auto_satin", tree, stdout, before_xml=before_xml, before_bbox=before_bbox)
        if routed is None:
            routed = new_tree
            continue
        ours, theirs = (next(e for e in t.getroot().iter() if e.get("id") == gid)
                        for t in (routed, new_tree))
        ours.getparent().replace(ours, theirs)
        # each run draws its new ids at random without seeing the others'
        # (lib/svg/svg.py generate_unique_id); nothing refers to them yet
        elsewhere = {e.get("id") for e in routed.getroot().iter()
                     if e is not theirs and theirs not in e.iterancestors()}
        for e in theirs.iter():
            if e.get("id") in elsewhere:
                e.set("id", f"{gid}_{e.get('id')}")
    return tree if routed is None else routed
