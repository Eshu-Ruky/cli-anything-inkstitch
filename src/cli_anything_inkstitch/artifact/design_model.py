"""Design model — the shared state the artifact loop edits.

Read side: project SVG → editor JSON (objects with stable element ids, kind
classification, satin rail/rung decomposition, fill start/end handles).

Write side: edit ops → SVG mutations routed through the same primitives the
CLI commands use (project lock, SHA-256 coherence, history patches), so undo
and external-edit detection keep working and the binary's per-element stitch
plan cache keys stay stable.

No Click in this module (repo convention: pure logic outside commands/).
"""

from __future__ import annotations

import os
import re
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from lxml import etree

from cli_anything_inkstitch.errors import UserError
from cli_anything_inkstitch.svg.attrs import (
    iter_inkstitch_attrs,
)
from cli_anything_inkstitch.svg.elements import element_summary

# stitch_plan_preview args mirroring `preview generate` defaults
# render-jumps=false is load-bearing: the engine's renderer
# (lib/svg/rendering.py color_block_to_point_lists) SPLICES jumps into the
# same polyline as stitches when rendering them, making travel visually
# indistinguishable from stitching. With false, paths split at every jump —
# so the gaps BETWEEN consecutive paths are exactly the jump/trim moves,
# which extract_stitch_blocks surfaces explicitly.
_PREVIEW_ARGS = {
    "render-mode": "simple",
    "needle-points": "false",
    "visual-commands": "false",
    "render-jumps": "false",
    "insensitive": "false",
}


@contextmanager
def _open_locked(project_file: str, *, mutate: bool = False):
    """The editor's project open: project.open_project with an SVG required."""
    from cli_anything_inkstitch.project import open_project
    hint = "re-open with `document open --force` to resync"
    # two calls so mcp_effects sees the write behind `if mutate:`
    if mutate:
        with open_project(project_file, mutate=True, require_svg=True,
                          resync_hint=hint) as pt:
            yield pt
    else:
        with open_project(project_file, require_svg=True, resync_hint=hint) as pt:
            yield pt


# -- read side ----------------------------------------------------------------

def split_subpaths(d: str) -> list[str]:
    """Split a path's `d` into subpath strings, each correct on its own
    (svg/path.py: a later relative ``m`` is re-anchored)."""
    from cli_anything_inkstitch.svg.path import split_subpaths as _split
    return _split(d)


from cli_anything_inkstitch.svg.elements import (  # noqa: E402,F401  moved down (M-4 B2)
    SHAPE_TAGS as _SHAPE_TAGS,
    command_uses as _command_uses,
    design_elements as _design_elements,
    engine_kind as _kind_of,
    is_command_plumbing as _is_command_plumbing,
    is_command_use as _is_command_use,
)


def _param_meta_for(stitch_type: str, param_names) -> dict[str, dict]:
    """Typed control metadata for the editor inspector, from the param schema.

    Only covers the params actually present on the element. Params the schema
    doesn't know (or a missing schema entirely) simply get no meta — the
    editor falls back to a free-text input, same as before.
    """
    try:
        from cli_anything_inkstitch.schema.cache import load_schema
        stitch_types = load_schema()["stitch_types"]
        params = stitch_types.get(stitch_type, {}).get("params", {})
    except Exception:  # noqa: BLE001 — schema cache problems must never break /design
        return {}

    def lookup(name: str):
        spec = params.get(name)
        if isinstance(spec, dict):
            return spec
        # Param not in this stitch type's schema (e.g. leftovers from a
        # previous fill method) — param definitions are shared across
        # inkstitch element types, so any type's spec is authoritative.
        for other in stitch_types.values():
            spec = (other.get("params") or {}).get(name)
            if isinstance(spec, dict):
                return spec
        return None

    meta: dict[str, dict] = {}
    for name in param_names:
        spec = lookup(name)
        if not isinstance(spec, dict):
            continue
        meta[name] = _meta_from_spec(spec)
    return meta


