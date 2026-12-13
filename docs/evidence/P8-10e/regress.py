"""Import each file, re-sew, report check + excess/missing (P8-10b measure).
python regress.py OUT.json [FILTER...]

P8-10e: P8-10c's version aligned the re-sew to the file by bounding-box
corner. One DST step (0.1 mm) of difference in that corner (a dropped end row
moved the lowest needle point) shifted the whole re-sew, and a dense run on
the 0.35 mm threshold then read 1.4 m worse (wide_shape). The re-sew is now
placed at the best of the 3 x 3 one-step shifts around the corner match, the
same shift for excess and missing. Set REGRESS_BBOX=1 for the old alignment.
Env REGRESS_FLAGS: comma list of machine_import module flags to set False."""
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
def _um(F,R,dx,dy):
    R=[(x+dx,y+dy,c) for x,y,c in R]
    tf=cKDTree([p[:2] for p in F if p[2]==pe.STITCH])
    return sum(math.dist(a[:2],b[:2]) for a,b in zip(R,R[1:]) if b[2]==pe.STITCH and (tf.query(a[:2])[0]>0.35 or tf.query(b[:2])[0]>0.35))
def unmatched(F,R):
    bf,br=bb(F),bb(R); dx,dy=bf[0]-br[0],bf[1]-br[1]
    return round(_um(F,R,dx,dy))
def ex_mi(F,R):
    """excess, missing at the best one-step shift around the corner match."""
    bf,br=bb(F),bb(R); dx,dy=bf[0]-br[0],bf[1]-br[1]
    if os.environ.get('REGRESS_BBOX'):
        return round(_um(F,R,dx,dy)), round(_um(R,F,-dx,-dy))
    best=None
    for ex in (-0.1,0,0.1):
        for ey in (-0.1,0,0.1):
            e=_um(F,R,dx+ex,dy+ey); m=_um(R,F,-dx-ex,-dy-ey)
            if best is None or e+m<best[0]+best[1]: best=(e,m)
    return round(best[0]),round(best[1])
for _f in filter(None,os.environ.get('REGRESS_FLAGS','').split(',')):
    setattr(mi,_f,False)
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
    r=dict(pay['elements'], **{k:c[k] for k in ('outline_p95_mm','thread_ratio','holes_mm2')}, **dict(zip(('excess','missing'),ex_mi(load(f),load(q)))))
    out[key]=r; print(key,r,flush=True)
json.dump(out,open(sys.argv[1],'w'),indent=1)
