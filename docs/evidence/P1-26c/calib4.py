"""Engine (no one-pass, no route, no ease, no curves; underlay+ties off) vs satin_sim from the plan and from the written SVG."""
import json, sys, random, string, tempfile, os
os.environ.update(NOKC='1',ENDSTYLE='engine',NOPASS='1')
sys.path.insert(0,'/tmp/p126c')
from pathlib import Path
from multiprocessing import Pool
from lxml import etree
import xin
from fonts import FONTS
from cli_anything_inkstitch.trace import glyph_columns as gc
from cli_anything_inkstitch.trace import satin_sim as ss
K=96/25.4
class C:
    def __init__(s,l,r): s.left=l; s.right=r
def job(spec):
    font,ch,h=spec.rsplit(':',2); d=Path(tempfile.mkdtemp())
    try:
        gc.JOIN_PASSING=os.environ.get('JOIN')=='1'
        e=xin.count(font,ch,float(h),gc.JOIN_PASSING,d)
        lt=gc.plan_text(gc.static_font(font,None),ch,float(h))[0]
        if not lt.ok: return {"spec":spec,"fallback":True}
        plan=[ss.column_crossings(c) for c in lt.columns]
        svg=[]
        for el in etree.parse(str(d/'m.svg')).getroot().iter():
            if (el.get('{http://inkstitch.org/namespace}satin_column') or '')=='True':
                subs=[s for s in el.get('d').split('M') if s.strip()]
                rails=[[tuple(float(v)/K for v in p.split(',')) for p in s.split('L')] for s in subs]
                svg.append(ss.column_crossings(C(*rails)))
        return {"spec":spec,"engine":e[0],"plan":plan,"svg":svg,"closed":[c.closed for c in lt.columns]}
    except Exception as ex:
        return {"spec":spec,"err":repr(ex)[:100]}
if __name__=='__main__':
    random.seed(int(sys.argv[2])); chars=string.ascii_uppercase+string.ascii_lowercase+string.digits
    specs=[f"{FONTS[random.choice(sorted(FONTS))]}:{random.choice(chars)}:{random.choice(['4','6','10'])}" for _ in range(int(sys.argv[3]))]
    with Pool(4) as p: res=p.map(job,specs)
    json.dump(res,open(sys.argv[1],'w'),indent=0)
