"""Where does a 1e-12 outline nudge first change a letter's plan? Runs plan_text's per-letter
stages for eps = 0 and the census JITTERS and prints the first stage whose output differs.
usage: python stages.py FONT CHAR SIZE"""
import sys, numpy as np
from pathlib import Path
from cli_anything_inkstitch.planner import columns as col, art_columns as ac
from cli_anything_inkstitch.planner.autostrokes import letter_strokes
from cli_anything_inkstitch.regress import census as C
from cli_anything_inkstitch.trace import glyph_columns as gc

def sig_strokes(ss):
    return [(len(s.path), s.closed, s.start_cut, s.end_cut, np.array(s.path, float)) for s in ss]

def sig_cols(cs, k):
    out = []
    for c in cs:
        P = np.array(c.pairs, float) / k
        out.append((len(c.pairs), c.closed, P))
    return out

def same(a, b, tol=1e-6):
    if isinstance(a, np.ndarray) or isinstance(b, np.ndarray):
        a, b = np.asarray(a), np.asarray(b)
        return a.shape == b.shape and (a.size == 0 or float(np.abs(a - b).max()) <= tol)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(same(x, y, tol) for x, y in zip(a, b))
    return a == b

def why(a, b, tol=1e-6):
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b): return f"count {len(a)} vs {len(b)}"
        for i, (x, y) in enumerate(zip(a, b)):
            if not same(x, y, tol):
                if isinstance(x, tuple):
                    for j, (u, v) in enumerate(zip(x, y)):
                        if not same(u, v, tol):
                            if isinstance(u, np.ndarray) and u.shape == np.asarray(v).shape:
                                return f"item {i} field {j}: max diff {np.abs(u - v).max():.2e}"
                            return f"item {i} field {j}: {np.shape(u)} vs {np.shape(v)}" if isinstance(u, np.ndarray) else f"item {i} field {j}: {u} vs {v}"
                return f"item {i}"
    return f"{a} vs {b}"

def stages(font, ch, h, eps):
    font = gc.with_cap_height(font)
    cs, adv, _ = col.glyph_outline(Path(font), ch, h)
    native = [c * (1 + eps) for c in cs]
    allp = np.vstack(native)
    nbox = (allp[:, 0].min(), allp[:, 1].min(), allp[:, 0].max(), allp[:, 1].max())
    k = 1 + eps
    st = {}
    s = letter_strokes(native, h, overlap_feet=True); st["strokes"] = sig_strokes(s)
    s = col.tuck_order(s, native, nbox); st["tuck"] = sig_strokes(s)
    spacing = min(col.DEFAULT_SPACING_MM, max(ac.MIN_SPACING_MM, 0.075 * h))
    cols = col.letter_columns(s, native, nbox, spacing, col.RING_OVERLAP_MM, col.BUTT_OVERLAP_MM, tuck=True)
    st["columns"] = sig_cols(cols, k)
    cols = [ac.trim_tips(c) for c in cols]; st["trim"] = sig_cols(cols, k)
    lt = col.Letter(ch, cols, native, nbox, s, butt_overlap=col.BUTT_OVERLAP_MM)
    chk = ac.flat_check(lt); st["check_ok"] = bool(chk["ok"])
    return st

if __name__ == "__main__":
    fname, ch, h = sys.argv[1], sys.argv[2], float(sys.argv[3])
    font = str(C.find_font(fname))
    base = stages(font, ch, h, 0.0)
    for eps in C.JITTERS[1:]:
        o = stages(font, ch, h, eps)
        first = next((k for k in base if not same(base[k], o[k])), None)
        print(f"{eps:+.0e}", first, why(base[first], o[first]) if first else "")
