"""Seam metric on engine CSV of one satin, underlay off.
rows = passes rail->rail; turning points = rail penetrations. For each split
penetration: cross position = distance from the rail-A end of its row.
vertical partner = split penetration in a later row within TOL cross; report
along-column distance (row index * pitch approximated by distance between row midpoints)."""
import csv, math, sys, statistics as st
def load(p):
    return [(float(r[3])/10, float(r[4])/10) for r in csv.reader(open(p)) if r and r[0]=="*" and r[2]=="STITCH"]
def rows_of(P):
    # dedupe consecutive identical
    Q=[P[0]]
    for p in P[1:]:
        if math.dist(p,Q[-1])>1e-6: Q.append(p)
    turns=[0]
    for i in range(1,len(Q)-1):
        a=(Q[i][0]-Q[i-1][0],Q[i][1]-Q[i-1][1]); b=(Q[i+1][0]-Q[i][0],Q[i+1][1]-Q[i][1])
        if a[0]*b[0]+a[1]*b[1] < 0: turns.append(i)
    turns.append(len(Q)-1)
    rows=[]
    for k in range(len(turns)-1):
        seg=Q[turns[k]:turns[k+1]+1]
        rows.append(seg)
    return rows
def metric(path, tol=0.3, minrow=8.0):
    rows=[r for r in rows_of(load(path)) if math.dist(r[0],r[-1])>minrow]  # only full-width passes
    # orient: all rows from the same side: alternate; pick side by proximity to row 0 start
    ref=rows[0][0]; out=[]
    for i,r in enumerate(rows):
        if i%2: r=r[::-1]
        L=math.dist(r[0],r[-1]); mid=((r[0][0]+r[-1][0])/2,(r[0][1]+r[-1][1])/2)
        cs=[math.dist(r[0],p) for p in r[1:-1]]
        out.append((mid,L,cs))
    # cumulative along distance
    along=[0.0]
    for i in range(1,len(out)): along.append(along[-1]+math.dist(out[i][0],out[i-1][0]))
    gaps=[]; nsplit=0
    for i,(m,L,cs) in enumerate(out):
        for c in cs:
            nsplit+=1
            g=None
            for j in range(i+1,len(out)):
                if along[j]-along[i]>10: break
                if any(abs(c-d)<tol for d in out[j][2]): g=along[j]-along[i]; break
            if g is not None: gaps.append(g)
    gaps.sort()
    return {"rows":len(out),"splits":nsplit,"pitch_mm":round(along[-1]/(len(out)-1),3),
            "partner_found":len(gaps),
            "p10":round(gaps[len(gaps)//10],2) if gaps else None,
            "median":round(st.median(gaps),2) if gaps else None}
if __name__=="__main__":
    for p in sys.argv[1:]: print(p, metric(p))

def nn2d(path, minrow=8.0):
    rows=[r for r in rows_of(load(path)) if math.dist(r[0],r[-1])>minrow]
    pts=[]; along=0; prev=None
    for i,r in enumerate(rows):
        if i%2: r=r[::-1]
        mid=((r[0][0]+r[-1][0])/2,(r[0][1]+r[-1][1])/2)
        if prev: along+=math.dist(mid,prev)
        prev=mid
        pts+=[(along, math.dist(r[0],p)) for p in r[1:-1]]
    d=[]
    for i,p in enumerate(pts):
        d.append(min(math.dist(p,q) for j,q in enumerate(pts) if j!=i and abs(q[0]-p[0])<5))
    d.sort(); return {"nn_p10":round(d[len(d)//10],2),"nn_median":round(st.median(d),2)}
