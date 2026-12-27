"""Editor write side: edit ops, knife, add, stitch-type conversion, apply_edits, undo and redo.

Import these names through `cli_anything_inkstitch.artifact.design_model` (it re-exports them); this module
is loaded by it, at its end."""
from __future__ import annotations
from cli_anything_inkstitch.svg.attrs import engine_bool
from pathlib import Path
from typing import Any
from lxml import etree
from cli_anything_inkstitch.errors import UserError
from cli_anything_inkstitch.history import (
    attr_diff,
    document_replace,
    make_entry,
    node_delete,
    node_insert,
    push,
    subtree_replace,
)
from cli_anything_inkstitch.project import ProjectFile
from cli_anything_inkstitch.svg.attrs import (
    SVG_NS,
    qname,
)
from cli_anything_inkstitch.svg.document import (
    find_by_id,
)
from cli_anything_inkstitch.svg.elements import classify, element_summary
from cli_anything_inkstitch.svg.elements import (
    design_elements as _design_elements,
    engine_kind as _kind_of,
    is_command_plumbing as _is_command_plumbing,
    is_command_use as _is_command_use,
)
from cli_anything_inkstitch.artifact.design_model import (  # noqa: E402  staying names (loaded before this module)
    _open_locked,
    _uu_per_mm,
)


def _find_use(tree, use_id: str):
    elem = find_by_id(tree, use_id)
    if elem is None or etree.QName(elem.tag).localname != "use":
        raise UserError(f"no <use> command with id={use_id!r}")
    return elem


def _xpath(svg_id: str) -> str:
    return f"//*[@id='{svg_id}']"


def _validated_param_value(elem, param: str, value: str) -> str:
    """Normalize a param write through the same validator `params set` uses.

    Known params get full validation against the engine's read contract
    (ranges, dropdown indexes, multi-value lists). set_attr writes into the
    Ink/Stitch namespace only, so a name no stitch type knows is one the
    engine never reads (it would sew as if unset, silently): refused, as
    `params set` refuses it. A schema that cannot load is an error, not a
    pass: the old code wrote anything when validation itself failed.
    """
    from cli_anything_inkstitch.schema.cache import load_schema
    from cli_anything_inkstitch.schema.validate import validate_param
    try:
        stitch_types = load_schema()["stitch_types"]
    except Exception as e:  # noqa: BLE001 - reported, never written blind
        raise UserError(f"cannot validate {param!r}: the param schema did not load ({e})") from e
    summary = element_summary(elem)
    spec = stitch_types.get(summary["stitch_type"], {})
    if param not in spec.get("params", {}):
        # cross-type lookup: shared definitions (e.g. leftovers from a
        # previous fill method) still deserve validation
        for other in stitch_types.values():
            if param in (other.get("params") or {}):
                spec = other
                break
        else:
            raise UserError(
                f"unknown Ink/Stitch param {param!r}: no stitch type reads it, so the "
                "engine would ignore it (see `schema params`)")
    return validate_param(spec, param, value)


