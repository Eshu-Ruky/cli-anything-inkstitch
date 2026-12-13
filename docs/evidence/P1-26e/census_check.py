"""One-plan census of every font/size (4 processes), compared with the ratchet. python census_check.py out.json"""
import json, sys
from multiprocessing import Pool
from cli_anything_inkstitch.regress import census as C
def job(a):
    f, h = a
    return C.run_census(fonts=(f,), sizes=(h,))
if __name__ == "__main__":
    with Pool(4) as p:
        res = p.map(job, [(f, h) for f in C.FONTS for h in C.SIZES_MM])
    doc = {"fonts": {}, "missing": []}
    for r in res:
        for f, per in r["fonts"].items():
            doc["fonts"].setdefault(f, {}).update({s: {c: {k: v for k, v in m.items() if k != "_plan"} for c, m in row.items()} for s, row in per.items()})
        doc["missing"] += r["missing"]
    cmp = C.compare(C.load(), doc)
    json.dump({"doc": doc, "cmp": cmp}, open(sys.argv[1], "w"))
    print("missing", doc["missing"], "worse", len(cmp["worse"]), "better", len(cmp["better"]), "new", len(cmp["new"]))
    for w in cmp["worse"]: print("WORSE", w["font"], w["size"], w["char"], w["was"], w["now"])
    tot = {k: 0 for k in C.FAULTS}
    for f, per in doc["fonts"].items():
        for s, row in per.items():
            for c, m in row.items():
                for k in C.FAULTS:
                    v = m.get(k)
                    tot[k] += (1 if v is True else 0) if k == "filled" else (v or 0)
    print("totals", {k: round(v, 1) for k, v in tot.items()})
