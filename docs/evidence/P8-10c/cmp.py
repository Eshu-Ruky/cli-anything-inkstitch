import ast, sys
def rd(f):
    d={}
    for l in open(f):
        if not l[0].isalnum() or '{' not in l: continue
        k,_,v=l.partition(' ')
        try: d[k]=ast.literal_eval(v.strip())
        except Exception: pass
    return d
base=rd(sys.argv[1]); others=[(f,rd(f)) for f in sys.argv[2:]]
keys=[k for k in base if all(k in o for _,o in others)]
print('file'.ljust(30),'| base', ' | '.join(f.split('/')[-1] for f,_ in others))
T={f:[0,0,0] for f in [sys.argv[1]]+[f for f,_ in others]}
for k in keys:
    row=[(sys.argv[1],base[k])]+[(f,o[k]) for f,o in others]
    cells=[]
    for f,x in row:
        em=x['excess']+x['missing']; T[f][0]+=em; T[f][1]+=abs(x['thread_ratio']-1); T[f][2]+=x['holes_mm2']
        cells.append(f"s{x['satin']} r{x['thread_ratio']} p{x['outline_p95_mm']} h{x['holes_mm2']} em{em}")
    print(k[:30].ljust(30),'|',' | '.join(cells))
for f,t in T.items(): print(f.split('/')[-1], 'sum ex+mi',t[0],'sum|ratio-1|',round(t[1],3),'holes',t[2])
