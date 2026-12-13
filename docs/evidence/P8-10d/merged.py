"""For each imported satin holding >1 source column: print the row-label
sequence and geometry at each switch."""
import sys, os, json, math
sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.abspath(__file__))+'/../P8-10c')
import diag
from endfeat import files
from collections import Counter
from cli_anything_inkstitch.embroidery import machine_import as mi
def rows_labelled(dst,truth):
    els,pos=diag.labels(truth)
    tree=mi.run_engine_import(diag.B,dst)
    blocks,size=mi.read_engine_import(tree)
    vb=[float(v) for v in size['viewBox'].split()]
    ox,oy=(vb[0]+vb[2]/2)/mi.PX_PER_MM,(vb[1]+vb[3]/2)/mi.PX_PER_MM
    def lab(p):
        return pos.get((round(p[0]-ox,1),round(p[1]-oy,1)),[])
    out=[]
    for b in blocks:
        runs=[[mi._mm(p) for p in r.points] for r in b.runs]
        flags=[(r.trim_after,r.stop_after) for r in b.runs]
        for o in mi.recognize_block(runs,flags):
            if o.kind!='satin' or not o.rows: continue
            L=[]
            for r in o.rows:
                la,lb=lab(r.a),lab(r.b)
                ta={x[1] for x in la if x[2]=='satin' and not x[3]}
                tb={x[1] for x in lb if x[2]=='satin' and not x[3]}
                t=ta&tb
                L.append(sorted(t)[0] if len(t)==1 else ('?' if not t else '+'.join(sorted(t))))
            out.append((o,L))
    return out
if __name__=='__main__':
    sel=sys.argv[1:]
    for dst,t in files():
        if sel and not any(s in dst for s in sel): continue
        for o,L in rows_labelled(dst,t):
            c=Counter(L); srcs=[e for e,n in c.items() if n>=3 and e not in('?',) and '+' not in e]
            if len(srcs)>1:
                # compress
                comp=[]
                for x in L:
                    if comp and comp[-1][0]==x: comp[-1][1]+=1
                    else: comp.append([x,1])
                print(dst.split('/p810c/')[1], len(L), ' '.join(f'{a}x{n}' for a,n in comp))