def _meta_from_spec(spec: dict) -> dict[str, Any]:
    m: dict[str, Any] = {"type": spec.get("type", "string")}
    for k in ("min", "max", "engine_min", "engine_max", "default", "tooltip", "gui_text", "value_kind",
              "sort_index", "group"):
        if spec.get(k) is not None:
            m[k] = spec[k]
    # honor the engine's read contract when it disagrees with the GUI type:
    # multi-value/list params must stay free-text (a number input would
    # reject "10 20"); int-declared-float-read params widen to float
    kind = m.get("value_kind")
    if kind in ("multi_float", "multi_int", "json"):
        m["type"] = "string"
    elif kind == "string" and m["type"] in ("float", "int"):
        m["type"] = "string"
    elif kind == "float" and m["type"] == "int":
        m["type"] = "float"
    options = spec.get("options") or spec.get("enum")
    if options:
        if m["type"] == "dropdown":
            # Ink/Stitch reads every dropdown param via get_int_param():
            # the stored value is the option's INDEX, the label is GUI-only
            m["options"] = [{"value": str(i), "label": str(o)}
                            for i, o in enumerate(options)]
        elif m["type"] == "combo":
            # combo params store the ParamOption id string verbatim —
            # engine reads plain get_param() (fill_stitch.py fill_method,
            # stroke.py stroke_method); option_labels are GUI-only
            labels = spec.get("option_labels") or options
            m["options"] = [{"value": str(o), "label": str(lb)}
                            for o, lb in zip(options, labels)]
        elif m["type"] in ("string", "str"):
            m["options"] = [{"value": str(o), "label": str(o)} for o in options]
    # normalize default to the STORED-value form the control commits
    # (the extractor renders dropdown defaults as labels for readability;
    # the editor select's option values are indexes/ids)
    if m.get("options") and m.get("default") is not None:
        d = str(m["default"])
        vals = [opt["value"] for opt in m["options"]]
        if d not in vals:
            labs = [opt["label"] for opt in m["options"]]
            if d in labs:
                m["default"] = vals[labs.index(d)]
        else:
            m["default"] = d
    return m


# The stitch-method selectors: the discriminator params the schema filters
# per-method params by. The editor promotes these inline even when unset.
_PRIMARY_PARAMS = frozenset({"fill_method", "stroke_method"})


def _available_params(stitch_type: str, set_names) -> dict[str, dict]:
    """Schema params applicable to this stitch type but NOT set on the element.

    Lets the editor offer every parameter the engine would read for the
    current stitch method (with schema defaults) instead of requiring the
    user to know inkstitch attr names. Changing fill_method/stroke_method
    reclassifies the element (svg/elements.py classify returns the method
    value as the stitch_type), so the applicable set follows automatically
    on the next design read.
    """
    try:
        from cli_anything_inkstitch.schema.cache import load_schema
        params = load_schema()["stitch_types"].get(stitch_type, {}).get("params", {})
    except Exception:  # noqa: BLE001 — schema cache problems must never break /design
        return {}
    out: dict[str, dict] = {}
    for name, spec in params.items():
        if name in set_names or not isinstance(spec, dict):
            continue
        m = _meta_from_spec(spec)
        if name in _PRIMARY_PARAMS:
            m["primary"] = True
        out[name] = m
    return out


