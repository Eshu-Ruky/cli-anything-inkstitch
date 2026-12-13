"""Compare the medial-axis graph (raw, pruned, junctions, chains) under outline nudges."""
import sys, numpy as np
from pathlib import Path
from cli_anything_inkstitch.planner import columns as col, autostrokes as A
from cli_anything_inkstitch.regress import census as C
from cli_anything_inkstitch.trace import glyph_columns as gc

def axis(font, ch, h, eps):
    cs, _, _ = col.glyph_outline(Path(gc.with_cap_height(font)), ch, h)
    contours = [c * (1 + eps) for c in cs]
    w = A.stroke_width_mm(contours)
    if 0 < w < A.PLAN_MIN_STROKE_MM:
        contours = [c * (A.PLAN_MIN_STROKE_MM / w) for c in contours]
    allp = np.vstack(contours); box = (allp[:,0].min(), allp[:,1].min(), allp[:,0].max(), allp[:,1].max())
    out = []
    for piece in A.islands(contours):
        glyph = col.Letter("?", [], piece, box).glyph()
        v, r, e = A.medial_axis(piece, glyph)
        pe = A.prune(v, r, e)
        adj = A._adjacency(pe); chains = A._branches(adj)
        deg = sorted(len(s) for s in adj.values() if len(s) >= 3)
        out.append(dict(raw=len(e), pruned=len(pe), deg=deg, chains=sorted(round(A._length(v, c), 3) for c in chains),
                        nv=len(v)))
    return out

fname, ch, h = sys.argv[1], sys.argv[2], float(sys.argv[3])
font = str(C.find_font(fname))
for eps in C.JITTERS:
    print(f"{eps:+.0e}", axis(font, ch, h, eps))
