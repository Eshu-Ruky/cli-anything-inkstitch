import sys, numpy as np
from pathlib import Path
from cli_anything_inkstitch.planner import columns as col, autostrokes as A
from cli_anything_inkstitch.regress import census as C
from cli_anything_inkstitch.trace import glyph_columns as gc
fname, ch, h = sys.argv[1], sys.argv[2], float(sys.argv[3])
font = str(C.find_font(fname))
cs, _, _ = col.glyph_outline(Path(gc.with_cap_height(font)), ch, h)
for eps in C.JITTERS:
    jo = []
    s = A.letter_strokes([c * (1 + eps) for c in cs], h, overlap_feet=True, junctions_out=jo)
    print(f"{eps:+.0e}", len(s), [(j["type"], j["n_ends"], j.get("through"), j.get("butting")) for d in jo for j in d["junctions"]],
          [(len(x.path), x.start_cut[:2], x.end_cut[:2]) for x in s])
