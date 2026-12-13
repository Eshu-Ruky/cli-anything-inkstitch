import sys, os; _h=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[_h+'/../P8-10c', _h+'/../P8-10d']
"""P8-10e: every non-reversing joint inside imported satins (rule off),
labelled same column / different columns / column end. python corner_stat.py [CORNER_DOT]"""
from merged import rows_labelled
from endfeat import files
from collections import Counter
from cli_anything_inkstitch.embroidery import machine_import as mi
mi.SPLIT_CORNERS = False   # measure the joints the rule would cut
C=Counter(); ex=[]
TH=float(sys.argv[1]) if len(sys.argv)>1 else -0.35
for root in ['/tmp/p810c/gt','/tmp/p810c/gt_nu']:
  for dst,t in files(root):
    for o,L in rows_labelled(dst,t):
        rows=o.rows
        lab=[x if (x!='?' and '+' not in x) else None for x in L]
        rev=[mi._dot(a.dir,b.dir)<mi.REVERSAL_COS for a,b in zip(rows,rows[1:])]
        for i in range(1,len(rows)):
            d=mi._dot(rows[i-1].dir,rows[i].dir)
            if d<=TH: continue
            iso = (i-2<0 or rev[i-2]) and (i>=len(rev) or rev[i])
            prev=next((lab[j] for j in range(i-1,-1,-1) if lab[j]),None)
            nxt=next((lab[j] for j in range(i,len(rows)) if lab[j]),None)
            kind='end' if prev is None or nxt is None else ('same' if prev==nxt else 'diff')
            C[(iso,kind)]+=1
            ex.append((iso,kind,round(d,2),dst.split('/p810c/')[1][:30],i,len(rows)))
print(C)
for e in ex:
    if e[0] and e[1]!='diff': print(e)
