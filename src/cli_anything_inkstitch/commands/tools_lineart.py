"""tools digitize-lineart: line-art image to running-stitch design (split from commands/tools.py, M-4 B7).

Import these names through `cli_anything_inkstitch.commands.tools` (it re-exports them); this module
is loaded by it, at its end."""
from __future__ import annotations
from pathlib import Path
import click
from cli_anything_inkstitch.commands._helpers import open_project
from cli_anything_inkstitch.errors import UserError
from cli_anything_inkstitch.output import emit
from cli_anything_inkstitch.commands.tools import (
    _strip_stale_underpaths,
    run_tool_core,
    tools,
)


@tools.command("digitize-lineart")
@click.option("--project", "project_path", required=True, type=click.Path())
@click.option("--image", "image_path", required=True, type=click.Path(),
              help="Source raster (line art; dark strokes on light ground).")
@click.option("--width-mm", type=float, default=None)
@click.option("--height-mm", type=float, default=None,
              help="Physical size; give one, the other follows the aspect.")
@click.option("--threshold", type=int, default=128, show_default=True)
@click.option("--spur-ink-threshold", type=float, default=0.5, show_default=True,
              help="Strokes whose on-ink fraction falls below this are "
                   "tracing spurs and get removed (after the overlay render).")
@click.option("--stitch-length-mm", type=float, default=2.5, show_default=True)
@click.option("--bean-repeats", type=int, default=1, show_default=True)
@click.option("--route/--no-route", default=True, show_default=True,
              help="auto-run routing + top styling after verification.")
