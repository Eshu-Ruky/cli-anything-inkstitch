"""Every census letter planned with the pinch clamp off and on: per open column, its crossing
clusters (satin_sim.crossing_clusters, with depth), plus the letter's ok flag and bare area.
Calibrates PINCH_DEPTH_MM and lists every letter the clamp changes. Writes the JSON given."""
import json, sys
from multiprocessing import Pool
from cli_anything_inkstitch.regress import census as C
from cli_anything_inkstitch.trace import glyph_columns as gc, satin_sim as ss
from cli_anything_inkstitch.trace.joins import _bare, _outline


def one(lt):
    if not lt.ok:
        return {"ok": False}
    ol = _outline(lt.contours)
    return {"ok": True, "bare": round(_bare(ol, lt.columns), 3) if ol is not None else None,
            "clamped": lt.check.get("pinch_clamped"),
            "cols": [ss.crossing_clusters(ss.stitches(c.left, c.right)) if not c.closed else None
                     for c in lt.columns]}


def job(spec):
    font, size = spec
    path = C.find_font(font)
    out = []
    if path is None:
        return out
    for ch in C.CHARS:
        rec = {"font": font, "size": size, "ch": ch}
        for tag, on in (("off", False), ("on", True)):
            try:
                (lt,) = gc.plan_text(str(path), ch, float(size), clamp_pinches=on)
                rec[tag] = one(lt)
            except Exception as e:  # noqa: BLE001
                rec[tag] = {"error": repr(e)[:80]}
        out.append(rec)
    print(font, size, file=sys.stderr, flush=True)
    return out


if __name__ == "__main__":
    specs = [(f, s) for f in C.FONTS for s in C.SIZES_MM]
    with Pool(4) as p:
        res = [r for chunk in p.imap_unordered(job, specs) for r in chunk]
    json.dump(res, open(sys.argv[1], "w"))
