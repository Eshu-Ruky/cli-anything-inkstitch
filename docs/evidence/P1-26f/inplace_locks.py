"""Which short satin elements (rails < LIM mm) get lock stitches in the whole-letter engine plan:
the engine ties in at the start of each sewn section and off at its end (after a jump longer than
collapse_len, a trim, or the letter's own start/end; lib/stitch_plan/stitch_plan.py). A section end
inside a short element's box (pull compensation included) = that element is tied there.
python inplace_locks.py [short_survey.json] -> inplace_locks.json"""
import json, sys, math
from multiprocessing import Pool
from pathlib import Path
from lxml import etree
import svgelements as se
import engine_whole as E
NS = E.NS; K = E.K; LIM = float(__import__("os").environ.get("LIM", "1.0")); PAD = 0.3; R = 0.5
def rails(d):
    """Subpaths of an absolute M/L/C path (what text-to-satin writes), flattened, mm."""
    import re
    tok = re.findall(r"[MLCZmlcz]|-?[0-9.]+(?:e-?[0-9]+)?", d)
    out, cur, cmd, i = [], None, None, 0
    while i < len(tok):
        if tok[i].isalpha():
            cmd = tok[i]; i += 1
            if cmd in "Zz": continue
        if cmd == "M":
            cur = [(float(tok[i]), float(tok[i + 1]))]; out.append(cur); i += 2; cmd = "L"
        elif cmd == "L":
            cur.append((float(tok[i]), float(tok[i + 1]))); i += 2
        elif cmd == "C":
            p0 = cur[-1]; c1, c2, p3 = [(float(tok[i + 2 * k]), float(tok[i + 2 * k + 1])) for k in range(3)]; i += 6
            for t in [j / 10 for j in range(1, 11)]:
                u = 1 - t
                cur.append(tuple(u**3 * p0[q] + 3 * u * u * t * c1[q] + 3 * u * t * t * c2[q] + t**3 * p3[q] for q in (0, 1)))
        else:
            raise ValueError(cmd)
    return [[(x / K, y / K) for x, y in r] for r in out]
def one(a):
    f, ch, h = a[:3]
    try:
        proj, svgp = E.make(f, ch, h, [])
        t = etree.parse(svgp)
        shorts = []
        for e in t.iter():
            if (e.get(NS + "satin_column") or "").lower() != "true": continue
            rs = rails(e.get("d"))
            if len(rs) < 2: continue
            ln = [sum(math.dist(p, q) for p, q in zip(r, r[1:])) for r in rs[:2]]
            if (ln[0] + ln[1]) / 2 < LIM:
                pts = rs[0] + rs[1]
                xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
                shorts.append({"id": e.get("id"), "len": round((ln[0] + ln[1]) / 2, 3),
                               "box": [min(xs) - PAD, min(ys) - PAD, max(xs) + PAD, max(ys) + PAD]})
        st = E.stitches(E.plan(proj))
        ins = lambda p, b: b[0] <= p[0] <= b[2] and b[1] <= p[1] <= b[3]
        for s in shorts:
            s["tied_start"] = sum(1 for path in st if ins(path[0], s["box"]))
            s["tied_end"] = sum(1 for path in st if ins(path[-1], s["box"]))
            # drops inside the box, whole plan (neighbours' stitches included)
            s["drops_in_box"] = sum(1 for path in st for p in path if ins(p, s["box"]))
        # needle drops within R mm of each tie (centroid of a section's first / last 5 drops),
        # whole plan, and whether that tie lies in a short element's box
        allp = [p for path in st for p in path]
        ties = []
        for path in st:
            for kind, seg in (("start", path[:5]), ("end", path[-5:])):
                c = (sum(p[0] for p in seg) / len(seg), sum(p[1] for p in seg) / len(seg))
                n = sum(1 for p in allp if math.dist(p, c) <= R)
                hit = [s["len"] for s in shorts if ins(seg[0] if kind == "start" else seg[-1], s["box"])]
                ties.append({"kind": kind, "short": bool(hit), "len": min(hit) if hit else None, "drops": n})
        # the same count at every drop of the plan: the letter's own busiest spot away from ties
        dens = sorted(sum(1 for q in allp if math.dist(p, q) <= R) for p in allp)
        return [f, ch, h, len(st), sum(map(len, st)), shorts, ties, dens[len(dens) // 2], dens[int(len(dens) * 0.95)], dens[-1]]
    except Exception as e:
        return [f, ch, h, None, None, repr(e)[:120]]
if __name__ == "__main__":
    src = json.load(open(sys.argv[1] if len(sys.argv) > 1 else "short_survey.json"))
    with Pool(4) as p: out = p.map(one, src, chunksize=2)
    json.dump(out, open(__import__("os").environ.get("OUT", "inplace_locks.json"), "w"), indent=0)
    tied = [(r[0], r[1], r[2], s["id"], s["len"]) for r in out if isinstance(r[5], list) for s in r[5] if s["tied_start"] or s["tied_end"]]
    n = sum(len(r[5]) for r in out if isinstance(r[5], list))
    print(len(out), "letters,", n, "short elements,", len(tied), "tied in place")
    for t in tied: print(t)
    print("errors", [r[:3] + [r[5]] for r in out if not isinstance(r[5], list)])
