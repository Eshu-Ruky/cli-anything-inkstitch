"""Unmatched re-sew thread: python unmatched.py FILE.dst RESEW.dst... (controls: self, 1 mm shift)."""
import pyembroidery as pe, math, sys
from scipy.spatial import cKDTree
def load(n):
    p=pe.read(n); return [(x/10,y/10,c) for x,y,c in p.stitches]
def bb(s): xs=[p[0] for p in s if p[2]==pe.STITCH]; ys=[p[1] for p in s if p[2]==pe.STITCH]; return min(xs),min(ys)
def unmatched(F,R,shift=(0,0)):
    bf,br=bb(F),bb(R); dx,dy=bf[0]-br[0]+shift[0],bf[1]-br[1]+shift[1]
    R=[(x+dx,y+dy,c) for x,y,c in R]
    tf=cKDTree([p[:2] for p in F if p[2]==pe.STITCH])
    un=[(a,b) for a,b in zip(R,R[1:]) if b[2]==pe.STITCH and (tf.query(a[:2])[0]>0.35 or tf.query(b[:2])[0]>0.35)]
    return round(sum(math.dist(a[:2],b[:2]) for a,b in un))
F=load(sys.argv[1])
print('self',unmatched(F,F),'self+1mm',unmatched(F,F,(1.0,0)))
for r in sys.argv[2:]: print(r,unmatched(F,load(r)))
