import sys, os; _h=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[_h+'/../P8-10c', _h+'/../P8-10d']
from merged import rows_labelled
from endfeat import files
from collections import Counter
from cli_anything_inkstitch.embroidery import machine_import as mi
C=Counter()
for root in ['/tmp/p810c/gt','/tmp/p810c/gt_nu']:
  for dst,t in files(root):
    if len(sys.argv)>1 and sys.argv[1] not in dst: continue
    mi.TRIM_PIECES=False
    A=rows_labelled(dst,t)
    mi.TRIM_PIECES=True
    Bk={(r.i0,r.i1) for o,L in rows_labelled(dst,t) for r in o.rows}
    for o,L in A:
        maj=Counter(x for x in L if x!='?' and '+' not in x).most_common(1)
        maj=maj[0][0] if maj else None
        for i,(r,l) in enumerate(zip(o.rows,L)):
            if (r.i0,r.i1) not in Bk:
                C[('own' if l==maj else 'foreign')]+=1
                if l==maj: print(dst, i, len(o.rows), mi._pieces(r), round(r.length,2))
print(C)
