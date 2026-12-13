import sys; sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.abspath(__file__))); sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.abspath(__file__))+'/../P8-10c')
import diag
from endfeat import files
from collections import Counter
from cli_anything_inkstitch.embroidery import machine_import as mi
REC=[]
orig=mi._halves
def h(a,b):
    r=orig(a,b)
    if r:
        pa,pb=mi._tail_cut(mi._row_pairs(a.rows)),mi._tail_cut(mi._row_pairs(b.rows))
        width=mi._median([mi._len(mi._sub(x,y)) for x,y in pa[-6:]+pb[-6:]])
        ca,cb=mi._pair_mid(pa[-1]),mi._pair_mid(pb[-1])
        # overlap: distance from cut_b to nearest a pair mid
        dmin=min(mi._len(mi._sub(mi._pair_mid(p),cb)) for p in pa)
        REC.append((a.rows,b.rows,mi._len(mi._sub(ca,cb))/width, dmin/ max(a.spacing,1e-6), a.spacing,width))
    return r
mi._halves=h
for root in ['/tmp/p810c/gt','/tmp/p810c/gt_nu']:
  for dst,t in files(root):
    els,pos=diag.labels(t)
    REC.clear()
    tree=mi.run_engine_import(diag.B,dst)
    blocks,size=mi.read_engine_import(tree)
    vb=[float(v) for v in size['viewBox'].split()]
    ox,oy=(vb[0]+vb[2]/2)/mi.PX_PER_MM,(vb[1]+vb[3]/2)/mi.PX_PER_MM
    lab=lambda p:{x[1] for x in pos.get((round(p[0]-ox,1),round(p[1]-oy,1)),[]) if x[2]=='satin' and not x[3]}
    for b in blocks:
        runs=[[mi._mm(p) for p in r.points] for r in b.runs]
        mi.recognize_block(runs,[(r.trim_after,r.stop_after) for r in b.runs])
    for ar,br,meet,ov,sp,w in REC:
        la=Counter(e for r in ar for e in lab(r.a)&lab(r.b)).most_common(1)
        lb=Counter(e for r in br for e in lab(r.a)&lab(r.b)).most_common(1)
        same = la and lb and la[0][0]==lb[0][0]
        print('SAME' if same else 'DIFF', dst.split('/p810c/')[1], f'meet/w {meet:.2f} nearest/spacing {ov:.2f} w {w:.2f}', la[:1], lb[:1])
