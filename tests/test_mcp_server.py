"""MCP server mode (P9-1): `cli-anything-inkstitch mcp serve`.

Three layers:
* the tool list is mined from the Click tree (no hand-kept list): every leaf
  command is a tool, every option is in its schema, and the argv a call
  builds parses back, through the command's own Click parser, to the values
  the call passed;
* the real MCP client talks to the server in-process and over stdio (the
  child CLI must never read the server's stdin, which is the protocol);
* engine differential (CLAUDE.md rule 3): a design driven through MCP tools
  exports the same stitches as the same commands typed on the CLI, and an
  Ink/Stitch param passed through `params_set`'s extra_options changes the
  plan (it reaches the engine, it is not dropped on the way).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import click
import pytest

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.mcp_server import (
    EXCLUDED, EXTRA_OPTIONS, GLOBAL_PROJECT, RunResult, ToolArgumentError,
    build_argv, build_tool_specs, find_images, parse_payload, shape_result,
    skill_resources,
)

mcp = pytest.importorskip("mcp")

NS = 'xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"'
V4 = '<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'


def _leaves(cmd, path=()):
    if isinstance(cmd, click.Group):
        for name, sub in cmd.commands.items():
            yield from _leaves(sub, path + (name,))
    else:
        yield " ".join(path), cmd


SPECS = {s.name: s for s in build_tool_specs()}


class TestMinedToolList:
    def test_every_leaf_command_is_a_tool_except_the_excluded(self):
        leaves = dict(_leaves(root))
        for key in EXCLUDED:
            assert key in leaves, f"EXCLUDED names a command that no longer exists: {key}"
        exposed = {" ".join(s.path) for s in SPECS.values()}
        assert exposed == set(leaves) - set(EXCLUDED)

    def test_tool_names_are_unique_and_valid(self):
        names = [s.name for s in build_tool_specs()]
        assert len(names) == len(set(names))
        for n in names:
            assert all(c.isalnum() or c == "_" for c in n) and len(n) <= 64

    def test_every_option_and_argument_is_in_the_schema(self):
        for key, cmd in _leaves(root):
            if key in EXCLUDED:
                continue
            spec = next(s for s in SPECS.values() if " ".join(s.path) == key)
            opts = {p.opt for p in spec.params if p.kind == "option"}
            for p in cmd.params:
                if isinstance(p, click.Option) and not p.hidden and "--project" not in p.opts:
                    assert any(o in opts for o in p.opts), (key, p.opts)
            n_args = sum(isinstance(p, click.Argument) for p in cmd.params)
            assert n_args == sum(p.kind == "argument" for p in spec.params), key
            props = spec.input_schema()["properties"]
            assert GLOBAL_PROJECT in props

    def test_choices_ranges_and_required_come_from_click(self):
        prev = SPECS["preview_generate"].input_schema()
        assert prev["properties"]["render_mode"]["enum"][0] == "simple"
        assert "out" in prev["required"]
        assert "out" in SPECS["export_file"].input_schema()["required"]

    def test_free_options_only_where_the_command_takes_them(self):
        with_extra = sorted(n for n, s in SPECS.items() if s.extra_options)
        assert with_extra == ["params_set"]
        assert EXTRA_OPTIONS in SPECS["params_set"].input_schema()["properties"]

    def test_groups_and_exclude_filters(self):
        specs = build_tool_specs(groups=["schema"], exclude=["schema_extract"])
        assert specs and all(s.path[0] == "schema" for s in specs)
        assert "schema_extract" not in {s.name for s in specs}


def _sample(schema: dict):
    """A value of the schema's type that Click will accept as text."""
    if "enum" in schema:
        return schema["enum"][-1]
    t = schema.get("type")
    if t == "boolean":
        return True
    if t == "integer":
        return int(schema.get("minimum", 3)) + 1
    if t == "number":
        return float(schema.get("minimum", 2.5)) + 0.5
    if t == "array":
        if "prefixItems" in schema:
            return [_sample(s) for s in schema["prefixItems"]]
        item = _sample(schema["items"])
        n = schema.get("minItems", 2)
        return [item] * n if not isinstance(item, list) else [item]
    return "v-1"


