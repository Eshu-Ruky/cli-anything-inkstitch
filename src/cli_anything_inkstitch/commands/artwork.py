"""`artwork` command group: do the stitches look like the artwork, and if not,
fix them (embroidery/artwork_check.py, artwork_fix.py, artwork_batch.py)."""

from __future__ import annotations

import json
from pathlib import Path

import click

from cli_anything_inkstitch.commands._helpers import get_project_path, open_project
from cli_anything_inkstitch.embroidery.fabric_presets import FABRICS
from cli_anything_inkstitch.errors import UserError, ValidationError
from cli_anything_inkstitch.output import emit
from cli_anything_inkstitch.project import require_absolute


@click.group("artwork")
def artwork():
    """Compare the stitching with the original artwork, and fix what differs."""


def _need_libraries() -> None:
    try:
        import numpy  # noqa: F401
        import resvg_py  # noqa: F401
        import scipy  # noqa: F401
        import shapely  # noqa: F401
    except ImportError as e:
        raise UserError("this needs numpy, scipy, shapely and resvg-py: "
                        "pip install 'cli-anything-inkstitch[artwork]'") from e


def compare_options(f):
    for opt in reversed([
        click.option("--align", type=click.Choice(["auto", "page", "fit"]), default="auto",
                     show_default=True,
                     help="page: the artwork lies on the design's own page. fit: scale and shift "
                          "it to the best overlap. auto: page when that overlaps as well."),
        click.option("--tolerance-mm", type=click.FloatRange(0.1, 5.0), default=0.5,
                     show_default=True,
                     help="Bare artwork this far from thread is normal; thread may reach 1.5 "
                          "times as far past the artwork (pull compensation)."),
        click.option("--min-spot-mm2", type=click.FloatRange(min=0.0), default=0.5,
                     show_default=True, help="Leave out spots smaller than this."),
        click.option("--background", default="auto", show_default=True,
                     help="Artwork colour that is not stitched: auto (transparent, else the one "
                          "colour around the border), none, or #rrggbb."),
    ]):
        f = opt(f)
    return f


def _art_path(proj, given: str | None) -> str:
    path = given or ((proj.session.get("reference") or {}).get("path") if proj else None)
    if not path:
        raise UserError("no artwork to compare with: pass --art, or store it with "
                        "`document set-reference --image`")
    path = require_absolute(path, "art")
    if not Path(path).is_file():
        raise UserError(f"artwork not found: {path}")
    return path


def _spot_lines(console, spots) -> None:
    for sp in spots:
        a, b, x, y = sp["bbox_mm"]
        console.print(f"  {sp['n']}. {sp['kind']}: {sp['area_mm2']} mm² at "
                      f"({(a + x) / 2:.1f}, {(b + y) / 2:.1f}) mm"
                      + (f" near {', '.join(sp['elements'])}" if sp.get("elements") else ""))


@artwork.command("check")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--art", "art_path", type=click.Path(), default=None,
              help="The original artwork: SVG, PNG, JPG. Default: the project's "
                   "reference image (`document set-reference`).")
@click.option("--file", "file_path", type=click.Path(), default=None,
              help="Compare this machine file (DST, PES, ...) instead of the project's "
                   "stitch plan. Needs no project and no Ink/Stitch.")
@click.option("--out", "out_path", type=click.Path(), default=None,
              help="PNG: artwork, stitches and differences side by side, spots numbered.")
