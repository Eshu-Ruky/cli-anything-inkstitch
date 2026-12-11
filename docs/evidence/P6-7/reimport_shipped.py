"""Re-import a shipped font one letter file at a time, then compare (P6-7).

Ground truth with a known answer: the engine renders each letter of a shipped
font to its own DST (so every file loses the font's baseline and spacing, as
hand-digitized letter files do). `font import` builds a font from them twice,
plain (per-letter bbox bottom on the baseline, 2 px gaps) and with --align.
Then the engine renders the same lines with all three fonts (Batch Lettering,
trim after every glyph) and each glyph is cut out of the DST at its trims.

* vertical: every glyph's top and bottom relative to the line's first H,
  compared with the shipped font (mm);
* spacing: the clearance between neighbouring letters (closest stitch
  points), and its spread over the test words.

Usage: python docs/evidence/P6-7/reimport_shipped.py FONT_DIR_NAME OUT_DIR
"""
import json
import math
import os
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

import pyembroidery

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.embroidery.batch import run_engine
from cli_anything_inkstitch.embroidery.lettering import _read_maybe_xz, shipped_fonts_dir

CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
WORDS = ["AVATAR", "Typography", "Hamburg", "jog", "LT", "Wave", "2049", "Yo", "fly", "quip"]


def stem(c):
    return f"Cap{c}" if c.isupper() else (f"Low{c.upper()}" if c.islower() else c)


def glyph_boxes(dst: bytes):
    """Stitch point sets per glyph (split at TRIM), in mm, y down."""
    p = tempfile.mktemp(suffix=".dst")
    Path(p).write_bytes(dst)
    pat = pyembroidery.read(p)
    os.unlink(p)
    segs, cur = [], []
    for x, y, cmd in pat.stitches:
        c = cmd & pyembroidery.COMMAND_MASK
        if c == pyembroidery.TRIM:
            if cur:
                segs.append(cur)
            cur = []
        elif c == pyembroidery.STITCH:
            cur.append((x / 10, y / 10))
    if cur:
        segs.append(cur)
    return segs


def bbox(pts):
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def clearance(a, b):
    """Closest distance between two stitch point sets (mm), on a 0.2 mm grid sample."""
    ax = max(p[0] for p in a)
    a2 = [p for p in a if p[0] > ax - 6]
    bx = min(p[0] for p in b)
    b2 = [p for p in b if p[0] < bx + 6]
    return min(math.dist(p, q) for p in a2[::2] for q in b2[::2])


def render(binary, font_name, texts):
    files = run_engine(binary, texts, font_name, 100, ["dst"], "left", "glyph")
    return [glyph_boxes(files[i]["dst"]) for i in range(len(texts))]


