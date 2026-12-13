"""P9-1b: the MCP `batch` tool — all or nothing, one undo step.

Calls run as real CLI children. Controls: the same calls made one by one
leave N history entries and need N undos; a batch leaves one. A failing call
leaves the project and SVG byte-identical to before the batch.
"""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
from pathlib import Path

import pytest

from cli_anything_inkstitch.mcp_server import (
    BATCH_TOOL, EXTRA_OPTIONS, batch_tool_names, build_tool_specs, run_batch,
)

NS = 'xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"'
V4 = '<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'

SPECS = {s.name: s for s in build_tool_specs()}


def _cli(*args):
    r = subprocess.run([sys.executable, "-m", "cli_anything_inkstitch", "--json", *args],
                       capture_output=True, text=True, stdin=subprocess.DEVNULL)
    assert r.returncode == 0, r.stdout + r.stderr
    return json.loads(r.stdout)


@pytest.fixture
def project(tmp_path):
    svg = tmp_path / "d.svg"
    svg.write_text(
        f'<svg {NS} width="40mm" height="40mm" viewBox="0 0 40 40">{V4}'
        '<path id="a" d="M5,5 H15 V15 H5 Z" style="fill:#1565c0;stroke:none"/>'
        '<path id="b" d="M20,5 H30 V15 H20 Z" style="fill:#c62828;stroke:none"/></svg>')
    proj = tmp_path / "p.json"
    _cli("document", "open", "--svg", str(svg), "--project", str(proj))
    return proj, svg


def _hist(proj: Path) -> dict:
    return json.loads(proj.read_text())["history"]


def _batch(proj, calls):
    return asyncio.run(run_batch(SPECS, {"project": str(proj), "calls": calls}))


CALLS = [
    {"tool": "params_set", "arguments": {"id": "a", "stitch_type": "auto_fill",
                                         EXTRA_OPTIONS: {"row_spacing_mm": 0.3}}},
    {"tool": "params_set", "arguments": {"id": "b", "stitch_type": "auto_fill",
                                         EXTRA_OPTIONS: {"angle": 45}}},
    {"tool": "document_set_hoop", "arguments": {"name": "100x100"}},
    {"tool": "element_describe", "arguments": {}},
]


def test_control_one_by_one_is_several_undo_steps(project):
    proj, svg = project
    n0 = len(_hist(proj)["entries"])
    _cli("--project", str(proj), "params", "set", "--id", "a", "--stitch-type", "auto_fill",
         "--row_spacing_mm=0.3", "--project", str(proj))
    _cli("--project", str(proj), "params", "set", "--id", "b", "--stitch-type", "auto_fill",
         "--angle=45", "--project", str(proj))
    assert len(_hist(proj)["entries"]) - n0 >= 2
    _cli("session", "undo", "--project", str(proj))
    text = svg.read_text()
    assert 'row_spacing_mm="0.3"' in text and 'angle="45"' not in text


def test_batch_is_one_undo_step_including_session_metadata(project):
    proj, svg = project
    svg0 = svg.read_bytes()
    hoop0 = json.loads(proj.read_text())["session"].get("hoop")
    n0 = len(_hist(proj)["entries"])
    out = _batch(proj, CALLS)
    assert not out["isError"], out["content"][0]["text"]
    body = out["structuredContent"]
    assert body["undo_steps"] == 1 and body["history_entry"]
    h = _hist(proj)
    assert len(h["entries"]) == n0 + 1
    assert h["entries"][-1]["command"].startswith("batch: params_set (+3 more)")
    text = svg.read_text()
    assert 'row_spacing_mm="0.3"' in text and 'angle="45"' in text
    assert json.loads(proj.read_text())["session"]["hoop"]["name"] == "100x100"

    _cli("session", "undo", "--project", str(proj))
    assert svg.read_bytes() == svg0 or ('row_spacing_mm' not in svg.read_text()
                                         and 'angle="45"' not in svg.read_text())
    assert json.loads(proj.read_text())["session"].get("hoop") == hoop0
    # and redo brings all of it back
    _cli("session", "redo", "--project", str(proj))
    text = svg.read_text()
    assert 'row_spacing_mm="0.3"' in text and 'angle="45"' in text
    assert json.loads(proj.read_text())["session"]["hoop"]["name"] == "100x100"


def test_a_failing_call_rolls_everything_back(project):
    proj, svg = project
    before = (proj.read_bytes(), svg.read_bytes())
    calls = CALLS[:2] + [{"tool": "params_set",
                          "arguments": {"id": "nope", "stitch_type": "auto_fill"}}]
    out = _batch(proj, calls)
    assert out["isError"]
    assert out["structuredContent"]["failed_call"] == 2
    assert out["structuredContent"]["rolled_back"] is True
    assert (proj.read_bytes(), svg.read_bytes()) == before


def test_calls_are_checked_before_any_runs(project):
    proj, svg = project
    before = (proj.read_bytes(), svg.read_bytes())
    out = _batch(proj, CALLS[:1] + [{"tool": "params_set", "arguments": {"bogus": 1}}])
    assert out["isError"] and "call 1" in out["content"][0]["text"]
    assert (proj.read_bytes(), svg.read_bytes()) == before


@pytest.mark.parametrize("tool", ["session_undo", "document_open", "export_file",
                                  "font_set_field"])
def test_tools_a_rollback_cannot_cover_are_refused(project, tool):
    proj, _ = project
    out = _batch(proj, [{"tool": tool, "arguments": {}}])
    assert out["isError"] and "cannot run in a batch" in out["content"][0]["text"]
    assert tool not in batch_tool_names(SPECS)


def test_another_project_in_a_call_is_refused(project, tmp_path):
    proj, _ = project
    out = _batch(proj, [{"tool": "element_describe",
                         "arguments": {"project": str(tmp_path / "other.json")}}])
    assert out["isError"] and "batch's project" in out["content"][0]["text"]


def test_batch_over_mcp(project):
    pytest.importorskip("mcp")
    from mcp import Client

    from cli_anything_inkstitch.mcp_server import make_server
    proj, svg = project

    async def go():
        async with Client(make_server()) as c:
            tools = {t.name: t for t in (await c.list_tools()).tools}
            assert BATCH_TOOL in tools
            r = await c.call_tool(BATCH_TOOL, {"project": str(proj), "calls": CALLS[:2]})
            assert not r.is_error, r.content[0].text
            assert r.structured_content["undo_steps"] == 1
    asyncio.run(go())
    assert 'angle="45"' in svg.read_text()
