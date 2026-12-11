"""P7-1 evidence: Auto Fabric on every reference design.

For each design: the design as it is, then `document set-fabric` for each
fabric, exported to DST by the engine. summary.json gets stitch counts,
density peak, lint errors and what set-fabric changed or kept. Round trip:
detected fabric applied -> fleece -> back must give the same settings again
(as the engine reads them).
sheets/<design>.png draws as-is | twill | knit | fleece at one scale (8 px/mm).

    python docs/evidence/P7-1/run_fabric.py [out_dir]
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from lxml import etree

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
REF = REPO / "tests" / "fixtures" / "reference"
DESIGNS = ["cap_logo", "round_patch", "small_lettering", "tight_curves", "wide_shape"]
FABRICS = ["twill", "knit", "fleece", "cap"]
CLI = [sys.executable, "-m", "cli_anything_inkstitch", "--json"]
NS = "{http://inkstitch.org/namespace}"
DEFAULTS = {"zigzag_underlay": "false", "zigzag_spacing_mm": "0.4",
            "center_walk_underlay": "false", "contour_underlay": "false",
            "contour_underlay_inset_percent": "0"}


def run(*a, check=True):
    r = subprocess.run([*CLI, *a], capture_output=True, text=True)
    if check and r.returncode:
        raise SystemExit(r.stdout + r.stderr)
    return json.loads(r.stdout) if r.stdout.strip() else {}


def params(svg: Path) -> dict:
    out = {}
    for e in etree.parse(str(svg)).getroot().iter():
        if isinstance(e.tag, str) and e.get("id"):
            p = {k[len(NS):]: v for k, v in e.attrib.items() if k.startswith(NS)
                 and DEFAULTS.get(k[len(NS):]) != v}
            if p:
                out[e.get("id")] = p
    return out


def build(work: Path, design: str, fabric: str | None) -> dict:
    tag = f"{design}_{fabric or 'asis'}"
    svg = work / f"{tag}.svg"
    shutil.copy(REF / f"{design}.svg", svg)
    proj = str(work / f"{tag}.json")
    run("document", "open", "--project", proj, "--svg", str(svg))
    out = {}
    if fabric:
        d = run("document", "set-fabric", fabric, "--project", proj)
        out["set_fabric"] = {"from": d["from"], "elements": d["elements"],
                             "changed": len(d["recalculated"]),
                             "kept_hand_set": d["kept_hand_set"],
                             "unmanaged": d["unmanaged"]}
    dst = work / f"{tag}.dst"
    exp = run("export", "file", "--project", proj, "--format", "dst", "--out", str(dst),
              "--no-engine-check")
    dens = run("preview", "density", "--project", proj, "--out", str(work / f"{tag}_d.png"))
    lint = run("validate", "lint", "--project", proj, check=False)
    out.update({"dst": str(dst), "stitches": exp.get("stitches"),
                "density_peak_per_mm2": dens["peak_per_mm2"],
                "density_high": [h["severity"] for h in dens["high"]],
                "lint_errors": sorted({f.get("rule") or f.get("code") or "?"
                                       for f in lint.get("findings", [])
                                       if f.get("severity") == "error"})})
    return out


def round_trip(work: Path, design: str) -> bool:
    svg = work / f"{design}_rt.svg"
    shutil.copy(REF / f"{design}.svg", svg)
    proj = str(work / f"{design}_rt.json")
    run("document", "open", "--project", proj, "--svg", str(svg))
    # baseline: the detected fabric applied (Auto Fabric also adopts what was
    # never set, e.g. width-rule spacing on a satin left at the engine default)
    d = run("document", "set-fabric", "standard", "--project", proj, "--dry-run")
    run("document", "set-fabric", d["from"], "--project", proj)
    before = params(svg)
    run("document", "set-fabric", "fleece", "--project", proj)
    run("document", "set-fabric", d["from"], "--project", proj)
    return params(svg) == before


def main():
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE
    (out_dir / "sheets").mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="p7-1-"))
    summary = {}
    for design in DESIGNS:
        rows = {"asis": build(work, design, None)}
        for f in FABRICS:
            rows[f] = build(work, design, f)
        rows["round_trip_ok"] = round_trip(work, design)
        summary[design] = rows
        subprocess.run([sys.executable, str(REPO / "docs/evidence/P6-6/thread_render.py"), "8",
                        str(out_dir / "sheets" / f"{design}.png"),
                        *[rows[k]["dst"] for k in ("asis", "twill", "knit", "fleece")]],
                       check=True)
        print(design, {k: (v["stitches"], v["density_peak_per_mm2"])
                       for k, v in rows.items() if isinstance(v, dict)},
              "round trip", rows["round_trip_ok"])
    for rows in summary.values():
        for v in rows.values():
            if isinstance(v, dict):
                v.pop("dst", None)
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