@compare_options
@click.option("--strict", is_flag=True, help="Exit non-zero when the score is under 8.")
@click.pass_context
def check(ctx, project_path, art_path, file_path, out_path, align, tolerance_mm,
          min_spot_mm2, background, strict):
    """Score the stitches against the artwork, 1 to 10. 8 passes.

    Draws the thread, lays it over the original artwork and lists every spot
    that differs: `missing` (artwork nothing is sewn on), `extra` (thread
    where the artwork has nothing) and `color`. Local image comparison: no
    AI, no graphics card, no network. It does not judge density, stitch
    direction or how the fabric will pull (`validate pull-risk`, `validate lint`).
    """
    _need_libraries()
    from cli_anything_inkstitch.embroidery import artwork_check as ac
    root = proj_file = None
    if file_path and art_path:
        art_path = _art_path(None, art_path)
    else:
        proj_file = get_project_path(ctx, project_path)
        with open_project(ctx, project_path, require_svg=True) as (proj, tree):
            root = tree.getroot()
            art_path = _art_path(proj, art_path)
    if out_path:
        out_path = require_absolute(out_path, "out")
    if file_path:
        file_path = require_absolute(file_path, "file")
        if not Path(file_path).is_file():
            raise UserError(f"machine file not found: {file_path}")
    try:
        art = ac.load_art(art_path, background)
        origin = None
        if file_path:
            blocks, colors_known = ac.file_blocks(file_path)
        else:
            blocks, colors_known = ac.project_blocks(
                proj_file, root, ctx.obj.get("binary_override")), True
            origin = ac.page_origin(art, root)
        result = ac.compare(art, blocks, page_origin_mm=origin, colors_known=colors_known,
                            tolerance_mm=tolerance_mm, min_spot_mm2=min_spot_mm2, align=align)
    except ValueError as e:
        raise UserError(str(e)) from e
    payload = {"artwork": art_path, "stitches": file_path or proj_file, **result.payload}
    if not file_path:
        ac.name_elements(payload["spots"], root)
    if not colors_known:
        payload["note"] = "the file names no thread colours, so colours were not compared"
    if out_path:
        ac.render(result, out_path)
        payload["picture"] = out_path

    def human(console):
        c = payload["color_match"]
        console.print(f"score {payload['score']}/10 ({ac.PASS_SCORE:g} passes)")
        console.print(f"shapes {payload['shape_match']}%, edges {payload['edge_match']}%, "
                      f"colours {'not compared' if c is None else f'{c}%'}")
        _spot_lines(console, payload["spots"])
        if not payload["spots"]:
            console.print("  no differences found")
    emit(ctx, payload, human=human)
    if strict and not payload["passed"]:
        raise ValidationError(f"score {payload['score']} is under {ac.PASS_SCORE:g}")


def fix_project(ctx, project_path, art_path, *, fabric, target, tries, options, background,
                out_path=None, dry_run=False, log_path=None, design=None) -> dict:
    """`artwork fix` as a function: the payload, with the project written."""
    from lxml import etree

    from cli_anything_inkstitch.commands.document import _ensure_context, apply_fabric
    from cli_anything_inkstitch.embroidery import artwork_check as ac
    from cli_anything_inkstitch.embroidery import artwork_fix as af
    from cli_anything_inkstitch.embroidery import learned
    from cli_anything_inkstitch.history import document_replace, make_entry, push
    from cli_anything_inkstitch.svg.document import sha256_of
    proj_file = get_project_path(ctx, project_path)
    set_fabric = None
    with open_project(ctx, project_path, mutate=bool(fabric) and not dry_run,
                      require_svg=True) as (proj, tree):
        art_path = _art_path(proj, art_path)
        context = _ensure_context(proj)
        if fabric and not dry_run:
            # the fabric's settings come first: most pull and puckering is
            # prevented here, not repaired later
            done = apply_fabric(proj, tree, fabric)
            set_fabric = {"fabric": fabric, "elements_changed": len(done["recalculated"])}
        known = context.get("fabric")
    try:
        art = ac.load_art(art_path, background)
        before_sha = _svg_sha(proj_file, sha256_of)
        got = af.run(proj_file, art, target=target, tries=tries, fabric=known, options=options)
    except ValueError as e:
        raise UserError(str(e)) from e
    first, best, rounds = got["first"], got["best"], got["rounds"]
    kept = [r for r in rounds if r["kept"]]
    if kept and not dry_run:
        with open_project(ctx, project_path, mutate=True, require_svg=True) as (proj, tree):
            if sha256_of(proj.svg_path) != before_sha:
                raise UserError("the design was changed while it was being fixed; run it again")
            entry = make_entry(command="artwork fix", patch=document_replace(
                etree.tostring(tree.getroot()).decode("utf-8"),
                etree.tostring(got["tree"].getroot()).decode("utf-8")))
            push(proj.history, entry)
            tree._setroot(got["tree"].getroot())
    problems = [f for c in got["checks"].values() for f in c["findings"] if f["severity"] == "error"]
    reasons = []
    if best.score < target:
        reasons.append(f"score {best.score} is under {target:g}")
    if got["risk"]["level"] == "high":
        reasons.append(f"{got['risk']['counts']['high']} high pull or pucker risk(s)")
    reasons += [f"{f.get('source', 'check')}: {f['message']}" for f in problems]
    spots = best.result.payload["spots"]
    ac.name_elements(spots, best.root)
    payload = {
        "status": "needs_review" if reasons else "passed", "review": reasons,
        "score": best.score, "score_before": first.score, "target": target,
        "artwork": art_path, "fabric": got["risk"]["fabric"], "fabric_known": got["risk"]["fabric_known"],
        **({"set_fabric": set_fabric} if set_fabric else {}),
        "rounds": rounds, "stopped": ("passed" if best.score >= target else
                                      "tries used up" if len(rounds) >= tries else
                                      "nothing left it knows how to fix"),
        "spots": spots, "pull_risk": got["risk"], "checks": got["checks"],
        "written": bool(kept) and not dry_run, "dry_run": dry_run,
    }
    if out_path:
        ac.render(best.result, out_path)
        payload["picture"] = out_path
    if not dry_run:
        payload["log"] = learned.log(_log_entry(payload, first, design or Path(art_path).stem, af),
                                     log_path)
    return payload