def _apply_one(proj: ProjectFile, tree, op: dict[str, Any]) -> dict[str, Any]:
    name = op.get("op")
    if name == "set_attr":
        elem = find_by_id(tree, op["id"])
        if elem is None:
            raise UserError(f"no element with id={op['id']!r}")
        key = qname(str(op["name"]))
        before = {key: elem.get(key)}
        elem.set(key, _validated_param_value(elem, str(op["name"]), str(op["value"])))
        push(proj.history, make_entry(
            command=f"artifact edit set_attr --id {op['id']} {op['name']}={op['value']}",
            patch=attr_diff(_xpath(op["id"]), before, {key: elem.get(key)})))
        return {"op": name, "id": op["id"], "name": op["name"]}

    if name == "set_svg_attr":
        # plain (non-inkstitch) presentation attrs — needed for conversions
        # like fill→satin where the element must become a stroke element.
        # Whitelisted: this op must not become a generic XML escape hatch.
        # "label" maps to inkscape:label — the human-friendly display name
        # (ids stay stable; connectors and history reference them).
        from cli_anything_inkstitch.svg.commands import INKSCAPE_LABEL
        allowed = {"fill", "stroke", "stroke-width", "style", "opacity", "label"}
        attr = str(op["name"])
        if attr not in allowed:
            raise UserError(
                f"set_svg_attr: {attr!r} not allowed (one of {sorted(allowed)})")
        key = INKSCAPE_LABEL if attr == "label" else attr
        elem = find_by_id(tree, op["id"])
        if elem is None:
            raise UserError(f"no element with id={op['id']!r}")
        before = {key: elem.get(key)}
        elem.set(key, str(op["value"]))
        # inline style beats presentation attrs in the SVG cascade (and the
        # engine reads the cascade winner) — a competing style declaration
        # would make this write a silent visual no-op, so strip it in the
        # same undoable patch
        style = elem.get("style")
        if attr != "label" and style and attr in style:
            decls = [s.strip() for s in style.split(";")
                     if s.strip() and not s.strip().startswith(attr + ":")]
            before["style"] = style
            if decls:
                elem.set("style", "; ".join(decls))
            else:
                del elem.attrib["style"]
        after = {key: elem.get(key)}
        if "style" in before:
            after["style"] = elem.get("style")
        push(proj.history, make_entry(
            command=f"artifact edit set_svg_attr --id {op['id']} {attr}={op['value']}",
            patch=attr_diff(_xpath(op["id"]), before, after)))
        return {"op": name, "id": op["id"], "name": attr}

    if name == "del_attr":
        elem = find_by_id(tree, op["id"])
        if elem is None:
            raise UserError(f"no element with id={op['id']!r}")
        key = qname(str(op["name"]))
        before = {key: elem.get(key)}
        if key in elem.attrib:
            del elem.attrib[key]
        push(proj.history, make_entry(
            command=f"artifact edit del_attr --id {op['id']} {op['name']}",
            patch=attr_diff(_xpath(op["id"]), before, {key: None})))
        return {"op": name, "id": op["id"], "name": op["name"]}

    if name == "set_path":
        elem = find_by_id(tree, op["id"])
        if elem is None:
            raise UserError(f"no element with id={op['id']!r}")
        before = {"d": elem.get("d")}
        new_d, rungs_added = str(op["d"]), 0
        if engine_bool(elem.get(qname("satin_column"))):
            # A hand edit that leaves a rung-less satin's rails at different node counts pairs
            # unrelated nodes (the gate's twist_risk): pair them with square rungs, leaving the
            # rails exactly as drawn (resampling them would move the outline).
            import math

            from cli_anything_inkstitch.svg.geometry import ctm_for
            from cli_anything_inkstitch.trace.rungs import pair_unpaired_rails
            m = ctm_for(elem)
            scale = math.sqrt(abs(m[0] * m[3] - m[1] * m[2])) or 1.0
            new_d, rungs_added = pair_unpaired_rails(new_d, _uu_per_mm(tree.getroot()) / scale)
        elem.set("d", new_d)
        push(proj.history, make_entry(
            command=f"artifact edit set_path --id {op['id']}",
            patch=attr_diff(_xpath(op["id"]), before, {"d": elem.get("d")})))
        return {"op": name, "id": op["id"], **({"rungs_added": rungs_added} if rungs_added else {})}

    if name == "move_command":
        from cli_anything_inkstitch.svg import commands as vc
        use = _find_use(tree, op["use_id"])
        group = use.getparent()
        real = (etree.QName(group.tag).localname == "g"
                and (group.get("id") or "").startswith("command_group_"))
        if real:
            before_xml = etree.tostring(group).decode()
            result = vc.move_command(tree, op["use_id"], float(op["x"]), float(op["y"]))
            push(proj.history, make_entry(
                command=f"artifact edit move_command --use-id {op['use_id']}",
                patch=subtree_replace(_xpath(group.get("id")), before_xml,
                                      etree.tostring(group).decode())))
        else:
            # legacy bare-child marker: migrating it to the engine-recognized
            # connector structure IS the move (two history entries)
            elem = group
            index = list(elem).index(use)
            before_xml = etree.tostring(use).decode()
            result = vc.move_command(tree, op["use_id"], float(op["x"]), float(op["y"]))
            push(proj.history, make_entry(
                command=f"artifact edit move_command --use-id {op['use_id']} (remove legacy)",
                patch=node_delete(parent_xpath=_xpath(elem.get("id")), index=index,
                                  before_xml=before_xml)))
            new_group = result.pop("group")
            parent = new_group.getparent()
            _ensure_id(parent)
            push(proj.history, make_entry(
                command=f"artifact edit move_command --use-id {op['use_id']} (migrate)",
                patch=node_insert(parent_xpath=_xpath(parent.get("id")),
                                  index=list(parent).index(new_group),
                                  after_xml=etree.tostring(new_group).decode())))
        result.pop("group", None)
        return {"op": name, **result}

    if name == "attach_command":
        from cli_anything_inkstitch.svg import commands as vc
        elem = find_by_id(tree, op["id"])
        if elem is None:
            raise UserError(f"no element with id={op['id']!r}")
        result = vc.attach_command(tree, elem, str(op["command"]),
                                   float(op.get("x") or 0), float(op.get("y") or 0))
        group = result.pop("group")
        parent = group.getparent()
        _ensure_id(parent)
        push(proj.history, make_entry(
            command=f"artifact edit attach_command --id {op['id']} --command {result['command']}",
            patch=node_insert(parent_xpath=_xpath(parent.get("id")),
                              index=list(parent).index(group),
                              after_xml=etree.tostring(group).decode())))
        return {"op": name, "id": op["id"], **result}

    if name == "detach_command":
        from cli_anything_inkstitch.svg import commands as vc
        use = _find_use(tree, op["use_id"])         # validates existence
        container_probe = use.getparent()
        container = (container_probe.getparent()
                     if (container_probe.get("id") or "").startswith("command_group_")
                     else container_probe)
        _ensure_id(container)
        result = vc.detach_command(tree, op["use_id"])
        push(proj.history, make_entry(
            command=f"artifact edit detach_command --use-id {op['use_id']}",
            patch=node_delete(parent_xpath=_xpath(result["parent_id"]),
                              index=result["index"], before_xml=result["xml"])))
        return {"op": name, "use_id": op["use_id"]}

    if name == "flatten_transform":
        # engine tools (convert_to_satin, ...) emit elements with compensating
        # transforms; the editor works in root coordinates, so bake the
        # transform into the geometry and drop the attribute
        from cli_anything_inkstitch.svg.geometry import parse_transform, transform_d
        elem = find_by_id(tree, op["id"])
        if elem is None:
            raise UserError(f"no element with id={op['id']!r}")
        t = elem.get("transform")
        if not t:
            return {"op": name, "id": op["id"], "changed": False}
        before = {"d": elem.get("d"), "transform": t}
        elem.set("d", transform_d(elem.get("d") or "", parse_transform(t)))
        del elem.attrib["transform"]
        push(proj.history, make_entry(
            command=f"artifact edit flatten_transform --id {op['id']}",
            patch=attr_diff(_xpath(op["id"]), before,
                            {"d": elem.get("d"), "transform": None})))
        return {"op": name, "id": op["id"], "changed": True}

    if name == "reorder_element":
        # element order IS stitch order — the Layers panel's drag-to-reorder
        # is a digitizing operation. Moves elem before `before_id`, or to the
        # end of its parent when before_id is null.
        elem = find_by_id(tree, op["id"])
        if elem is None:
            raise UserError(f"no element with id={op['id']!r}")
        before_id = op.get("before_id")
        target = None
        if before_id:
            target = find_by_id(tree, str(before_id))
            if target is None:
                raise UserError(f"no element with id={before_id!r}")
            if target.getparent() is not elem.getparent():
                # The Layers panel lists shapes, but a shape often sits in its own group (a satin's
                # <g elem_..._sat>), so two neighbours in the list need not be SVG siblings (Bob 2026-11-21:
                # swapping two outline shapes errored). Stitch order is document order, so move the
                # ancestor of each that are siblings under their nearest common group.
                anc_t = [target] + list(target.iterancestors())
                chain = [elem] + list(elem.iterancestors())
                common = next((a for a in chain[1:] if any(a is x for x in anc_t)), None)
                if common is None or any(elem is x for x in anc_t):
                    raise UserError(f"can't move {op['id']!r} before {before_id!r}")
                elem = next(a for a in chain if a.getparent() is common)
                target = next(a for a in anc_t if a.getparent() is common)
                if elem is target:
                    return {"op": name, "id": op["id"], "changed": False}
        parent = elem.getparent()
        _ensure_id(parent)
        old_index = list(parent).index(elem)
        xml = etree.tostring(elem).decode()
        push(proj.history, make_entry(
            command=f"artifact edit reorder_element --id {op['id']} (remove)",
            patch=node_delete(parent_xpath=_xpath(parent.get("id")),
                              index=old_index, before_xml=xml)))
        parent.remove(elem)
        new_index = list(parent).index(target) if target is not None else len(parent)
        parent.insert(new_index, elem)
        push(proj.history, make_entry(
            command=f"artifact edit reorder_element --id {op['id']} (insert)",
            patch=node_insert(parent_xpath=_xpath(parent.get("id")),
                              index=new_index,
                              after_xml=etree.tostring(elem).decode())))
        return {"op": name, "id": op["id"], "moved": elem.get("id"), "index": new_index}

    if name == "delete_element":
        from cli_anything_inkstitch.svg import commands as vc
        elem = find_by_id(tree, op["id"])
        if elem is None:
            raise UserError(f"no element with id={op['id']!r}")
        # attached command groups reference the element by id — remove them
        # first so no dangling connectors survive (each its own undo step)
        removed_commands = 0
        for cmd in vc.find_commands(tree, elem):
            result = vc.detach_command(tree, cmd["use_id"])
            push(proj.history, make_entry(
                command=f"artifact edit delete_element --id {op['id']} "
                        f"(detach {cmd['command']})",
                patch=node_delete(parent_xpath=_xpath(result["parent_id"]),
                                  index=result["index"], before_xml=result["xml"])))
            removed_commands += 1
        parent = elem.getparent()
        _ensure_id(parent)
        index = list(parent).index(elem)
        before_xml = etree.tostring(elem).decode()
        parent.remove(elem)
        push(proj.history, make_entry(
            command=f"artifact edit delete_element --id {op['id']}",
            patch=node_delete(parent_xpath=_xpath(parent.get("id")),
                              index=index, before_xml=before_xml)))
        return {"op": name, "id": op["id"], "removed_commands": removed_commands}

    if name == "convert_element":
        return _convert_element(proj, tree, op)

    if name == "add_element":
        return _add_element(proj, tree, op)

    if name == "knife":
        return _knife(proj, tree, op)

    raise UserError(f"unknown edit op: {name!r}")


