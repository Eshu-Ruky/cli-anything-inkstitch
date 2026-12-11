"""P6-8 gate: five personalized cap files from a name list.

Every Phase 6 feature, end to end, on the P5-4 SUMMIT logo:

1. P6-4  `params apply-style cap-structured` on the logo.
2. P6-6  `document resize --height-mm 35 --fabric cap`: the logo leaves room
         for 12 mm capitals (and a descender) under it inside the 53.3 mm
         structured-cap front,
         and its own SUMMIT letters stay over the 6.35 mm cap minimum.
3. P6-3  `brand create` (threads, primary + secondary font, 80 x 12 mm name
         box, cap context) and `brand apply` to the logo.
4. P6-1  `font batch --brand --template logo.svg --height-by cap`: one
         letter height for the set; the engine's Batch
         Lettering renders each name INTO the logo, centred under it.
5. P6-2  the name that won't fit the primary font at its minimum scale gets
         the measured suggestion; it is re-run in that font.
6. P6-5  per name: `brand apply` (the font's black snaps to brand navy),
         `validate lint` with the cap checks, `colorway export` in two
         colorways (DST + PES + threadlist).
P6-7 (own letters as a font) is not in the chain: the brand fonts are shipped
ones; its import path is covered by docs/evidence/P6-7.

Writes out/ (the cap files: <nnn-name>_<colorway>.dst/.pes + threadlists), sheet.png (every file drawn in its engine threadlist colours on a cap
colour), summary.json, names.txt. Run from the repo root:
    python docs/evidence/P6-8/run_gate.py
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "P5-4" / "out" / "summit.svg"
BRAND = "Summit Outfitters"
NAMES = ["Bo", "Jo Ann", "McKenzie", "Alexander", "Maximiliano Rodriguez"]
COLORWAYS = [("Original", ["Summit Navy=#0f4678@1843", "Summit Orange=#f38b1c@1955",
                           "Snow=#ecece6@1804"], "#2b2b2b"),
             ("On navy cap", ["Madeira Polyneon:1801", "Summit Orange=#f38b1c@1955",
                              "Sky=#8fb8de@1832"], "#1b2a4a")]
OUT = HERE / "out"
LOGO_H_MM, BOX_W_MM, BOX_H_MM, GAP_MM = 35.0, 80.0, 12.0, 3.0

_spec = importlib.util.spec_from_file_location("p65", HERE.parent / "P6-5" / "run_colorways.py")
p65 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(p65)


def cli(*args):
    r = subprocess.run([shutil.which("cli-anything-inkstitch"), "--json", *map(str, args)],
                       capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"{' '.join(map(str, args))}\n{r.stdout}\n{r.stderr}")
    return json.loads(r.stdout) if r.stdout.strip() else {}


def isolate(work: Path):
    """Brands/palettes into scratch dirs; shipped fonts stay visible (they are
    found under $XDG_CONFIG_HOME/inkscape/extensions)."""
    real = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "inkscape" / "extensions"
    (work / "xdg" / "inkscape").mkdir(parents=True)
    (work / "xdg" / "inkscape" / "extensions").symlink_to(real)
    os.environ["XDG_CONFIG_HOME"] = str(work / "xdg")
    os.environ["INKSCAPE_PROFILE_DIR"] = str(work / "inkscape")


def main():
    from PIL import Image, ImageDraw
    work = Path(tempfile.mkdtemp(prefix="p6-8-"))
    isolate(work)
    logo, proj = work / "logo.svg", work / "logo.json"
    shutil.copy(SRC, logo)
    cli("document", "open", "--project", proj, "--svg", logo)
    cli("document", "set-context", "--project", proj, "--cap-style", "structured",
        "--cap-frame", "standard", "--material", "structured twill cap")
    style = cli("params", "apply-style", "--project", proj, "--style", "cap-structured")
    resize = cli("document", "resize", "--project", proj, "--height-mm", LOGO_H_MM, "--fabric", "cap")
    cli("brand", "create", "--name", BRAND, *[a for t in COLORWAYS[0][1] for a in ("--thread", t)],
        "--font-primary", "TT Directors", "--font-secondary", "Bluenesia Satin",
        "--max-width-mm", BOX_W_MM, "--max-height-mm", BOX_H_MM,
        "--context", "cap_style=structured", "--context", "cap_frame=standard")
    for name, threads, _bg in COLORWAYS:
        cli("colorway", "add", "--brand", BRAND, "--name", name,
            *[a for t in threads for a in ("--thread", t)])
    cli("brand", "apply", "--project", proj, "--brand", BRAND)
    cli("document", "save", "--project", proj)

    names = HERE / "names.txt"
    names.write_text("\n".join(NAMES) + "\n", encoding="utf-8")
    first = cli("font", "batch", "--brand", BRAND, "--names", names, "--template", logo,
                "--gap-mm", GAP_MM, "--height-by", "cap", "--out-dir", work / "batch",
                "--formats", "svg,dst")
    rows = {r["name"]: {"svg": next(f for f in r["files"] if f.endswith(".svg")),
                        "font": first["font"], **{k: r[k] for k in (
                            "scale_pct", "fits", "width_mm", "height_mm")}}
            for r in first["names"]}
    retry = {}
    for r in first["names"]:
        if not r["fits"]:
            s = r["suggestions"][0]
            retry.setdefault(s["font"], []).append(r["name"])
            rows[r["name"]]["suggestion"] = s
    alt = {}
    for font, ns in retry.items():
        lst = work / f"retry_{font}.txt"
        lst.write_text("\n".join(ns) + "\n", encoding="utf-8")
        again = cli("font", "batch", "--font", font, "--names", lst, "--template", logo,
                    "--max-width-mm", BOX_W_MM, "--max-height-mm", BOX_H_MM, "--gap-mm", GAP_MM,
                    "--height-by", "cap", "--out-dir", work / f"batch_{font}", "--formats", "svg,dst")
        for r in again["names"]:
            alt[r["name"]] = {"svg": next(f for f in r["files"] if f.endswith(".svg")),
                              "font": again["font"], **{k: r[k] for k in (
                                  "scale_pct", "fits", "width_mm", "height_mm")}}

    def evaluate(stem: str, cand: dict) -> tuple[Path, dict]:
        d = work / stem
        d.mkdir()
        svg = d / f"{stem}.svg"
        shutil.copy(cand["svg"], svg)
        p = d / "p.json"
        cli("document", "open", "--project", p, "--svg", svg)
        snapped = cli("brand", "apply", "--project", p, "--brand", BRAND)["colors"]
        lint = cli("validate", "lint", "--project", p)
        # cap lettering rule (skill cap-digitizing; cap.py text_findings): name
        # columns under 2 mm sew on center walk only. The fonts carry contour
        # or zigzag underlay sized for flat goods.
        walk = [i for f in lint["warnings"] if f.get("check") == "cap_text_underlay"
                for i in f.get("ids", [])]
        for i in walk:
            cli("params", "apply-preset", "--project", p, "--id", i,
                "--preset", "cap-small-text-satin")
        if walk:
            lint = cli("validate", "lint", "--project", p)
        cand["center_walk_applied"] = len(walk)
        cand["snapped"] = [c for c in snapped if c["from"] != c["to"]]
        cand["lint"] = {"ok": lint["ok"], "errors": [e["message"] for e in lint["errors"]],
                        "warnings": [w["message"] for w in lint["warnings"]]}
        return p, cand

    tiles = {cw[0]: [] for cw in COLORWAYS}
    for i, name in enumerate(NAMES, start=1):
        stem = f"{i:03d}-{name.replace(' ', '_')}"
        p, row = evaluate(stem, rows[name])
        if name in alt:
            # A name over the box: the brand font sewn at its minimum is the
            # first choice (one font across the set) when it passes the cap
            # checks; the measured suggestion only when it doesn't, and only
            # if IT passes them (a box fit is not a cap fit).
            p2, cand = evaluate(stem + "_suggested", alt[name])
            row["suggestion"]["engine_render"] = {k: v for k, v in cand.items() if k != "svg"}
            if not row["lint"]["ok"] and cand["lint"]["ok"]:
                p, row = p2, {**cand, "suggestion": row["suggestion"], "primary_font": {
                    k: v for k, v in row.items() if k not in ("svg", "suggestion")}}
            row["chosen"] = row["font"]
        rows[name] = row
        d = p.parent
        exp = cli("colorway", "export", "--project", p, "--brand", BRAND,
                  "--formats", "dst,pes", "--out-dir", d / "out", "--threadlist")
        row["files"] = []
        for (cw, _t, bg), cwrow in zip(COLORWAYS, exp["colorways"]):
            for f in cwrow["files"]:
                row["files"].append({"colorway": cw, "file": Path(f["path"]).name})
            dst = Path(next(f["path"] for f in cwrow["files"] if f["path"].endswith(".dst")))
            dec = cli("validate", "decode", dst)
            row.setdefault("decoded", {})[cw] = {k: dec[k] for k in (
                "stitches", "trims", "color_changes", "longest_stitch_mm")} | {
                "width_mm": dec["bounding_box"]["width_mm"],
                "height_mm": dec["bounding_box"]["height_mm"]}
            cols = p65.block_colors(dst.with_name(dst.stem + "_threadlist.txt"))
            row["decoded"][cw]["blocks"] = cols
            tile = p65.draw(dst, cols, bg)
            ImageDraw.Draw(tile).text((10, 5), f"{name} / {cw}", fill="#ffffff")
            tiles[cw].append(tile)
            OUT.mkdir(exist_ok=True)
            for f in cwrow["files"]:
                shutil.copy(f["path"], OUT / Path(f["path"]).name)
        row.pop("svg", None)

    sheet = Image.new("RGB", (600 * len(NAMES), 600 * len(COLORWAYS)), "#ffffff")
    for r, (cw, _t, _b) in enumerate(COLORWAYS):
        for c, t in enumerate(tiles[cw]):
            sheet.paste(t, (600 * c, 600 * r))
    sheet.save(HERE / "sheet.png")
    summary = {"logo": {"style_changed": len(style["changed"]), "size_mm": resize["size_mm"],
                        "recalculated": resize["recalculated"]},
               "box_mm": [BOX_W_MM, BOX_H_MM], "gap_mm": GAP_MM,
               "template": {**first["template"], "path": "logo.svg (scratch copy)"}, "names": rows}
    (HERE / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    shutil.rmtree(work)
    for n in NAMES:
        r = rows[n]
        print(f"{n}: {r['font']} {r['scale_pct']} %, name {r['width_mm']} x {r['height_mm']} mm, "
              f"design {r['decoded']['Original']['width_mm']} x {r['decoded']['Original']['height_mm']}"
              f" mm, {r['decoded']['Original']['stitches']} st, lint ok={r['lint']['ok']}"
              f" warnings={len(r['lint']['warnings'])}")


if __name__ == "__main__":
    main()