def read_design(project_file: str) -> dict[str, Any]:
    """The design as editor JSON. Read-only (no lock held after return)."""
    with _open_locked(project_file) as (proj, tree):
        root = tree.getroot()
        objects: list[dict[str, Any]] = []
        for elem in root.iter():
            if not isinstance(elem.tag, str):
                continue
            local = etree.QName(elem.tag).localname
            if local not in ("path", "rect", "circle", "ellipse", "line", "polygon", "polyline"):
                continue
            if _is_command_use(elem) or _is_command_plumbing(elem) or not elem.get("id"):
                continue
            summary = element_summary(elem)
            stitch_type = summary["stitch_type"]
            kind = _kind_of(elem, stitch_type)
            from cli_anything_inkstitch.svg.commands import INKSCAPE_LABEL
            obj: dict[str, Any] = {
                "id": elem.get("id"),
                "label": elem.get(INKSCAPE_LABEL),
                "transform": elem.get("transform"),
                "kind": kind,
                "stitch_type": stitch_type,
                "tag": local,
                "d": elem.get("d"),
                "fill": summary["fill"],
                "stroke": summary["stroke"],
                "params": dict(iter_inkstitch_attrs(elem)),
                "commands": _command_uses(tree, elem),
            }
            obj["param_meta"] = _param_meta_for(stitch_type, obj["params"])
            obj["available_params"] = _available_params(stitch_type, obj["params"])
            if kind == "satin" and elem.get("d"):
                subpaths = split_subpaths(elem.get("d"))
                obj["rails"] = subpaths[:2]
                obj["rungs"] = subpaths[2:]
            if kind in ("fill", "satin"):
                # SatinColumn reads the same commands as fills — engine
                # satin_column.py start_point()/end_point() call
                # _get_command_point('starting_point'/'ending_point'), and
                # the command wins over nearest-point routing when present.
                # Engine names first; legacy invented names still display so
                # old designs show their (inert) markers until migrated.
                for cmd in obj["commands"]:
                    name = cmd["command"]
                    entry = {"x": cmd["x"], "y": cmd["y"], "use_id": cmd["use_id"],
                             **({"legacy": True} if cmd.get("legacy") else {})}
                    if name in ("starting_point", "fill_start"):
                        obj["start"] = entry
                    elif name in ("ending_point", "fill_end"):
                        obj["end"] = entry
            objects.append(obj)
        return {
            "origin": _origin_command_point(root),
            "svg_path": proj.svg_path,
            "width": root.get("width"),
            "height": root.get("height"),
            "viewBox": root.get("viewBox"),
            "preserveAspectRatio": root.get("preserveAspectRatio"),
            "objects": objects,
            # design-intent context (document set-context) + machine settings —
            # the constraints that drove digitizing decisions belong in front
            # of whoever is correcting the design
            "context": proj.session.get("context") or {},
            "reference": proj.session.get("reference") or None,
            "session": {k: proj.session.get(k)
                        for k in ("hoop", "thread_palette", "machine_target")
                        if proj.session.get(k)},
            # installed binary vs the source the schema was mined from — a
            # NEWER schema offers options an older binary silently ignores
            # (the gate's ignored_fill_method check measures actual cases)
            "engine": _engine_versions(),
        }


def _origin_command_point(root) -> list[float] | None:
    """The export origin the engine will use, if the design pins one.

    Engine reader: lib/output.py get_origin — a global "origin" command
    wins, else the centre of the stitch plan's bounding box. Global commands
    are standalone <use xlink:href="#inkstitch_origin"> symbols
    (lib/commands.py _standalone_commands / global_command, which errors on
    more than one); the point is the use's x/y through its transforms
    (StandaloneCommand.point). Returned in root user units, like every other
    editor coordinate; None when absent or ambiguous.
    """
    from cli_anything_inkstitch.svg.geometry import apply_matrix, ctm_for
    xlink = "{http://www.w3.org/1999/xlink}href"
    uses = [u for u in root.iter("{http://www.w3.org/2000/svg}use")
            if (u.get(xlink) or u.get("href") or "") == "#inkstitch_origin"]
    if len(uses) != 1:
        return None
    u = uses[0]
    x, y = apply_matrix(ctm_for(u), float(u.get("x", 0)), float(u.get("y", 0)))
    return [round(x, 4), round(y, 4)]