_KNIFE_SRC = "data-knife-src"        # our own marker; the engine never reads it


def _fresh_id(tree, taken: set[str]) -> str:
    import secrets
    while True:
        cand = "elem_" + secrets.token_hex(3)
        if cand not in taken and find_by_id(tree, cand) is None:
            taken.add(cand)
            return cand


def _knife(proj: ProjectFile, tree, op: dict[str, Any]) -> dict[str, Any]:
    """Slice shapes along a polyline (editor knife tool). Atomic: every cut
    element is replaced by its pieces under ONE history entry, so a single
    undo restores all of them.

    op = {"op": "knife", "line": [[x, y], ...], "ids": [...] (optional)}
    ``line`` is in root user units (the editor's canvas space); without
    ``ids`` every design element is a candidate (Illustrator's knife cuts
    whatever lies under it).

    * fill / run: svg/knife.py, exact bezier subdivision. The line is mapped
      into each element's own coordinate system (inverse of its composed
      transform — an affine map keeps a straight cut straight), so pieces
      keep the original's transform and need no baking.
    * satin: the engine's own tool (CLAUDE.md "prefer the engine's tool"),
      see _knife_satins.

    Pieces are deep copies of the original — style, inkscape:label (with a
    piece suffix) and every inkstitch:* param carry over — with fresh ids,
    inserted where the original was (element order is stitch order).
    Commands attached to the original (fill start/end, …) reference its id
    and would dangle, so they are detached, as delete_element does.
    """
    from cli_anything_inkstitch.history import multi_patch
    from cli_anything_inkstitch.svg import commands as vc
    from cli_anything_inkstitch.svg.geometry import apply_matrix, ctm_for
    from cli_anything_inkstitch.svg.knife import knife_fill, knife_run

    raw = op.get("line") or []
    try:
        line = [(float(p[0]), float(p[1])) for p in raw]
    except (TypeError, ValueError, IndexError):
        raise UserError("knife: 'line' must be a list of [x, y] points")
    if len(line) < 2:
        raise UserError("knife: 'line' needs at least two points")
    ids = op.get("ids")
    if ids:
        targets = []
        for i in ids:
            e = find_by_id(tree, str(i))
            if e is None:
                raise UserError(f"no element with id={i!r}")
            targets.append(e)
    else:
        targets = list(_design_elements(tree))

    plans: list[tuple[Any, list[str]]] = []     # (element, piece d's)
    satins = []
    skipped: list[dict[str, str]] = []
    for elem in targets:
        kind = _kind_of(elem, classify(elem))
        if etree.QName(elem.tag).localname != "path":
            if ids:
                skipped.append({"id": elem.get("id"), "reason": "not a <path>"})
            continue
        if kind == "satin":
            satins.append(elem)
            continue
        if kind not in ("fill", "run"):
            continue
        m = _invert(ctm_for(elem))
        local = [apply_matrix(m, x, y) for x, y in line]
        d = elem.get("d") or ""
        try:
            pieces = (knife_fill if kind == "fill" else knife_run)(d, local)
        except (ValueError, IndexError, ZeroDivisionError):
            skipped.append({"id": elem.get("id"), "reason": "unreadable path data"})
            continue
        if pieces:
            plans.append((elem, pieces))
    if satins:
        plans.extend(_knife_satins(proj, tree, satins, line))
    if not plans:
        return {"op": "knife", "cut": [], "pieces": {}, "skipped": skipped}

    patches: list[dict] = []
    taken: set[str] = set()
    result_pieces: dict[str, list[str]] = {}
    for elem, pieces in plans:
        src_id = elem.get("id")
        for cmd in vc.find_commands(tree, elem):
            r = vc.detach_command(tree, cmd["use_id"])
            patches.append(node_delete(parent_xpath=_xpath(r["parent_id"]),
                                       index=r["index"], before_xml=r["xml"]))
        parent = elem.getparent()
        _ensure_id(parent)
        index = list(parent).index(elem)
        patches.append(node_delete(parent_xpath=_xpath(parent.get("id")), index=index,
                                   before_xml=etree.tostring(elem).decode("utf-8")))
        parent.remove(elem)
        from cli_anything_inkstitch.svg.commands import INKSCAPE_LABEL
        label = elem.get(INKSCAPE_LABEL) or src_id
        new_ids = []
        for k, piece in enumerate(pieces):
            if isinstance(piece, str):
                node = _copy_node(elem)
                node.set("d", piece)
            else:
                node = piece                       # engine-made satin piece
            # one label scheme for every kind, numbered in stitch order
            # (cut_satin's own "label n" counts backwards)
            node.set(INKSCAPE_LABEL, f"{label} {k + 1}")
            node.set("id", _fresh_id(tree, taken))
            node.tail = elem.tail
            parent.insert(index + k, node)
            patches.append(node_insert(parent_xpath=_xpath(parent.get("id")),
                                       index=index + k,
                                       after_xml=etree.tostring(node).decode("utf-8")))
            new_ids.append(node.get("id"))
        result_pieces[src_id] = new_ids
    cut = list(result_pieces)
    push(proj.history, make_entry(
        command=f"artifact edit knife ({', '.join(cut)})",
        patch=multi_patch(patches)))
    return {"op": "knife", "cut": cut, "pieces": result_pieces, "skipped": skipped}


