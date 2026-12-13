"""Letter census (P9-2j): every letter and digit of a fixed font list, planned as satin at 8 and 15 mm,
with per-letter fault counts and a ratchet file that fails any letter that gets worse.

The suite's word cases (regress/cases.json) judge a planner change by totals; a junction change that
fixes one letter and breaks another nets to zero there. The census names the letter.

Everything here is plan-level (glyph_columns.plan_text, no engine run), so the whole census takes
minutes, not hours. Each fault is a measure already checked against the engine or against letters
judged by eye (docs/evidence/P9-2j/NOTES.md):

* ``filled``: the letter falls back to fill (plan_text says it can't be satin).
* ``folds``: top-layer stitches of one open column that cross, from trace/satin_sim.py, the engine's
  satin zigzag re-done from the plan (matched the engine on 175 of 181 open-column letters, P1-26c).
  Rings are left out: their seam overlaps by design (columns.RING_OVERLAP_MM, P1-26 README), and
  there satin_sim matched the engine on only 4 of 8.
* ``bare_pct``: % of the glyph no column covers (glyph_columns.plan_quality).
* ``off_pct``: % of the columns' area outside the glyph, against the glyph's area.
* ``piled``: the widest overlap of two columns, in squares of their widths (plan_quality).
* ``seams``: hard seams, one stroke sewn as two columns (column_checks.seams).
* ``fans``: stitches radiating from a point (column_checks.fans).
* ``travel_mm``: straight travel between columns that lies on bare cloth (exposed_travel_mm).

A filled letter has no satin measures (None). Lower is better for every fault.
"""

from __future__ import annotations

import json
import string
from pathlib import Path
from typing import Any, Callable

CHARS = string.ascii_uppercase + string.ascii_lowercase + string.digits
SIZES_MM = (8.0, 15.0)
FAULTS = ("filled", "folds", "bare_pct", "off_pct", "piled", "seams", "fans", "travel_mm")
# How much a measure may rise before the letter counts as worse. Counts are strict; the areas and the
# travel carry float noise from planning one glyph (P1-27: the planner is not translation-invariant).
SLACK = {"filled": 0, "folds": 0, "seams": 0, "fans": 0,
         "bare_pct": 0.5, "off_pct": 0.5, "piled": 0.05, "travel_mm": 0.5}

_REPO_FONTS = Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "fonts"
_SYSTEM = ("/usr/share/fonts", "/usr/local/share/fonts", str(Path.home() / ".fonts"),
           "/Library/Fonts", "C:/Windows/Fonts")
# The fixed font list, by file name. The repo's own fixtures come first (always present, so CI has
# a census); the rest are common Linux packages (fonts-dejavu, fonts-liberation, fonts-freefont-ttf,
# fonts-crosextra-caladea, fonts-inter, fonts-urw-base35) and are skipped where not installed.
FONTS = ("Lato-Regular.ttf", "Lato-Black.ttf", "Lora[wght].ttf",
         "DejaVuSans-Bold.ttf", "DejaVuSerif.ttf", "LiberationSans-Bold.ttf",
         "LiberationSerif-Regular.ttf", "FreeSans.ttf", "Caladea-Regular.ttf",
         "Inter-Bold.otf", "Inter-Regular.otf", "C059-Bold.otf", "NimbusSans-Bold.otf")
BASELINE = Path(__file__).with_name("census_baseline.json")


def find_font(name: str) -> Path | None:
    p = _REPO_FONTS / name
    if p.exists():
        return p
    for root in _SYSTEM:
        r = Path(root)
        if r.is_dir():
            for hit in r.rglob(name):
                return hit
    return None


def letter_faults(lt) -> dict[str, Any]:
    """The census faults of one planned letter (glyph_columns.PlannedLetter, after plan_text)."""
    from cli_anything_inkstitch.trace import glyph_columns as gc
    from cli_anything_inkstitch.trace import satin_sim

    if not lt.ok or not lt.columns:
        return {"filled": 1, **{k: None for k in FAULTS[1:]}, "columns": 0}
    from shapely.ops import unary_union

    q = gc.plan_quality(lt)
    sr = gc.seam_report(lt)
    glyph = gc.glyph_polygon(lt.contours)
    cover = unary_union([gc.column_shape(c) for c in lt.columns])
    off = cover.difference(glyph).area / glyph.area * 100 if glyph is not None and glyph.area > 0 else 0.0
    return {"filled": 0,
            "folds": sum(satin_sim.column_crossings(c) for c in lt.columns if not c.closed),
            "bare_pct": round(q["bare_pct"], 1),
            "off_pct": round(off, 1),
            "piled": round(q["overlap_squares"], 2),
            "seams": sr["hard_seams"],
            "fans": sr["fans"],
            "travel_mm": round(gc.exposed_travel_mm(lt), 1),
            "columns": len(lt.columns)}