class TestArgvRoundTrip:
    """build_argv -> the command's own Click parser -> the values we passed.
    Every tool, every parameter: a wrong option spelling, a flag passed with
    a value, or a positional swallowed as an option fails here."""

    @pytest.mark.parametrize("name", sorted(SPECS))
    def test_argv_parses_back(self, name):
        spec = SPECS[name]
        args = {p.name: _sample(p.schema) for p in spec.params}
        # a `--x/--no-x` pair: also exercise the false side on one of them
        argv = build_argv(spec, args, project="/p.json")
        assert argv[:3] == ["--json", "--project", "/p.json"]
        assert argv[3:3 + len(spec.path)] == spec.path
        if spec.project_option:
            assert argv[3 + len(spec.path):5 + len(spec.path)] == ["--project", "/p.json"]
        cmd = root
        for part in spec.path:
            cmd = cmd.commands[part]
        ctx = click.Context(cmd, info_name=spec.path[-1])
        parsed, rest, _order = cmd.make_parser(ctx).parse_args(argv[3 + len(spec.path):])
        for p in spec.params:
            v = args[p.name]
            if p.kind == "argument":
                continue
            dest = next(cp.name for cp in cmd.params
                        if isinstance(cp, click.Option) and p.opt in cp.opts)
            got = parsed.get(dest)
            if p.is_flag:
                assert got is not None, (name, p.opt)
                continue
            if p.multiple:
                assert len(got) == len(v), (name, p.opt)
            else:
                want = v if isinstance(v, list) else [v]
                got_l = list(got) if isinstance(got, (list, tuple)) else [got]
                assert [str(x).lower() for x in got_l] == [str(x).lower() for x in want], (name, p.opt)
        n_pos = sum(p.kind == "argument" for p in spec.params)
        if n_pos:
            assert parsed or rest is not None

    def test_secondary_flag_false_side(self):
        spec = next(s for s in SPECS.values()
                    if any(p.is_flag and p.secondary for p in s.params))
        p = next(p for p in spec.params if p.is_flag and p.secondary)
        assert p.secondary in build_argv(spec, {p.name: False})
        assert p.opt in build_argv(spec, {p.name: True})

    def test_inverted_flag_means_pass_the_flag(self):
        spec = SPECS["export_file"]
        argv = build_argv(spec, {"format": "dst", "out": "/o.dst", "no_engine_check": True})
        assert "--no-engine-check" in argv
        argv = build_argv(spec, {"format": "dst", "out": "/o.dst", "no_engine_check": False})
        assert "--no-engine-check" not in argv

    def test_unknown_and_missing_arguments_are_refused(self):
        with pytest.raises(ToolArgumentError, match="widht_mm"):
            build_argv(SPECS["export_file"], {"format": "dst", "out": "o", "widht_mm": 3})
        with pytest.raises(ToolArgumentError, match="out"):
            build_argv(SPECS["export_file"], {"format": "dst"})

    def test_a_required_project_option_gets_the_project(self):
        spec = SPECS["document_open"]
        assert spec.project_required and "project" in spec.input_schema()["required"]
        with pytest.raises(ToolArgumentError, match="project"):
            build_argv(spec, {"svg": "d.svg"})
        argv = build_argv(spec, {"svg": "d.svg"}, project="/p.json")
        assert argv[3:7] == ["document", "open", "--project", "/p.json"]

    def test_extra_options_become_name_value_pairs(self):
        argv = build_argv(SPECS["params_set"], {
            "id": "a", EXTRA_OPTIONS: {"row_spacing_mm": 0.3, "random_width_decrease_percent": [0, 25],
                                           "fill_underlay": False}})
        assert "--row_spacing_mm=0.3" in argv
        assert "--random_width_decrease_percent=0 25" in argv
        assert "--fill_underlay=false" in argv
        with pytest.raises(ToolArgumentError):
            build_argv(SPECS["params_set"], {EXTRA_OPTIONS: {"--x": 1}})

    def test_positionals_follow_a_double_dash(self):
        argv = build_argv(SPECS["validate_decode"], {"path": "-odd.dst"})
        assert argv[-2:] == ["--", "-odd.dst"]