def _copy_node(elem):
    import copy
    node = copy.deepcopy(elem)
    node.tail = None
    return node


def _invert(m):
    from cli_anything_inkstitch.svg.geometry import invert_matrix
    inv = invert_matrix(m)
    if inv is None:
        raise UserError("knife: element has a degenerate transform")
    return inv


def _rails_bbox(d: str):
    """Bbox of a satin's two rails ON the curve (flattened), not of the
    bezier control polygon — control points overstate a curved rail's span
    and made the drift guard below fire on an exact cut."""
    from cli_anything_inkstitch.svg.path import flatten_path
    from cli_anything_inkstitch.svg.units import satin_parts
    pts = [q for sub in satin_parts(d)[0] for q in flatten_path(sub, 32)]
    if not pts:
        return None
    xs, ys = [q[0] for q in pts], [q[1] for q in pts]
    return (min(xs), min(ys), max(xs), max(ys))


def _knife_satins(proj: ProjectFile, tree, satins, line) -> list[tuple[Any, list]]:
    """Cut satin columns with the engine's own cut_satin extension.

    Engine contract (inkstitch/lib/extensions/cut_satin.py CutSatin):
    selected Stroke elements are cut lines — each subpath separately
    (``_select_elements``: ``as_multi_line_string().geoms``) — and a line
    cuts a satin where it intersects a rail in exactly one point
    (``_get_cut_points``: ``geom_type == "Point"``). The cut itself is
    ``SatinColumn.split(None, cut_points)`` (lib/elements/satin_column.py):
    rails are cut at the projected points, existing rungs go to the piece
    whose two rails they cross (``_assign_rungs_to_split_rails``) and rungs
    are added where a piece would lack them (``_add_rungs_if_necessary``).
    Pieces are inserted at the satin's index with the correction transform
    applied (``insert_satin``: ``apply_transform``), the satin and the cut
    lines are deleted.

    So the knife polyline is handed over with every segment as its own
    subpath (one rail crossing per segment, as the engine requires), in root
    coordinates on a root-level stroke. The engine runs on a scratch copy of
    the IN-MEMORY tree, so this op batches safely with others.

    The engine rebuilds rails from flattened coordinates, so pieces come
    back as polylines; their rails are refit as beziers the same way
    convert_element does (trace/satinize.py simplify_satin_d).
    """
    import tempfile
    from cli_anything_inkstitch.binary import require, run_extension
    from cli_anything_inkstitch.svg import commands as vc
    from cli_anything_inkstitch.svg.geometry import (
        apply_matrix,
        ctm_for,
        parse_transform,
        transform_d,
        transformed_bbox,
    )
    from cli_anything_inkstitch.svg.knife import knife_run
    from cli_anything_inkstitch.svg.units import check_scale_drift, satin_parts
    from cli_anything_inkstitch.trace.satinize import simplify_satin_d
    from cli_anything_inkstitch.engine_tools import _fit_tolerance

    # only satins whose rails the line actually crosses go to the engine
    crossed = []
    for s in satins:
        m = _invert(ctm_for(s))
        local = [apply_matrix(m, x, y) for x, y in line]
        if any(knife_run(rail, local) for rail in satin_parts(s.get("d") or "")[0]):
            crossed.append(s)
    if not crossed:
        return []

    binary = require(None, proj.session)
    root_copy = etree.fromstring(etree.tostring(tree.getroot()))
    work = etree.ElementTree(root_copy)
    for s in crossed:
        twin = find_by_id(work, s.get("id"))
        twin.set(_KNIFE_SRC, s.get("id"))
        # the satin's own satin_cut_point commands would ALSO cut it
        # (cut_satin reads satin.get_commands("satin_cut_point")); the knife
        # is the only cut the user asked for, and every attached command is
        # detached from the original anyway
        for cmd in vc.find_commands(work, twin):
            vc.detach_command(work, cmd["use_id"])
    cut_id = "knife_cut_line"
    cut = etree.SubElement(root_copy, f"{{{SVG_NS}}}path")
    cut.set("id", cut_id)
    cut.set("d", " ".join(f"M{a[0]:.6g},{a[1]:.6g} L{b[0]:.6g},{b[1]:.6g}"
                          for a, b in zip(line, line[1:])))
    cut.set("fill", "none")
    cut.set("stroke", "#000000")       # a Stroke element (classify by paint)
    with tempfile.TemporaryDirectory() as tmp:
        tmp_svg = str(Path(tmp) / "knife.svg")
        Path(tmp_svg).write_bytes(etree.tostring(work, xml_declaration=True,
                                                 encoding="utf-8"))
        stdout = run_extension(binary, "cut_satin", tmp_svg,
                               ids=[s.get("id") for s in crossed] + [cut_id],
                               capture_stdout=True)
    if not stdout:
        return []
    out_root = etree.fromstring(stdout)
    tol = _fit_tolerance(tree)
    plans = []
    for s in crossed:
        sid = s.get("id")
        pieces = [e for e in out_root.iter()
                  if isinstance(e.tag, str) and e.get(_KNIFE_SRC) == sid]
        if len(pieces) < 2:
            continue                   # engine found no usable cut point
        before = _rails_bbox(s.get("d") or "")
        boxes = []
        for p in pieces:
            del p.attrib[_KNIFE_SRC]
            p.tail = None
            # insert_satin applied the correction transform; anything left
            # would mean raw d is not effective geometry (CLAUDE.md rule 5)
            if p.get("transform"):
                p.set("d", transform_d(p.get("d"), parse_transform(p.get("transform"))))
                del p.attrib["transform"]
            new_d, nb, na = simplify_satin_d(p.get("d"), tolerance=tol)
            if na < nb:
                p.set("d", new_d)
            bb = _rails_bbox(p.get("d"))
            if bb:
                boxes.append(bb)
        if s.get("transform") and before:
            # (bbox of a transformed box: the guard only checks spans)
            # pieces are baked into the parent's space; compare like for like
            before = transformed_bbox(before, parse_transform(s.get("transform")))
        if boxes:
            after = (min(b[0] for b in boxes), min(b[1] for b in boxes),
                     max(b[2] for b in boxes), max(b[3] for b in boxes))
            check_scale_drift("cut_satin", before, after, tolerance=0.05)
        plans.append((s, pieces))
    return plans


