"""P6-6 evidence: resize every reference design to 0.5x and 2x.

For each design and scale: `document resize` (recalculated) and
`document resize --no-recalc` (geometry only), both exported to DST by the
engine; stitch count, density peak and the resize payload go to summary.json.
sheets/<design>.png draws the 0.5x, 1x and 2x recalculated DSTs at ONE
scale (6 px/mm) so the sizes compare honestly: density must look the same.

    python docs/evidence/P6-6/run_resize.py [out_dir]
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
DESIGNS = ["cap_logo", "round_patch", "small_lettering", "tight_curves", "wide_shape"]
SCALES = [0.5, 2.0]
CLI = [sys.executable, "-m", "cli_anything_inkstitch", "--json"]


def run(*a):
    r = subprocess.run([*CLI, *a], capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


def build(work: Path, design: str, scale: float | None, recalc: bool) -> dict:
    tag = f"{design}_{scale or 1:g}{'' if recalc else '_norecalc'}"
    svg = work / f"{tag}.svg"
    shutil.copy(REF / f"{design}.svg", svg)
    proj = str(work / f"{tag}.json")
    run("document", "open", "--project", proj, "--svg", str(svg))
    out = {}
    if scale:
        out["resize"] = run("document", "resize", "--project", proj, "--scale", str(scale),
                            *([] if recalc else ["--no-recalc"]))
    dst = work / f"{tag}.dst"
    exp = run("export", "file", "--project", proj, "--format", "dst", "--out", str(dst),
              "--no-engine-check")
    dens = run("preview", "density", "--project", proj, "--out", str(work / f"{tag}_d.png"))
    out.update({"dst": str(dst), "stitches": exp.get("stitches"),
                "density_peak_per_mm2": dens["peak_per_mm2"],
                "density_high": [h["severity"] for h in dens["high"]]})
    return out


def sheet(dsts: list[str], out: Path, px_per_mm: float = 6.0) -> None:
    pats = [pyembroidery.read(f) for f in dsts]
    boxes = [p.bounds() for p in pats]
    k = px_per_mm / 10.0                       # DST units are 0.1 mm
    W = int(sum((b[2] - b[0]) * k + 40 for b in boxes))
    H = int(max((b[3] - b[1]) * k for b in boxes) + 40)
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)
    cols = [(200, 30, 30), (30, 30, 200), (20, 140, 20), (150, 80, 0)]
    ox = 20
    for p, b in zip(pats, boxes):
        cur, ci = None, 0
        for x, y, c in p.stitches:
            c &= pyembroidery.COMMAND_MASK
            if c == pyembroidery.STITCH:
                if cur is not None:
                    d.line([(ox + (cur[0] - b[0]) * k, 20 + (cur[1] - b[1]) * k),
                            (ox + (x - b[0]) * k, 20 + (y - b[1]) * k)], fill=cols[ci % 4])
                cur = (x, y)
            elif c == pyembroidery.JUMP:
                cur = (x, y)
            elif c == pyembroidery.TRIM:
                cur = None
            elif c == pyembroidery.COLOR_CHANGE:
                ci, cur = ci + 1, None
        ox += int((b[2] - b[0]) * k + 40)
    im.save(out)


def main() -> None:
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE
    (out_dir / "sheets").mkdir(parents=True, exist_ok=True)
    summary = {}
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        for design in DESIGNS:
            res = {"1": build(work, design, None, True)}
            for s in SCALES:
                res[f"{s:g}"] = build(work, design, s, True)
                res[f"{s:g}_norecalc"] = build(work, design, s, False)
            sheet([res["0.5"]["dst"], res["1"]["dst"], res["2"]["dst"]],
                  out_dir / "sheets" / f"{design}.png")
            for v in res.values():
                v.pop("dst")
                r = v.get("resize")
                if r:
                    v["resize"] = {k: r[k] for k in ("scale", "size_mm", "fabric", "recalculated",
                                                    "kept_hand_set", "unmanaged", "type_advice",
                                                    "warnings")}
            summary[design] = res
            print(design, {k: (v["stitches"], v["density_peak_per_mm2"]) for k, v in res.items()})
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
