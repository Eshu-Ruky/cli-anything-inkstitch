"""First planner function whose RETURN VALUE differs (beyond 1e-6 relative) between eps = 0 and a
nudge. Line-level tracing (branch.py) stops at benign splits (shapely's coordinate order, Qhull's
ridge order); return values with a tolerance skip those and stop at the decision that matters.
usage: python retdiff.py FONT CHAR SIZE EPS"""
import sys, math, numpy as np
from cli_anything_inkstitch.regress import census as C
import branch

KEEP = ("/planner/", "/trace/")

def close(a, b, tol=1e-6, depth=0):
    if depth > 6: return True
    if a is b: return True
    if isinstance(a, (bool, str, type(None))) or isinstance(b, (bool, str, type(None))):
        return a == b
    if isinstance(a, (int, float, np.floating, np.integer)) and isinstance(b, (int, float, np.floating, np.integer)):
        a, b = float(a), float(b)
        if math.isnan(a) and math.isnan(b): return True
        return abs(a - b) <= tol * (1 + abs(a))
    if isinstance(a, np.ndarray) or isinstance(b, np.ndarray):
        try:
            a, b = np.asarray(a, float), np.asarray(b, float)
        except (TypeError, ValueError):
            return True
        if a.shape != b.shape: return False
        return a.size == 0 or bool(np.allclose(a, b, rtol=tol, atol=tol, equal_nan=True))
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(close(x, y, tol, depth + 1) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return set(map(str, a)) == set(map(str, b)) and all(close(a[k], b[k], tol, depth + 1) for k in a if k in b)
    if isinstance(a, (set, frozenset)) and isinstance(b, (set, frozenset)):
        return len(a) == len(b)
    if hasattr(a, "geom_type") and hasattr(b, "geom_type"):
        return a.geom_type == b.geom_type and close([a.area, a.length, *a.bounds] if not a.is_empty else [], [b.area, b.length, *b.bounds] if not b.is_empty else [], 1e-5)
    if hasattr(a, "__dict__") and hasattr(b, "__dict__") and type(a) is type(b):
        return close(vars(a), vars(b), tol, depth + 1)
    return True

def run(font, ch, h, eps):
    import numpy as np
    from pathlib import Path
    from cli_anything_inkstitch.planner import columns as col
    from cli_anything_inkstitch.trace import glyph_columns as gc
    cs, _, _ = col.glyph_outline(Path(gc.with_cap_height(font)), ch, h)
    native = [c * (1 + eps) for c in cs]
    allp = np.vstack(native)
    nbox = (allp[:, 0].min(), allp[:, 1].min(), allp[:, 0].max(), allp[:, 1].max())
    rets = []
    def tr(frame, event, arg):
        fn = frame.f_code.co_filename
        if not any(k in fn for k in KEEP):
            return None
        if event == "return" and not frame.f_code.co_name.startswith("<"):
            stack = []; f = frame
            while f is not None:
                if any(k in f.f_code.co_filename for k in KEEP):
                    stack.append(f"{f.f_code.co_name}:{f.f_lineno}")
                f = f.f_back
            rets.append((frame.f_code.co_name, arg, stack, dict(frame.f_locals)))
        return tr
    sys.settrace(tr)
    try:
        branch._plan(native, nbox, ch, h)
    finally:
        sys.settrace(None)
    return rets

if __name__ == "__main__":
    fname, ch, h, eps = sys.argv[1], sys.argv[2], float(sys.argv[3]), float(sys.argv[4])
    font = str(C.find_font(fname))
    A = run(font, ch, h, 0.0); B = run(font, ch, h, eps)
    for i, (x, y) in enumerate(zip(A, B)):
        if x[0] != y[0] or not close(x[1], y[1]):
            print("returns", len(A), len(B), "first differing return", i, x[0], "vs", y[0])
            print("  stack:", x[2])
            print("  eps=0:", repr(x[1])[:300]); print("  nudge:", repr(y[1])[:300])
            # which arguments/locals differ
            for k in x[3]:
                if k in y[3] and not close(x[3][k], y[3][k]):
                    print("  local differs:", k, repr(x[3][k])[:150], "|", repr(y[3][k])[:150])
            break
    else:
        print("no difference", len(A), len(B))