def _add_element(proj: ProjectFile, tree, op: dict[str, Any]) -> dict[str, Any]:
    """Create a new <path> from drawn geometry (editor pen tool).

    kind picks the paint so the engine classifies it as intended
    (svg/elements.py classify): "fill" → filled path (auto_fill),
    "run" → stroked path (running_stitch; also usable as rung guides for
    the engine's fill_to_satin). Appended after the last design element so
    it stitches last and inherits the same parent/layer context.
    """
    d = str(op.get("d") or "").strip()
    if not d or not d.upper().startswith("M"):
        raise UserError("add_element: 'd' must be SVG path data starting at M")
    kind = str(op.get("kind") or "run")
    if kind not in ("fill", "run"):
        raise UserError("add_element: 'kind' must be fill or run")
    color = str(op.get("color") or "#000000")
    import secrets
    new_id = "elem_" + secrets.token_hex(3)
    elem = etree.SubElement(tree.getroot(), f"{{{SVG_NS}}}path")
    elem.set("id", new_id)
    elem.set("d", d)
    if kind == "fill":
        elem.set("fill", color)
        elem.set("stroke", "none")
    else:
        elem.set("fill", "none")
        elem.set("stroke", color)
        elem.set("stroke-width", "1")
    # place after the last design element (element order IS stitch order)
    last = None
    for e in tree.getroot().iter():
        if (isinstance(e.tag, str) and e is not elem and e.get("id")
                and etree.QName(e.tag).localname in
                ("path", "rect", "circle", "ellipse", "line", "polygon", "polyline")
                and not _is_command_use(e) and not _is_command_plumbing(e)):
            last = e
    parent = tree.getroot()
    if last is not None:
        # re-home next to the last design element — which may live inside a
        # group (engine tools wrap their output in <g>s), so detach from
        # OUR parent (the root), not the destination's
        parent = last.getparent()
        elem.getparent().remove(elem)
        parent.insert(list(parent).index(last) + 1, elem)
    _ensure_id(parent)
    push(proj.history, make_entry(
        command=f"artifact edit add_element --kind {kind} ({new_id})",
        patch=node_insert(parent_xpath=_xpath(parent.get("id")),
                          index=list(parent).index(elem),
                          after_xml=etree.tostring(elem).decode("utf-8"))))
    return {"op": "add_element", "id": new_id, "kind": kind}


