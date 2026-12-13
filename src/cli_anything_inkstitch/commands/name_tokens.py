"""`document apply-name-tokens` (P9-2k): stitch settings from layer and
object names. Token table, translations and engine readers:
embroidery/name_tokens.py. Registered on the `document` group from cli.py.
"""

from __future__ import annotations

import click
from lxml import etree

from cli_anything_inkstitch.commands._helpers import open_project
from cli_anything_inkstitch.errors import UserError
from cli_anything_inkstitch.output import emit


def _set_style(elem, prop: str, value: str) -> None:
    from cli_anything_inkstitch.svg.units import _set_style as set_style
    set_style(elem, prop, value)


def _stroke_width_uu(elem, root, width_mm: float) -> float:
    """User units of stroke-width that the engine reads as `width_mm`:
    stroke_width = stroke-width x stroke_scale, stroke_scale from the node's
    full transform incl. the viewBox (lib/elements/element.py stroke_width,
    stroke_scale; lib/svg/path.py get_node_transform)."""
    from cli_anything_inkstitch.svg.geometry import ctm_for
    from cli_anything_inkstitch.svg.units import _engine_stroke_scale, mm_per_user_unit
    return width_mm / (mm_per_user_unit(root) * _engine_stroke_scale(ctm_for(elem)))


def _apply(tree, found, schema) -> tuple[list[dict], list[dict]]:
    """Write every element's tokens. Returns (applied, errors); the caller
    discards the tree when there are errors."""
    from cli_anything_inkstitch.commands.params import (
        _apply_params_to_element,
        _defining,
    )
    from cli_anything_inkstitch.embroidery import name_tokens as N
    from cli_anything_inkstitch.schema.validate import validate_param
    from cli_anything_inkstitch.svg.attrs import del_inkstitch, qname
    from cli_anything_inkstitch.svg.commands import (
        _elem_center,
        attach_command,
        find_commands,
    )
    from cli_anything_inkstitch.svg.elements import classify, has_fill, has_stroke

    root = tree.getroot()
    applied, errors = [], []
    for elem, tok in found:
        eid = elem.get("id")
        row = {"id": eid, "name": N.element_name(elem)}
        try:
            if tok["skip"]:
                if not any(c["command"] == "ignore_object" for c in find_commands(tree, elem)):
                    x, y = _elem_center(elem)
                    attach_command(tree, elem, "ignore_object", x, y)
                row["skip"] = True
                applied.append(row)
                continue
            changed: dict[str, str | None] = {}
            for side, stype, raw, explicit in N._sides(elem, tok, classify, has_fill, has_stroke):
                params, style = N.to_params(stype, raw)
                st_schema = schema["stitch_types"].get(stype)
                if st_schema is None:
                    raise N.TokenError(f"no stitch type {stype!r} in the engine schema")
                removed = [k for k, v in params.items()
                           if k == "max_stitch_length_mm" and stype == "satin_column"
                           and v.strip() in ("0", "0.0", "0.")]
                params = {k: v for k, v in params.items() if k not in removed}
                try:
                    if side == "main":
                        _before, after = _apply_params_to_element(
                            elem, stype if explicit else None, params, schema, force=False)
                        changed.update({k.split("}")[-1]: v for k, v in after.items()})
                    else:
                        # the stroke of a filled object: its own definer, no
                        # stripping of the fill's (nodes.py node_to_elements
                        # makes a FillStitch AND a Stroke/SatinColumn of one node)
                        normalized = {k: validate_param(st_schema, k, v)
                                      for k, v in params.items()}
                        da = _defining(stype, schema)
                        if da:
                            elem.set(qname(da[0]), da[1])
                            changed[da[0]] = da[1]
                        for k, v in normalized.items():
                            elem.set(qname(k), v)
                            changed[k] = v
                except UserError as e:
                    raise N.TokenError(str(e)) from e
                for k in removed:
                    if del_inkstitch(elem, k):
                        changed[k] = None
                if "color" in style:
                    prop = "stroke" if (side == "stroke" or stype in N.STROKE_TYPES.values()) \
                        else "fill"
                    _set_style(elem, prop, style["color"])
                    changed[f"style:{prop}"] = style["color"]
                if "width_mm" in style:
                    uu = _stroke_width_uu(elem, root, float(style["width_mm"]))
                    _set_style(elem, "stroke-width", f"{uu:.4g}")
                    changed["style:stroke-width"] = f"{uu:.4g}"
                row.setdefault("stitch_types", []).append(stype)
            row["stitch_type"] = classify(elem)
            row["changed"] = changed
            if tok["words"]:
                row["name_words"] = tok["words"]
            applied.append(row)
        except N.TokenError as e:
            errors.append({**row, "error": str(e)})
    return applied, errors


@click.command("apply-name-tokens")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--dry-run", is_flag=True, help="Report what would be set; change nothing.")
@click.pass_context
def apply_name_tokens(ctx, project_path, dry_run):
    """Set stitch types and params from layer/object names (Illustrator handoff).

    Names like `logo fill a=45 s=0.35`, `title satin`, `outline stroke.satin
    stroke.w=1.5` (from inkscape:label, else the id; Illustrator's `_x3D_`
    escapes decoded). A group's tokens apply to everything inside it. Every
    token becomes an engine param checked against the schema; an unknown or
    inapplicable token is refused and NOTHING is written. One undo step.
    """
    from cli_anything_inkstitch.binary import installed_version
    from cli_anything_inkstitch.embroidery import name_tokens as N
    from cli_anything_inkstitch.history import document_replace, make_entry, push
    from cli_anything_inkstitch.schema.cache import load_schema

    schema = load_schema(prefer_version=installed_version(
        ctx.obj.get("binary_override") if ctx.obj else None))
    with open_project(ctx, project_path, mutate=not dry_run) as (proj, tree):
        if tree is None:
            raise UserError("project has no SVG attached")
        before_xml = etree.tostring(tree.getroot()).decode("utf-8")
        found, errors = N.collect(tree.getroot())
        applied, apply_errors = _apply(tree, found, schema)
        errors += apply_errors
        if errors:
            raise UserError("refused, nothing written: " + "; ".join(
                f"{e.get('id')} ({e.get('name')}): {e['error']}" for e in errors))
        payload = {"applied": applied, "count": len(applied), "dry_run": dry_run}
        if not dry_run and applied:
            push(proj.history, make_entry(
                command=f"document apply-name-tokens ({len(applied)} elements)",
                patch=document_replace(before_xml,
                                       etree.tostring(tree.getroot()).decode("utf-8"))))
        emit(ctx, payload)
