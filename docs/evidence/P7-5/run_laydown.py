"""P7-5 evidence: a laydown under the reference lettering and logo, on towel.

For small_lettering and cap_logo: set-fabric towel, then tools laydown (grid,
the towel preset) and open; exported to DST by the engine. sheet.png draws
towel-without | towel+grid | towel+open per design, the laydown in its own
light colour so it can be seen under the design (8 px/mm, whole design).

    python docs/evidence/P7-5/run_laydown.py [out_dir]
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pyembroidery
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
REF = REPO / "tests" / "fixtures" / "reference"
CLI = [sys.executable, "-m", "cli_anything_inkstitch", "--json"]


def run(*a):
    r = subprocess.run([*CLI, *a], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(r.stdout + r.stderr)
    return json.loads(r.stdout)


def build(work, design, style):
    tag = f"{design}_{style or 'none'}"
    svg = work / f"{tag}.svg"
    shutil.copy(REF / f"{design}.svg", svg)
    proj = str(work / f"{tag}.json")
    run("document", "open", "--project", proj, "--svg", str(svg))
    run("document", "set-fabric", "towel", "--project", proj)
    out = {}
    if style:
        # a light thread for the picture only, so the laydown shows under the design
        out["laydown"] = run("tools", "laydown", "--project", proj, "--style", style,
                             "--color", "#e0c060")["laydown"]
    dst = work / f"{tag}.dst"
    exp = run("export", "file", "--project", proj, "--format", "dst", "--out", str(dst),
              "--no-engine-check")
    dens = run("preview", "density", "--project", proj, "--out", str(work / f"{tag}_d.png"))
    out.update({"dst": str(dst), "stitches": exp.get("stitches"),
                "density_peak_per_mm2": dens["peak_per_mm2"]})
    return out


def draw(rows, out, px=8.0):
    global ld_first
    pats = [pyembroidery.read(r["dst"]) for r in rows]
    boxes = [p.bounds() for p in pats]
    k = px / 10
    W = int(sum((b[2] - b[0]) * k + 40 for b in boxes)) + 20
    H = int(max((b[3] - b[1]) * k for b in boxes)) + 40
    im = Image.new("RGB", (W, H), (60, 60, 70))
    d = ImageDraw.Draw(im)
    ox = 20
    for p, b, r in zip(pats, boxes, rows):
        ld_first = "laydown" in r
        # DST carries no colours: block 0 is the laydown when there is one
        cols = [(224, 192, 96), (200, 40, 40), (40, 90, 200), (40, 150, 70)] if ld_first \
            else [(200, 40, 40), (40, 90, 200), (40, 150, 70)]
        cur, ci = None, 0
        for x, y, c in p.stitches:
            c &= pyembroidery.COMMAND_MASK
            if c == pyembroidery.STITCH:
                if cur is not None:
                    d.line([(ox + (cur[0] - b[0]) * k, 20 + (cur[1] - b[1]) * k),
                            (ox + (x - b[0]) * k, 20 + (y - b[1]) * k)],
                           fill=cols[ci % len(cols)], width=max(1, round(0.38 * px)))
                cur = (x, y)
            elif c == pyembroidery.JUMP:
                cur = (x, y)
            elif c == pyembroidery.TRIM:
                cur = None
            elif c == pyembroidery.COLOR_CHANGE:
                ci += 1
                cur = None
        ox += int((b[2] - b[0]) * k + 40)
    im.save(out)


def main():
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE
    out_dir.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="p7-5-"))
    summary = {}
    for design in ("small_lettering", "cap_logo"):
        rows = {s or "none": build(work, design, s) for s in (None, "grid", "open")}
        draw(list(rows.values()), out_dir / f"{design}.png")
        for r in rows.values():
            r.pop("dst")
        summary[design] = rows
        print(design, {k: (v["stitches"], v["density_peak_per_mm2"]) for k, v in rows.items()})
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
