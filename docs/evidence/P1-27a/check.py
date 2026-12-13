"""One plan per census letter (no nudges), 4 processes, compared with the ratchet file.
usage: python check.py OUT.json [BASELINE]"""
import sys, json
from multiprocessing import Pool
from cli_anything_inkstitch.regress import census as C

def job(a):
    f, h = a
    return C.run_census(fonts=(f,), sizes=(h,))

if __name__ == "__main__":
    jobs = [(f, h) for f in C.FONTS for h in C.SIZES_MM]
    with Pool(4) as p:
        res = p.map(job, jobs)
    doc = {"fonts": {}, "missing": []}
    for r in res:
        for f, per in r["fonts"].items():
            doc["fonts"].setdefault(f, {}).update(per)
        doc["missing"] += r["missing"]
    json.dump(doc, open(sys.argv[1], "w"))
    base = C.load(sys.argv[2] if len(sys.argv) > 2 else C.BASELINE)
    cmp = C.compare(base, doc)
    print("worse", len(cmp["worse"]), "better", len(cmp["better"]))
    for w in cmp["worse"]:
        print("  W", w["font"], w["size"], w["char"], w["was"], "->", w["now"])
    tot = lambda d, k: sum((m.get(k) or 0) for per in d["fonts"].values() for row in per.values() for m in row.values() if "error" not in m)
    for k in C.FAULTS:
        print(f"  {k}: baseline-envelope {tot(base, k):.1f}  now {tot(doc, k):.1f}")
    print("letters with a pinch:", sorted(f"{f} {s} {c}" for f, per in doc["fonts"].items() for s, row in per.items() for c, m in row.items() if (m.get("pinch_clusters") or 0) > 0))
