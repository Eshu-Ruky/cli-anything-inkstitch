import sys; sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.abspath(__file__))); sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.abspath(__file__))+'/../P8-10c')
from merged import *
from endfeat import files
import glob
roots=['/tmp/p810c/gt','/tmp/p810c/gt_nu']
from collections import Counter
C=Counter(); ex=[]
for root in roots:
  for dst,t in files(root):
    for o,L in rows_labelled(dst,t):
        rows=o.rows
        lab=[x if (x!='?' and '+' not in x) else None for x in L]
        for i in range(1,len(rows)):
            gap=rows[i].i0>rows[i-1].i1
            prev=next((lab[j] for j in range(i-1,-1,-1) if lab[j]),None)
            nxt=next((lab[j] for j in range(i,len(rows)) if lab[j]),None)
            if prev is None or nxt is None: kind='end'
            else: kind='same' if prev==nxt else 'diff'
            # count only first joint of each run of unlabelled for diff
            C[(gap,kind)]+=1
            if gap and kind=='same': ex.append((dst.split('/p810c/')[1],i,len(rows)))
print(C)
for e in ex[:40]: print(e)