def _engine_versions() -> dict[str, Any]:
    out: dict[str, Any] = {}
    try:
        from cli_anything_inkstitch.binary import detect_binary_version, discover
        out["binary"] = detect_binary_version(discover())
    except Exception:  # noqa: BLE001
        out["binary"] = None
    try:
        from cli_anything_inkstitch.schema.cache import load_schema
        out["schema"] = load_schema().get("inkstitch_version")
    except Exception:  # noqa: BLE001
        out["schema"] = None
    try:
        # measured per-binary verdicts (schema/probe.py) — populated in the
        # background by the artifact server; absent until the probe has run
        from cli_anything_inkstitch.schema.probe import get_cached
        probe = get_cached()
        if probe is not None:
            out["ignored_fill_methods"] = probe.get("no_effect", [])
    except Exception:  # noqa: BLE001
        pass
    return out


def history_entries(project_file: str, limit: int = 50) -> dict[str, Any]:
    """Project history for the editor's History panel (read-only)."""
    from cli_anything_inkstitch.history import can_redo, can_undo
    with _open_locked(project_file) as (proj, _tree):
        entries = proj.history.get("entries", [])
        cursor = proj.history.get("cursor", -1)
        recent = entries[-limit:] if limit > 0 else entries
        offset = len(entries) - len(recent)
        return {
            "entries": [{
                "index": offset + i,
                "id": e["id"],
                "command": e["command"],
                "ts": e["ts"],
                "current": (offset + i) == cursor,
            } for i, e in enumerate(recent)],
            "cursor": cursor,
            "total": len(entries),
            "can_undo": can_undo(proj.history),
            "can_redo": can_redo(proj.history),
        }


# -- write side ---------------------------------------------------------------


# -- knife ---------------------------------------------------------------------


# -- stitch-type conversion -------------------------------------------------------


# -- entry/exit routing for the editor overlay -----------------------------------


def _uu_per_mm(root) -> float:
    """User units per millimetre for the document, in any CSS width unit
    (svg/units.py mm_per_user_unit, the engine's get_viewbox_transform
    scale). Falls back to CSS px (96/25.4) when the width or viewBox is
    unusable, so travel thresholds stay in real millimetres."""
    from cli_anything_inkstitch.svg.units import mm_per_user_unit
    return 1.0 / mm_per_user_unit(root)


# -- stitch sequence for the editor timeline -------------------------------------

_STROKE_RE = re.compile(r"stroke:\s*([^;]+)")


def extract_stitch_blocks(svg_bytes: bytes) -> dict[str, Any]:
    """Parse Ink/Stitch's stitch-plan SVG into ordered stitch polylines.

    The plan layer (`__inkstitch_stitch_plan__`) is rendered side-by-side with
    the design via a translate() on the layer — we deliberately DROP that
    translate so coordinates land back on the design, and apply each path's
    scale() so they're in design user units. Structure: one group per color
    block, one path per continuous stitch section; every path vertex is a
    needle penetration, in stitch order.
    """
    from cli_anything_inkstitch.engine_plan import plan_blocks
    try:
        raw = plan_blocks(etree.fromstring(svg_bytes))
    except LookupError:
        raise UserError("no stitch plan layer in preview output") from None
    blocks: list[dict[str, Any]] = []
    total = 0
    for b in raw:
        paths = [p for p in b["paths"] if len(p) >= 2]
        total += sum(len(p) for p in paths)
        if paths:
            # paths split at needle-up moves (render-jumps=false), so each
            # inter-path gap is a jump/trim travel segment
            jumps = [[*paths[i - 1][-1], *paths[i][0]]
                     for i in range(1, len(paths))]
            blocks.append({"color": b["color"] or "#000000", "paths": paths,
                           "jumps": jumps})
    return {"blocks": blocks, "total_stitches": total}


def _cut_moves(binary: str, svg_path: str,
               ids: list[str] | None = None) -> list[bool] | None:
    """For each needle-up move, in order: was the thread cut before it?

    The plan SVG cannot answer this. It splits the stitching at every needle-up
    move, so a trim and a float look identical in it -- which is why the canvas
    drew both the same and nobody could tell a clean design from one dragging
    thread between letters. Only the machine command stream carries TRIM, so
    this costs a second engine call.
    """
    from cli_anything_inkstitch.binary import run_extension
    try:
        out = run_extension(binary, "output", svg_path,
                            args={"format": "csv"}, ids=list(ids or []),
                            capture_stdout=True)
    except Exception:
        return None                      # never let this break the plan
    if not out:
        return None
    return _cut_from_commands(out)