# (from_kind, to_kind) → (engine extension, args). Each extension rewrites
# the whole document on stdout; verified against
# ./inkstitch/lib/extensions/<name>.py (same tools `tools convert-*` wrap).
_ENGINE_CONVERSIONS = {
    ("run", "satin"): ("stroke_to_satin", {}),
    ("satin", "run"): ("satin_to_stroke", {"keep_satin": "false"}),
    ("fill", "run"): ("fill_to_stroke", {}),
}


def _convert_element(proj: ProjectFile, tree, op: dict[str, Any]) -> dict[str, Any]:
    elem = find_by_id(tree, op["id"])
    if elem is None:
        raise UserError(f"no element with id={op['id']!r}")
    kind = _kind_of(elem, classify(elem))
    to = str(op.get("to") or "")
    if to not in ("satin", "fill", "run"):
        raise UserError("convert_element: 'to' must be one of satin, fill, run")
    if to == kind:
        raise UserError(f"element {op['id']} is already a {kind}")
    if kind == "fill" and to == "satin":
        # the engine's fill_to_satin demands user-drawn rung guide lines
        # crossing the shape (lib/extensions/fill_to_satin.py errors without
        # them) — not a one-click conversion
        raise UserError(
            "fill → satin needs rung guide lines crossing the shape; "
            "ask the agent to add rungs and run the engine's fill_to_satin, "
            "or convert to a running stitch first")
    if (kind, to) in _ENGINE_CONVERSIONS:
        return _convert_via_engine(proj, tree, elem, op["id"], kind, to)
    if kind == "satin" and to == "fill":
        return _satin_to_fill(proj, tree, elem, op["id"])
    if kind == "run" and to == "fill":
        return _stroke_to_fill(proj, tree, elem, op["id"])
    raise UserError(f"conversion {kind} → {to} is not supported")