def run_census(fonts=FONTS, sizes=SIZES_MM, chars: str = CHARS,
               log: Callable[[str], None] | None = None, keep_plans: bool = False) -> dict:
    """{"fonts": {font: {size: {char: faults}}}, "missing": [font names not found]}. With
    keep_plans, each letter's columns and outline ride along under "_plan" for the contact sheet."""
    from cli_anything_inkstitch.trace import glyph_columns as gc

    out: dict[str, Any] = {"fonts": {}, "missing": []}
    for name in fonts:
        path = find_font(name)
        if path is None:
            out["missing"].append(name)
            continue
        f = gc.static_font(str(path), None)
        per = out["fonts"].setdefault(name, {})
        for h in sizes:
            row = per.setdefault(f"{h:g}", {})
            for ch in chars:
                try:
                    (lt,) = gc.plan_text(f, ch, h)
                except Exception as e:  # noqa: BLE001 - a glyph the font lacks, or a planner error
                    row[ch] = {"error": f"{type(e).__name__}: {str(e)[:80]}"}
                    continue
                row[ch] = letter_faults(lt)
                if keep_plans:
                    row[ch]["_plan"] = {"contours": lt.contours,
                                        "columns": [(c.left, c.right) for c in lt.columns] if lt.ok else []}
            if log:
                n = sum(1 for v in row.values() if v.get("filled"))
                log(f"{name} {h:g} mm: {len(row)} letters, {n} filled")
    return out


def strip_plans(doc: dict) -> dict:
    return {"fonts": {f: {s: {c: {k: v for k, v in m.items() if k != "_plan"} for c, m in row.items()}
                          for s, row in per.items()} for f, per in doc["fonts"].items()},
            "missing": list(doc.get("missing", []))}


def _worse(old: dict, new: dict) -> list[str]:
    """The faults on which `new` is worse than `old` for one letter."""
    if "error" in old or "error" in new:
        return [] if ("error" in old) == ("error" in new) else (["error"] if "error" in new else [])
    if new["filled"] > old["filled"]:
        return ["filled"]
    if new["filled"] or old["filled"]:
        return []
    return [k for k in FAULTS[1:] if new[k] is not None and old[k] is not None and new[k] > old[k] + SLACK[k]]


def _better(old: dict, new: dict) -> list[str]:
    if "error" in old or "error" in new:
        return ["error"] if "error" in old and "error" not in new else []
    if new["filled"] < old["filled"]:
        return ["filled"]
    if new["filled"] or old["filled"]:
        return []
    return [k for k in FAULTS[1:] if new[k] < old[k] - SLACK[k]]


def compare(baseline: dict, new: dict) -> dict:
    """Per letter, against the ratchet: {"worse": [{font, size, char, faults, was, now}], "better":
    [...], "new": [letters with no baseline], "unmeasured": [baseline fonts not run]}."""
    worse, better, fresh = [], [], []
    for font, per in new["fonts"].items():
        for size, row in per.items():
            base_row = baseline.get("fonts", {}).get(font, {}).get(size, {})
            for ch, m in row.items():
                if ch not in base_row:
                    fresh.append(f"{font}:{size}:{ch}")
                    continue
                old = base_row[ch]
                for bucket, faults in ((worse, _worse(old, m)), (better, _better(old, m))):
                    if faults:
                        bucket.append({"font": font, "size": size, "char": ch, "faults": faults,
                                       "was": {k: old.get(k) for k in faults},
                                       "now": {k: m.get(k) for k in faults}})
    unmeasured = sorted(set(baseline.get("fonts", {})) - set(new["fonts"]))
    return {"ok": not worse, "worse": worse, "better": better, "new": fresh, "unmeasured": unmeasured}


def ratchet(baseline: dict, new: dict, accept_worse: bool = False) -> dict:
    """The baseline moved to `new` wherever a letter got better (or is new). A letter that got worse
    keeps its old entry unless accept_worse (a deliberate re-baseline)."""
    out = json.loads(json.dumps(baseline)) if baseline else {"fonts": {}}
    out.setdefault("fonts", {})
    for font, per in new["fonts"].items():
        for size, row in per.items():
            dst = out["fonts"].setdefault(font, {}).setdefault(size, {})
            for ch, m in row.items():
                m = {k: v for k, v in m.items() if k != "_plan"}
                if ch not in dst or accept_worse or not _worse(dst[ch], m):
                    dst[ch] = m
    out["missing"] = []
    return out


def load(path: str | Path = BASELINE) -> dict:
    p = Path(path)
    return json.loads(p.read_text()) if p.exists() else {"fonts": {}}


