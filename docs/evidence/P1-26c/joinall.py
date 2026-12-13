"""List letters whose plan changes when the join is allowed on passing letters."""
import json, string, sys
from multiprocessing import Pool
sys.path.insert(0,'/tmp/p126c')
from fonts import FONTS
from cli_anything_inkstitch.trace import glyph_columns as gc
SIZES=[float(x) for x in sys.argv[2].split(',')]
def job(args):
    name, h = args
    f = gc.static_font(FONTS[name], None); out=[]
    for ch in string.ascii_uppercase+string.ascii_lowercase+string.digits:
        try:
            gc.JOIN_PASSING=False; o=gc.plan_text(f,ch,h)[0]
            gc.JOIN_PASSING=True; n=gc.plan_text(f,ch,h)[0]
        except Exception as e:
            continue
        if 'joined_strokes' in n.check and 'joined_strokes' not in o.check:
            out.append(f"{FONTS[name]}:{ch}:{h:g}")
    return out
if __name__=='__main__':
    names=sys.argv[3].split(',') if len(sys.argv)>3 else list(FONTS)
    with Pool(4) as p:
        res=p.map(job,[(n,h) for n in names for h in SIZES])
    L=[x for r in res for x in r]
    open(sys.argv[1],'w').write('\n'.join(L)+'\n'); print(len(L))