@click.option("--trim/--no-trim", default=True, show_default=True)
@click.pass_context
def digitize_lineart(ctx, project_path, image_path, width_mm, height_mm,
                     threshold, spur_ink_threshold, stitch_length_mm,
                     bean_repeats, route, trim):
    """Digitize raster line art into a verified stroke-only design.

    Pipeline (trace/lineart.py documents each stage's rationale):
    threshold → vtracer trace → px-unit document → engine centerlines →
    ink-fraction spur sweep (overlay PNG rendered BEFORE deleting) →
    reverse coverage recovery of dropped thin marks → auto-run + bean
    styling → gate.  Every geometric step is verified against the source
    raster; the overlay PNG is the human-checkable record.
    """
    from cli_anything_inkstitch.artifact.design_model import (
        apply_edits,
        read_design,
    )
    from cli_anything_inkstitch.svg.path import flatten_path
    from cli_anything_inkstitch.artifact.gate import run_gate
    from cli_anything_inkstitch.project import (
        ProjectFile,
        project_lock,
        require_absolute,
    )
    from cli_anything_inkstitch.svg.document import save_svg
    from cli_anything_inkstitch.svg.geometry import transform_d
    from cli_anything_inkstitch.trace import lineart

    if (width_mm is None) == (height_mm is None):
        raise UserError("give exactly one of --width-mm / --height-mm "
                        "(the other follows the source aspect ratio)")

    project_path = require_absolute(project_path, "project")
    stem = Path(project_path).with_suffix("")
    if str(stem).endswith(".inkstitch-cli"):
        stem = Path(str(stem)[: -len(".inkstitch-cli")])
    bw_path = Path(f"{stem}-bw.png")
    traced_path = Path(f"{stem}-traced.svg")
    svg_path = Path(f"{stem}.svg")
    overlay_path = Path(f"{stem}-overlay.png")

    # 1-3: raster → binarized crop → traced outlines → px-unit document
    img = lineart.threshold_image(image_path, threshold=threshold)
    img.save(bw_path)
    lineart.trace_to_svg(bw_path, traced_path)
    tree, kd = lineart.build_px_document(traced_path, img.size,
                                         width_mm, height_mm)
    fill_count = sum(1 for _ in tree.getroot().iter(
        "{http://www.w3.org/2000/svg}path"))

    with project_lock(project_path):
        proj, _created = ProjectFile.load_or_create(project_path)
        if proj.svg_path and proj.svg_path != str(svg_path):
            raise UserError(
                f"project already attached to {proj.svg_path}; use a fresh "
                "project file for digitize-lineart")
        proj.svg_sha256 = save_svg(tree, str(svg_path))
        proj.svg_path = str(svg_path)
        proj.save()

    # 4: engine centerlines (convert_element runs fill_to_stroke with the
    # bake + scale guard from svg/units.py)
    for i in range(1, fill_count + 1):
        apply_edits(project_path, [
            {"op": "convert_element", "id": f"elem_{i}", "to": "run"}])

    # 5: align art onto the raster's pixel grid so kd maps geometry <-> ink.
    # The engine writes px-space absolute coordinates, so position is
    # measured, never assumed: register the centerlines onto the ink's medial
    # axis (lineart.stroke_offset). Matching the strokes' bbox to the ink's
    # bbox (the old step) put them half a line width off and, at higher
    # scan resolutions, deleted real outlines as spurs (P1-35).
    def strokes():
        return [(o["id"], flatten_path(o["d"]))
                for o in read_design(project_path)["objects"]
                if len(flatten_path(o["d"])) >= 2]

    found = strokes()
    if not found:
        raise UserError("centerline extraction produced no strokes")
    ox, oy = lineart.stroke_offset(
        img, [[(x / kd, y / kd) for x, y in pts] for _sid, pts in found])
    if ox or oy:
        apply_edits(project_path, [
            {"op": "set_path", "id": o["id"],
             "d": transform_d(o["d"], (1, 0, 0, 1, ox * kd, oy * kd))}
            for o in read_design(project_path)["objects"]])

    # 6: stroke→ink verification; overlay rendered BEFORE any deletion
    scored = [(lineart.ink_fraction(pts, img, kd), sid, pts)
              for sid, pts in strokes()]
    suspects = [(sid, pts) for f, sid, pts in scored if f < spur_ink_threshold]
    kept = [(sid, pts) for f, sid, pts in scored if f >= spur_ink_threshold]

    def to_src(pts):
        return [(x / kd, y / kd) for x, y in pts]

    # 7: ink→stroke verification — recover thin marks the trace/centerline
    # pass dropped
    mask = lineart.stroke_cover_mask(
        img.size, [to_src(pts) for _sid, pts in kept])
    missed = lineart.uncovered_ink_components(img, mask)
    added_ids = []
    added_src = []
    for comp in missed:
        line = lineart.component_centerline(comp)
        added_src.append(line)
        d = "M " + " L ".join(f"{x * kd:.2f},{y * kd:.2f}" for x, y in line)
        r = apply_edits(project_path, [
            {"op": "add_element", "d": d, "kind": "run", "color": "#1a1a1a"}])
        added_ids.append(r["results"][0]["id"])

    # 7b: what is still not stitched, judged per ink pixel (P1-24): a mark
    # merged into a covered shape escapes the per-component pass above
    from cli_anything_inkstitch.svg.geometry import PIXELS_PER_MM
    uncovered, _reg = lineart.uncovered_ink(
        img, [to_src(pts) for _sid, pts in kept], px_per_mm=PIXELS_PER_MM / kd,
        registered_polys_src=added_src)

    lineart.overlay_png(img,
                        kept_src=[to_src(pts) for _sid, pts in kept],
                        suspects_src=[to_src(pts) for _sid, pts in suspects],
                        added_src=added_src,
                        out_path=overlay_path,
                        uncovered_src=uncovered)
    for sid, _pts in suspects:
        apply_edits(project_path, [{"op": "delete_element", "id": sid}])

    payload = {
        "project": project_path,
        "svg": str(svg_path),
        "overlay": str(overlay_path),
        "traced_fills": fill_count,
        "strokes": len(kept) + len(added_ids),
        "spurs_removed": [sid for sid, _ in suspects],
        "recovered_marks": added_ids,
        # source px -> mm: kd maps source px to document px (px-unit document)
        "uncovered_ink": [
            {"bbox_mm": [round(v * kd / PIXELS_PER_MM, 2) for v in (
                min(x for x, _ in c), min(y for _, y in c),
                max(x for x, _ in c) + 1, max(y for _, y in c) + 1)],
             "area_mm2": round(len(c) * (kd / PIXELS_PER_MM) ** 2, 2)}
            for c in uncovered],
    }
    # report, don't block: gate_ok judges stitchability of what was made,
    # coverage_ok whether everything drawn was made (P1-24: a 6 mm "Ruky"
    # lost three letters with gate_ok true and nothing else saying so)
    payload["coverage_ok"] = not uncovered

    # 8: route + style
    if route:
        ids = [o["id"] for o in read_design(project_path)["objects"]]

        def _pre(t, ids_in):
            kept_ids, removed = _strip_stale_underpaths(t, ids_in)
            return (kept_ids, {"removed_stale_underpaths": removed}) \
                if removed else (ids_in, {})

        route_payload = run_tool_core(
            ctx, project_path, "auto_run", ids,
            {"trim": str(trim).lower(), "preserve_order": "false",
             "break_up": "true"}, pre_process=_pre)
        payload["routed"] = route_payload.get("changed", False)

        styled = _style_autorun_tops(ctx, project_path, stitch_length_mm,
                                     bean_repeats)
        payload.update(styled)

    gate = run_gate(project_path)
    payload["gate_ok"] = gate.get("ok")
    payload["gate_issues"] = len(gate.get("issues", []))
    if uncovered and not (ctx.obj or {}).get("json"):
        total = sum(u["area_mm2"] for u in payload["uncovered_ink"])
        click.echo(
            f"warning: {len(uncovered)} patch(es) of drawn ink "
            f"({total:.1f} mm2) have no stitches — magenta in "
            f"{overlay_path}; see uncovered_ink", err=True)
    emit(ctx, payload)


