import sys, os; _h=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[_h+'/../P8-10c', _h+'/../P8-10d']
import sys, json
import diag
from endfeat import files
from collections import Counter
from cli_anything_inkstitch.embroidery import machine_import as mi
C=Counter(); ex={}
for dst,t in files('/tmp/p810c/gt'):
    els,pos=diag.labels(t)
    tree=mi.run_engine_import(diag.B,dst); blocks,size=mi.read_engine_import(tree)
    vb=[float(v) for v in size['viewBox'].split()]
    ox,oy=(vb[0]+vb[2]/2)/mi.PX_PER_MM,(vb[1]+vb[3]/2)/mi.PX_PER_MM
    lab=lambda p: pos.get((round(p[0]-ox,1),round(p[1]-oy,1)),[])
    for b in blocks:
        runs=[[mi._mm(p) for p in r.points] for r in b.runs]
        seq=mi.recognize_block(runs,[(r.trim_after,r.stop_after) for r in b.runs])
        for i,o in enumerate(seq):
            if o.kind!='satin' or not o.rows or len(o.rows)<3: continue
            r0=o.rows[0]
            ta={x[1] for x in lab(r0.a) if x[2]=='satin' and x[3]}
            tb={x[1] for x in lab(r0.b) if x[2]=='satin' and not x[3]}
            t1={x[1] for x in lab(o.rows[1].a) if x[2]=='satin' and not x[3]}
            if ta & tb & t1:
                prev=seq[i-1] if i else None
                k=(bool(o.ul_model), prev.kind if prev else None, prev.note if prev else None, r0.i1-r0.i0)
                C[k]+=1; ex.setdefault(k,[]).append((dst.split('/gt/')[1][:22],i,round(r0.length,2)))
for k,v in C.most_common(): print(k,v,ex[k][:3])
