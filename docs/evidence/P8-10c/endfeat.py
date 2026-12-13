import sys, glob, os, math
sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.abspath(__file__)))
import diag
from cli_anything_inkstitch.embroidery import machine_import as mi
def files(root='/tmp/p810c/gt'):
    for dst in sorted(glob.glob(root+'/*/*.dst')):
        t=dst[:-4]+'.truth.json'
        if not os.path.exists(t):
            t='/tmp/p810c/gt/'+os.path.basename(dst)[:-4]+'.truth.json'
        if os.path.exists(t): yield dst,t
def load(dst,truth):
    els,pos=diag.labels(truth)
    tree=mi.run_engine_import(diag.B,dst)
    blocks,size=mi.read_engine_import(tree)
    vb=[float(v) for v in size['viewBox'].split()]
    ox,oy=(vb[0]+vb[2]/2)/mi.PX_PER_MM,(vb[1]+vb[3]/2)/mi.PX_PER_MM
    def lab(p):
        key=(round(p[0]-ox,1),round(p[1]-oy,1))
        return pos.get(key,[])
    seqs=[]
    for b in blocks:
        runs=[[mi._mm(p) for p in r.points] for r in b.runs]
        seqs.append((runs,mi.recognize_block(runs,[(r.trim_after,r.stop_after) for r in b.runs])))
    return els,lab,seqs
def tops(la,lb):
    A={x[1] for x in la if x[2]=='satin' and not x[3]}; Bs={x[1] for x in lb if x[2]=='satin' and not x[3]}
    return A&Bs
def offset(pairs, k, step):
    # free end side of rung k; rail line through same side of rungs k+step..k+4step
    s_pts=[pairs[k+step*j] for j in range(1,4)]
    out=[]
    for s in (0,1):
        a,b=s_pts[0][s],s_pts[2][s]
        d=mi._unit(mi._sub(b,a)); p=pairs[k][s]
        other=s_pts[0][1-s]
        c=mi._cross(d,mi._sub(p,a)); co=mi._cross(d,mi._sub(other,a))
        out.append(c*(1 if co>0 else -1))   # + = toward the other rail
    return out
if __name__=='__main__':
    for dst,t in files(sys.argv[1] if len(sys.argv)>1 else '/tmp/p810c/gt'):
        els,lab,seqs=load(dst,t)
        for runs,seq in seqs:
            for o in seq:
                if o.kind!='satin' or not o.rows or len(o.rows)<5: continue
                rl=[tops(lab(r.a),lab(r.b)) for r in o.rows]
                from collections import Counter
                mc=Counter(e for s in rl for e in s).most_common(1)
                if not mc: continue
                main=mc[0][0]
                pairs=mi._row_pairs(o.rows)
                for k,step,name in ((0,1,'first'),(len(pairs)-1,-1,'last')):
                    off=offset(pairs,k,step)
                    bad = main not in rl[k]
                    nst=o.rows[k].i1-o.rows[k].i0
                    print(os.path.basename(dst)[:12],name,'BAD' if bad else 'ok ', f'{off[0]:+.2f} {off[1]:+.2f}', nst, f'{o.rows[k].length:.2f}', f'{o.rows[k+step].length:.2f}', f'{o.rows[k+2*step].length:.2f}', f'{o.rows[k+3*step].length:.2f}', f'{o.spacing:.2f}')
