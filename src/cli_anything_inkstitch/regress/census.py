"""Letter census (P9-2j): every letter and digit of a fixed font list, planned as satin at 8 and 15 mm,
with per-letter fault counts and a ratchet file that fails any letter that gets worse.

The suite's word cases (regress/cases.json) judge a planner change by totals; a junction change that
fixes one letter and breaks another nets to zero there. The census names the letter.

Everything here is plan-level (glyph_columns.plan_text, no engine run), so the whole census takes
minutes, not hours. Each fault is a measure already checked against the engine or against letters
judged by eye (docs/evidence/P9-2j/NOTES.md):

* ``filled``: the letter falls back to fill (plan_text says it can't be satin). ``fill_reason`` says
  which check sent it there (fill_reason), so a fallback the ratchet expects reads apart from a new
  one: a newly filled letter fails the run by name whatever its reason.
* ``folds``: top-layer stitches of one open column that cross, from trace/satin_sim.py, the engine's
  satin zigzag re-done from the plan (matched the engine on 175 of 181 open-column letters, P1-26c).
  Rings are left out: their seam overlaps by design (columns.RING_OVERLAP_MM, P1-26 README), and
  there satin_sim matched the engine on only 4 of 8.
* ``pinch_clusters``: groups of those crossings (by place) where the later stitches lie over the
  earlier ones deeper than a joint overlap (satin_sim.PINCH_DEPTH_MM): a rail fanned into a counter
  corner (a knot), not a seam touch where a column comes back past its own end. P1-26a gates on
  these, not on raw folds.
* ``bare_pct``: % of the glyph no column covers (glyph_columns.plan_quality).
* ``off_pct``: % of the columns' area outside the glyph, against the glyph's area.
* ``piled``: the widest overlap of two columns, in squares of their widths (plan_quality).
* ``seams``: hard seams, one stroke sewn as two columns (column_checks.seams).
* ``fans``: stitches radiating from a point (column_checks.fans).
* ``travel_mm``: straight travel between columns that lies on bare cloth (exposed_travel_mm).
* ``micro``: columns shorter than MICRO_MM along their centre: serif fragments at small sizes
  (Liberation Serif "m" 6 mm: three 0.3 x 0.3 mm foot pieces), each sewn as a few stitches plus its
  locks. Geometric by definition; counted, not judged. Since P1-26e plan_text leaves such pieces
  out where that costs next to no bare fabric (glyph_columns.drop_micro_columns), so this counts
  the ones it had to keep.

Gate outside the ratchet: a letter whose split strokes were joined (``joined``) must sew no folds; any
that does fails the run as ``joined_folds``, whatever the baseline says.

A filled letter has no satin measures (None). Lower is better for every fault.

The ratchet file holds each letter's noise envelope (JITTERS, run_census(jitter=True)): the planner
flipped 467 letters on a 1e-12..1e-8 nudge of the outline, which differs between machines. P1-27a
removed the float ties behind that (every letter now plans the same under all nudges,
docs/evidence/P1-27a/NOTES.md); the envelope stays as the check that it remains so: a letter that
moves again shows up in its "unstable" list.
"""

from __future__ import annotations

import json
import os
import string
from pathlib import Path
from typing import Any, Callable

