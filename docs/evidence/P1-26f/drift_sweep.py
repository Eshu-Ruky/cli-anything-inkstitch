"""Every census letter through text-to-satin (defaults, engine routing), the drift check spied: for
each routed letter, the art-bbox span ratio auto_satin's output/input under the old bound (path_bbox:
bezier control points) and the new one (the flattened curve). Tolerance for auto_satin is 0.05.
-> drift_sweep.json [font, ch, h, routed, old ratios (w, h), new ratios (w, h), error]"""
import json, sys
from multiprocessing import Pool
from pathlib import Path
from lxml import etree

def one(a):
    f, ch, h = a
    import engine_whole as E
    import cli_anything_inkstitch.svg.units as U
    import cli_anything_inkstitch.commands.tools as T
    from cli_anything_inkstitch.svg.geometry import path_bbox
    rec = {}
    def old_bbox(tree):
        boxes = []
        for e in tree.getroot().iter():
            if (e.get(E.NS + "satin_column") or "").lower() == "true" or e.get(E.NS + "path_type"):
                d = e.get("d")
                if (e.get(E.NS + "satin_column") or "").lower() == "true":
                    d = U.satin_rails_d(d) or d
                b = path_bbox(d)
                if b: boxes.append(b)
        return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)) if boxes else None
    def spy(name, b, a, tol):
        rec["new"] = (b, a)
    U.check_scale_drift = spy
    orig = T.run_tool_core
    def rtc(ctx, proj, ext, ids, args, **kw):
        svgp = json.loads(Path(proj).read_text())["svg_path"]
        t0 = etree.parse(svgp)
        r = orig(ctx, proj, ext, ids, args, **kw)
        rec["old"] = (old_bbox(t0), old_bbox(etree.parse(svgp)))
        return r
    T.run_tool_core = rtc
    try:
        E.make(f, ch, h, [])
        err = None
    except Exception as e:
        err = repr(e)[:160]
    def ratio(p):
        if not p or not p[0] or not p[1]: return None
        b, a = p
        return [round((a[2] - a[0]) / (b[2] - b[0]), 4), round((a[3] - a[1]) / (b[3] - b[1]), 4)]
    return [f, ch, h, "old" in rec, ratio(rec.get("old")), ratio(rec.get("new")), err]

if __name__ == "__main__":
    from cli_anything_inkstitch.regress import census as C
    jobs = [(f, ch, h) for f in C.FONTS if C.find_font(f) for h in C.SIZES_MM for ch in C.CHARS]
    with Pool(4) as p: out = p.map(one, jobs, chunksize=4)
    json.dump(out, open("drift_sweep.json", "w"))
    routed = [r for r in out if r[3]]
    bad = lambda q: q is not None and max(abs(q[0] - 1), abs(q[1] - 1)) > 0.05
    print(len(out), "letters,", len(routed), "routed")
    print("refused under the old bound:", sum(bad(r[4]) for r in routed), " under the new:", sum(bad(r[5]) for r in routed))
    print("errors:", [(r[0], r[1], r[2], r[6][:60]) for r in out if r[6]])
