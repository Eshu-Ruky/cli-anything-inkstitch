"""M-5a: undo works on a design of any size, and one command is one undo."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.errors import ProjectError
from cli_anything_inkstitch.history import (
    attr_diff,
    document_replace,
    join_patches,
    make_entry,
    metadata_diff,
    one_command,
    push,
)
from cli_anything_inkstitch.history_files import INLINE_XML_CHARS, history_dir
from cli_anything_inkstitch.project import ProjectFile
from cli_anything_inkstitch.svg.document import load_svg

needs_binary = pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
SHIPPED = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
NS = 'xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"'
FILL = ('<path id="f{i}" style="fill:#c62828;stroke:none" '
        'd="M {x},10 h 20 v 20 h -20 Z"/>')


def _cli(*args, code=0):
    r = CliRunner().invoke(root, ["--json", *map(str, args)])
    assert r.exit_code == code, r.output
    return json.loads(r.stdout)


def _project(tmp_path, *, kb=0):
    """Two squares, plus `kb` of drawing that never sews (a hidden <desc>)."""
    svg = tmp_path / "d.svg"
    svg.write_text(f'<svg {NS} width="200" height="100" viewBox="0 0 200 100">'
                   '<metadata><inkstitch:inkstitch_svg_version>4</inkstitch:inkstitch_svg_version></metadata>'
                   f'<desc>{"x" * 1024 * kb}</desc>'
                   + "".join(FILL.format(i=i, x=10 + 30 * i) for i in range(2)) + '</svg>')
    proj = tmp_path / "p.json"
    _cli("document", "open", "--project", proj, "--svg", svg)
    return proj, svg


def _doc(svg):
    """The document's elements and attributes, whatever the serialization."""
    return [(e.tag, dict(e.attrib), e.text) for e in load_svg(str(svg)).getroot().iter()]


def _files(proj):
    return sorted(f.name for f in history_dir(str(proj)).glob("*")) if history_dir(str(proj)).is_dir() else []


def _entries(proj):
    return json.loads(proj.read_text())["history"]["entries"]


@pytest.mark.parametrize("kb", [0, 400])
def test_a_whole_document_command_is_undone_and_redone(tmp_path, kb):
    """400 KB is over the old limit: `session undo` refused it. set-fabric also took two undos
    (the settings, then the fabric's name in the project)."""
    proj, svg = _project(tmp_path, kb=kb)
    n, before = len(_entries(proj)), _doc(svg)
    session = json.loads(proj.read_text())["session"]
    _cli("document", "set-fabric", "knit", "--project", proj)
    after = _doc(svg)
    assert after != before and len(_entries(proj)) == n + 1
    _cli("session", "undo", "--project", proj)
    assert _doc(svg) == before
    assert json.loads(proj.read_text())["session"] == session
    _cli("session", "redo", "--project", proj)
    assert _doc(svg) == after
    assert json.loads(proj.read_text())["session"] != session


def test_big_xml_is_kept_out_of_the_project_file_and_dropped_when_unused(tmp_path):
    proj, svg = _project(tmp_path, kb=400)
    _cli("document", "set-fabric", "knit", "--project", proj)
    assert len(_files(proj)) == 2 and proj.stat().st_size < 4 * INLINE_XML_CHARS
    _cli("document", "set-fabric", "towel", "--project", proj)
    assert len(_files(proj)) == 3                       # the state in between is one file
    _cli("session", "undo", "--project", proj)
    _cli("params", "set", "--project", proj, "--id", "f0", "--stitch-type", "auto_fill", "--angle=30")
    assert len(_files(proj)) == 2                       # the undone change can't come back
    _cli("session", "reset", "--project", proj)
    assert _files(proj) == []


def test_checkpoint_of_an_older_big_state(tmp_path):
    proj, svg = _project(tmp_path, kb=400)
    _cli("params", "set", "--project", proj, "--id", "f0", "--stitch-type", "auto_fill", "--angle=30")
    at, then = _entries(proj)[-1]["id"], _doc(svg)
    _cli("document", "set-fabric", "knit", "--project", proj)
    cp = _cli("session", "checkpoint", "create", "--project", proj, "-m", "x", "--at", at)["checkpoint"]
    _cli("session", "checkpoint", "restore", "--project", proj, "--id", cp["id"])
    assert _doc(svg) == then


