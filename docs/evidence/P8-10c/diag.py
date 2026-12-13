"""Label each imported satin's rows with the source element their needle
points came from (ground truth from truth.py) and report hooks (end rows from
another element / underlay / travel), foreign rows, and merged columns."""
import sys, json, math
from collections import Counter
from lxml import etree
from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.embroidery import machine_import as mi
B=discover()
def labels(truth):
    d=json.load(open(truth))
    pos={}
    for e,((eid,k),f,t) in enumerate(zip(d['els'],d['full'],d['top'])):
        ts={(round(x,1),round(y,1)) for x,y in t}
        for x,y in f:
            key=(round(x,1),round(y,1))
            ul = k=='satin' and key not in ts
            pos.setdefault(key,[]).append((e,eid,k,ul))
    return d['els'],pos
def run(dst,truth,verbose=True):
    els,pos=labels(truth)
    tree=mi.run_engine_import(B,dst)
    blocks,size=mi.read_engine_import(tree)
    vb=[float(v) for v in size['viewBox'].split()]
    ox,oy=(vb[0]+vb[2]/2)/mi.PX_PER_MM,(vb[1]+vb[3]/2)/mi.PX_PER_MM
    def lab(p):
        key=(round(p[0]-ox,1),round(p[1]-oy,1))
        c=pos.get(key)
        if not c:
            # tolerate 0.1 rounding
            for dx in (-.1,0,.1):
                for dy in (-.1,0,.1):
                    c=pos.get((round(key[0]+dx,1),round(key[1]+dy,1)))
                    if c: break
                if c: break
        return c or []
    out=[]
    for b in blocks:
        runs=[[mi._mm(p) for p in r.points] for r in b.runs]
        flags=[(r.trim_after,r.stop_after) for r in b.runs]
        seq=mi.recognize_block(runs,flags)
        out.append(seq)
    res={'hooks':[], 'merged':[], 'foreign':[], 'satins':0}
    seen=Counter()
    for seq in out:
        for i,o in enumerate(seq):
            if o.kind!='satin': continue
            res['satins']+=1
            if o.rows:
                rl=[]
                for r in o.rows:
                    la,lb=lab(r.a),lab(r.b)
                    sat_a={(x[1],x[3]) for x in la if x[2]=='satin'}
                    sat_b={(x[1],x[3]) for x in lb if x[2]=='satin'}
                    tops={e for e,u in sat_a if not u}&{e for e,u in sat_b if not u}
                    rl.append((tops, la, lb))
                if sum(1 for t,_,_ in rl if t) < 0.5*len(rl):
                    res.setdefault('ul_pieces',0); res['ul_pieces']=res.get('ul_pieces',0)+1; continue
                maj=Counter(e for t,_,_ in rl for e in t).most_common()
                main=maj[0][0] if maj else None
                srcs=[e for e,c in maj if c>=3]
                for e in srcs: seen[e]+=1
                if len(srcs)>1: res['merged'].append((i,srcs,[c for e,c in maj]))
                for j,(t,la,lb) in enumerate(rl):
                    if main in t: continue
                    desc=lambda L: sorted({f"{x[1]}{'/ul' if x[3] else ''}" for x in L}) or ['?']
                    end = 'first' if j==0 else 'last' if j==len(rl)-1 else f'row {j}/{len(rl)}'
                    rec=(i,main,end,desc(la),desc(lb),round(o.rows[j].length,2))
                    (res['hooks'] if end in('first','last') else res['foreign']).append(rec)
            else:
                res.setdefault('pairs_satins',0); res['pairs_satins']+=1
    src=[e[0] for e in els if e[1]=='satin']
    res['source_satins']=len(src)
    res['unseen']=[e for e in src if e not in seen]
    if verbose:
        for k in ('hooks','foreign','merged'):
            print(k,len(res[k]))
            for r in res[k]: print('  ',r)
        print('satins',res['satins'],'source',len(src),'unseen',res['unseen'], 'pairs-satins',res.get('pairs_satins',0))
    return res
if __name__=='__main__':
    run(sys.argv[1],sys.argv[2])
