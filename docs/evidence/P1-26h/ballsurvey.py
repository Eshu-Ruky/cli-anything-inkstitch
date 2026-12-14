"""Census letters with a column whose fans cover >= 0.3 of its long rail, and which got a ball dot. python ballsurvey.py"""
import sys, json
from multiprocessing import Pool
def one(a):
    f,ch,h=a
    from cli_anything_inkstitch.trace import glyph_columns as G
    from cli_anything_inkstitch.regress import census as C
    try: lt=G.plan_text(C.find_font(f),ch,h)[0]
    except Exception as e: return None
    cand=[(k,round(G._fan_share(c),2)) for k,c in enumerate(lt.columns) if not c.closed and len(c.left)>=3 and G._fan_share(c)>=0.3]
    return (f,ch,h,lt.ok,lt.check.get("ball_dots"),cand) if (cand or lt.check.get("ball_dots")) else None
if __name__=="__main__":
    from cli_anything_inkstitch.regress import census as C
    jobs=[(f,ch,h) for f in C.FONTS if C.find_font(f) for h in C.SIZES_MM for ch in C.CHARS]
    with Pool(4) as p: res=[r for r in p.map(one,jobs,chunksize=8) if r]
    for r in res: print(r)