CHARS = string.ascii_uppercase + string.ascii_lowercase + string.digits
SIZES_MM = (8.0, 15.0)
FAULTS = ("filled", "folds", "pinch_clusters", "bare_pct", "off_pct", "piled", "seams", "fans", "travel_mm", "micro")
from cli_anything_inkstitch.trace.glyph_columns import MICRO_MM  # noqa: E402  shorter: a knot, not a satin
# How much a measure may rise before the letter counts as worse. Counts are strict; the areas and the
# travel carry float noise from planning one glyph (P1-27: the planner is not translation-invariant).
SLACK = {"filled": 0, "folds": 0, "pinch_clusters": 0, "seams": 0, "fans": 0, "micro": 0,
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
# Input nudges for the noise envelope. The planner is not stable at the last bits of a float: scaling
# a Lora "X" outline by (1 + 1e-12) took it from 9 folds to 1, and CI's runners (same packages, other
# CPUs) sewed exactly those nudged values, so one plan per letter is not reproducible across machines.
# The ratchet therefore records, per letter, the worst value over these relative scalings of the
# outline (and which measures moved: "unstable"); a run plans each letter once and is worse only past
# that envelope (docs/evidence/P9-2j/NOTES.md, "CI").
JITTERS = (0.0, 1e-12, -1e-12, 1e-10, -1e-10, 1e-9, -1e-9, 1e-8, -1e-8)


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


def fill_reason(lt) -> str:
    """Why plan_text sent a letter to fill, from its own checks: "stacked" (glyph_columns.flag_stacked:
    two columns lie on each other), else the first art_columns.flat_check rule it broke: "bare" (the
    columns leave too much of the sewable glyph bare: ball terminals, wedge serifs, wide bowls),
    "outside", "crossed" (rungs of two columns cross), "overlap"; "error" when it could not be planned."""
    from cli_anything_inkstitch.planner import art_columns as ac
    c = lt.check if isinstance(lt.check, dict) else {}
    if not c or "sewable_bare_pct" not in c:
        return "error"
    if lt.error and "lies" in lt.error and "on top of" in lt.error:
        return "stacked"
    bare, bare_mm2 = c["sewable_bare_pct"], c["sewable_bare_mm2"]
    if not (bare <= ac.FLAT_UNCOVERED_PCT or (bare_mm2 <= ac.FLAT_SMALL_ARTIFACT_MM2
                                              and bare <= ac.FLAT_SMALL_ARTIFACT_MAX_PCT)):
        return "bare"
    if not (c["outside_pct"] <= ac.FLAT_OUTSIDE_PCT or c["outside_mm2"] <= ac.FLAT_SMALL_ARTIFACT_MM2):
        return "outside"
    if c.get("crossed_pairs"):
        return "crossed"
    if c.get("overlap_mm2", 0) > c.get("overlap_allowed_mm2", 0):
        return "overlap"
    return "stacked" if c.get("stacked_share") is not None else "other"


def letter_faults(lt) -> dict[str, Any]:
    """The census faults of one planned letter (glyph_columns.PlannedLetter, after plan_text)."""
    from cli_anything_inkstitch.trace import glyph_columns as gc
    from cli_anything_inkstitch.trace import satin_sim

    if not lt.ok or not lt.columns:
        return {"filled": 1, **{k: None for k in FAULTS[1:]}, "columns": 0, "fill_reason": fill_reason(lt)}
    from shapely.ops import unary_union

    q = gc.plan_quality(lt)
    sr = gc.seam_report(lt)
    glyph = gc.glyph_polygon(lt.contours)
    cover = unary_union([gc.column_shape(c) for c in lt.columns])
    off = cover.difference(glyph).area / glyph.area * 100 if glyph is not None and glyph.area > 0 else 0.0
    # folds: every within-column crossing; pinch_clusters: the groups of them where the later
    # stitches lie deeper over the earlier than a joint overlap (satin_sim.PINCH_DEPTH_MM): a rail
    # fanned into a counter corner, not a benign seam touch (P1-26a gates on these)
    clusters = [satin_sim.crossing_clusters(satin_sim.stitches(c.left, c.right))
                for c in lt.columns if not c.closed]
    return {"filled": 0,
            "folds": sum(x["n"] for cl in clusters for x in cl),
            "pinch_clusters": sum(1 for cl in clusters for x in cl
                                  if x["depth_mm"] > satin_sim.PINCH_DEPTH_MM),
            "bare_pct": round(q["bare_pct"], 1),
            "off_pct": round(off, 1),
            "piled": round(q["overlap_squares"], 2),
            "seams": sr["hard_seams"],
            "fans": sr["fans"],
            "travel_mm": round(gc.exposed_travel_mm(lt), 1),
            "micro": sum(1 for c in lt.columns if not c.closed and gc._centre_length(c) < MICRO_MM),
            "columns": len(lt.columns),
            **({"joined": len(lt.check["joined_strokes"])} if lt.check.get("joined_strokes") else {})}


def envelope(runs: list[dict]) -> dict:
    """One letter's faults over several nudged plans: the worst of each, and which ones moved."""
    if all("error" in r for r in runs):
        return runs[0]
    runs = [r for r in runs if "error" not in r]
    out: dict[str, Any] = {}
    for k in FAULTS + ("columns",):
        vals = [r[k] for r in runs if r.get(k) is not None]
        out[k] = max(vals) if vals else None
    reasons = sorted({r["fill_reason"] for r in runs if r.get("fill_reason")})
    if reasons:
        out["fill_reason"] = "/".join(reasons)
    moved = [k for k in FAULTS + ("columns",) if len({r.get(k) for r in runs}) > 1]
    if moved:
        out["unstable"] = moved
    return out


class _nudged:
    """Plan with every glyph outline scaled by (1 + eps) (the planner's own glyph_outline, wrapped)."""

    def __init__(self, eps: float):
        self.eps = eps

    def __enter__(self):
        from cli_anything_inkstitch.planner import columns as col
        self.col, self.orig = col, col.glyph_outline
        if self.eps:
            eps, orig = self.eps, self.orig

            def nudged(font_path, char, height_mm):
                contours, adv, k = orig(font_path, char, height_mm)
                return [c * (1.0 + eps) for c in contours], adv, k
            col.glyph_outline = nudged
        return self

    def __exit__(self, *exc):
        self.col.glyph_outline = self.orig


def run_census(fonts=FONTS, sizes=SIZES_MM, chars: str = CHARS,
               log: Callable[[str], None] | None = None, keep_plans: bool = False,
               jitter: bool = False, jobs: int | None = None) -> dict:
    """{"fonts": {font: {size: {char: faults}}}, "missing": [font names not found]}. With
    keep_plans, each letter's columns and outline ride along under "_plan" for the contact sheet.
    jitter: each letter's faults are its noise envelope over JITTERS (what the ratchet file holds);
    without it, one plan per letter (what a check run compares against the envelope).
    jobs: worker processes, each planning a few letters of one font and size at a time (None: one
    per CPU; 1: plan here, in turn).
    Planning is pure Python, so threads would not help. The planner keeps no state between letters, so
    a letter plans the same in any worker (all 1,364 installed census letters, plans included, matched
    a run in turn, 2026-12-13); the result is assembled in the same order."""
    out: dict[str, Any] = {"fonts": {}, "missing": []}
    rows = []
    for name in fonts:
        path = find_font(name)
        if path is None:
            out["missing"].append(name)
            continue
        out["fonts"][name] = {}
        rows += [(name, str(path), h) for h in sizes]
    jobs = jobs or os.cpu_count() or 1
    # a row is cut into pieces of a few letters so the slow fonts (Lora takes ~4x Lato) don't
    # leave the other workers idle at the end
    step = len(chars) if jobs == 1 else max(1, -(-len(chars) // 4))
    tasks = [(r, chars[i:i + step]) for r in rows for i in range(0, len(chars), step)]
    if jobs == 1 or len(tasks) <= 1:
        done = (_census_row(path, h, part, keep_plans, jitter) for (_n, path, h), part in tasks)
        pool = None
    else:
        from concurrent.futures import ProcessPoolExecutor
        pool = ProcessPoolExecutor(max_workers=min(jobs, len(tasks)))
        done = pool.map(_census_row, *zip(*[(path, h, part, keep_plans, jitter)
                                            for (_n, path, h), part in tasks]))
    try:
        for ((name, _path, h), part), piece in zip(tasks, done):
            row = out["fonts"][name].setdefault(f"{h:g}", {})
            row.update(piece)
            if log and part[-1:] == chars[-1:] and len(row) == len(chars):
                n = sum(1 for v in row.values() if v.get("filled"))
                log(f"{name} {h:g} mm: {len(row)} letters, {n} filled")
    finally:
        if pool is not None:
            pool.shutdown(cancel_futures=True)
    return out


def _census_row(path: str, h: float, chars: str, keep_plans: bool, jitter: bool) -> dict:
    """These letters of one font at one size: {char: faults} (a process-pool worker for run_census)."""
    from cli_anything_inkstitch.trace import glyph_columns as gc

    f = gc.static_font(path, None)
    row: dict[str, Any] = {}
    for ch in chars:
        runs, lt = [], None
        for eps in (JITTERS if jitter else (0.0,)):
            try:
                with _nudged(eps):
                    (one,) = gc.plan_text(f, ch, h)
            except Exception as e:  # noqa: BLE001 - a glyph the font lacks, or a planner error
                runs.append({"error": f"{type(e).__name__}: {str(e)[:80]}"})
                continue
            runs.append(letter_faults(one))
            lt = lt or one
        row[ch] = envelope(runs) if jitter else runs[0]
        if lt is None:
            continue
        if keep_plans:
            row[ch]["_plan"] = {"contours": lt.contours,
                                "columns": [(c.left, c.right) for c in lt.columns] if lt.ok else []}
    return row


def strip_plans(doc: dict) -> dict:
    return {"fonts": {f: {s: {c: {k: v for k, v in m.items() if k != "_plan"} for c, m in row.items()}
                          for s, row in per.items()} for f, per in doc["fonts"].items()},
            "missing": list(doc.get("missing", []))}


def _worse(old: dict, new: dict) -> list[str]:
    """The faults on which `new` is worse than `old` for one letter (`old` may be an envelope)."""
    if "error" in old or "error" in new:
        return [] if ("error" in old) == ("error" in new) else (["error"] if "error" in new else [])
    if new["filled"] > old["filled"]:
        return ["filled"]
    return [k for k in FAULTS[1:] if new.get(k) is not None and old.get(k) is not None
            and new[k] > old[k] + SLACK[k]]


def _better(old: dict, new: dict) -> list[str]:
    if "error" in old or "error" in new:
        return ["error"] if "error" in old and "error" not in new else []
    if new["filled"] < old["filled"]:
        return ["filled"]
    return [k for k in FAULTS[1:] if new.get(k) is not None and old.get(k) is not None
            and new[k] < old[k] - SLACK[k]]


def compare(baseline: dict, new: dict) -> dict:
    """Per letter, against the ratchet: {"worse": [{font, size, char, faults, was, now}], "better":
    [...], "new": [letters with no baseline], "unmeasured": [baseline fonts not run]}."""
    worse, better, fresh = [], [], []
    for font, per in new["fonts"].items():
        for size, row in per.items():
            base_row = baseline.get("fonts", {}).get(font, {}).get(size, {})
            for ch, m in row.items():
                if m.get("joined") and m.get("folds"):
                    # the join gate (glyph_columns._join_text_seams) must never let a joined column fold,
                    # whatever the ratchet holds
                    worse.append({"font": font, "size": size, "char": ch, "faults": ["joined_folds"],
                                  "was": {"joined_folds": 0}, "now": {"joined_folds": m["folds"]}})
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
    fills: dict[str, dict[str, list[str]]] = {}
    for font, per in new["fonts"].items():
        for size, row in per.items():
            for ch, m in row.items():
                if m.get("filled"):
                    fills.setdefault(f"{font} {size} mm", {}).setdefault(m.get("fill_reason", "?"), []).append(ch)
    return {"ok": not worse, "worse": worse, "better": better, "new": fresh, "unmeasured": unmeasured,
            "fills": fills}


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
    for f, by in sorted(res.get("fills", {}).items()):
        out.append(f"  fill fallbacks {f}: " + ", ".join(f"{r} {''.join(cs)}" for r, cs in sorted(by.items())))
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
                           "red frame: worse than the ratchet, ~: plan flips on float noise", fill=(0, 0, 0), font=font)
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
                label = ch + ("~" if m.get("unstable") else "")
                if m.get("filled"):
                    label += " fill: " + str(m.get("fill_reason", "?"))
                if not m.get("filled") and m.get("folds"):
                    label += f" folds {m['folds']}"
                    if m.get("pinch_clusters"):
                        label += f" pinch {m['pinch_clusters']}"
                note = flagged.get((fname, size, ch))
                if note:
                    d.rectangle([ox + 1, oy + 1, ox + cell - 2, oy + cell - 2], outline=(220, 0, 0), width=3)
                    label += " " + note
                d.text((ox + 4, oy + cell - 14), label[:22], fill=(0, 0, 0), font=font)
            p = out_dir / f"census_{Path(fname).stem}_{size}mm.png"
            im.save(p)
            written.append(str(p))
    return written