def _convert_via_engine(proj: ProjectFile, tree, elem, svg_id: str,
                        kind: str, to: str) -> dict[str, Any]:
    from cli_anything_inkstitch.binary import require, run_extension
    ext, args = _ENGINE_CONVERSIONS[(kind, to)]
    binary = require(None, proj.session)
    # the binary reads the file on disk — apply_edits guarantees this op is
    # alone in its batch, so disk still matches the in-memory tree here
    before_xml = etree.tostring(tree.getroot()).decode("utf-8")
    stdout = run_extension(binary, ext, proj.svg_path, args=args,
                           ids=[svg_id], capture_stdout=True)
    if not stdout:
        raise UserError(
            f"{ext}: engine made no changes — the element may not meet the "
            "tool's geometry requirements")
    # the same pipeline as `tools ...` (engine_tools.rewrite_from_engine):
    # bake, scale guard, satin ids/paints, rail and stroke refit
    from cli_anything_inkstitch.engine_tools import rewrite_from_engine
    new_tree, _post, _baked = rewrite_from_engine(ext, tree, stdout, before_xml=before_xml)
    new_root = new_tree.getroot()
    tree._setroot(new_root)
    push(proj.history, make_entry(
        command=f"artifact edit convert_element --id {svg_id} --to {to} ({ext})",
        patch=document_replace(before_xml,
                               etree.tostring(new_root).decode("utf-8"))))
    return {"op": "convert_element", "id": svg_id, "to": to, "via": ext}


def _set_paint(elem, fill: str, stroke: str) -> None:
    """Set fill/stroke winning over any inline style (style beats
    presentation attrs in the SVG cascade, so stale declarations must go)."""
    style = elem.get("style")
    if style:
        decls = [s.strip() for s in style.split(";")
                 if s.strip() and not s.strip().startswith(("fill:", "stroke:"))]
        if decls:
            elem.set("style", "; ".join(decls))
        else:
            del elem.attrib["style"]
    elem.set("fill", fill)
    elem.set("stroke", stroke)


def _satin_only_params() -> set[str]:
    """Param names read only by SatinColumn (mined from the schema) —
    cleared on conversion away from satin so no-longer-read attrs don't
    clutter the params panel. Falls back to just satin_column."""
    try:
        from cli_anything_inkstitch.schema.cache import load_schema
        st = load_schema()["stitch_types"]
        satin = set(st.get("satin_column", {}).get("params", {}))
        others: set[str] = set()
        for name, spec in st.items():
            if name in ("satin_column", "satin_zigzag"):
                continue
            others |= set(spec.get("params", {}))
        return (satin - others) | {"satin_column"}
    except Exception:  # noqa: BLE001 — schema problems must never block edits
        return {"satin_column"}


def _satin_to_fill(proj: ProjectFile, tree, elem, svg_id: str) -> dict[str, Any]:
    """Satin column → fill: the stitched band outline becomes the fill shape.

    Geometry only — the band ring is railA + reversed railB, the same
    outline the editor draws for satins. The result is an ordinary filled
    path; the engine classifies any element with a fill color as FillStitch
    (lib/elements/fill_stitch.py) — no invented attrs involved.

    The rails' own segments are reused — rail A forward, rail B reversed
    (exact: a cubic reverses by swapping its controls) — so the user's
    curves and node count survive instead of becoming a 12-points-per-curve
    polyline. Two CLOSED rails (a ring satin) become outer ring + hole:
    FillStitch.original_shape (lib/elements/fill_stitch.py) takes the
    largest subpath as the shape and subtracts the rest.
    """
    from cli_anything_inkstitch.svg.curvefit import (
        parse_segments,
        reverse_segments,
        segments_to_d,
    )
    from cli_anything_inkstitch.svg.units import satin_parts
    rails, _rungs = satin_parts(elem.get("d") or "")
    if len(rails) < 2:
        raise UserError("satin → fill needs two rails on the element")
    try:
        a0, a_segs, a_closed = parse_segments(rails[0])
        b0, b_segs, b_closed = parse_segments(rails[1])
    except (ValueError, IndexError):
        raise UserError("satin → fill: could not read rail geometry")
    if not a_segs or not b_segs:
        raise UserError("satin → fill: could not read rail geometry")
    before_xml = etree.tostring(elem).decode("utf-8")
    color = element_summary(elem)["stroke"] or "#000000"
    if a_closed and b_closed:
        d = (segments_to_d(a0, a_segs, closed=True) + " "
             + segments_to_d(b0, b_segs, closed=True))
    else:
        # rails may be drawn in opposite directions (the engine reverses
        # them as needed, satin_column.py _get_rails_to_reverse): walk B
        # back from whichever of its ends is nearer A's end, or the band
        # outline crosses itself into a bow-tie
        import math as _m
        a_end, b_end = a_segs[-1][-1], b_segs[-1][-1]
        if _m.dist(a_end, b_end) <= _m.dist(a_end, b0):
            b_from, b_walk = reverse_segments(b0, b_segs)
        else:
            b_from, b_walk = b0, b_segs
        d = segments_to_d(a0, a_segs + [("L", b_from)] + b_walk, closed=True)
    elem.set("d", d)
    _set_paint(elem, fill=color, stroke="none")
    for local in _satin_only_params():
        key = qname(local)
        if key in elem.attrib:
            del elem.attrib[key]
    push(proj.history, make_entry(
        command=f"artifact edit convert_element --id {svg_id} --to fill",
        patch=subtree_replace(_xpath(svg_id), before_xml,
                              etree.tostring(elem).decode("utf-8"))))
    return {"op": "convert_element", "id": svg_id, "to": "fill", "via": "band"}


