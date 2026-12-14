"""Every census letter's planned columns with a fan (column_checks.fans), as planned. python fansurvey.py OUT.json"""
import sys, json
from multiprocessing import Pool
def one(a):
    f,ch,h=a
    from cli_anything_inkstitch.trace import glyph_columns as G, column_checks as cc
    from cli_anything_inkstitch.regress import census as C
    try: lt=G.plan_text(C.find_font(f),ch,h)[0]
    except Exception as e: return (f,ch,h,"ERR",repr(e)[:80])
    out=[]
    for i,c in enumerate(lt.columns):
        fs=cc.fans(list(zip(c.left,c.right)))
        if fs: out.append((i,len(c.left),fs))
    return (f,ch,h,lt.ok,out)
if __name__=="__main__":
    from cli_anything_inkstitch.regress import census as C
    jobs=[(f,ch,h) for f in C.FONTS if C.find_font(f) for h in C.SIZES_MM for ch in C.CHARS]
    with Pool(4) as p: res=p.map(one,jobs,chunksize=8)
    json.dump(res,open(sys.argv[1],"w"))
    hits=[r for r in res if r[4] and r[3]!="ERR"]
    print(len(jobs),"letters;",len(hits),"with fans;",sum(len(r[4]) for r in hits),"fan columns")
    for r in hits: print(r[0],r[1],r[2],r[3],[(i,n,[ (x['short_mm'],x['long_mm']) for x in fs]) for i,n,fs in r[4]])