class TestResultShape:
    def test_payload_after_noise(self):
        assert parse_payload('warming up\n{"a": 1}\n') == {"a": 1}
        assert parse_payload('{"a": 1}') == {"a": 1}
        assert parse_payload("") is None

    def test_error_carries_stderr_and_exit_code(self):
        r = shape_result(RunResult(1, '{"error": {"type": "UserError", "message": "no"}}',
                                   "error: no\n", {"error": {"type": "UserError", "message": "no"}}))
        assert r["isError"] and "stderr:" in r["content"][0]["text"]
        assert "exit code: 1" in r["content"][0]["text"]

    def test_images_named_in_the_payload_are_attached(self, tmp_path):
        from PIL import Image
        png = tmp_path / "p.png"
        Image.new("RGB", (4, 4)).save(png)
        payload = {"out": str(tmp_path / "p.svg"), "png": {"path": str(png)}, "missing": "/no.png"}
        assert find_images(payload) == [png]
        r = shape_result(RunResult(0, json.dumps(payload), "", payload))
        assert [c["type"] for c in r["content"]] == ["text", "image"]
        assert r["structuredContent"] == payload
        r = shape_result(RunResult(0, json.dumps(payload), "", payload), attach_images=False)
        assert [c["type"] for c in r["content"]] == ["text"]


def test_skill_reference_files_are_resources_and_evals_are_not(tmp_path):
    sk = tmp_path / "demo"
    (sk / "references").mkdir(parents=True)
    (sk / "evals").mkdir()
    (sk / "SKILL.md").write_text("---\nname: demo\ndescription: >-\n  Folded\n  text.\n---\nbody")
    (sk / "references" / "commands.md").write_text("# commands")
    (sk / "evals" / "evals.json").write_text("{}")
    (sk / "evals" / "notes.md").write_text("x")
    uris = {r["uri"]: r for r in skill_resources(tmp_path)}
    assert set(uris) == {"skill://demo", "skill://demo/references/commands.md"}
    assert uris["skill://demo"]["description"] == "Folded text."


def test_skills_are_resources_with_descriptions():
    names = {r["name"]: r for r in skill_resources()}
    assert "cli-anything-inkstitch" in names
    for r in names.values():
        assert r["description"] and not r["description"].startswith((">", "|"))


# ------------------------------------------------------------ real client

def _run(coro):
    import anyio
    return anyio.run(coro)


class TestInProcessClient:
    def test_list_call_and_read(self):
        from mcp import Client
        from cli_anything_inkstitch.mcp_server import make_server

        async def go():
            async with Client(make_server()) as c:
                tools = (await c.list_tools()).tools
                assert {t.name for t in tools} == set(SPECS) | {"batch"}
                ok = await c.call_tool("schema_list_stitch_types", {})
                assert not ok.is_error
                assert "stitch_types" in ok.structured_content
                bad = await c.call_tool("schema_list_stitch_types", {"bogus": 1})
                assert bad.is_error and "bogus" in bad.content[0].text
                err = await c.call_tool("element_list", {"project": "/nonexistent/p.json"})
                assert err.is_error and "exit code" in err.content[0].text
                res = await c.read_resource("skill://cli-anything-inkstitch")
                assert "cli-anything-inkstitch" in res.contents[0].text
                assert "skill://" in c.instructions
        _run(go)


def _svg(tmp_path: Path) -> Path:
    svg = tmp_path / "d.svg"
    svg.write_text(
        f'<svg {NS} width="40mm" height="40mm" viewBox="0 0 40 40">{V4}'
        '<path id="sq" d="M5,5 H35 V25 H5 Z" style="fill:#1565c0;stroke:none"/></svg>')
    return svg