def _svg_sha(proj_file, sha256_of):
    from cli_anything_inkstitch.project import ProjectFile
    return sha256_of(ProjectFile.load(proj_file).svg_path)


def _log_entry(payload, first, design, af) -> dict:
    changes = [{**c, "round": r["round"]} for r in payload["rounds"] for c in r["changes"]]
    widths = af.widths_mm(first.root, {c.get("element") for c in changes})
    return {
        "design": design, "fabric": payload["fabric"], "status": payload["status"],
        "score_before": payload["score_before"], "score_after": payload["score"],
        "pull_risk": payload["pull_risk"]["level"],
        "mistakes": [{**c, **({"width_mm": widths[c["element"]]} if c.get("element") in widths else {})}
                     for c in changes],
        "not_fixed": [{k: sp[k] for k in ("kind", "area_mm2", "bbox_mm") if k in sp}
                      for sp in payload["spots"]],
    }


def fix_options(f):
    for opt in reversed([
        click.option("--fabric", type=click.Choice(sorted(FABRICS)), default=None,
                     help="Set the design up for this fabric first (`document set-fabric`): "
                          "density, underlay, pull compensation."),
        click.option("--target", type=click.FloatRange(1, 10), default=8.0, show_default=True,
                     help="The score that passes."),
        click.option("--tries", type=click.IntRange(0, 10), default=4, show_default=True,
                     help="Most rounds of fixing. 0: only score."),
        click.option("--log", "log_path", type=click.Path(), default=None,
                     help="Append the mistakes and fixes to this file (default: the log "
                          "`learn mistakes` reads)."),
    ]):
        f = opt(f)
    return f


@artwork.command("fix")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--art", "art_path", type=click.Path(), default=None,
              help="The original artwork: SVG, PNG, JPG. Default: the project's "
                   "reference image (`document set-reference`).")
@fix_options
@click.option("--out", "out_path", type=click.Path(), default=None,
              help="PNG of the result: artwork, stitches, differences.")
