"""Ruky's review of the P9-1 demo, on the engine's plan (CLAUDE.md rule 3).

The standard fabric now gives fills 1.0 mm underlay rows (engine default:
3 x the 0.25 mm row spacing = 0.75), 0.2 mm pull compensation and 2.0 mm
travel stitches (default 2.5). Same design exported with and without
`document set-fabric standard`; the measures are checked on the control
first (defaults read 0.75 mm underlay rows and a 30 mm rectangle).
Full measurement: docs/evidence/P9-1-review/measure.py.
"""

from __future__ import annotations

import json
import math
import statistics

import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root

SVG = ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace" '
       'width="40mm" height="40mm" viewBox="0 0 40 40"><metadata><inkstitch_svg_version>4'
       '</inkstitch_svg_version></metadata><path id="sq" d="M5,5 H35 V25 H5 Z" '
       'inkstitch:auto_fill="True" style="fill:#1565c0;stroke:none"/></svg>')


def _run(*args):
    r = CliRunner().invoke(root, ["--json", *args])
    assert r.exit_code == 0, r.output
    return json.loads(r.output)


def _export(tmp_path, name, fabric):
    d = tmp_path / name
    d.mkdir()
    (d / "d.svg").write_text(SVG)
    proj = str(d / "p.json")
    _run("document", "open", "--project", proj, "--svg", str(d / "d.svg"))
    if fabric:
        _run("document", "set-fabric", fabric, "--project", proj)
    _run("export", "file", "--project", proj, "--format", "dst", "--out", str(d / "o.dst"),
         "--no-engine-check")
    return d / "o.dst"


def _measure(path):
    import pyembroidery as pe
    runs, run = [], []
    for x, y, c in pe.read(str(path)).stitches:
        if c & pe.COMMAND_MASK == pe.STITCH:
            run.append((x / 10.0, y / 10.0))
        else:                      # break at jumps/trims: no fake adjacency
            if len(run) > 1:
                runs.append(run)
            run = []
    if len(run) > 1:
        runs.append(run)
    segs = [(a, b) for r in runs for a, b in zip(r, r[1:])]
    xs = [p[0] for r in runs for p in r]
    vx = sorted({round(a[0], 1) for a, b in segs
                 if abs(b[0] - a[0]) < 0.05 and abs(b[1] - a[1]) > 1.0})
    gaps = [q - p for p, q in zip(vx, vx[1:]) if q - p > 0.15]
    travel = [math.dist(a, b) for a, b in segs
              if abs(b[0] - a[0]) > 0.05 and abs(b[1] - a[1]) > 0.05]
    return {"width": max(xs) - min(xs), "underlay_gap": statistics.median(gaps),
            "travel": max(travel)}


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
def test_standard_fabric_fill_settings_reach_the_plan(tmp_path, monkeypatch):
    import os
    src = os.path.join(os.path.dirname(__file__), "..", "inkstitch")
    if not os.path.isdir(os.path.join(src, "lib")):
        pytest.skip("engine source not checked out (needed for the full param schema)")
    monkeypatch.setenv("INKSTITCH_SOURCE", src)
    _run("schema", "extract")
    control = _measure(_export(tmp_path, "control", None))
    assert control["underlay_gap"] == pytest.approx(0.75, abs=0.06)   # 3 x 0.25
    assert control["width"] == pytest.approx(30.0, abs=0.15)
    std = _measure(_export(tmp_path, "standard", "standard"))
    assert std["underlay_gap"] == pytest.approx(1.0, abs=0.06)
    assert std["travel"] <= 2.1 < control["travel"]
    assert std["width"] > control["width"] + 0.3        # pull comp along the rows
