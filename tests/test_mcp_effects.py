"""P9-1a: MCP read-only / destructive hints, mined from what commands do.

The hints are derived statically (mcp_effects walks each command's call graph
for write markers). These tests check that derivation against behaviour: run
commands on a real project with HOME and the cache redirected into tmp, and
compare every file under tmp before and after. A command hinted read-only
must change nothing (the schema cache fill excepted); a command hinted as a
project write must change the project. The write-side cases are also the
control that the snapshot sees a change at all.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import click
import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.mcp_effects import command_effects
from cli_anything_inkstitch.mcp_server import build_tool_specs

NS = 'xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"'
V4 = '<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'


def _cmd(*path: str) -> click.Command:
    c: click.Command = root
    for p in path:
        c = c.commands[p]  # type: ignore[attr-defined]
    return c


def _snapshot(base: Path) -> dict[str, str]:
    out = {}
    for f in sorted(base.rglob("*")):
        if f.is_file() and not f.name.endswith(".lock"):
            rel = f.relative_to(base).as_posix()
            # the memoizing schema cache is allowed to fill (mcp_effects._CACHE_FILLS)
            if f.name.startswith("schema-") and f.suffix == ".json":
                continue
            out[rel] = hashlib.sha256(f.read_bytes()).hexdigest()
    return out


@pytest.fixture
def world(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CACHE_HOME", str(home / ".cache"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    work = tmp_path / "work"
    work.mkdir()
    svg = work / "d.svg"
    svg.write_text(
        f'<svg {NS} width="40mm" height="40mm" viewBox="0 0 40 40">{V4}'
        '<path id="sq" d="M5,5 H35 V25 H5 Z" style="fill:#1565c0;stroke:none"/></svg>')
    proj = work / "p.json"
    runner = CliRunner()

    def run(*args: str):
        words = [a for a in args if not a.startswith("-") and "=" not in a]
        c: click.Command = root
        for w in words:
            if not isinstance(c, click.Group) or w not in c.commands:
                break
            c = c.commands[w]
        own = any(isinstance(p, click.Option) and "--project" in p.opts for p in c.params)
        argv = ["--json", *args, "--project", str(proj)] if own else \
            ["--json", "--project", str(proj), *args]
        r = runner.invoke(root, argv, catch_exceptions=False)
        assert r.exit_code == 0, r.output
        return r

    run("document", "open", "--svg", str(svg))
    run("params", "set", "--id", "sq", "--stitch-type", "auto_fill", "--row_spacing_mm=0.25")
    return tmp_path, run


# Commands that run without the engine, with the args they need.
READ_CASES = [
    (("document", "info"), ()),
    (("document", "json"), ()),
    (("document", "get-context"), ()),
    (("element", "get"), ("--id", "sq")),
    (("element", "describe"), ()),
    (("params", "get"), ("--id", "sq")),
    (("session", "status"), ()),
    (("session", "history"), ()),
    (("session", "checkpoint", "list"), ()),
    (("schema", "list-stitch-types"), ()),
    (("commands", "list-types"), ()),
    (("brand", "list"), ()),
    (("motif", "list"), ()),
    (("export", "formats"), ()),
]

WRITE_CASES = [
    (("params", "set"), ("--id", "sq", "--row_spacing_mm=0.3")),
    (("params", "unset"), ("--id", "sq", "--param", "row_spacing_mm")),
    (("session", "undo"), ()),
    (("session", "checkpoint", "create"), ("-m", "x")),
    (("document", "set-hoop"), ("--name", "100x100")),
    (("element", "clear-params"), ("--id", "sq")),
]


@pytest.mark.parametrize("path,args", READ_CASES, ids=[" ".join(p) for p, _ in READ_CASES])
def test_read_only_hint_changes_nothing(world, path, args):
    base, run = world
    eff = command_effects(_cmd(*path))
    assert eff.read_only, eff.reason
    before = _snapshot(base)
    run(*path, *args)
    assert _snapshot(base) == before


@pytest.mark.parametrize("path,args", WRITE_CASES, ids=[" ".join(p) for p, _ in WRITE_CASES])
def test_project_write_hint_changes_the_project(world, path, args):
    base, run = world
    eff = command_effects(_cmd(*path))
    assert eff.writes_project and eff.destructive, eff.reason
    before = _snapshot(base)
    run(*path, *args)
    after = _snapshot(base)
    assert after != before
    changed = {k for k in after if before.get(k) != after[k]} | (before.keys() - after.keys())
    assert any(Path(k).parts[0] == "work" for k in changed), changed   # "work\\" on Windows


def test_conditional_write_follows_the_flag(world):
    """`element list --refresh` writes; plain `element list` does not. The
    tool can write, so its hint is not read-only — the conservative side."""
    base, run = world
    assert not command_effects(_cmd("element", "list")).read_only
    before = _snapshot(base)
    run("element", "list")
    assert _snapshot(base) == before


def test_brand_library_write_is_destructive_without_an_output_option(world):
    base, run = world
    eff = command_effects(_cmd("params", "save-style"))
    assert not eff.read_only and eff.destructive and not eff.writes_project, eff.reason


def test_output_option_write_is_additive():
    eff = command_effects(_cmd("preview", "stitch-sim"))
    assert eff.writes_files and not eff.destructive and not eff.read_only


# --- the walker itself, on synthetic commands (control: known answers) -----

def _helper_writes(p):
    with open(p, "w") as f:
        f.write("x")


def _helper_conditional(p, really=False):
    if really:
        Path(p).write_text("x")


@click.command()
def _c_pure():
    click.echo("hi")


@click.command()
def _c_writes():
    _helper_writes("/nonexistent")


@click.command()
def _c_cond_off():
    _helper_conditional("/nonexistent")


@click.command()
def _c_cond_on():
    _helper_conditional("/nonexistent", really=True)


@click.command()
def _c_cond_positional():
    _helper_conditional("/nonexistent", True)


@pytest.mark.parametrize("cmd,read_only", [
    (_c_pure, True), (_c_writes, False), (_c_cond_off, True),
    (_c_cond_on, False), (_c_cond_positional, False),
])
def test_walker_on_known_commands(cmd, read_only, monkeypatch):
    # the walker only follows this package's functions; let it follow ours
    import cli_anything_inkstitch.mcp_effects as me
    monkeypatch.setattr(me, "PACKAGE", __name__.split(".")[0])
    assert command_effects(cmd).read_only is read_only


def test_every_tool_carries_annotations():
    specs = build_tool_specs()
    for s in specs:
        a = s.annotations()
        assert set(a) == {"readOnlyHint", "destructiveHint", "openWorldHint"}
        assert not (a["readOnlyHint"] and a["destructiveHint"]), s.name
        assert s.effect_reason
    by = {s.name: s for s in specs}
    # names do not decide: undo records no history yet writes
    assert not by["session_undo"].read_only
    assert by["element_describe"].read_only
    assert by["schema_get_stitch_type"].read_only


def test_list_tools_over_mcp_has_the_hints():
    pytest.importorskip("mcp")
    import asyncio

    from mcp import Client

    from cli_anything_inkstitch.mcp_server import make_server

    async def go():
        async with Client(make_server()) as c:
            tools = {t.name: t for t in (await c.list_tools()).tools}
            assert tools["element_describe"].annotations.read_only_hint is True
            assert tools["params_set"].annotations.destructive_hint is True
            assert tools["export_file"].annotations.read_only_hint is False
            assert tools["export_file"].annotations.destructive_hint is False
    asyncio.run(go())
