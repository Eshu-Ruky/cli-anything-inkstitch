"""Which census letters plan differently under an outline nudge? Plans each letter under eps = 0 and
the given nudges and compares the whole plan (ok, column count, every rail point to 1e-6 relative).
usage: python sweep.py OUT.json [all|unstable] [eps,eps,...]"""
import sys, json, numpy as np
from multiprocessing import Pool
from cli_anything_inkstitch.regress import census as C
from cli_anything_inkstitch.trace import glyph_columns as gc

def sig(lt):
    return (bool(lt.ok), [np.array([*c.left, *c.right], float) for c in lt.columns] if lt.ok else [])

def diff(a, b):
    if a[0] != b[0]: return "ok/fill"
    if len(a[1]) != len(b[1]): return "columns"
    for x, y in zip(a[1], b[1]):
        if x.shape != y.shape: return "rungs"
        if not np.allclose(x, y, rtol=1e-6, atol=1e-6): return f"rails {np.abs(x - y).max():.2g}"
    return None

def job(arg):
    font, h, chars, epss = arg
    f = gc.static_font(str(C.find_font(font)), None)
    out = {}
    for ch in chars:
        try:
            with C._nudged(0.0):
                (a,) = gc.plan_text(f, ch, h)
            sa = sig(a); res = {}
            for e in epss:
                with C._nudged(e):
                    (b,) = gc.plan_text(f, ch, h)
                d = diff(sa, sig(b))
                if d: res[f"{e:g}"] = d
        except Exception as ex:  # noqa: BLE001
            res = {"error": str(ex)[:80]}
        if res: out[ch] = res
    return font, h, out

if __name__ == "__main__":
    outp, which = sys.argv[1], sys.argv[2]
    epss = [float(x) for x in sys.argv[3].split(",")] if len(sys.argv) > 3 else list(C.JITTERS[1:])
    base = json.load(open(C.BASELINE))["fonts"]
    jobs = []
    for font in C.FONTS:
        if C.find_font(font) is None: continue
        for h in C.SIZES_MM:
            row = base.get(font, {}).get(f"{h:g}", {})
            chars = "".join(c for c in C.CHARS if which == "all" or row.get(c, {}).get("unstable"))
            for i in range(0, len(chars), 8):
                jobs.append((font, h, chars[i:i + 8], epss))
    res = {}
    with Pool(4) as p:
        for font, h, out in p.imap_unordered(job, jobs):
            for ch, r in out.items():
                res[f"{font} {h:g} {ch}"] = r
    json.dump(dict(sorted(res.items())), open(outp, "w"), indent=0)
    n = sum(1 for _ in jobs)
    print("letters moved:", len(res))
    from collections import Counter
    print(Counter(v for r in res.values() for v in r.values() if not v.startswith("rails")),
          Counter("rails" for r in res.values() for v in r.values() if v.startswith("rails")))