def save(doc: dict, path: str | Path = BASELINE) -> None:
    """One letter per line, so a ratchet diff names its letters."""
    lines = ["{", '"fonts": {']
    fonts = sorted(doc["fonts"])
    for fi, font in enumerate(fonts):
        lines.append(f"  {json.dumps(font)}: {{")
        sizes = sorted(doc["fonts"][font], key=float)
        for si, size in enumerate(sizes):
            lines.append(f"    {json.dumps(size)}: {{")
            row = doc["fonts"][font][size]
            chars = [c for c in CHARS if c in row] + sorted(c for c in row if c not in CHARS)
            for ci, ch in enumerate(chars):
                m = {k: v for k, v in row[ch].items() if k != "_plan"}
                lines.append(f"      {json.dumps(ch)}: {json.dumps(m, separators=(',', ':'))}"
                             + ("," if ci < len(chars) - 1 else ""))
            lines.append("    }" + ("," if si < len(sizes) - 1 else ""))
        lines.append("  }" + ("," if fi < len(fonts) - 1 else ""))
    lines.append("}")
    lines.append("}")
    Path(path).write_text("\n".join(lines) + "\n")


def format_report(res: dict) -> str:
    out = [f"census: {'OK' if res['ok'] else 'WORSE'} - {len(res['worse'])} worse, "
           f"{len(res['better'])} better, {len(res['new'])} new letters"]
    for tag, rows in (("WORSE", res["worse"]), ("better", res["better"])):
        for r in rows:
            out.append(f"  {tag:6s} {r['font']} {r['size']} mm '{r['char']}': "
                       + ", ".join(f"{k} {r['was'][k]} -> {r['now'][k]}" for k in r["faults"]))
    if res["unmeasured"]:
        out.append("  not run (font missing here): " + ", ".join(res["unmeasured"]))
    return "\n".join(out)


def draw_sheet(doc: dict, out_dir: str | Path, flagged: dict | None = None, cell: int = 120) -> list[str]:
    """One contact sheet per font and size: each letter's outline in grey, its columns' rails and
    rungs in colour, a filled letter shaded. Letters named in `flagged` ({(font, size, char): text})
    get a red frame and the text. Needs run_census(keep_plans=True)."""
    from PIL import Image, ImageDraw, ImageFont

    pal = [(220, 60, 60), (40, 150, 60), (50, 90, 220), (210, 140, 20), (160, 60, 170), (20, 160, 160)]
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        font = ImageFont.load_default(size=11)
    except TypeError:
        font = ImageFont.load_default()
    written = []
    flagged = flagged or {}
    for fname, per in doc["fonts"].items():
        for size, row in per.items():
            cols_n = 13
            chars = [c for c in CHARS if c in row]
            rows_n = (len(chars) + cols_n - 1) // cols_n
            im = Image.new("RGB", (cols_n * cell, rows_n * cell + 24), "white")
            d = ImageDraw.Draw(im)
            d.text((6, 5), f"{fname} {size} mm - grey: outline, colour: satin columns, shaded: fill fallback, "
                           "red frame: worse than the ratchet", fill=(0, 0, 0), font=font)
            for i, ch in enumerate(chars):
                m = row[ch]
                plan = m.get("_plan")
                ox, oy = (i % cols_n) * cell, (i // cols_n) * cell + 24
                if not plan or not plan["contours"]:
                    d.text((ox + 6, oy + 6), f"{ch}: {m.get('error', 'no plan')[:18]}", fill=(200, 0, 0), font=font)
                    continue
                pts = [p for c in plan["contours"] for p in c]
                x0, x1 = min(p[0] for p in pts), max(p[0] for p in pts)
                y0, y1 = min(p[1] for p in pts), max(p[1] for p in pts)
                k = (cell - 26) / max(x1 - x0, y1 - y0, 1e-6)

                def T(p):
                    return (ox + 10 + (p[0] - x0) * k, oy + 8 + (y1 - p[1]) * k)
                if m.get("filled"):
                    from cli_anything_inkstitch.trace.glyph_columns import glyph_polygon
                    g = glyph_polygon(plan["contours"])
                    for part in getattr(g, "geoms", [g]) if g is not None else []:
                        d.polygon([T(p) for p in part.exterior.coords], fill=(215, 215, 230))
                        for hole in part.interiors:
                            d.polygon([T(p) for p in hole.coords], fill="white")
                for c in plan["contours"]:
                    poly = [T(p) for p in c]
                    d.line(poly + [poly[0]], fill=(160, 160, 160))
                for j, (L, R) in enumerate(plan["columns"]):
                    cl = pal[j % len(pal)]
                    for a, b in zip(L, R):
                        d.line([T(a), T(b)], fill=cl)
                    d.line([T(p) for p in L], fill=cl, width=2)
                    d.line([T(p) for p in R], fill=cl, width=2)
                label = ch
                if not m.get("filled") and m.get("folds"):
                    label += f" folds {m['folds']}"
                note = flagged.get((fname, size, ch))
                if note:
                    d.rectangle([ox + 1, oy + 1, ox + cell - 2, oy + cell - 2], outline=(220, 0, 0), width=3)
                    label += " " + note
                d.text((ox + 4, oy + cell - 14), label[:22], fill=(0, 0, 0), font=font)
            p = out_dir / f"census_{Path(fname).stem}_{size}mm.png"
            im.save(p)
            written.append(str(p))
    return written
