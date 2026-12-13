"""Import each file, re-sew, report check + excess/missing (P8-10b measure).
python regress.py OUT.json [FILTER...]"""
import sys, tempfile, json, math, glob, os
import pyembroidery as pe
from scipy.spatial import cKDTree
from cli_anything_inkstitch.binary import discover, run_extension_full
from cli_anything_inkstitch.embroidery import machine_import as mi
B=discover(); TMP=tempfile.mkdtemp()
R=str(__import__('pathlib').Path(__file__).resolve().parents[1])
FILES=sorted(glob.glob('/tmp/p810c/gt/*/*.dst'))+[R+'/P5-4/out/summit.dst',R+'/P6-8/out/001-Bo_on_navy_cap.pes']
def load(n):
    p=pe.read(str(n)); return [(x/10,y/10,c&pe.COMMAND_MASK) for x,y,c in p.stitches]
def bb(s): return min(p[0] for p in s if p[2]==pe.STITCH),min(p[1] for p in s if p[2]==pe.STITCH)
def unmatched(F,R):
    bf,br=bb(F),bb(R); dx,dy=bf[0]-br[0],bf[1]-br[1]
    R=[(x+dx,y+dy,c) for x,y,c in R]
    tf=cKDTree([p[:2] for p in F if p[2]==pe.STITCH])
    return round(sum(math.dist(a[:2],b[:2]) for a,b in zip(R,R[1:]) if b[2]==pe.STITCH and (tf.query(a[:2])[0]>0.35 or tf.query(b[:2])[0]>0.35)))
out={}
sel=sys.argv[2:]
for f in FILES:
    key=f.split('/gt/')[-1] if '/gt/' in f else os.path.basename(f)
    if sel and not any(s in key for s in sel): continue
    tree,pay=mi.import_machine_file(B,f); ref=pay.pop('_reference')
    svg=f'{TMP}/rs.svg'; tree.write(svg)
    c=mi.replan_check(B,svg,ref)
    data,err=run_extension_full(B,'output',svg,args={'format':'dst'},capture_stdout=True)
    q=f'{TMP}/rs.dst'; open(q,'wb').write(data)
    r=dict(pay['elements'], **{k:c[k] for k in ('outline_p95_mm','thread_ratio','holes_mm2')}, excess=unmatched(load(f),load(q)), missing=unmatched(load(q),load(f)))
    out[key]=r; print(key,r,flush=True)
json.dump(out,open(sys.argv[1],'w'),indent=1)
