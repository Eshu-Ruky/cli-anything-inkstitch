"""Measure spacing facts over the engine's shipped fonts (P6-7).

For every shipped font with an H and flat capitals to measure, as the engine
lays text out (lib/lettering/font.py _render_glyph):

* gap_per_cap  : room between two H's (advance - width) / cap height
* space_per_cap: horiz_adv_x_space (engine default 20) / cap height
* closure      : for each kerning pair, kerning / the extra room the two facing
                 profiles leave beyond their bounding boxes (align.extra_room,
                 widened by half that font's own H gap, as align does)

Script fonts (keyword "script", or H's that touch) are left out of the
spacing medians: their letters are meant to join.

Run: python docs/evidence/P6-7/mine_shipped_spacing.py > docs/evidence/P6-7/summary.json
"""
import json
import math
import statistics
import sys
from pathlib import Path

from lxml import etree

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.embroidery.lettering import _read_maybe_xz, shipped_fonts_dir
from cli_anything_inkstitch.font_format import align

PX_PER_MM = 96 / 25.4


def main():
    base = shipped_fonts_dir(discover())
    rows, skipped = [], []
    for d in sorted(base.iterdir()):
        raw = _read_maybe_xz(d / "font.json")
        if not raw:
            continue
        meta = json.loads(raw)
        variant = meta.get("default_variant") or "ltr"
        svg = None
        for cand in (f"{variant}.svg", "ltr.svg", "→.svg"):
            svg = _read_maybe_xz(d / cand)
            if svg:
                break
        if not svg:
            skipped.append((d.name, "no svg"))
            continue
        root = etree.fromstring(svg, etree.XMLParser(huge_tree=True))
        try:
            g = align.measure(root, step_px=1.0)
        except Exception as e:                       # noqa: BLE001
            skipped.append((d.name, f"measure: {e}"))
            continue
        bands, over = align.band_heights(g)
        cap = bands.get("cap")
        if not cap or "H" not in g:
            skipped.append((d.name, "no H / capitals"))
            continue
        hax = meta.get("horiz_adv_x") or {}
        default = meta.get("horiz_adv_x_default")
        H = g["H"]
        adv = hax.get("H", default if default is not None else H.width + H.min_x)
        gap = float(adv) - H.width
        kw = " ".join(meta.get("keywords") or []).lower() if isinstance(meta.get("keywords"), list) \
            else str(meta.get("keywords") or "").lower()
        script = "script" in kw or gap <= 0
        space = float(meta.get("horiz_adv_x_space", 20))
        # kerning closure
        closures = []
        kp = meta.get("kerning_pairs") or {}
        if kp and not script:
            y0 = min(x.min_y for x in g.values())
            y1 = max(x.max_y for x in g.values())
            band = max(0.1 * PX_PER_MM, (y1 - y0) / 400)
            n = int((y1 - y0) / band) + 1
            dil = max(0, round(gap / 2 / band))
            prof = {}
            for key, k in kp.items():
                if " " in key:
                    a, b = key.split(" ", 1)
                elif len(key) == 2:
                    a, b = key[0], key[1]
                else:
                    continue
                if a not in g or b not in g:
                    continue
                for c in (a, b):
                    if c not in prof:
                        prof[c] = align.profiles(g[c], y0, band, n, dil)
                room = align.extra_room(prof[a][1], g[a].max_x, prof[b][0], g[b].min_x)
                if room is None or room < 0.1 * PX_PER_MM * 5:      # only pairs with real room (>= 0.5 mm)
                    continue
                closures.append(float(k) / room)
        rows.append({"font": d.name, "cap_px": round(cap, 2), "script": script,
                     "gap_per_cap": round(gap / cap, 4), "space_per_cap": round(space / cap, 4),
                     "overshoot_cap": round(over.get("cap", 0) / cap, 4),
                     "kern_pairs_used": len(closures),
                     "closure_median": round(statistics.median(closures), 4) if closures else None})
    block = [r for r in rows if not r["script"]]
    summary = {
        "fonts_measured": len(rows),
        "block_fonts": len(block),
        "gap_per_cap_median": statistics.median(r["gap_per_cap"] for r in block),
        "gap_per_cap_quartiles": statistics.quantiles([r["gap_per_cap"] for r in block], n=4),
        "space_per_cap_median": statistics.median(r["space_per_cap"] for r in block),
        "space_per_cap_quartiles": statistics.quantiles([r["space_per_cap"] for r in block], n=4),
        "closure_median": statistics.median(r["closure_median"] for r in block if r["closure_median"] is not None),
        "closure_quartiles": statistics.quantiles([r["closure_median"] for r in block if r["closure_median"] is not None], n=4),
        "closure_fonts": sum(1 for r in block if r["closure_median"] is not None),
        "overshoot_cap_median": statistics.median(r["overshoot_cap"] for r in block),
        "skipped": skipped,
        "fonts": rows,
    }
    json.dump(summary, sys.stdout, indent=1)


if __name__ == "__main__":
    main()
