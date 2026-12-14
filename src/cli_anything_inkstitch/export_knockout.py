"""Automatic fill knockout at export and preview time, on a copy (Ruky's
review of PR 44, item 3b; Ruky chose export-time on 2026-12-13).

The engine is handed a trimmed copy of the project SVG
(``embroidery/overlap.py export_knockouts``); the design itself keeps its
full shapes, so editing goes on as before. ``--knockout false`` or
``--overlay`` hands the engine the design as drawn.

The copy has the original's file name, in a temporary directory, because
``lib/extensions/zip.py Zip._get_file_name`` names the files in the archive
after the input SVG.
"""

from __future__ import annotations

import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path

import click
from lxml import etree


def knockout_options(f):
    """--knockout true|false and --overlay, shared by export and preview."""
    f = click.option("--overlay", is_flag=True,
                     help="Sew fills over fills as drawn: no automatic knockout "
                          "(same as --knockout false).")(f)
    f = click.option("--knockout", "knockout", type=click.Choice(["true", "false"]),
                     default="true", show_default=True,
                     help="Trim each fill under a later covering fill, with a 0.5-0.8 mm "
                          "underlap, on a copy handed to the engine (the design is not "
                          "changed). A fill with data-cli-overlay=\"true\" is left out.")(f)
    return f


def wanted(knockout: str, overlay: bool) -> bool:
    return knockout == "true" and not overlay


def apply_knockouts(tree, session: dict) -> dict:
    """The automatic fill knockout, applied to `tree` in place (the copy that
    goes to the engine; never the design). Every path that hands the engine a
    design for a machine file uses it: `export file/zip/worksheet` through
    engine_svg, and `colorway export` and `multihoop` on their own copies,
    which used to skip it and sewed fills under fills."""
    from cli_anything_inkstitch.embroidery.fabric_presets import FABRICS
    from cli_anything_inkstitch.embroidery.overlap import export_knockouts
    name = (((session or {}).get("context") or {}).get("fabric")) or "standard"
    fabric = FABRICS.get(name, FABRICS["standard"])
    report = export_knockouts(tree.getroot(), fabric)
    report["fabric"] = name if name in FABRICS else "standard"
    return report


@contextmanager
def engine_svg(proj, enabled: bool):
    """Yield (path to hand the engine, report). The report is None when off,
    else {"changes": [...], "left": [...]}; with no changes the original file
    is handed over unchanged."""
    if not enabled or not proj.svg_path:
        yield proj.svg_path, None
        return
    tree = etree.parse(proj.svg_path)
    report = apply_knockouts(tree, proj.session)
    if not report["changes"]:
        yield proj.svg_path, report
        return
    td = tempfile.mkdtemp(prefix="inkstitch-knockout-")
    try:
        path = Path(td) / Path(proj.svg_path).name
        tree.write(str(path), xml_declaration=True, encoding="utf-8")
        yield str(path), report
    finally:
        shutil.rmtree(td, ignore_errors=True)
