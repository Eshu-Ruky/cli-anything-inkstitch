"""P8-10b: import each reference file, re-sew it with the engine, print the
check and the thread off the file both ways (mm):
  excess  = re-sew thread with no file needle drop within 0.35 mm
  missing = file thread with no re-sew needle drop within 0.35 mm
Fills rephase their rows, so on fill designs both are large and only the
change matters. python regress.py [NAME-FILTER...]"""
import sys, tempfile, json, math
from pathlib import Path
import pyembroidery as pe
from scipy.spatial import cKDTree
from cli_anything_inkstitch.binary import discover, run_extension_full
from cli_anything_inkstitch.embroidery import machine_import as mi
B=discover()
TMP=tempfile.mkdtemp()
R=Path(__file__).resolve().parents[1]
FILES=[R/'baseline'/n/f'{n}.dst' for n in ('cap_logo','round_patch','small_lettering','wide_shape','tight_curves')]+[R/'P5-4/out/summit.dst',R/'P6-8/out/001-Bo_on_navy_cap.pes',R/'P6-1/out/004-ALEXANDER.dst']
def load(n):
    p=pe.read(str(n)); return [(x/10,y/10,c&pe.COMMAND_MASK) for x,y,c in p.stitches]
def bb(s): return min(p[0] for p in s if p[2]==pe.STITCH),min(p[1] for p in s if p[2]==pe.STITCH)
def unmatched(F,R):
    bf,br=bb(F),bb(R); dx,dy=bf[0]-br[0],bf[1]-br[1]
    R=[(x+dx,y+dy,c) for x,y,c in R]
    tf=cKDTree([p[:2] for p in F if p[2]==pe.STITCH])
    return round(sum(math.dist(a[:2],b[:2]) for a,b in zip(R,R[1:]) if b[2]==pe.STITCH and (tf.query(a[:2])[0]>0.35 or tf.query(b[:2])[0]>0.35)))
sel=sys.argv[1:] 
for f in FILES:
    if sel and not any(s in f.name for s in sel): continue
    tree,pay=mi.import_machine_file(B,str(f)); ref=pay.pop('_reference')
    svg=f'{TMP}/rs_{f.stem}.svg'; tree.write(svg)
    c=mi.replan_check(B,svg,ref)
    data,err=run_extension_full(B,'output',svg,args={'format':'dst'},capture_stdout=True)
    q=f'{TMP}/rs_{f.stem}.dst'; open(q,'wb').write(data)
    print(f.name, pay['elements'], {k:c[k] for k in ('outline_p95_mm','thread_ratio','holes_mm2','excess_mm2')}, 'excess', unmatched(load(f),load(q)), 'missing', unmatched(load(q),load(f)), flush=True)
