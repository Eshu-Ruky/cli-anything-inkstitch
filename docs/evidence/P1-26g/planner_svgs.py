"""Every census letter's text-to-satin columns as planned, before any routing (auto_satin is not run),
one SVG per letter in DIR, for rung_check.py. python planner_svgs.py DIR"""
import os, sys
from multiprocessing import Pool
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../P1-26f"))
DIR = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else None

def one(a):
    f, ch, h = a
    import json
    from pathlib import Path
    import engine_whole as E
    import cli_anything_inkstitch.commands.tools as T
    T.run_tool_core = lambda *a, **k: {}
    try:
        proj, svgp = E.make(f, ch, h, [])
    except Exception as e:
        return repr(e)[:100]
    stem = f"{f.split('.')[0]}_{ch}{'_' if ch.isupper() else ''}_{h:g}"
    Path(DIR, stem + ".svg").write_bytes(Path(svgp).read_bytes())

if __name__ == "__main__":
    from cli_anything_inkstitch.regress import census as C
    jobs = [(f, ch, h) for f in C.FONTS if C.find_font(f) for h in C.SIZES_MM for ch in C.CHARS]
    with Pool(4) as p: out = p.map(one, jobs, chunksize=8)
    print(len(jobs), "letters, errors:", [o for o in out if o])