@click.option("--dry-run", is_flag=True, help="Report, write nothing.")
@compare_options
@click.option("--strict", is_flag=True, help="Exit non-zero unless the design passed.")
@click.pass_context
def fix(ctx, project_path, art_path, fabric, target, tries, log_path, out_path, dry_run,
        align, tolerance_mm, min_spot_mm2, background, strict):
    """Score the design, fix what is wrong, score it again, until it passes.

    Trims thread left between shapes, corrects thread colours, closes rows
    that are too far apart, opens holes that sewed shut, and sews artwork that
    was left out. Stops at --target or after --tries rounds, keeps the best
    version, then checks it for pull and pucker risks. `status` is `passed` or
    `needs_review` with the reasons. One `session undo` takes the fixes back.
    """
    _need_libraries()
    if out_path:
        out_path = require_absolute(out_path, "out")
    options = {"tolerance_mm": tolerance_mm, "min_spot_mm2": min_spot_mm2, "align": align}
    payload = fix_project(ctx, project_path, art_path, fabric=fabric, target=target, tries=tries,
                          options=options, background=background, out_path=out_path,
                          dry_run=dry_run, log_path=log_path)

    def human(console):
        console.print(f"{payload['status'].replace('_', ' ')}: score {payload['score_before']} → "
                      f"{payload['score']} of 10")
        for r in payload["rounds"]:
            console.print(f"round {r['round']}: {r['score_before']} → {r['score']}"
                          + ("" if r["kept"] else f" (taken back: {r.get('why', 'no better')})"))
            for c in r["changes"]:
                console.print(f"  {c.get('element') or ''}: {c['did']}")
        for why in payload["review"]:
            console.print(f"look at: {why}")
        _spot_lines(console, payload["spots"])
    emit(ctx, payload, human=human)
    if strict and payload["status"] != "passed":
        raise ValidationError("; ".join(payload["review"]))


@artwork.command("batch")
@click.argument("folder", type=click.Path(exists=True, file_okay=False))
@click.option("--out", "out_dir", required=True, type=click.Path(),
              help="Folder for the results: one sub-folder per design, report.html, report.json.")
@fix_options
@click.option("--width-mm", type=click.FloatRange(5, 1000), default=100.0, show_default=True,
              help="Design width where designs.csv gives none.")
@click.option("--colors", type=click.IntRange(1, 32), default=6, show_default=True)
@click.option("--format", "fmt", default="dst", show_default=True, help="Machine file to export.")
@click.option("--limit", type=click.IntRange(min=1), default=None, help="Only the first N designs.")
@click.option("--jobs", type=click.IntRange(min=1), default=None,
              help="Designs at the same time (default: half the processors).")
@click.option("--timeout", type=click.IntRange(min=10), default=900, show_default=True,
              help="Seconds one design may take before it is given up.")
@click.pass_context
def batch(ctx, folder, out_dir, fabric, target, tries, log_path, width_mm, colors, fmt, limit,
          jobs, timeout):
    """Digitize a folder of artwork and report on every design.

    Each PNG, JPG or SVG is traced, turned into satin columns and fills, set
    up for the fabric, scored and fixed (`artwork fix`), checked for pull
    risks and exported. An optional designs.csv in the folder (columns: file,
    width_mm, fabric, colors) sets those per design. The report lists each
    score before and after, what was fixed and what needs a look. A design
    that fails does not stop the others.
    """
    _need_libraries()
    from cli_anything_inkstitch.embroidery.artwork_batch import run_batch
    try:
        report = run_batch(Path(require_absolute(folder, "folder")),
                           Path(require_absolute(out_dir, "out")), width_mm=width_mm, colors=colors,
                           fabric=fabric, target=target, tries=tries, fmt=fmt, limit=limit,
                           jobs=jobs, timeout=timeout,
                           log_path=require_absolute(log_path, "log") if log_path else None,
                           binary=ctx.obj.get("binary_override"))
    except ValueError as e:
        raise UserError(str(e)) from e

    def human(console):
        console.print(f"{report['designs']} designs: {report['passed']} passed, "
                      f"{report['needs_review']} need a look, {report['failed']} failed")
        console.print(report["report"])
    emit(ctx, report, human=human)


@artwork.command("redraw")
@click.option("--redraw", "redraw_path", required=True, type=click.Path(),
              help="The SVG an AI model drew of the picture, as it came from the model.")
@click.option("--art", "art_path", required=True, type=click.Path(),
              help="The picture it was drawn from (PNG, JPG).")
@click.option("--out", "out_path", required=True, type=click.Path(),
              help="SVG to open with `document open`. Written only when the redraw is accepted.")
