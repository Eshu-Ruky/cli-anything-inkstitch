"""Every census letter on current main: per open column its crossing clusters with depth."""
import json, sys
from multiprocessing import Pool
from cli_anything_inkstitch.regress import census as C
from cli_anything_inkstitch.trace import glyph_columns as gc, satin_sim as ss

def job(spec):
    font, size = spec
    path = C.find_font(font)
    out = []
    if path is None:
        return out
    for ch in C.CHARS:
        rec = {"font": font, "size": size, "ch": ch}
        try:
            (lo,) = gc.plan_text(str(path), ch, float(size), clamp_pinches=False)
            if lo.ok:
                rec["cols_off"] = [ss.crossing_clusters(ss.stitches(c.left, c.right)) if not c.closed else None for c in lo.columns]
            (lt,) = gc.plan_text(str(path), ch, float(size))
            rec["ok"] = lt.ok
            if lt.ok:
                rec["cols"] = [ss.crossing_clusters(ss.stitches(c.left, c.right)) if not c.closed else None for c in lt.columns]
                rec["micro"] = [round(gc._centre_length(c),3) for c in lt.columns if not c.closed and gc._centre_length(c) < C.MICRO_MM]
        except Exception as e:
            rec["error"] = repr(e)[:80]
        out.append(rec)
    print(font, size, file=sys.stderr, flush=True)
    return out

if __name__ == "__main__":
    specs = [(f, s) for f in C.FONTS for s in C.SIZES_MM]
    with Pool(4) as p:
        res = [r for chunk in p.imap_unordered(job, specs) for r in chunk]
    json.dump(res, open(sys.argv[1], "w"))