def _style_autorun_tops(ctx, project_path, stitch_length_mm, bean_repeats):
    """Bean-style every autorun-top in one history entry (undo-atomic)."""
    from cli_anything_inkstitch.binary import installed_version
    from cli_anything_inkstitch.commands._helpers import record, xpath_for_id
    from cli_anything_inkstitch.commands.params import _apply_params_to_element
    from cli_anything_inkstitch.history import attr_diff, multi_patch
    from cli_anything_inkstitch.schema.cache import load_schema
    from cli_anything_inkstitch.svg.attrs import qname
    from cli_anything_inkstitch.svg.elements import classify, set_params_on

    schema = load_schema(prefer_version=installed_version(None))
    extra = {"bean_stitch_repeats": str(bean_repeats),
             "running_stitch_length_mm": str(stitch_length_mm)}
    patches = []
    styled = []
    errors = []
    with open_project(ctx, project_path, mutate=True) as (proj, tree):
        key = qname("path_type")
        tops = [e for e in tree.getroot().iter()
                if e.get(key) == "autorun-top" and e.get("id")]
        for elem in tops:
            # recovered marks re-routed by the engine may come back without
            # stroke paint (style copied from a paint-less input) — classify
            # needs it, so restore paint before applying params
            try:
                before, after = _apply_params_to_element(
                    elem, None, extra, schema, force=False)
            except UserError:
                elem.set("fill", "none")
                elem.set("stroke", elem.get("stroke") or "#1a1a1a")
                try:
                    before, after = _apply_params_to_element(
                        elem, "running_stitch", extra, schema, force=False)
                except UserError as exc:
                    errors.append({"id": elem.get("id"), "error": str(exc)})
                    continue
            if after:
                patches.append(attr_diff(xpath_for_id(elem.get("id")),
                                         before, after))
            styled.append(elem.get("id"))
            proj.elements.setdefault(elem.get("id"), {})
            proj.elements[elem.get("id")]["stitch_type"] = classify(elem)
            proj.elements[elem.get("id")]["set_params"] = set_params_on(elem)
        if patches:
            record(proj.history,
                   f"tools digitize-lineart style ({len(styled)} tops)",
                   multi_patch(patches))
    return {"styled_tops": len(styled), "style_errors": errors}
