"""P9-2b: `doctor` — engine, schema, engine debug files, optional tools, and
an end-to-end smoke export judged by its content."""

from __future__ import annotations

import json
import os
import stat

import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root


def _doctor(*args):
    r = CliRunner().invoke(root, ["--json", *args, "doctor"])
    return r.exit_code, json.loads(r.output)


def _fake_engine(tmp_path):
    b = tmp_path / "bin" / "inkstitch"
    b.parent.mkdir()
    b.write_text("#!/bin/sh\nexit 0\n")
    b.chmod(b.stat().st_mode | stat.S_IEXEC)
    return b


def test_debug_ini_next_to_the_engine_is_an_error(tmp_path):
    b = _fake_engine(tmp_path)
    code, out = _doctor("--inkstitch-binary", str(b))
    dbg = next(c for c in out["checks"] if c["check"] == "debug_files")
    assert dbg["status"] == "ok"                       # control: nothing there
    (b.parent / "DEBUG.ini").write_text("[DEBUG]\n")
    code, out = _doctor("--inkstitch-binary", str(b))
    dbg = next(c for c in out["checks"] if c["check"] == "debug_files")
    assert dbg["status"] == "error" and code == 1 and out["ok"] is False
    (b.parent / "DEBUG.ini").unlink()
    (b.parent.parent / "DEBUG.toml").write_text("[DEBUG]\n")
    code, out = _doctor("--inkstitch-binary", str(b))
    dbg = next(c for c in out["checks"] if c["check"] == "debug_files")
    assert dbg["status"] == "warning" and "DEBUG.toml" in dbg["detail"]


def test_every_check_names_a_fix_when_not_ok(tmp_path):
    b = _fake_engine(tmp_path)
    _code, out = _doctor("--inkstitch-binary", str(b))
    for c in out["checks"]:
        assert c["status"] in ("ok", "warning", "error")
        if c["status"] != "ok":
            assert c.get("fix"), c


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
def test_smoke_export_reads_the_machine_file():
    r = CliRunner().invoke(root, ["--json", "doctor", "--smoke"])
    out = json.loads(r.output)
    smoke = next(c for c in out["checks"] if c["check"] == "smoke_export")
    assert smoke["status"] == "ok", smoke
    assert smoke["stitches"] > 100 and 19.0 <= smoke["width_mm"] <= 21.5


def test_smoke_with_a_broken_engine_fails(tmp_path):
    """Control: an 'engine' that exits 0 and writes nothing fails the smoke
    check (the engine exits 0 on errors, so the file is what is judged)."""
    b = _fake_engine(tmp_path)
    r = CliRunner().invoke(root, ["--json", "--inkstitch-binary", str(b), "doctor", "--smoke"])
    out = json.loads(r.output)
    smoke = next(c for c in out["checks"] if c["check"] == "smoke_export")
    assert smoke["status"] == "error" and r.exit_code == 1
