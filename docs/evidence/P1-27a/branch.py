"""First diverging line of code between eps = 0 and a nudge: runs plan_text's per-letter stages under
sys.settrace (planner/ and trace/ only), and prints where the executed line sequences part, with the
call stack there. The line just before the split is the decision taken on a float tie.
usage: python branch.py FONT CHAR SIZE EPS"""
import sys, numpy as np, linecache
from pathlib import Path
from cli_anything_inkstitch.planner import columns as col, art_columns as ac
from cli_anything_inkstitch.planner.autostrokes import letter_strokes
from cli_anything_inkstitch.regress import census as C
from cli_anything_inkstitch.trace import glyph_columns as gc

KEEP = ("/planner/", "/trace/")

def run(font, ch, h, eps):
    cs, _, _ = col.glyph_outline(Path(gc.with_cap_height(font)), ch, h)
    native = [c * (1 + eps) for c in cs]
    allp = np.vstack(native)
    nbox = (allp[:, 0].min(), allp[:, 1].min(), allp[:, 0].max(), allp[:, 1].max())
    seq, stacks = [], []
    def tr(frame, event, arg):
        fn = frame.f_code.co_filename
        if not any(k in fn for k in KEEP):
            return None
        if event == "line":
            seq.append((fn, frame.f_lineno))
            if len(seq) % 1 == 0:
                st = []; f = frame
                while f is not None:
                    if any(k in f.f_code.co_filename for k in KEEP):
                        st.append((f.f_code.co_filename.split('/')[-1], f.f_code.co_name, f.f_lineno))
                    f = f.f_back
                stacks.append(st)
        return tr
    sys.settrace(tr)
    try:
        (pl,) = gc.plan_text(font, ch, h) if eps is None else _plan(native, nbox, ch, h)
    finally:
        sys.settrace(None)
    return seq, stacks

def _plan(native, nbox, ch, h):
    # plan_text's per-letter body without the layout (same calls, same order)
    ac_, col_ = gc.require_planner()
    spacing = min(col_.DEFAULT_SPACING_MM, max(ac_.MIN_SPACING_MM, 0.075 * h))
    options = []
    lt, check = gc._plan_glyph(native, nbox, ch, h, spacing, ac_, col_, options_out=options)
    planned = gc.flag_stacked(gc._from_letter(lt, bool(check["ok"]), check))
    if not planned.ok and options:
        planned = gc._search_junctions(native, nbox, ch, h, spacing, ac_, col_, options) or planned
    if planned.ok:
        planned = gc._join_text_seams(native, nbox, ch, h, spacing, ac_, col_, planned) or planned
    if planned.ok:
        planned = gc.clamp_letter_pinches(planned)
    return (planned,)

if __name__ == "__main__":
    fname, ch, h, eps = sys.argv[1], sys.argv[2], float(sys.argv[3]), float(sys.argv[4])
    font = str(C.find_font(fname))
    a, sa = run(font, ch, h, 0.0)
    b, sb = run(font, ch, h, eps)
    i = next((k for k in range(min(len(a), len(b))) if a[k] != b[k]), None)
    print("lines", len(a), len(b), "first split at", i)
    if i is not None:
        for k in range(max(0, i - 4), i):
            print("   ", a[k][0].split('/')[-1], a[k][1], linecache.getline(a[k][0], a[k][1]).rstrip())
        print("  eps=0 ->", a[i][1], linecache.getline(a[i][0], a[i][1]).rstrip())
        print("  nudge ->", b[i][1], linecache.getline(b[i][0], b[i][1]).rstrip())
        print("  stack:", sa[i])
