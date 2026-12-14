"""Single-junction choice trials for one glyph: columns, short ones, ok. python trials.py FONT CH H"""
import sys
import numpy as np
from cli_anything_inkstitch.regress import census as C
from cli_anything_inkstitch.trace import glyph_columns as gc
from cli_anything_inkstitch.planner import art_columns as ac, columns as col
font, ch, h = sys.argv[1], sys.argv[2], float(sys.argv[3])
contours, adv, _ = col.glyph_outline(C.find_font(font), ch, h)
native = contours; allp = np.vstack(native); nbox = (allp[:,0].min(), allp[:,1].min(), allp[:,0].max(), allp[:,1].max())
spacing = min(col.DEFAULT_SPACING_MM, max(ac.MIN_SPACING_MM, 0.075 * h))
opts = []
lt, chk = gc._plan_glyph(native, nbox, ch, h, spacing, ac, col, options_out=opts)
def desc(lt, chk):
    p = gc.flag_stacked(gc._from_letter(lt, bool(chk["ok"]), chk))
    L = [round(gc._centre_length(c), 2) for c in p.columns if not c.closed]
    return f"ok={p.ok} cols={len(p.columns)} short<1mm={sorted(x for x in L if x < 1)} overlap={chk.get('overlap_mm2')}"
print("default", desc(lt, chk)); print("options", opts)
for pi, jo, n in opts:
    for o in gc._junction_options(n):
        try:
            lt, chk = gc._plan_glyph(native, nbox, ch, h, spacing, ac, col, choices={(pi, jo): o})
            print((pi, jo), o, desc(lt, chk))
        except Exception as e:
            print((pi, jo), o, "ERR", type(e).__name__)