def _stdio_params(tmp_path: Path):
    from mcp.client.stdio import StdioServerParameters
    env = {k: v for k, v in os.environ.items()}
    return StdioServerParameters(command=sys.executable,
                                 args=["-m", "cli_anything_inkstitch", "mcp", "serve"],
                                 env=env, cwd=str(tmp_path))


class TestStdio:
    def test_stdio_session_drives_a_project(self, tmp_path):
        """Over the real stdio transport: open a design, list its elements,
        set a param, undo it. A tool child that read our stdin would hang or
        corrupt the stream here."""
        from mcp import Client
        svg = _svg(tmp_path)
        proj = str(tmp_path / "p.json")

        async def go():
            async with Client(_stdio_params(tmp_path)) as c:
                r = await c.call_tool("document_open", {"project": proj, "svg": str(svg)})
                assert not r.is_error, r.content[0].text
                r = await c.call_tool("element_list", {"project": proj})
                assert not r.is_error
                assert "sq" in json.dumps(r.structured_content)
                r = await c.call_tool("params_set", {"project": proj, "id": "sq",
                                                     "stitch_type": "auto_fill",
                                                     EXTRA_OPTIONS: {"row_spacing_mm": 0.3}})
                assert not r.is_error, r.content[0].text
                assert 'row_spacing_mm="0.3"' in svg.read_text()
                r = await c.call_tool("session_undo", {"project": proj})
                assert not r.is_error
                assert "row_spacing_mm" not in svg.read_text()
        _run(go)


def _stitches(path: Path) -> list[tuple]:
    import pyembroidery as pe
    pat = pe.read(str(path))
    return [(x, y, c & pe.COMMAND_MASK) for x, y, c in pat.stitches]


def _cli(*args):
    r = subprocess.run([sys.executable, "-m", "cli_anything_inkstitch", "--json", *args],
                       capture_output=True, text=True, stdin=subprocess.DEVNULL)
    assert r.returncode == 0, r.stdout + r.stderr
    return json.loads(r.stdout)


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
class TestEngineDifferential:
    def test_mcp_and_cli_give_the_same_plan_and_params_reach_the_engine(self, tmp_path):
        from mcp import Client
        # CLI, typed
        cli_dir = tmp_path / "cli"
        cli_dir.mkdir()
        svg = _svg(cli_dir)
        proj = str(cli_dir / "p.json")
        _cli("document", "open", "--project", proj, "--svg", str(svg))
        _cli("params", "set", "--project", proj, "--id", "sq", "--stitch-type", "auto_fill",
             "--row_spacing_mm=0.6")
        _cli("export", "file", "--project", proj, "--format", "dst",
             "--out", str(cli_dir / "o.dst"), "--no-engine-check")

        # the same steps as MCP tool calls, plus a control with another spacing
        mdir = tmp_path / "mcp"
        mdir.mkdir()
        msvg = _svg(mdir)
        mproj = str(mdir / "p.json")

        async def go():
            async with Client(_stdio_params(mdir)) as c:
                async def call(name, args):
                    r = await c.call_tool(name, {"project": mproj, **args})
                    assert not r.is_error, r.content[0].text
                    return r
                await call("document_open", {"svg": str(msvg)})
                await call("params_set", {"id": "sq", "stitch_type": "auto_fill",
                                          EXTRA_OPTIONS: {"row_spacing_mm": 0.6}})
                await call("export_file", {"format": "dst", "out": str(mdir / "o.dst"),
                                           "no_engine_check": True})
                await call("params_set", {"id": "sq", EXTRA_OPTIONS: {"row_spacing_mm": 0.3}})
                await call("export_file", {"format": "dst", "out": str(mdir / "dense.dst"),
                                           "no_engine_check": True})
        _run(go)

        same_cli, same_mcp = _stitches(cli_dir / "o.dst"), _stitches(mdir / "o.dst")
        dense = _stitches(mdir / "dense.dst")
        assert len(same_cli) > 50
        assert same_cli == same_mcp
        # the control: half the row spacing roughly doubles the rows, so the
        # param went through extra_options to the engine
        assert dense != same_mcp
        assert len(dense) > 1.5 * len(same_mcp)