def main(font_key, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    binary = discover()
    src = shipped_fonts_dir(binary) / font_key
    meta = json.loads(_read_maybe_xz(src / "font.json"))
    have = [c for c in CHARS if c in (meta.get("glyphs") or CHARS)]
    home = Path(tempfile.mkdtemp())
    fonts = home / ".inkstitch" / "fonts"
    fonts.mkdir(parents=True)
    letters = home / "letters"
    letters.mkdir()
    files = run_engine(binary, have, meta["name"], 100, ["dst"], "left", "off")
    for i, c in enumerate(have):
        (letters / f"{stem(c)}.dst").write_bytes(files[i]["dst"])
    names = {"shipped": meta["name"]}
    reports = {}
    for kind, extra in (("plain", []), ("aligned", ["--align"])):
        name = f"P67 {font_key} {kind}"
        r = subprocess.run([sys.executable, "-m", "cli_anything_inkstitch", "--json", "font", "import",
                            "--name", name, "--source-dir", str(letters),
                            "--output-dir", str(fonts / f"p67_{kind}"), *extra],
                           capture_output=True, text=True, check=True)
        reports[kind] = json.loads(r.stdout)
        names[kind] = name
    os.environ["HOME"] = str(home)            # engine font path ~/.inkstitch/fonts (lib/lettering/paths.py)
    line = "H" + "".join(have)
    texts = [line, *[w for w in WORDS if all(ch in have for ch in w)]]
    result = {"font": font_key, "letters": len(have)}
    rendered = {}
    for kind, name in names.items():
        segs = render(binary, name, texts)
        rendered[kind] = segs
        if len(segs[0]) != len(line):
            result[f"{kind}_warning"] = f"line split into {len(segs[0])} glyphs, expected {len(line)}"
    # vertical: per glyph top/bottom relative to the first H
    def rel(segs):
        h = bbox(segs[0])
        return [(bbox(s)[1] - h[1], bbox(s)[3] - h[3]) for s in segs[1:]]
    truth = rel(rendered["shipped"][0])
    for kind in ("plain", "aligned"):
        got = rel(rendered[kind][0])
        if len(got) != len(truth):
            continue
        errs = {c: round(max(abs(g[0] - t[0]), abs(g[1] - t[1])), 2)
                for c, g, t in zip(have, got, truth)}
        result[f"{kind}_baseline_error_mm"] = {
            "median": round(statistics.median(errs.values()), 2),
            "max": max(errs.values()),
            "over_0.5mm": {c: e for c, e in errs.items() if e > 0.5}}
    # spacing: clearances between neighbours in the test words
    for kind in names:
        cl = []
        widths = []
        for segs in rendered[kind][1:]:
            boxes = [bbox(s) for s in segs]
            widths.append(round(boxes[-1][2] - boxes[0][0], 1))
            cl += [clearance(a, b) for a, b in zip(segs, segs[1:])]
        result[f"{kind}_clearance_mm"] = {
            "median": round(statistics.median(cl), 2),
            "min": round(min(cl), 2), "max": round(max(cl), 2),
            "spread_sd": round(statistics.pstdev(cl), 2)}
        result[f"{kind}_word_widths_mm"] = dict(zip(texts[1:], widths))
    result["align_report"] = {k: reports["aligned"]["align"][k]
                              for k in ("bands_mm", "gap_mm", "word_space_mm", "kerning_pairs", "kept", "warnings")}
    (out / "result.json").write_text(json.dumps(result, indent=1))
    draw(rendered, texts, names, out / f"{font_key}_compare.png")
    print(json.dumps(result, indent=1))


def draw(rendered, texts, names, path):
    from PIL import Image, ImageDraw
    scale = 8                               # px per mm
    rows = []
    for kind in names:
        for t, segs in zip(texts, rendered[kind]):
            rows.append((kind, t, segs))
    # lay rows out: line text at top, then words in a row per font
    blocks = []
    for kind in names:
        line = rendered[kind][0]
        words = rendered[kind][1:]
        blocks.append((kind, [(texts[0], line)], list(zip(texts[1:], words))))
    width_mm = 0
    for _, lines, words in blocks:
        width_mm = max(width_mm, *(bbox(sum(l, []))[2] - bbox(sum(l, []))[0] for _, l in lines),
                       sum(bbox(sum(w, []))[2] - bbox(sum(w, []))[0] + 8 for _, w in words))
    W = int(width_mm * scale) + 40
    row_h = 40 * scale
    img = Image.new("RGB", (W, row_h * 2 * len(blocks) + 20), "white")
    d = ImageDraw.Draw(img)
    from PIL import ImageFont
    label_font = ImageFont.load_default(size=60)
    y = 10
    for kind, lines, words in blocks:
        d.text((W - 400, y), kind, fill="red", font=label_font)
        for row in (lines, words):
            x0 = 20
            for text, segs in row:
                allp = sum(segs, [])
                bx = bbox(allp)
                # the row's baseline: the foot of its first letter with a flat foot
                ref = next((i for i, ch in enumerate(text.replace(" ", ""))
                            if ch in "HILEFTMNKXZhiklmnrxz1247" and i < len(segs)), 0)
                foot = bbox(segs[ref])[3]
                base = y + 30 * scale
                for s in segs:
                    pts = [((px - bx[0]) * scale + x0, (py - foot) * scale + base) for px, py in s]
                    if len(pts) > 1:
                        d.line(pts, fill="black", width=1)
                d.line([(x0, base), (x0 + (bx[2] - bx[0]) * scale, base)], fill=(80, 160, 255))
                x0 += (bx[2] - bx[0] + 8) * scale
            y += row_h
    img.save(path)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