def test_a_missing_file_is_named_and_nothing_changes(tmp_path):
    proj, svg = _project(tmp_path, kb=400)
    _cli("document", "set-fabric", "knit", "--project", proj)
    for f in history_dir(str(proj)).iterdir():
        f.unlink()
    was = svg.read_bytes(), proj.read_bytes()
    body = _cli("session", "undo", "--project", proj, code=ProjectError.exit_code)
    assert ".undo" in body["error"]["message"]
    assert (svg.read_bytes(), proj.read_bytes()) == was


def test_failed_mcp_batch_keeps_the_undo_it_dropped(tmp_path):
    """The first call replaces an undone change, so its file goes; the rollback needs it back."""
    from cli_anything_inkstitch.mcp_server import build_tool_specs, run_batch
    proj, svg = _project(tmp_path, kb=400)
    _cli("document", "set-fabric", "knit", "--project", proj)
    after = _doc(svg)
    _cli("session", "undo", "--project", proj)
    specs = {s.name: s for s in build_tool_specs()}
    out = asyncio.run(run_batch(specs, {"project": str(proj), "calls": [
        {"tool": "document_set_hoop", "arguments": {"name": "100x100"}},
        {"tool": "params_set", "arguments": {"id": "nope", "stitch_type": "auto_fill"}}]}))
    assert out["isError"] and out["structuredContent"]["rolled_back"]
    _cli("session", "redo", "--project", proj)
    assert _doc(svg) == after


# ---- joining the steps of one command ----

def _svgs(*names):
    return [f"<svg><{n}/></svg>" for n in names]


def test_whole_document_steps_become_one():
    a, b, c, d = _svgs("a", "b", "c", "d")
    edit = attr_diff("//x", {"k": None}, {"k": "1"})
    assert join_patches([document_replace(a, b), edit, document_replace(c, d)]) == document_replace(a, d)
    assert join_patches([edit, document_replace(a, b)])["patches"] == [edit, document_replace(a, b)]


def test_a_session_change_between_them_keeps_its_place():
    a, b, c, d = _svgs("a", "b", "c", "d")
    meta = metadata_diff({"collapse_len_mm": 3}, {"collapse_len_mm": 2})
    steps = [document_replace(a, b), meta, document_replace(c, d)]
    assert join_patches(steps)["patches"] == steps


def test_only_entries_of_the_same_command_are_joined():
    h = {"cursor": -1, "entries": []}

    def edit(i):
        push(h, make_entry(f"e{i}", attr_diff("//x", {"k": str(i)}, {"k": str(i + 1)})))
    edit(0)
    edit(1)                                             # outside a command: apart
    with one_command():
        edit(2)
        edit(3)
    with one_command():
        edit(4)
    assert [e["command"] for e in h["entries"]] == ["e0", "e1", "e2", "e4"]
    assert len(h["entries"][2]["patch"]["patches"]) == 2 and h["cursor"] == 3


def test_batches_of_one_mcp_server_are_separate_steps(tmp_path):
    """The server is itself one long CLI command (`mcp serve`)."""
    from cli_anything_inkstitch.mcp_server import build_tool_specs, run_batch
    proj, _ = _project(tmp_path)
    n = len(_entries(proj))
    specs = {s.name: s for s in build_tool_specs()}
    with one_command():
        for angle in (10, 20):
            calls = [{"tool": "params_set", "arguments": {
                "id": i, "stitch_type": "auto_fill", "extra_options": {"angle": angle}}} for i in ("f0", "f1")]
            out = asyncio.run(run_batch(specs, {"project": str(proj), "calls": calls}))
            assert not out["isError"], out
    assert len(_entries(proj)) == n + 2


@needs_binary
@pytest.mark.skipif(not SHIPPED.exists(), reason="DejaVu not installed")
def test_text_to_satin_is_one_undo(tmp_path):
    """One entry for the letters and one per routed letter before: a word took several undos."""
    proj, svg = _project(tmp_path)
    n, before = len(_entries(proj)), _doc(svg)
    _cli("tools", "text-to-satin", "--project", proj, "--font", SHIPPED, "--text", "EH", "--height-mm", 12)
    assert _doc(svg) != before and len(_entries(proj)) == n + 1
    _cli("session", "undo", "--project", proj)
    assert _doc(svg) == before
    assert ProjectFile.load(str(proj)).history["cursor"] == n - 1
