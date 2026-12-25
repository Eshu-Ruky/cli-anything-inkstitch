"""Write a stitch type and params onto one element, validated against the
mined schema. Pure logic, no Click: moved down from commands/params.py
(M-4 B2), which re-exports the names; tools, lettering, styles and the
editor all write params through here."""
from __future__ import annotations

from cli_anything_inkstitch.errors import UserError
from cli_anything_inkstitch.schema.probe import fill_method_aliases
from cli_anything_inkstitch.schema.validate import validate_geometry, validate_param
from cli_anything_inkstitch.svg.attrs import del_inkstitch, get_inkstitch, qname
from cli_anything_inkstitch.svg.elements import _beaned, classify


def _defining(stitch_type: str, schema: dict) -> tuple[str, str] | None:
    st = schema["stitch_types"].get(stitch_type)
    if not st:
        return None
    da = st.get("defining_attribute")
    if not da:
        return None
    return da["name"], da["value"]


def _strip_competing_definers(elem, target: str, schema: dict) -> dict[str, str | None]:
    """Remove other stitch types' defining attributes so element classifies as `target`.

    Returns the before-map (qname -> old value) for history.
    """
    keep = _defining(target, schema)
    keep_name = keep[0] if keep else None
    before: dict[str, str | None] = {}
    for st_name, st in schema["stitch_types"].items():
        da = st.get("defining_attribute")
        if not da:
            continue
        if da["name"] == keep_name:
            continue
        # only strip if value matches (don't accidentally remove a shared key)
        existing = get_inkstitch(elem, da["name"])
        if existing == da["value"]:
            before[qname(da["name"])] = existing
            del_inkstitch(elem, da["name"])
    # Pre-v4 definers this CLI used to write. The engine reads neither on a
    # current document, but lib/update.py converts them on an older one
    # (_update_to_four: auto_fill False -> fill_method legacy_fill, overriding
    # any fill_method; _update_to_one/_update_to_two: manual_stitch True ->
    # stroke_method manual_stitch), and classify() still honours them — so a
    # left-over one would pin the element to its old type.
    for name, value in (("auto_fill", "False"), ("manual_stitch", "True"),
                        # P1-37: a stroke_method no engine version knows
                        ("stroke_method", "bean_stitch")):
        if name == keep_name:
            continue
        existing = get_inkstitch(elem, name)
        if existing is not None and existing.strip().lower() == value.lower():
            before.setdefault(qname(name), existing)
            del_inkstitch(elem, name)
    return before


def _apply_params_to_element(elem, stitch_type, extra, schema, force):
    """Apply --stitch-type/params to one element; returns (before, after).

    Raises UserError on validation failure without mutating the element
    beyond what already validated (defining-attr and each param write happen
    only after their own validation).
    """
    effective = stitch_type or classify(elem)
    if effective not in schema["stitch_types"] and effective in fill_method_aliases():
        effective = "auto_fill"    # fill_method="tatami_fill" written out: same fill, 3.3.0's name
    st_schema = schema["stitch_types"].get(effective)
    if not st_schema:
        raise UserError(f"unknown stitch type: {effective}")

    if stitch_type and not force:
        issues = validate_geometry(stitch_type, schema, elem)
        if issues:
            raise UserError("; ".join(issues) + " (use --force to override)")

    # validate every param BEFORE writing anything, so a failing element is
    # left untouched (matters in bulk mode where we continue past failures)
    normalized_params = {
        raw_name.replace("-", "_"):
            validate_param(st_schema, raw_name.replace("-", "_"), raw_value)
        for raw_name, raw_value in extra.items()
    }

    before: dict[str, str | None] = {}
    after: dict[str, str | None] = {}

    if stitch_type:
        before.update(_strip_competing_definers(elem, stitch_type, schema))
        da = _defining(stitch_type, schema)
        if da:
            key = qname(da[0])
            old = elem.get(key)
            # a bean stroke already beaned keeps its own repeats ("2", "1 2")
            keep = da[0] == "bean_stitch_repeats" and _beaned(elem)
            if old != da[1] and not keep:
                before.setdefault(key, old)
                after[key] = da[1]
                elem.set(key, da[1])

    for attr_local, normalized in normalized_params.items():
        key = qname(attr_local)
        old = elem.get(key)
        if old != normalized:
            before.setdefault(key, old)
            after[key] = normalized
            elem.set(key, normalized)

    return before, after
