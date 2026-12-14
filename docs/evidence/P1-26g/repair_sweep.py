"""Every census letter through text-to-satin (defaults): what svg/route_repair.py does to each routed
letter's auto_satin output, and the drift check's own ratio after it (spied, not enforced).
-> repair_sweep.json [font, ch, h, routed, repair result or None, (w, h) ratio, error]"""
import json, os, sys
from multiprocessing import Pool
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../P1-26f"))

OUT = os.environ.get("REPAIR_SVGS")   # set: keep before / engine / repaired SVGs of every repaired letter


def one(a):
    f, ch, h = a
    import engine_whole as E
    import cli_anything_inkstitch.svg.units as U
    import cli_anything_inkstitch.svg.route_repair as R
    rec = {}
    real = R.__dict__.setdefault("_unspied", R.repair_routed_satins)   # one spy per process, not nested
    def spy_rep(b, a_, tol):
        from lxml import etree
        raw = etree.tostring(a_.getroot())
        r = real(b, a_, tol); rec["rep"] = r
        if OUT and any(r.get(k) for k in ("rebuilt", "extended", "unrepaired")):
            stem = os.path.join(OUT, f"{f.split('.')[0]}_{ch}{'_' if ch.isupper() else ''}_{h:g}")
            open(stem + "_before.svg", "wb").write(etree.tostring(b.getroot()))
            open(stem + "_engine.svg", "wb").write(raw)
            open(stem + "_repaired.svg", "wb").write(etree.tostring(a_.getroot()))
        return r
    R.repair_routed_satins = spy_rep
    def spy(name, b, a_, tol):
        if b and a_:
            rec["ratio"] = [round((a_[2] - a_[0]) / (b[2] - b[0]), 4), round((a_[3] - a_[1]) / (b[3] - b[1]), 4)]
    U.check_scale_drift = spy
    try:
        E.make(f, ch, h, []); err = None
    except Exception as e:
        err = repr(e)[:160]
    return [f, ch, h, "rep" in rec, rec.get("rep"), rec.get("ratio"), err]

if __name__ == "__main__":
    from cli_anything_inkstitch.regress import census as C
    jobs = [(f, ch, h) for f in C.FONTS if C.find_font(f) for h in C.SIZES_MM for ch in C.CHARS]
    with Pool(4) as p: out = p.map(one, jobs, chunksize=4)
    json.dump(out, open("repair_sweep.json", "w"))
    routed = [r for r in out if r[3]]
    hit = lambda r, k: bool(r[4] and r[4].get(k))
    print(len(out), "letters,", len(routed), "routed")
    for k in ("rebuilt", "extended", "unrepaired"):
        print(k, sum(hit(r, k) for r in routed), "letters,", sum(len(r[4].get(k, [])) for r in routed if r[4]), "pieces")
    bad = [r for r in routed if r[5] and max(abs(r[5][0] - 1), abs(r[5][1] - 1)) > 0.05]
    print("still over the drift tolerance:", [(r[0], r[1], r[2], r[5]) for r in bad])
    print("errors:", [(r[0], r[1], r[2], r[6][:80]) for r in out if r[6]])