def _cut_from_commands(out: bytes) -> list[bool]:
    """One flag per JUMP record of the CSV: was the thread cut since the last
    STITCH (stitch_stream.jump_cut_flags, the cut rule of engine_gate.stream_stats
    and plan_audit.stream_moves). A 3-record look-back window lost the trim on
    the 4th jump of a long travel run, and ignored STOP."""
    from cli_anything_inkstitch.stitch_stream import jump_cut_flags
    return jump_cut_flags(m.group(1) for m in re.finditer(
        r'"\*","\d+","(\w+)"', out.decode("utf-8", "replace")))


def _mark_cut(blocks: list[dict[str, Any]], cut: list[bool] | None) -> None:
    """Attach per-gap cut flags to the blocks, aligned by stitch order.

    The command stream has one move the blocks do not: the initial jump into
    the design. Each colour change is likewise a move between blocks rather
    than a gap inside one. Walk both in step.
    """
    if cut is None:
        return
    i = 1                                 # skip the jump into the design
    for b_index, block in enumerate(blocks):
        if b_index:
            i += 1                        # the colour change between blocks
        n = len(block.get("jumps", []))
        flags = cut[i:i + n]
        if len(flags) != n:
            return                        # counts disagree; say nothing
        block["jumps_cut"] = flags
        i += n


def stitch_sequence(project_file: str, *, binary_override: str | None = None,
                    exclude: list[str] | None = None) -> dict[str, Any]:
    """Authoritative stitch order for the editor's plan display + timeline.

    `exclude` drops elements from the plan by re-planning the visible
    subset: stitch_plan_preview accepts a selection (--id per element), so
    the include list is every stitchable element id minus the excluded
    ones. Passing no ids keeps whole-document behavior byte-identical.
    """
    ids: list[str] | None = None
    if exclude:
        dropped = set(exclude)
        shape_tags = ("path", "rect", "circle", "ellipse", "line",
                      "polygon", "polyline")
        with _open_locked(project_file) as (_proj, tree):
            all_ids = [
                elem.get("id") for elem in tree.getroot().iter()
                if isinstance(elem.tag, str)
                and etree.QName(elem.tag).localname in shape_tags
                and elem.get("id")
                and not _is_command_use(elem)
                and not _is_command_plumbing(elem)]
        ids = [i for i in all_ids if i not in dropped]
        if not ids:
            return {"blocks": [], "total_stitches": 0}
    # both engine passes read ONE snapshot: _mark_cut aligns their results
    # move by move, so they must describe the same revision of the design.
    # They are independent reads of that copy, so they run side by side:
    # each binary launch costs ~1.1 s of startup alone, and back to back the
    # editor waited for both (measured on a 14k-stitch design: 3.7 s
    # sequential, 2.2 s parallel, identical plan and trim flags).
    from concurrent.futures import ThreadPoolExecutor
    with engine_snapshot(project_file, binary_override=binary_override) as (binary, path):
        # warm engine: plan SVG + machine commands from ONE stitch plan in one call (Bob 2026-11-21, "as snappy as
        # we can"); same bytes as the two separate passes, which stay the fallback
        if os.environ.get("INKSTITCH_WARM_SOCKET"):
            try:
                import struct as _struct
                from cli_anything_inkstitch.binary import run_extension
                both = run_extension(binary, "editor_plan", path, args=_PREVIEW_ARGS, ids=list(ids or []),
                                     capture_stdout=True) or b""
                (n,) = _struct.unpack(">I", both[:4])
                out = extract_stitch_blocks(both[4:4 + n])
                _mark_cut(out["blocks"], _cut_from_commands(both[4 + n:]))
                return out
            except Exception:
                pass
        with ThreadPoolExecutor(max_workers=2) as pool:
            plan = pool.submit(_render_plan, binary, path, ids)
            cut = pool.submit(_cut_moves, binary, path, ids)
            out = extract_stitch_blocks(plan.result())
            _mark_cut(out["blocks"], cut.result())
    return out


