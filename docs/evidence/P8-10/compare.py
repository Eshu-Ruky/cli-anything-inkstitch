"""P8-10 evidence: import a machine file, re-sew it with the engine, and draw
the whole design three ways side by side -- the file as the engine read it,
the imported elements as vectors, the engine's re-plan of those elements.

    python docs/evidence/P8-10/compare.py OUT_DIR FILE [FILE ...]

Writes OUT_DIR/<stem>_compare.png and OUT_DIR/summary.json (the import
payload and the re-plan check per file).
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

from cli_anything_inkstitch.binary import discover, run_extension
from cli_anything_inkstitch.embroidery import machine_import as mi
from cli_anything_inkstitch.embroidery.needle_path import read_pattern, thread_blocks

S = 8   # px per mm


def _canvas(bounds, title):
    x0, y0, x1, y1 = bounds
    im = Image.new("RGB", (int((x1 - x0) * S) + 20, int((y1 - y0) * S) + 40), "white")
    d = ImageDraw.Draw(im, "RGBA")
    d.text((10, 8), title, fill="black")
    return im, d


def _xy(p, bounds):
    return ((p[0] - bounds[0]) * S + 10, (p[1] - bounds[1]) * S + 30)


def _shade(hexc):
    """Light threads drawn darker so they show on white (as the engine does)."""
    r, g, b = (int(hexc[i:i + 2], 16) for i in (1, 3, 5))
    if r + g + b > 600:
        r, g, b = r // 2, g // 2, b // 2
    return (r, g, b, 255)


def draw_thread(blocks, bounds, title):
    im, d = _canvas(bounds, title)
    for b in blocks:
        c = _shade(b.get("color") or "#000000")
        for a, e, k in b["segments"]:
            if k != "jump":
                d.line([_xy(a, bounds), _xy(e, bounds)], fill=c, width=1)
    return im


def draw_elements(svg_path, origin_px, bounds, title):
    im, d = _canvas(bounds, title + "  (blue fill, red satin rails, green running, black manual)")
    from lxml import etree
    col = {"satin": (220, 50, 50, 255), "running": (30, 150, 30, 255),
           "manual": (0, 0, 0, 255)}
    for p in etree.parse(str(svg_path)).iter("{http://www.w3.org/2000/svg}path"):
        kind = (p.get("id") or "").split("_")[0]
        subs = []
        for sp in re.split(r"(?=M)", p.get("d") or ""):
            n = [float(v) for v in re.findall(r"-?[\d.]+(?:e-?\d+)?", sp)]
            if len(n) >= 4:
                subs.append([_xy(((n[i] - origin_px[0]) / mi.PX_PER_MM,
                                  (n[i + 1] - origin_px[1]) / mi.PX_PER_MM), bounds)
                             for i in range(0, len(n) - 1, 2)])
        if kind == "fill":
            for s in subs:
                d.polygon(s, fill=(60, 120, 220, 90), outline=(20, 60, 160, 255))
        elif kind in col:
            for s in subs:
                d.line(s, fill=col[kind], width=2)
    return im


def main(out_dir: str, files: list[str]) -> None:
    binary = discover()
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    summary = {}
    for f in files:
        tree, payload = mi.import_machine_file(binary, f)
        ref = payload.pop("_reference")
        with tempfile.TemporaryDirectory() as td:
            svg = Path(td) / "imported.svg"
            tree.write(str(svg), xml_declaration=True, encoding="utf-8")
            check = mi.replan_check(binary, str(svg), ref)
            dst = Path(td) / "replan.dst"
            dst.write_bytes(run_extension(binary, "output", str(svg), args={"format": "dst"},
                                          capture_stdout=True))
            new = thread_blocks(read_pattern(str(dst)), "dst")
            for b, r in zip(new, ref):
                b["color"] = r["color"]
            pts = [p for b in ref for s in b["segments"] for p in s[:2]]
            bounds = (min(p[0] for p in pts) - 2, min(p[1] for p in pts) - 2,
                      max(p[0] for p in pts) + 2, max(p[1] for p in pts) + 2)
            ims = [draw_thread(ref, bounds, f"{Path(f).name}: the file"),
                   draw_elements(svg, payload["origin_px"], bounds, "imported elements"),
                   draw_thread(new, bounds, "imported elements re-sewn by the engine")]
        W = sum(i.width for i in ims)
        sheet = Image.new("RGB", (W, max(i.height for i in ims)), "white")
        x = 0
        for i in ims:
            sheet.paste(i, (x, 0))
            x += i.width
        sheet.save(out / f"{Path(f).stem}_compare.png")
        summary[Path(f).name] = {"elements": payload["elements"], "absorbed": payload["absorbed"],
                                 "colors": payload["colors"], "check": check}
        print(Path(f).name, payload["elements"], {k: check[k] for k in
                                                  ("outline_within_0_5mm", "outline_p95_mm", "thread_ratio", "holes_mm2", "excess_mm2")})
    (out / "summary.json").write_text(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
