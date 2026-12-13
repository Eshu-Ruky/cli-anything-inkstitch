"""`tools simplify` (P9-2l). Logic and sources: embroidery/simplify.py.
Registered on the tools group from cli.py so tools.py stays untouched."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

import click
from lxml import etree

from cli_anything_inkstitch.commands._helpers import open_project
from cli_anything_inkstitch.errors import UserError
from cli_anything_inkstitch.export_knockout import knockout_options, wanted
from cli_anything_inkstitch.output import emit

ROWS = ("threads", "color_changes", "trims", "jumps", "stitches", "run_minutes")


@click.command("simplify")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--threads", "n_threads", type=click.IntRange(min=1), default=None,
              help="Merge the most alike threads until this many are left (each pair "
                   "becomes the thread that sews more). Default: keep every thread.")
@click.option("--no-cleanup", is_flag=True, help="Keep details too small to sew.")
@click.option("--fill-threshold-mm2", type=float, default=5.0, show_default=True,
              help="Cleanup: remove fills smaller than this.")
@click.option("--stroke-threshold-mm", type=float, default=1.35, show_default=True,
              help="Cleanup: remove running-stitch strokes shorter than this.")
@click.option("--satin-threshold-mm", type=float, default=1.35, show_default=True,
              help="Cleanup: remove satin columns shorter than this.")
@click.option("--no-trims", is_flag=True, help="Keep every trim.")
@click.option("--min-jump-mm", type=float, default=2.0, show_default=True,
              help="Trims: jumps at or under this are sewn through, not trimmed.")
@click.option("--format", "fmt", default=None,
              help="Machine format the table is measured in (default: the machine target).")
@click.option("--spm", type=int, default=800, show_default=True,
              help="Stitches per minute, for the run time.")
@click.option("--dry-run", is_flag=True, help="Report the table; change nothing.")
@knockout_options
@click.pass_context
def simplify(ctx, project_path, n_threads, no_cleanup, fill_threshold_mm2,
             stroke_threshold_mm, satin_threshold_mm, no_trims, min_jump_mm, fmt, spm,
             dry_run, knockout, overlay):
    """Fewer threads, no unsewable details, fewer trims: before/after table.

    Threads, colour changes, trims, jumps, stitches and run time before and
    after, measured on the machine file the engine writes. The whole change
    is one undo step; --dry-run changes nothing.
    """
    from cli_anything_inkstitch.binary import require, run_extension_full
    from cli_anything_inkstitch.embroidery import simplify as S
    from cli_anything_inkstitch.embroidery.trims import apply_trim_economy, plan_trim_economy
    from cli_anything_inkstitch.engine_output import engine_message
    from cli_anything_inkstitch.history import document_replace, make_entry, push
    from cli_anything_inkstitch.svg.document import save_svg

    with open_project(ctx, project_path, mutate=False) as (proj, tree):
        if tree is None:
            raise UserError("project has no SVG attached")
        binary = require(ctx.obj.get("binary_override"), proj.session)
        fmt = (fmt or proj.session.get("machine_target") or "dst").lower().lstrip(".")
        ko = wanted(knockout, overlay)
        before_xml = etree.tostring(tree.getroot()).decode("utf-8")
        steps: dict = {}
        warnings: list[str] = []
        with tempfile.TemporaryDirectory() as d:
            # same folder name as the project's so relative hrefs still resolve
            scratch = Path(d) / Path(proj.svg_path).name
            shutil.copy(proj.svg_path, scratch)
            before = S.measure(binary, str(scratch), fmt, spm, proj.session, ko)

            work = etree.parse(str(scratch))
            if n_threads and before["threads"] > n_threads:
                mapping, merges = S.merge_plan(before["_thread_list"], n_threads)
                changed = S.recolor(work.getroot(), mapping)
                steps["threads"] = {"merges": merges, "elements_recolored": len(changed)}
                from cli_anything_inkstitch.svg.document import get_inkstitch_metadata
                try:
                    collapse = float(get_inkstitch_metadata(work, "collapse_len_mm") or 3.0)
                except (TypeError, ValueError):
                    collapse = 3.0
                joins = S.new_connections(before["_block_ends"], mapping, collapse)
                if joins:
                    steps["threads"]["new_connections"] = joins
                    through = [j for j in joins if j["sewn_through"]]
                    if through:
                        warnings.append(
                            f"{len(through)} colour change(s) became travel the engine sews "
                            f"through (under collapse_len {collapse:g} mm), e.g. "
                            f"{through[0]['length_mm']:g} mm from {through[0]['from_mm']} "
                            f"to {through[0]['to_mm']} mm: thread over the fabric between. "
                            "Look at the plan; give the first element trim_after, or keep "
                            "the threads apart")
                if not changed:
                    steps["threads"]["warning"] = (
                        "no element carries these colours as hex; named and gradient "
                        "colours are not recoloured")
                save_svg(work, str(scratch))

            if not no_cleanup:
                ids_before = {e.get("id") for e in work.getroot().iter() if e.get("id")}
                args = {"rm_fill": "true", "rm_stroke": "true", "rm_satin": "true",
                        "rm_groups": "true", "fill_threshold": fill_threshold_mm2,
                        "stroke_threshold": stroke_threshold_mm,
                        "satin_threshold": satin_threshold_mm, "dry_run": "false"}
                out, err = run_extension_full(binary, "cleanup", str(scratch), args=args,
                                              capture_stdout=True)
                if out:
                    # take only WHICH elements the engine removed, not its whole
                    # document: its output also rewrites <metadata> (adds its
                    # own inkstitch_svg_version beside ours), and that alone
                    # changed an imported design's stitch count by 25%
                    ids_after = {e.get("id") for e in etree.fromstring(out).iter()
                                 if isinstance(e.tag, str) and e.get("id")}
                    removed = sorted(i for i in ids_before - ids_after if i)
                    for i in removed:
                        el = work.getroot().find(f".//*[@id='{i}']")
                        if el is not None and el.getparent() is not None:
                            el.getparent().remove(el)
                    steps["cleanup"] = {"removed": removed}
                    if removed:
                        save_svg(work, str(scratch))
                elif engine_message(err):
                    steps["cleanup"] = {"removed": [], "engine_message": engine_message(err)}

            if not no_trims:
                plan = plan_trim_economy(work, min_jump_mm=min_jump_mm)
                stripped = [r for r in plan if r["action"] == "strip"]
                if stripped:
                    apply_trim_economy(work, plan)
                    save_svg(work, str(scratch))
                steps["trims"] = {"stripped": [r["id"] for r in stripped],
                                  "kept": len(plan) - len(stripped)}

            after = S.measure(binary, str(scratch), fmt, spm, proj.session, ko)
            after_xml = etree.tostring(work.getroot()).decode("utf-8")

        table = [{"measure": k, "before": before[k], "after": after[k]} for k in ROWS]
        payload = {**({"warnings": warnings} if warnings else {}), "format": fmt, "spm": spm, "table": table, "steps": steps,
                   "threads_before": before["_thread_list"],
                   "threads_after": after["_thread_list"],
                   "dry_run": dry_run,
                   "changed": bool(steps.get("threads", {}).get("elements_recolored")
                                   or steps.get("cleanup", {}).get("removed")
                                   or steps.get("trims", {}).get("stripped"))}
        if not dry_run and payload["changed"]:
            new_tree = etree.ElementTree(etree.fromstring(after_xml.encode("utf-8")))
            proj.svg_sha256 = save_svg(new_tree, proj.svg_path)
            push(proj.history, make_entry(command="tools simplify",
                                          patch=document_replace(before_xml, after_xml)))
            proj.save()
        emit(ctx, payload)