# -- Tier-2: authoritative stitch plan ------------------------------------------

def ensure_prepped(project_file: str) -> bool:
    """Guarantee the on-disk SVG carries inkstitch_svg_version metadata.

    The compiled binary blocks headless invocations with a GUI dialog on
    unversioned SVGs, so the binary must never see one (spec §6a finding 3).
    load_svg stamps the marker in memory; this persists it when missing.
    Returns True if the file was modified.
    """
    with _open_locked(project_file) as (proj, _tree):
        raw = Path(proj.svg_path).read_text(encoding="utf-8", errors="replace")
        if "inkstitch_svg_version" in raw:
            return False
    with _open_locked(project_file, mutate=True):
        pass  # load_svg stamped the marker; mutate=True persists it
    return True


@contextmanager
def engine_snapshot(project_file: str, *, binary_override: str | None = None):
    """Yield ``(binary, path)``: a private copy of the design for the engine.

    Rendering used to run the binary while holding the project lock, so
    every /edit and /design request from the editor queued behind a render
    that takes seconds. Now the lock is held only to copy the file; the
    engine reads the copy. The render may then describe a revision one edit
    old — the editor re-requests the plan after every edit and drops
    superseded answers (editor.html fetchTier2 / tier2Gen).

    The copy lives in a temp dir under the original file name. Nothing the
    engine reads depends on the file's location: the design name comes from
    the in-file sodipodi:docname (inkstitch lib/extensions/base.py
    get_base_file_name), and stitch_plan_preview / output write their own
    temp files (lib/extensions/stitch_plan_preview.py, output.py).
    """
    import tempfile
    from cli_anything_inkstitch.binary import require

    ensure_prepped(project_file)
    with _open_locked(project_file) as (proj, _tree):
        binary = require(binary_override, proj.session)
        src = Path(proj.svg_path)
        data = src.read_bytes()
    with tempfile.TemporaryDirectory(prefix="inkstitch-render-") as td:
        copy = Path(td) / src.name
        copy.write_bytes(data)
        yield binary, str(copy)


def _render_plan(binary: str, svg_path: str, ids: list[str] | None) -> bytes:
    """The engine's stitch-plan SVG. Empty output is an engine failure: the
    engine exits 0 after printing an error (engine_output.py), and lxml then
    reported only "Document is empty" (P1-19's one captured failure, under
    load). Raise with the engine's own stderr instead."""
    from cli_anything_inkstitch.binary import run_extension_full
    from cli_anything_inkstitch.engine_output import EngineOutputError
    out, err = run_extension_full(binary, "stitch_plan_preview", svg_path,
                                  args=_PREVIEW_ARGS, ids=list(ids or []),
                                  capture_stdout=True)
    if not (out or b"").strip():
        raise EngineOutputError("stitch_plan_preview", "wrote no SVG", err)
    return out


def stitch_plan_svg(project_file: str, *, binary_override: str | None = None,
                    ids: list[str] | None = None) -> bytes:
    """Authoritative Tier-2 render: the binary's stitch-plan SVG for the design.

    Runs on an engine_snapshot, so the project lock is free while the
    binary works."""
    with engine_snapshot(project_file, binary_override=binary_override) as (binary, path):
        return _render_plan(binary, path, ids)


# -- split out (M-4 B7): the editor's write side and overlay routing, re-exported here --
# Loaded at the end because they import staying names from this module.
from cli_anything_inkstitch.artifact import design_edit  # noqa: E402
from cli_anything_inkstitch.artifact import design_route  # noqa: E402

_SPLIT_MODULES = (design_edit, design_route)


def __getattr__(name):
    """Names moved to the split-out modules (back-compat re-export)."""
    for mod in _SPLIT_MODULES:
        if name in vars(mod):
            return vars(mod)[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
