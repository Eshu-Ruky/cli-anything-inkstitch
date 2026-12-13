import sys, os; _h=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[_h+'/../P8-10c', _h+'/../P8-10d']
from merged import rows_labelled
from endfeat import files
from collections import Counter
from cli_anything_inkstitch.embroidery import machine_import as mi
C=Counter(); ex=[]
K=int(sys.argv[1]) if len(sys.argv)>1 else 3
TH=float(sys.argv[2]) if len(sys.argv)>2 else 0.15
def advs(rows):
    out=[]
    for j in range(len(rows)-2):
        u=rows[j].dir
        out.append(mi._cross(u, mi._sub(mi._mid(rows[j+2]),mi._mid(rows[j]))) * (1 if j%2==0 else -1))
    return out
for root in ['/tmp/p810c/gt','/tmp/p810c/gt_nu']:
  for dst,t in files(root):
    for o,L in rows_labelled(dst,t):
        rows=o.rows
        lab=[x if (x!='?' and '+' not in x) else None for x in L]
        A=advs(rows)
        for i in range(2,len(rows)-1):
            before=A[max(0,i-1-K):i-1]   # steps j..j+2 all < i  -> j<=i-3 ; use j+2<=i  
            before=[A[j] for j in range(max(0,i-2-K+1),i-1) if j+2<=i]
            after=[A[j] for j in range(i, min(len(A),i+K))]
            if len(before)<K or len(after)<2: continue
            sb,sa=sum(before),sum(after)
            flip = (sb>TH and sa<-TH*len(after)/K) or (sb<-TH and sa>TH*len(after)/K)
            if not flip: continue
            prev=next((lab[j] for j in range(i-1,-1,-1) if lab[j]),None)
            nxt=next((lab[j] for j in range(i,len(rows)) if lab[j]),None)
            kind='end' if prev is None or nxt is None else ('same' if prev==nxt else 'diff')
            C[kind]+=1
            ex.append((kind,dst.split('/p810c/')[1][:30],i,len(rows),round(sb,2),round(sa,2)))
print(C)
for e in ex: print(e)
