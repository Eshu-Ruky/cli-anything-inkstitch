import sys
from multiprocessing import Pool
from cli_anything_inkstitch.regress import census as C
def job(a):
    f,h=a; return C.run_census(fonts=(f,),sizes=(h,),jitter=True)
if __name__=='__main__':
    jobs=[(f,h) for f in C.FONTS for h in C.SIZES_MM]
    with Pool(4) as p: res=p.map(job,jobs)
    doc={"fonts":{},"missing":[]}
    for r in res:
        for f,per in r["fonts"].items(): doc["fonts"].setdefault(f,{}).update(per)
        doc["missing"]+=r["missing"]
    C.save(C.ratchet({"fonts":{}},doc),C.BASELINE)
    un=[(f,s,c,m["unstable"]) for f,per in doc["fonts"].items() for s,row in per.items() for c,m in row.items() if m.get("unstable")]
    print("unstable",len(un)); [print(u) for u in un]
