"""python survey.py out.json : 10 fonts x A-Z a-z 0-9 x 6, 4 mm (P1-26 survey) + 3 bold fonts x 10/20/30; columns per letter."""
import json, string, sys
sys.path.insert(0,'/tmp/p126c')
from multiprocessing import Pool
from fonts import FONTS
def job(a):
    name,h=a
    from cli_anything_inkstitch.trace import glyph_columns as gc
    f=gc.static_font(FONTS[name],None); out=[]
    for ch in string.ascii_uppercase+string.ascii_lowercase+string.digits:
        try: lt=gc.plan_text(f,ch,h)[0]
        except Exception as e:
            out.append({"font":name,"h":h,"ch":ch,"ok":False,"err":repr(e)[:80]}); continue
        out.append({"font":name,"h":h,"ch":ch,"ok":lt.ok,"cols":[[list(map(list,c.left)),list(map(list,c.right))] for c in lt.columns],
                    "joined":lt.check.get("joined_strokes"),"sewn":lt.check.get("join_sewn_crossings")})
    return out
if __name__=='__main__':
    jobs=[(n,h) for n in FONTS for h in (6.0,4.0)]+[(n,h) for n in ('DejaVuSans-Bold.ttf','LiberationSans-Bold.ttf','Inter-Bold.otf') for h in (10.0,20.0,30.0)]
    with Pool(int(sys.argv[2]) if len(sys.argv)>2 else 2) as p: res=p.map(job,jobs)
    json.dump([x for r in res for x in r],open(sys.argv[1],'w'))
