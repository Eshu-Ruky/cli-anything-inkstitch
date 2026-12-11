"""P7-9 gate: every Phase 7 tool on the reference designs, as a shop would chain them.

Per design: record the garment (context), apply the fabric (P7-1), add a
laydown on pile/stretch (P7-5; letter spacing first on small towel text),
overlap and knock out (P7-2, P7-3), sequence with branching (P7-4, --cap on
the cap), untrimmed connectors between letters (optimize-trims --lettering),
then lint, density, export, the
production worksheet (P7-6) and the realistic preview or cap mockup (P7-7).
round_patch is also grown to 150 mm and split for a 100x100 hoop (P7-8).
Every step's payload goes to summary.json; "before" is the reference as it is.

    python docs/evidence/P7-9/run_gate.py [out_dir]
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
REF = REPO / "tests" / "fixtures" / "reference"
CLI = [sys.executable, "-m", "cli_anything_inkstitch", "--json"]

RECIPES = {
    # design: (context args, fabric, laydown?, sequence args, picture)
    "cap_logo": (["--material", "cotton twill cap", "--stabilizer", "cap backing",
                  "--cap-style", "structured", "--cap-frame", "standard"],
                 "cap", False, ["--cap", "--branch"], "cap"),
    "round_patch": (["--material", "canvas twill", "--stabilizer", "tear-away",
                     "--set", "garment_color=#e8dcc0"],
                    "twill", False, ["--branch"], "flat"),
    "small_lettering": (["--material", "terry towel", "--stabilizer", "tear-away + topping",
                         "--set", "garment_color=#ffffff"],
                        "towel", True, ["--branch"], "flat"),
    "tight_curves": (["--material", "cotton jersey", "--stretch", "high",
                      "--stabilizer", "medium cut-away", "--set", "garment_color=#d9d9d9"], "knit", True, ["--branch"], "flat"),
    "wide_shape": (["--material", "fleece", "--stretch", "high",
                    "--stabilizer", "heavy cut-away", "--set", "garment_color=#1f2a44"], "fleece", True, ["--branch"], "flat"),
}


# letter spacing added for small text on pile (mm), P7-9 review
SPACING = {"small_lettering": [("text0", 0.4), ("text1", 0.6)]}   # 6 mm and 4 mm lines


def run(*a, check=True):
    r = subprocess.run([*CLI, *a], capture_output=True, text=True)
    if check and r.returncode:
        raise SystemExit(f"{a}: {r.stdout}{r.stderr}")
    try:
        return json.loads(r.stdout)
    except json.JSONDecodeError:
        return {"exit": r.returncode, "out": r.stdout[-500:], "err": r.stderr[-500:]}


def measure(proj, work, tag):
    dst = work / f"{tag}.dst"
    exp = run("export", "file", "--project", proj, "--format", "dst", "--out", str(dst),
              "--no-engine-check")
    from cli_anything_inkstitch.engine_output import decode_machine_file
    dec = decode_machine_file(str(dst))
    dens = run("preview", "density", "--project", proj, "--out", str(work / f"{tag}_d.png"))
    lint = run("validate", "lint", "--project", proj, check=False)
    findings = lint.get("findings", [])
    return {"stitches": exp.get("stitches"),
            "decoded": {k: dec.get(k) for k in ("stitches", "trims", "color_changes", "jumps",
                                                "longest_thread_mm", "bounding_box")
                        if k in dec},
            "density_peak": dens["peak_per_mm2"],
            "density_errors": sum(h["severity"] == "error" for h in dens["high"]),
            "lint_errors": sorted({f.get("rule") or f.get("code") or "?" for f in findings
                                   if f.get("severity") == "error"}),
            "lint_warnings": len([f for f in findings if f.get("severity") == "warning"]),
            "dst": str(dst)}


def gate_design(design, out, work):
    ctx, fabric, laydown, seq, picture = RECIPES[design]
    spacing = SPACING.get(design)
    svg = work / f"{design}.svg"
    shutil.copy(REF / f"{design}.svg", svg)
    proj = str(work / f"{design}.json")
    run("document", "open", "--project", proj, "--svg", str(svg))
    run("document", "set-context", "--project", proj, *ctx)   # garment colour for both renders
    row = {"before": measure(proj, work, f"{design}_before")}
    if picture == "flat":
        run("preview", "realistic", "--project", proj, "--out", str(out / f"{design}_before.png"))
    steps = {}
    d = run("document", "set-fabric", fabric, "--project", proj)
    steps["set_fabric"] = {"from": d["from"], "changed": len(d["recalculated"]),
                           "kept": d["kept_hand_set"]}
    if spacing:      # small text on pile: air between letters first (P7-9a)
        steps["letter_spacing"] = [run("tools", "letter-spacing", "--project", proj,
                                       "--id", line, "--add-mm", str(mm))["lines"][0]
                                   for line, mm in spacing]
    if laydown:
        steps["laydown"] = run("tools", "laydown", "--project", proj)["laydown"]
    d = run("tools", "auto-overlap", "--project", proj, check=False)
    steps["auto_overlap"] = {k: d.get(k) for k in ("grown", "skipped", "margin_mm", "error")
                             if k in d} or d
    d = run("tools", "auto-knockout", "--project", proj, check=False)
    steps["auto_knockout"] = {k: d.get(k) for k in ("cut", "removed", "not_worth_it",
                                                     "margin_mm", "error") if k in d} or d
    d = run("tools", "sequence", "--project", proj, *seq, check=False)
    steps["sequence"] = {k: d.get(k) for k in ("branched", "not_branched", "trims_removed",
                                               "moved", "order", "error") if k in d} or d
    d = run("tools", "optimize-trims", "--project", proj, "--lettering", check=False)
    steps["optimize_trims"] = {"routed": [(r["id"], r["next"], r["connector_mm"])
                                          for r in (d.get("lettering") or {}).get("routed", [])],
                               "stripped": d.get("stripped")}
    row["steps"] = steps
    row["after"] = measure(proj, work, f"{design}_after")
    ws = out / f"{design}_worksheet.pdf"
    d = run("export", "worksheet", "--project", proj, "--out", str(ws), check=False)
    row["worksheet"] = {k: d.get(k) for k in ("pages", "stitches", "threads", "warnings")
                        if k in d} or d
    if picture == "cap":
        d = run("preview", "cap-mockup", "--project", proj,
                "--out", str(out / f"{design}_cap_mockup.png"), check=False)
        row["mockup"] = {k: d.get(k) for k in ("findings", "warnings") if k in d} or d
    else:
        run("preview", "realistic", "--project", proj, "--out", str(out / f"{design}_after.png"))
    return row


def multihoop(out, work):
    svg = work / "big_patch.svg"
    shutil.copy(REF / "round_patch.svg", svg)
    proj = str(work / "big_patch.json")
    run("document", "open", "--project", proj, "--svg", str(svg))
    run("document", "set-fabric", "twill", "--project", proj)
    r = run("document", "resize", "--project", proj, "--width-mm", "150")
    d = run("multihoop", "split", "--project", proj, "--out-dir", str(out / "multihoop"),
            "--hoop", "100x100", "--format", "dst", check=False)
    return {"size_mm": r["size_mm"]["after"],
            "split": {k: d.get(k) for k in ("hoopings", "cuts", "warnings", "marks")
                      if k in d} or d}


def sheet(out, designs):
    from PIL import Image, ImageDraw
    tiles = []
    for d in designs:
        pair = [out / f"{d}_before.png", out / f"{d}_after.png"]
        if not pair[1].exists():
            pair = [out / f"{d}_cap_mockup.png"]
        ims = [Image.open(p).convert("RGB") for p in pair if p.exists()]
        h = 320
        ims = [im.resize((max(1, int(im.width * h / im.height)), h)) for im in ims]
        row = Image.new("RGB", (sum(i.width for i in ims) + 20 * len(ims), h + 30), "white")
        x = 10
        for im in ims:
            row.paste(im, (x, 25))
            x += im.width + 20
        ImageDraw.Draw(row).text((10, 5), d + ("  (before | after)" if len(ims) == 2 else ""),
                                 fill="black")
        tiles.append(row)
    W = max(t.width for t in tiles)
    im = Image.new("RGB", (W, sum(t.height for t in tiles)), "white")
    y = 0
    for t in tiles:
        im.paste(t, (0, y))
        y += t.height
    im.save(out / "sheet.png")


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "out"
    out.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="p7-9-"))
    summary = {}
    for design in RECIPES:
        summary[design] = gate_design(design, out, work)
        b, a = summary[design]["before"], summary[design]["after"]
        print(design, "stitches", b["stitches"], "->", a["stitches"], "trims",
              b["decoded"].get("trims"), "->", a["decoded"].get("trims"),
              "peak", b["density_peak"], "->", a["density_peak"], "lint", a["lint_errors"],
              flush=True)
    summary["multihoop_round_patch_150mm"] = multihoop(out, work)
    for row in summary.values():
        for k in ("before", "after"):
            if isinstance(row, dict) and k in row:
                row[k].pop("dst", None)
    (out / "summary.json").write_text(json.dumps(summary, indent=1, default=str))
    sheet(out, list(RECIPES))


if __name__ == "__main__":
    main()
