"""Per rung step inside imported satins: features vs truth boundary."""
import sys; sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from endfeat import *
from collections import Counter
import math
root=sys.argv[1] if len(sys.argv)>1 else '/tmp/p810c/gt'
out=[]
for dst,t in files(root):
    els,lab,seqs=load(dst,t)
    for runs,seq in seqs:
        for i,o in enumerate(seq):
            if o.kind!='satin' or not o.rows or len(o.rows)<5 or mi._is_underlay_density(o): continue
            rows=o.rows
            L=[]
            for r in rows:
                tp=tops(lab(r.a),lab(r.b))
                L.append(next(iter(tp)) if len(tp)==1 else (sorted(tp)[0] if tp else 'x'))
            pairs=mi._row_pairs(rows)
            sp=o.spacing
            mids=[((a[0]+b[0])/2,(a[1]+b[1])/2) for a,b in pairs]
            for k in range(2,len(rows)-2):
                sa=math.dist(pairs[k][0],pairs[k-1][0]); sb=math.dist(pairs[k][1],pairs[k-1][1])
                adv0=mi._sub(mids[k-1],mids[k-2]); adv1=mi._sub(mids[k+1],mids[k])
                # advance across the rows
                d=rows[k].dir
                a0=mi._cross(d,mi._sub(mids[k],mids[k-2])); a1=mi._cross(d,mi._sub(mids[k+2],mids[k]))
                lr=rows[k].length/max(rows[k-2].length,1e-6)
                bnd = L[k]!=L[k-1]
                out.append((os.path.basename(dst)[:10],i,k,L[k-1],L[k],bnd,round(sa/sp,2),round(sb/sp,2),round(a0,2),round(a1,2),round(lr,2),round(sp,2)))
import json; json.dump(out,open('/tmp/p810c/bfeat.json','w'))
print(len(out), sum(1 for o in out if o[5]))