def _stroke_to_fill(proj: ProjectFile, tree, elem, svg_id: str) -> dict[str, Any]:
    """Stroke → fill: keep the path, paint it filled. FillStitch polygonizes
    the path shape (shapely closes open rings), so no geometry change is
    needed."""
    before_xml = etree.tostring(elem).decode("utf-8")
    color = element_summary(elem)["stroke"] or "#000000"
    _set_paint(elem, fill=color, stroke="none")
    push(proj.history, make_entry(
        command=f"artifact edit convert_element --id {svg_id} --to fill",
        patch=subtree_replace(_xpath(svg_id), before_xml,
                              etree.tostring(elem).decode("utf-8"))))
    return {"op": "convert_element", "id": svg_id, "to": "fill", "via": "paint"}


def _ensure_id(elem) -> None:
    if not elem.get("id"):
        import secrets
        elem.set("id", f"g_{secrets.token_hex(3)}")


def apply_edits(project_file: str, ops: list[dict[str, Any]]) -> dict[str, Any]:
    """Apply edit ops in order under one lock/load/save cycle.

    A batch is one user action (a group move, an align, a nudge burst), so
    its entries are folded into ONE history entry (`multi_patch`, which
    undoes its parts in reverse order): one Cmd+Z undoes the whole action.
    Before, an align of three satins with start/end markers took nine undo
    steps. Entries are only folded when all of them are plain SVG patches;
    anything else keeps its own entries. All-or-nothing: an invalid op
    aborts the batch before anything is written to disk.
    """
    if not ops:
        return {"applied": 0}
    if len(ops) > 1 and any(o.get("op") == "convert_element" for o in ops):
        # engine-backed conversions run the binary against the on-disk file
        # and swap in its whole-document output — batching them with other
        # ops would silently drop the earlier in-memory edits
        raise UserError("convert_element must be the only op in its batch")
    results = []
    with _open_locked(project_file, mutate=True) as (proj, tree):
        before_ids = {e.get("id") for e in proj.history.get("entries", [])}
        for op in ops:
            results.append(_apply_one(proj, tree, op))
        _fold_batch_history(proj.history, before_ids)
    proj_after = ProjectFile.load(project_file)
    return {"applied": len(results), "results": results,
            "svg_sha256": proj_after.svg_sha256}


def _fold_batch_history(history: dict, before_ids: set) -> None:
    """Replace the entries a batch just pushed with one multi-patch entry."""
    from cli_anything_inkstitch.history import join_patches
    entries = history.get("entries", [])
    new = [e for e in entries if e.get("id") not in before_ids]
    if len(new) < 2 or entries[-len(new):] != new:
        return                                  # nothing to fold / not contiguous
    if any(e.get("scope", "svg") != "svg"
           or e["patch"].get("type") in ("oversize", "metadata_diff") for e in new):
        return
    commands = [e["command"] for e in new]
    label = commands[0] if len(set(commands)) == 1 else \
        f"{commands[0]} (+{len(commands) - 1} more)"
    merged = make_entry(command=label,
                        patch=join_patches([e["patch"] for e in new]))
    history["entries"] = entries[:-len(new)]
    history["cursor"] = len(history["entries"]) - 1
    push(history, merged)


def apply_history_step(project_file: str, *, redo: bool = False) -> dict[str, Any]:
    """Step the project history one entry back (or forward with redo=True).

    Same machinery as `session undo`/`session redo` (history.step), so
    browser Cmd+Z and CLI undo interleave on one history, metadata entries
    (set-palette, set-collapse-len, ...) included: they used to be refused.
    """
    from cli_anything_inkstitch.history import peek_redo, peek_undo, step
    with _open_locked(project_file, mutate=True) as (proj, tree):
        entry = (peek_redo if redo else peek_undo)(proj.history)
        if entry is None:
            return {"applied": None, "cursor": proj.history.get("cursor", -1)}
        step(tree, proj.patch_of(entry), reverse=not redo, session=proj.session)
        proj.history["cursor"] += 1 if redo else -1
        return {"applied": entry["id"], "command": entry["command"],
                "cursor": proj.history["cursor"]}
