import sys, os; _h=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[_h+'/../P8-10c', _h+'/../P8-10d']
import sys, json
import diag
from endfeat import files
from collections import Counter
from cli_anything_inkstitch.embroidery import machine_import as mi
rows_out=[]
for root in ['/tmp/p810c/gt','/tmp/p810c/gt_nu']:
  for dst,t in files(root):
    els,pos=diag.labels(t)
    tree=mi.run_engine_import(diag.B,dst); blocks,size=mi.read_engine_import(tree)
    vb=[float(v) for v in size['viewBox'].split()]
    ox,oy=(vb[0]+vb[2]/2)/mi.PX_PER_MM,(vb[1]+vb[3]/2)/mi.PX_PER_MM
    lab=lambda p: pos.get((round(p[0]-ox,1),round(p[1]-oy,1)),[])
    for b in blocks:
        runs=[[mi._mm(p) for p in r.points] for r in b.runs]
        seq=mi.recognize_block(runs,[(r.trim_after,r.stop_after) for r in b.runs])
        for i,o in enumerate(seq):
            if o.kind!='satin' or not o.rows or len(o.rows)<4: continue
            for end in ('first','last'):
                R=o.rows if end=='first' else [mi.Stroke(r.i1,r.i0,r.b,r.a) for r in reversed(o.rows)]
                r0,r1=R[0],R[1]
                top1={x[1] for x in lab(r1.a) if x[2]=='satin' and not x[3]} & {x[1] for x in lab(r1.b) if x[2]=='satin' and not x[3]}
                if not top1: continue
                m=sorted(top1)[0]
                ok0=any(x[1]==m and not x[3] for x in lab(r0.a)) and any(x[1]==m and not x[3] for x in lab(r0.b))
                w=r1.length; sp=o.spacing
                d=mi._len(mi._sub(r0.a,r1.b))
                rows_out.append((end, ok0, d/w, d/max(sp,1e-6), r0.length/w, dst.split('/p810c/')[1][:26], i, prev_ul := bool(o.ul_model)))

from collections import Counter
for end in ('first','last'):
  for th in (0.2,0.3,0.4,0.5):
    C=Counter((r[1]) for r in rows_out if r[0]==end and r[2]>th)
    print(end, th, 'own',C[True],'foreign',C[False], 'of own',sum(1 for r in rows_out if r[0]==end and r[1]),'foreign total',sum(1 for r in rows_out if r[0]==end and not r[1]))
