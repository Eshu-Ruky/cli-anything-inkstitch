"""Stitchability gate — static geometry audit before handback (spec §8).

Error severity blocks handback; warning severity surfaces without blocking.
v1 checks:

  errors   — satin rail count != 2; rung not paired to both rails (the risk
             accepted by choosing independent rails); rail node-count mismatch
             with no rungs (interpolation twist); self-crossing rail; satin
             width outside stitchable range
  warnings — narrow/wide-but-stitchable satin, very long unbroken satin,
             fill start/end handle far from its boundary (engine resolves to
             the nearest boundary point, so a far handle almost certainly
             isn't where the digitizer thinks it is)

Pure geometry, no binary invocation — cheap enough to run on every handback
and after every edit batch.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

# stitchable satin width, mm (limits.py holds them; re-exported here)
from cli_anything_inkstitch.limits import (  # noqa: E402,F401
    SATIN_LONG_WARN_MM,
    SATIN_MAX_WIDTH_MM,
    SATIN_MIN_WIDTH_MM,
    SATIN_NARROW_WARN_MM,
    SATIN_WIDE_WARN_MM,
)
RUNG_PAIR_TOL_MM = 0.8
FILL_HANDLE_FAR_MM = 10.0
_WIDTH_SAMPLES = 24

from cli_anything_inkstitch.svg.units import PIXELS_PER_MM  # noqa: E402
_PX_TO_MM = 1 / PIXELS_PER_MM  # SVG default: 1 user unit = 1 CSS px


# -- geometry primitives -------------------------------------------------------
# They live in svg/path.py (flatten_path) and svg/polyline.py; re-exported
# here for callers that still import them from the gate.
from cli_anything_inkstitch.svg.path import flatten_path, rail_node_count  # noqa: E402,F401
from cli_anything_inkstitch.svg.polyline import (  # noqa: E402,F401
    _arc_position,
    _sub_poly,
    point_to_poly_dist,
    poly_length,
    poly_self_intersects,
    sample_poly,
    seg_to_poly_distance,
    segments_intersect,
)


def sectioned_widths(flat, rungs, samples: int = 24) -> list[float] | None:
    """Stitch widths as the engine pairs the rails: cut both rails where the
    rungs cross them and walk each pair of sections at equal fractions of
    their length (lib/elements/satin_column.py plot_points_on_rails over
    flattened_sections; "an equal number of points on both rails"). None
    when it can't be done the engine's way here (no rungs, a rung that
    misses a rail, or rungs that cut the two rails in a different order),
    and the caller keeps the nearest-point width.

    Nearest-point width is fooled where a rail wraps a counter: TT Directors'
    R runs one rail up the stem and round the bowl, and where the bowl meets
    the leg the nearest point of the other rail belongs to another part of
    the letter (0.28 mm "width" on a column the engine sews ~2 mm wide, P6-8a).
    """
    if not rungs:
        return None
    pos = [[], []]
    for rung in rungs:
        rf = flatten_path(rung)
        if len(rf) < 2:
            return None
        for side in (0, 1):
            d, at = min((_arc_position(p, flat[side]) for p in sample_poly(rf, 8)),
                        key=lambda t: t[0])
            pos[side].append(at)
    order0 = sorted(range(len(rungs)), key=lambda i: pos[0][i])
    order1 = sorted(range(len(rungs)), key=lambda i: pos[1][i])
    if order0 != order1:
        return None
    cuts = [[0.0, *sorted(pos[s]), poly_length(flat[s])] for s in (0, 1)]
    widths = []
    total = max(cuts[0][-1], cuts[1][-1]) or 1.0
    for k in range(len(cuts[0]) - 1):
        sec = [_sub_poly(flat[s], cuts[s][k], cuts[s][k + 1]) for s in (0, 1)]
        if any(len(x) < 2 for x in sec):
            continue
        # samples in proportion to the section's length (the engine bases a
        # section's stitch count on the longer rail), so the caller's
        # end-trimming and taper walk see the same share of the column as
        # with arc-length sampling
        length = max(cuts[0][k + 1] - cuts[0][k], cuts[1][k + 1] - cuts[1][k])
        n = max(2, round(samples * length / total))
        a, b = sample_poly(sec[0], n), sample_poly(sec[1], n)
        widths += [math.dist(p, q) for p, q in zip(a, b)]
    return widths or None


# -- document scale ---------------------------------------------------------------

def mm_per_unit(width: str | None, view_box: str | None, height: str | None = None,
                preserve_aspect: str | None = None) -> float:
    """mm per user unit of a document with these root attributes, as the
    engine resolves it: svg/units.py mm_per_user_unit (the mirror of
    lib/svg/units.py get_viewbox_transform, aspect rule included).

    Only ``width="Xmm"`` used to be understood, so an ``in`` or ``cm``
    document was measured as px: every width 3.78x off. With no height the
    engine falls back to the viewBox size (get_doc_size), i.e. px units,
    so pass the height too."""
    from lxml import etree as _et

    from cli_anything_inkstitch.svg.units import mm_per_user_unit
    root = _et.Element("svg")
    for k, v in (("width", width), ("height", height), ("viewBox", view_box),
                 ("preserveAspectRatio", preserve_aspect)):
        if v:
            root.set(k, v)
    return mm_per_user_unit(root)


def design_mm_per_unit(design: dict) -> float:
    """mm_per_unit for a read_design() payload (all four root attributes)."""
    return mm_per_unit(design.get("width"), design.get("viewBox"), design.get("height"),
                       design.get("preserveAspectRatio"))


# -- the gate --------------------------------------------------------------------

def _finding(severity: str, obj_id: str, check: str, message: str, **data) -> dict:
    return {"severity": severity, "object": obj_id, "check": check,
            "message": message, **data}


def split_length_mm(obj: dict[str, Any]) -> float | None:
    """The satin's split length in mm, or None when it sets none.

    lib/elements/satin_column.py SatinColumn.max_stitch_length_px:
    ``get_float_param("max_stitch_length_mm") or None`` (unset or 0 = no split).
    """
    try:
        v = float((obj.get("params") or {}).get("max_stitch_length_mm") or 0)
    except (TypeError, ValueError):
        return None
    return v if v > 0 else None


def check_satin(obj: dict[str, Any], scale: float, *,
                narrow_mm: float = SATIN_NARROW_WARN_MM,
                wide_mm: float = SATIN_WIDE_WARN_MM,
                max_mm: float = SATIN_MAX_WIDTH_MM) -> list[dict]:
    """Geometry audit of one satin. The width thresholds default to the
    module constants; `validate lint --limits` passes a shop's own (P9-2c:
    narrowest_satin, widest_satin, machine.longest_stitch). The error floor
    is SATIN_MIN_WIDTH_MM or the shop's narrowest_satin, whichever is less,
    so narrowest_satin 0 never reports a narrow satin."""
    min_mm = min(SATIN_MIN_WIDTH_MM, narrow_mm)
    max_mm = max(max_mm, wide_mm)
    out: list[dict] = []
    rails = obj.get("rails") or []
    if len(rails) != 2:
        out.append(_finding("error", obj["id"], "rail_count",
                            f"satin column needs two rails, found {len(rails)}"))
        return out
    flat = [flatten_path(r) for r in rails]
    if any(len(f) < 2 for f in flat):
        out.append(_finding("error", obj["id"], "rail_geometry",
                            "a rail has no usable geometry"))
        return out

    # self-crossing rails (concave-turn failure mode)
    for i, f in enumerate(flat):
        if poly_self_intersects(f):
            out.append(_finding("error", obj["id"], "rail_self_cross",
                                f"rail {'AB'[i]} crosses itself", rail="AB"[i]))

    # closed-loop rails running in opposite directions: the engine pairs rail
    # sections by order-from-start, so opposed directions make the zigzag
    # sweep between unrelated sections (a web across the shape). Caught here
    # because the stitch count still looks plausible when it happens.
    closed = [math.dist(f[0], f[-1]) * scale < 0.05 for f in flat]
    if all(closed):
        def _signed_area(pts):
            return sum(pts[i - 1][0] * pts[i][1] - pts[i][0] * pts[i - 1][1]
                       for i in range(1, len(pts))) / 2
        a0, a1 = _signed_area(flat[0]), _signed_area(flat[1])
        if a0 * a1 < 0:
            out.append(_finding(
                "error", obj["id"], "rail_direction",
                "closed rails run in opposite directions — the zigzag will "
                "sweep across the shape; reverse one rail so both run the "
                "same way"))

    # rung pairing — the primary check (spec §8): every rung must meet BOTH rails
    tol = RUNG_PAIR_TOL_MM / scale
    rungs = obj.get("rungs") or []
    for ri, rung in enumerate(rungs):
        rf = flatten_path(rung)
        if len(rf) < 2:
            continue
        for side, f in enumerate(flat):
            if seg_to_poly_distance(rf[0], rf[-1], f) > tol:
                out.append(_finding(
                    "error", obj["id"], "rung_pairing",
                    f"rung {ri + 1} does not reach rail {'AB'[side]} — rails and "
                    "rungs are desynced (drag the rung endpoint back onto the rail "
                    "or delete and re-add it)",
                    rung=ri, rail="AB"[side]))

    # no rungs at all: node-count mismatch means the zigzag can twist
    if not rungs:
        n_a, n_b = rail_node_count(rails[0]), rail_node_count(rails[1])
        if n_a != n_b:
            out.append(_finding(
                "error", obj["id"], "twist_risk",
                f"no rungs and rail node counts differ ({n_a} vs {n_b}) — "
                "zigzag interpolation can twist; add rungs to pair the rails"))

    # width envelope — nearest-rail distance per sample, NOT same-arc-fraction
    # pairing: closed or reversed rails (e.g. a ring converted to satin) put
    # equal fractions at unrelated positions, which reads as ring-diameter
    # "width". Nearest-point matches how the zigzag actually spans the column.
    a = sample_poly(flat[0], _WIDTH_SAMPLES)
    widths = [point_to_poly_dist(p, flat[1]) * scale for p in a]
    # the narrowest point: as the engine pairs the rails when the satin has
    # rungs to pair them by (open rails only: closed rings keep the
    # nearest-point reading their check was built on). Paired distance is
    # never below the nearest-point one, so this only clears false narrows;
    # the widest point keeps the nearest-point reading.
    narrow = widths
    rails_open = not all(math.dist(f[0], f[-1]) * scale < 0.05 for f in flat)
    if rails_open:
        sec = sectioned_widths(flat, rungs)
        if sec:
            narrow = [w * scale for w in sec]
    if widths:
        # open columns legitimately taper to ~0 where the rails meet at the
        # ends — evaluate the minimum on the interior only; closed rings have
        # no ends and keep the full-sample minimum
        rails_closed = all(math.dist(f[0], f[-1]) * scale < 0.05 for f in flat)
        interior = narrow if rails_closed or len(narrow) < 10 \
            else narrow[len(narrow) // 10: -len(narrow) // 10]
        # a professional column ENDS in a taper — rails converge to the
        # artwork's true point (engine fill_to_satin output does this) and
        # the tip is legitimately below stitchable width. Walk in from each
        # end past any sub-minimum taper (up to a third of the column);
        # only narrowness that survives in the interior is an error.
        taper_ends = False
        if not rails_closed and len(interior) >= 10:
            # a taper may occupy up to half the column (spiral tips do)
            cap = len(interior) // 2
            lo, hi = 0, len(interior)
            while lo < cap and interior[lo] < min_mm:
                lo += 1
                taper_ends = True
            while hi > len(interior) - cap and \
                    interior[hi - 1] < min_mm:
                hi -= 1
                taper_ends = True
            interior = interior[lo:hi] or interior
        wmin, wmax = min(interior or narrow), max(widths)
        if wmin < min_mm:
            out.append(_finding("error", obj["id"], "width_min",
                                f"satin narrows to {wmin:.2f}mm (min stitchable "
                                f"{min_mm}mm)", width_mm=round(wmin, 2)))
        elif taper_ends:
            out.append(_finding("warning", obj["id"], "width_taper_ends",
                                "column tapers below stitchable width at its "
                                "tip (normal for pointed terminals)"))
        elif wmin < narrow_mm:
            out.append(_finding("warning", obj["id"], "width_narrow",
                                f"satin narrows to {wmin:.2f}mm — consider ≥"
                                f"{narrow_mm}mm", width_mm=round(wmin, 2)))
        # P2-8: a satin that sets a split length does not sew one stitch
        # across its width. lib/elements/satin_column.py
        # SatinColumn.max_stitch_length_px reads max_stitch_length_mm and the
        # split methods (_get_split_points_default / _staggered) break any
        # zigzag longer than it; unset or 0 = no split. Judge the stitch the
        # needle actually makes. Random split jitter can stretch a piece a
        # little past the length; the engine checks (run_gate engine=True)
        # judge the real stitches.
        split = split_length_mm(obj)
        longest = wmax if split is None else min(wmax, split)
        how = "" if split is None or split >= wmax else \
            f" (engine splits its {wmax:.2f}mm stitches at {split:g}mm)"
        if longest > max_mm:
            out.append(_finding("error", obj["id"], "width_max",
                                f"satin stitches reach {longest:.2f}mm{how} (max "
                                f"stitchable {max_mm}mm) — split or use a fill",
                                width_mm=round(wmax, 2), stitch_mm=round(longest, 2)))
        elif longest > wide_mm:
            out.append(_finding("warning", obj["id"], "width_wide",
                                f"satin stitches reach {longest:.2f}mm{how} — long "
                                "stitches may snag; consider splitting",
                                width_mm=round(wmax, 2), stitch_mm=round(longest, 2)))
        elif how and wmax > wide_mm:
            out.append(_finding("warning", obj["id"], "width_split",
                                f"satin is {wmax:.2f}mm wide; the engine splits its "
                                f"stitches at {split:g}mm (max_stitch_length_mm)",
                                width_mm=round(wmax, 2), stitch_mm=round(longest, 2)))

    # very long unbroken satin
    length = max(poly_length(f) for f in flat) * scale
    if length > SATIN_LONG_WARN_MM:
        out.append(_finding("warning", obj["id"], "satin_long",
                            f"unbroken satin is {length:.0f}mm long — consider "
                            "splitting for trim/registration", length_mm=round(length)))
    return out


def check_fill(obj: dict[str, Any], scale: float) -> list[dict]:
    out: list[dict] = []
    boundary = flatten_path(obj.get("d") or "")
    if len(boundary) < 2:
        return out
    for role in ("start", "end"):
        h = obj.get(role)
        if not h:
            continue
        dist = point_to_poly_dist((h["x"], h["y"]), boundary) * scale
        if dist > FILL_HANDLE_FAR_MM:
            out.append(_finding(
                "warning", obj["id"], f"{role}_handle_far",
                f"fill_{role} handle is {dist:.1f}mm from the boundary — the "
                "engine snaps it to the nearest boundary point, which is "
                "probably not where you intended (drag it onto the shape)",
                distance_mm=round(dist, 1)))
    return out


def check_ignored_fill_methods(project_file: str, design: dict, *,
                               binary_override: str | None = None) -> list[dict]:
    """Fill methods the INSTALLED binary silently ignores.

    The schema (and the editor's method dropdown) is mined from engine
    SOURCE, which can be newer than the installed binary: an unknown
    fill_method falls through the engine's elif chain into plain auto fill
    with no error (fill_stitch.py to_stitch_groups) — found live with
    cross_stitch on an Ink/Stitch v3.2.2 binary. No version→feature table
    exists to mine, so we MEASURE: render the element with its method and
    with auto_fill; identical plans mean the method never reached the
    stitches (engine too old for the option, or the method's requirements
    aren't met — e.g. guided fill without a guide line).
    """
    import hashlib
    import json as _json
    import tempfile

    from lxml import etree

    from cli_anything_inkstitch.binary import detect_binary_version, discover

    from cli_anything_inkstitch.schema.probe import (
        default_fill_method,
        fill_method_aliases,
    )
    aliases = fill_method_aliases()
    baseline_method = default_fill_method()
    targets = [o for o in design["objects"]
               if o["kind"] == "fill"
               and o["params"].get("fill_method")
               and o["params"]["fill_method"] not in aliases]
    if not targets:
        return []
    from cli_anything_inkstitch.project import ProjectFile
    proj = ProjectFile.load(project_file)
    # the engine the rest of the gate uses (--inkstitch-binary, the project's
    # session.inkstitch_binary): a bare discover() measured a different
    # binary than the one the finding names
    binary = discover(binary_override, proj.session)
    if not binary:
        # The measurement needs the engine. Not checked is not a pass (P1-18),
        # so say it once for the design: per element it would be noise in the
        # editor, which gates after every edit (P1-31). A warning, not an
        # error: a missing engine is not the design's fault.
        return [_finding(
            "warning", "design", "fill_method_not_checked",
            f"could not check that the fill method of {len(targets)} fill(s) takes "
            "effect: no Ink/Stitch binary found. An installed engine older than "
            "the method would stitch them as plain auto fill without saying so.",
            ids=[o["id"] for o in targets],
            fill_methods=sorted({o["params"]["fill_method"] for o in targets}),
            reason="no Ink/Stitch binary found")]
    from cli_anything_inkstitch.artifact.design_model import (
        _PREVIEW_ARGS,
        extract_stitch_blocks,
    )
    from cli_anything_inkstitch.binary import run_extension_full
    from cli_anything_inkstitch.engine_output import engine_message
    tree = etree.parse(proj.svg_path)
    version = detect_binary_version(binary) or "unknown version"
    fm_attr = "{http://inkstitch.org/namespace}fill_method"

    def plan_hash(svg_id: str) -> tuple[str | None, str]:
        """(hash of the element's stitch plan, '') or (None, why it failed)."""
        with tempfile.NamedTemporaryFile("wb", suffix=".svg", delete=False) as f:
            tree.write(f)
            path = f.name
        try:
            out, stderr = run_extension_full(binary, "stitch_plan_preview", path,
                                             args=_PREVIEW_ARGS, ids=[svg_id],
                                             capture_stdout=True)
        except Exception as exc:  # noqa: BLE001 — reported as "not checked", below
            return None, f"{type(exc).__name__}: {str(exc)[:300]}"
        finally:
            Path(path).unlink(missing_ok=True)
        if not out:
            return None, engine_message(stderr) or "the engine rendered no stitch plan"
        blocks = extract_stitch_blocks(out)
        return hashlib.sha256(_json.dumps(blocks).encode()).hexdigest(), ""

    findings: list[dict] = []
    for obj in targets:
        elem = tree.getroot().find(f".//*[@id='{obj['id']}']")
        if elem is None:
            continue
        method = elem.get(fm_attr)
        # the binary caches stitch plans per element content — a stale entry
        # for the design's current XML would poison one side of the
        # comparison (observed live). Append the same microscopic no-op
        # lineto to BOTH variants: novel XML forces fresh renders, and the
        # shared nudge keeps the pair apples-to-apples.
        d0 = elem.get("d") or ""
        elem.set("d", d0 + " l0.0013,0")
        with_method, why_a = plan_hash(obj["id"])
        elem.set(fm_attr, baseline_method)
        as_auto, why_b = plan_hash(obj["id"])
        elem.set(fm_attr, method)
        elem.set("d", d0)
        if with_method is None or as_auto is None:
            # a failed render is not evidence either way, but it is not a pass:
            # say the check did not run (AUDIT L3, P1-18). Warning, not error --
            # the engine failing here is not this element's fault.
            findings.append(_finding(
                "warning", obj["id"], "fill_method_not_checked",
                f"could not check that fill_method='{method}' takes effect: the "
                f"engine could not render this element ({why_a or why_b}).",
                fill_method=method, binary_version=version, reason=why_a or why_b))
            continue
        if with_method == as_auto:
            findings.append(_finding(
                "error", obj["id"], "ignored_fill_method",
                f"fill_method='{method}' has no effect — the installed "
                f"Ink/Stitch ({version}) stitches this element identically "
                "to plain auto fill. Either the engine predates this method "
                "(the option list comes from newer engine source; upgrade "
                "Ink/Stitch) or the method's requirements aren't met (e.g. "
                "guided fill needs a guide line).",
                fill_method=method, binary_version=version))
    return findings


def run_gate(project_file: str, *, engine: bool = False,
             engine_binary: str | None = None, engine_cache: bool = True,
             reference_dst: str | None = None) -> dict[str, Any]:
    """Audit the design. `ok` is False only on error-severity findings.

    With `engine=True` the real Ink/Stitch binary is run (cached per SVG hash,
    see `engine_gate`) and its stitches are judged too: top-layer passes per
    satin column, untrimmed travel, longest stitch. Off by default because a
    cold run takes tens of seconds and the editor gates after every edit; a
    delivery path should pass `engine=True` (see `require_gate`). An engine
    that cannot run is an error, never a silent skip.
    """
    from cli_anything_inkstitch.artifact.design_model import read_design

    design = read_design(project_file)
    scale = design_mm_per_unit(design)
    findings: list[dict] = []
    findings.extend(check_ignored_fill_methods(project_file, design, binary_override=engine_binary))
    for obj in design["objects"]:
        if obj["kind"] == "satin":
            findings.extend(check_satin(obj, scale))
        elif obj["kind"] == "fill":
            findings.extend(check_fill(obj, scale))
        for cmd in obj.get("commands", []):
            if cmd.get("legacy"):
                findings.append(_finding(
                    "error", obj["id"], "inert_command",
                    f"command marker '{cmd['command']}' is not connected to the "
                    "element — Ink/Stitch silently ignores it (drag the handle "
                    "in the editor or run `commands migrate` to fix)",
                    command=cmd["command"], use_id=cmd.get("use_id")))
    engine_info = None
    if engine:
        from cli_anything_inkstitch.artifact.engine_gate import run_engine_checks
        res = run_engine_checks(project_file, binary=engine_binary,
                                use_cache=engine_cache, reference_dst=reference_dst)
        findings.extend(res["findings"])
        engine_info = res["engine"]
    from cli_anything_inkstitch.fixes import attach_fixes
    attach_fixes(findings, project_file=project_file, design=design)   # P9-2f
    errors = [f for f in findings if f["severity"] == "error"]
    warnings = [f for f in findings if f["severity"] == "warning"]
    out = {"ok": not errors, "errors": errors, "warnings": warnings,
           "checked_objects": len(design["objects"]), "engine_checked": engine}
    if engine:
        out["engine"] = engine_info
    return out


def require_gate(project_file: str, **kwargs) -> dict[str, Any]:
    """Gate WITH the engine checks; raise UserError listing the errors if any.

    For delivery/export paths that must not hand over a design the machine
    will sew wrong.
    """
    from cli_anything_inkstitch.errors import UserError
    result = run_gate(project_file, engine=True, **kwargs)
    if not result["ok"]:
        lines = [f"{f['object']}: [{f['check']}] {f['message']}" for f in result["errors"]]
        raise UserError(f"gate failed with {len(lines)} error(s):\n" + "\n".join(lines[:20]))
    return result