@click.option("--fonts-dir", type=click.Path(), default=None,
              help="Folder of TTF fonts to rebuild lettering with. Default: the few fonts "
                   "shipped with the browser editor.")
@click.option("--details", "details_path", type=click.Path(), default=None,
              help="JSON file: each line of lettering, where the picture's own letters are, and "
                   "their shape as a PNG.")
@click.option("--render", "render_path", type=click.Path(), default=None,
              help="PNG of the cleaned redraw, the picture that was compared.")
@click.option("--strict", is_flag=True, help="Exit non-zero when the redraw is refused.")
@click.pass_context
def redraw(ctx, redraw_path, art_path, out_path, fonts_dir, details_path, render_path, strict):
    """Clean an AI redraw of a picture for sewing, and check it is still the same picture.

    For a model that answers a picture with an SVG, such as Unlimited-SVG. The
    model runs elsewhere; this command makes no network call. Gradients become
    one colour, shadows go, lettering becomes outlines in the closest font,
    the page is left out, and every shape becomes one plain path. Then the
    result is compared with the picture: under 90% the same, or one patch more
    than 25% off, and it is refused (`accepted: false` with the `reason`).
    Trace the picture instead then (`document import-image`).

    Next: document open, document resize, tools thicken for each line of
    lettering, tools auto-knockout on the wide fills, tools shapes-to-satin
    --keep-order.
    """
    try:
        import numpy  # noqa: F401
        import resvg_py  # noqa: F401
        import shapely  # noqa: F401
        import svgelements  # noqa: F401
        from fontTools import ttLib  # noqa: F401
    except ImportError as e:
        raise UserError("this needs the artwork and satin extras: "
                        "pip install 'cli-anything-inkstitch[artwork,satin]'") from e
    from cli_anything_inkstitch.trace import redraw as rd
    from cli_anything_inkstitch.trace.raster import open_image
    paths = {name: require_absolute(p, name) if p else None for name, p in
             (("redraw", redraw_path), ("art", art_path), ("out", out_path), ("fonts-dir", fonts_dir),
              ("details", details_path), ("render", render_path))}
    if not Path(paths["redraw"]).is_file():
        raise UserError(f"redraw not found: {paths['redraw']}")
    if fonts_dir and not Path(paths["fonts-dir"]).is_dir():
        raise UserError(f"fonts folder not found: {paths['fonts-dir']}")
    got = rd.judge(Path(paths["redraw"]).read_bytes(), open_image(paths["art"]),
                   Path(paths["fonts-dir"]) if fonts_dir else None)
    cleaned = got["cleaned"]
    payload = {"accepted": got["accepted"], "reason": got["reason"], "match": got["match"],
               "worst_patch_miss": got["worst_patch_miss"],
               "limits": {"match": rd.MIN_MATCH, "worst_patch_miss": rd.MAX_PATCH_MISS},
               "svg": paths["out"] if got["accepted"] else None}
    if cleaned is not None:
        payload.update(size=[cleaned.width, cleaned.height], colors=cleaned.colors,
                       fabric=cleaned.fabric, shaded=cleaned.shaded, dropped=cleaned.dropped,
                       lettering=[{**row, "ids": line.ids, "straight": line.straight, "style": line.style}
                                  for row, line in zip(cleaned.lettering, cleaned.lines)])
    if got["accepted"]:
        Path(paths["out"]).write_bytes(cleaned.sewing_svg)
        if details_path:
            Path(paths["details"]).write_text(json.dumps({"lines": rd.line_details(cleaned)}), encoding="utf-8")
    if render_path and got["render"] is not None:
        got["render"].save(paths["render"])
        payload["render"] = paths["render"]

    def human(console):
        if got["match"] is not None:
            console.print(f"{got['match']:.0%} the same, worst patch {got['worst_patch_miss']:.0%} off")
        console.print(f"accepted: {paths['out']}" if got["accepted"] else f"refused: {got['reason']}")
    emit(ctx, payload, human=human)
    if strict and not got["accepted"]:
        raise ValidationError(f"redraw refused: {got['reason']}")
