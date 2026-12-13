"""Ruky's review of the P9-1 demo (rectangle + circle fill): measure the
settings on the engine's own output, and check each measure on a control.

    python docs/evidence/P9-1-review/measure.py OUTDIR

Builds the demo design twice through `mcp serve` (engine defaults, then
Ruky's settings) and reads both DSTs with pyembroidery. Measures, per colour
block (block 0 = 30 x 20 mm rectangle, block 1 = 10 mm circle), breaking the
needle path at every jump/trim so no two stitches look adjacent across one:

* width along the stitch direction (rows are horizontal, angle 0): x extent;
  pull compensation should add ~2 x its value;
* underlay row spacing: underlay rows run at 90 deg (vertical); median gap
  between distinct x positions of vertical stitches > 1 mm long;
* travel: the longest stitch that is neither a top row (horizontal) nor an
  underlay row (vertical): bounded by running_stitch_length_mm;
* circle overshoot: how far needle points sit outside the 5 mm radius.
"""

import base64
import json
import math
import os
import statistics
import sys
from pathlib import Path

import anyio
import pyembroidery as pe
from mcp import Client
from mcp.client.stdio import StdioServerParameters

SVG = ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace" '
       'width="40mm" height="40mm" viewBox="0 0 40 40"><metadata><inkstitch_svg_version>4'
       '</inkstitch_svg_version></metadata><path id="sq" d="M5,5 H35 V25 H5 Z" '
       'style="fill:#1565c0;stroke:none"/><circle id="dot" cx="20" cy="32" r="5" '
       'style="fill:#e53935"/></svg>')

RUKY = {"fill_underlay": True, "fill_underlay_row_spacing_mm": 1.0,
        "running_stitch_length_mm": 2.0, "running_stitch_tolerance_mm": 0.1,
        "pull_compensation_mm": 0.2}


async def build(d: Path, extra: dict | None, fabric: str | None = None) -> None:
    d.mkdir(parents=True, exist_ok=True)
    (d / "d.svg").write_text(SVG)
    for f in ("p.json", "p.json.lock"):
        (d / f).unlink(missing_ok=True)
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "cli_anything_inkstitch", "--project", str(d / "p.json"), "mcp", "serve"],
        cwd=str(d), env=dict(os.environ))
    async with Client(params) as c:
        async def call(name, args):
            r = await c.call_tool(name, args)
            assert not r.is_error, r.content[0].text
            return r
        await call("document_open", {"svg": str(d / "d.svg")})
        args = {"ids": "sq,dot", "stitch_type": "auto_fill"}
        if extra:
            args["extra_options"] = extra
        await call("params_set", args)
        if fabric:
            await call("document_set_fabric", {"fabric": fabric})
        await call("export_file", {"format": "dst", "out": str(d / "o.dst")})
        r = await call("preview_stitch_sim", {"dst": str(d / "o.dst"), "out": str(d / "sim.png"),
                                              "width": 800, "height": 700})
        for x in r.content:
            if x.type == "image":
                (d / "from_mcp.png").write_bytes(base64.b64decode(x.data))


def runs(path: Path):
    """Per colour block, the stitch runs between jumps/trims (mm)."""
    pat = pe.read(str(path))
    blocks, cur, run = [], [], []
    for x, y, c in pat.stitches:
        c &= pe.COMMAND_MASK
        if c == pe.STITCH:
            run.append((x / 10.0, y / 10.0))
            continue
        if len(run) > 1:
            cur.append(run)
        run = []
        if c in (pe.COLOR_CHANGE, pe.END):
            if cur:
                blocks.append(cur)
            cur = []
    if len(run) > 1:
        cur.append(run)
    if cur:
        blocks.append(cur)
    return blocks


def segs(block):
    for run in block:
        for (x0, y0), (x1, y1) in zip(run, run[1:]):
            yield x0, y0, x1, y1


def measure(path: Path) -> dict:
    out = {}
    for name, block in zip(("rect", "circle"), runs(path)):
        pts = [p for run in block for p in run]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        vx = sorted({round(x0, 1) for x0, y0, x1, y1 in segs(block)
                     if abs(x1 - x0) < 0.05 and abs(y1 - y0) > 1.0})
        gaps = [b - a for a, b in zip(vx, vx[1:]) if b - a > 0.15]
        travel = [math.hypot(x1 - x0, y1 - y0) for x0, y0, x1, y1 in segs(block)
                  if abs(y1 - y0) > 0.05 and abs(x1 - x0) > 0.05]
        m = {"width_x_mm": round(max(xs) - min(xs), 2),
             "underlay_row_gap_mm": round(statistics.median(gaps), 2) if gaps else None,
             "longest_travel_mm": round(max(travel), 2) if travel else 0}
        if name == "circle":
            # centre from the vertical extent (pull comp works along x only)
            cy = (max(ys) + min(ys)) / 2
            cx = (max(xs) + min(xs)) / 2
            m["max_outside_r5_mm"] = round(max(math.hypot(x - cx, y - cy) for x, y in pts) - 5.0, 2)
        out[name] = m
    return out


def main(base: Path) -> None:
    cases = {"engine_defaults": (None, None), "ruky": (RUKY, None),
             "fabric_standard": (None, "standard")}
    res = {}
    for name, (extra, fabric) in cases.items():
        anyio.run(build, base / name, extra, fabric)
        res[name] = measure(base / name / "o.dst")
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/p91review"))
