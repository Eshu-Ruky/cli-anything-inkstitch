"""`doctor` (P9-2b): is this machine ready to digitize headless?

One call an agent (or the MCP server's client) can make first. Each check is
`ok`, `warning` or `error` with a fix:

* engine binary found, and its version (binary.discover, detect_binary_version);
* param schema: extracted for that version, or the built-in bootstrap (params
  mined at packaging time, no extension schemas) (schema/cache.py schema_warning);
* debug files left next to the engine's `inkstitch.py`: the engine reads
  `DEBUG.toml` (debugger/profiler hooks that can wait for a debugger on a
  headless run) and exits with an error when an old `DEBUG.ini` is there
  (`inkstitch.py`: SCRIPTDIR = Path(__file__).parent; "old DEBUG.ini exists");
  idea from InkStitchMCP's health check, via the P9-2 review;
* Inkscape on PATH (only realistic renders and --raster need it);
* the `mcp` package (only `mcp serve` needs it).

`--smoke` also exports a 20 x 10 mm fill through the engine and reads the
DST back: the whole path from SVG to machine file, judged by its content.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import click

from cli_anything_inkstitch.output import emit


def _debug_files(binary: str | None, source: str | None) -> list[str]:
    dirs: list[Path] = []
    if binary:
        b = Path(binary).resolve()
        # onedir builds: the script dir is the executable's dir or its
        # bundled-data dir (pyinstaller 6: _internal); a source checkout runs
        # inkstitch.py from its root
        dirs += [b.parent, b.parent / "_internal", b.parent.parent]
    if source:
        dirs.append(Path(source))
    found = []
    for d in dirs:
        for name in ("DEBUG.toml", "DEBUG.ini"):
            p = d / name
            if p.is_file() and str(p) not in found:
                found.append(str(p))
    return found


def _smoke(binary: str) -> dict:
    from click.testing import CliRunner
    import json
    import pyembroidery as pe

    from cli_anything_inkstitch.cli import root
    with tempfile.TemporaryDirectory() as td:
        svg = Path(td) / "smoke.svg"
        svg.write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace" '
            'width="30mm" height="20mm" viewBox="0 0 30 20"><metadata><inkstitch_svg_version>4'
            '</inkstitch_svg_version></metadata><path id="sq" d="M5,5 H25 V15 H5 Z" '
            'inkstitch:auto_fill="True" style="fill:#1565c0;stroke:none"/></svg>')
        proj = str(Path(td) / "p.json")
        out = Path(td) / "smoke.dst"
        runner = CliRunner()
        r = runner.invoke(root, ["--json", "--inkstitch-binary", binary, "document", "open",
                                 "--project", proj, "--svg", str(svg)])
        if r.exit_code != 0:
            return {"ok": False, "error": r.output.strip()[-500:]}
        r = runner.invoke(root, ["--json", "--inkstitch-binary", binary, "export", "file",
                                 "--project", proj, "--format", "dst", "--out", str(out)])
        if r.exit_code != 0 or not out.is_file():
            return {"ok": False, "error": r.output.strip()[-500:]}
        from cli_anything_inkstitch.engine_output import read_machine_file
        pat = read_machine_file(out)
        stitches = sum(1 for *_xy, c in pat.stitches if c & pe.COMMAND_MASK == pe.STITCH)
        xs = [x for x, _y, c in pat.stitches if c & pe.COMMAND_MASK == pe.STITCH]
        width = (max(xs) - min(xs)) / 10.0 if xs else 0.0
        try:
            payload = json.loads(r.output)
        except ValueError:
            payload = {}
        # a 20 mm wide fill must sew about 20 mm wide, with real stitches
        ok = stitches > 100 and 19.0 <= width <= 21.5
        return {"ok": ok, "stitches": stitches, "width_mm": round(width, 1),
                "engine_check": payload.get("engine_check")}


@click.command("doctor")
@click.option("--smoke", is_flag=True,
              help="Also export a 20 x 10 mm fill through the engine and check the DST.")
@click.pass_context
def doctor(ctx, smoke):
    """Check the engine, schema, debug files and optional tools before work."""
    import importlib.util
    import os

    from cli_anything_inkstitch import inkscape
    from cli_anything_inkstitch.binary import detect_binary_version, discover
    from cli_anything_inkstitch.schema.cache import load_schema, schema_warning

    checks: list[dict] = []

    def add(name, status, detail, fix=None, **extra):
        c = {"check": name, "status": status, "detail": detail, **extra}
        if fix:
            c["fix"] = fix
        checks.append(c)

    binary = discover(ctx.obj.get("binary_override") if ctx.obj else None)
    version = detect_binary_version(binary) if binary else None
    if binary:
        add("engine", "ok", f"Ink/Stitch {version or '(version unknown)'} at {binary}",
            binary=binary, version=version)
    else:
        add("engine", "error", "Ink/Stitch binary not found",
            fix="install Ink/Stitch (3.3.0) into ~/.config/inkscape/extensions/inkstitch, "
                "or pass --inkstitch-binary / set INKSTITCH_BINARY")

    schema = load_schema(prefer_version=version)
    w = schema_warning(schema, version)
    if w:
        add("schema", "warning", w, fix="cli-anything-inkstitch schema extract")
    else:
        add("schema", "ok", f"extracted schema for {schema.get('inkstitch_version') or version}")

    source = os.environ.get("INKSTITCH_SOURCE") or os.environ.get("INKSTITCH_SRC")
    found = _debug_files(binary, source)
    if found:
        add("debug_files", "error" if any(f.endswith(".ini") for f in found) else "warning",
            "engine debug files present: " + ", ".join(found),
            fix="remove them: DEBUG.ini makes the engine exit with an error; DEBUG.toml "
                "can enable debugger/profiler hooks that stall a headless run",
            files=found)
    else:
        add("debug_files", "ok", "no DEBUG.toml / DEBUG.ini next to the engine")

    ink = inkscape.discover()
    add("inkscape", "ok" if ink else "warning",
        f"Inkscape at {ink}" if ink else "Inkscape not found (only realistic renders, "
        "cap mockups and --raster previews need it)",
        fix=None if ink else "install Inkscape 1.x or set INKSCAPE_BINARY")

    has_mcp = importlib.util.find_spec("mcp") is not None
    add("mcp", "ok" if has_mcp else "warning",
        "mcp package installed" if has_mcp else "mcp package missing (only `mcp serve` needs it)",
        fix=None if has_mcp else "pip install 'cli-anything-inkstitch[mcp]'")

    from cli_anything_inkstitch.binary import trace_available
    has_trace = trace_available()
    add("trace_engine", "ok" if has_trace else "warning",
        "Ink/Stitch source runtime configured" if has_trace else
        "no Ink/Stitch source runtime (only `preview trims` and `export stitch-map` need it)",
        fix=None if has_trace else "scripts/setup_engine_source.sh, then set INKSTITCH_SRC_PYTHON "
                                   "(and INKSTITCH_SRC to a v3.3.0 checkout)")

    if smoke:
        if not binary:
            add("smoke_export", "error", "skipped: no engine")
        else:
            res = _smoke(binary)
            add("smoke_export", "ok" if res["ok"] else "error",
                f"20 mm fill exported: {res.get('stitches', 0)} stitches, "
                f"{res.get('width_mm', 0)} mm wide" if "stitches" in res
                else f"export failed: {res.get('error')}", **{k: v for k, v in res.items()
                                                              if k != "ok"})

    payload = {"ok": not any(c["status"] == "error" for c in checks), "checks": checks}

    def human(console):
        for c in checks:
            mark = {"ok": "ok  ", "warning": "warn", "error": "FAIL"}[c["status"]]
            console.print(f"[{mark}] {c['check']}: {c['detail']}", markup=False)
            if c.get("fix"):
                console.print(f"       fix: {c['fix']}", markup=False)

    emit(ctx, payload, human=human)
    if not payload["ok"]:
        import sys
        sys.exit(1)     # ctx.exit is swallowed under --json (standalone_mode=False)
