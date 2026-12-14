"""Lengthening a rung that only just reaches its rail must not change what the engine sews: plan
(binary, preview generate) each letter's planned SVG from before and after the change and compare
the needle drops. python rung_noop.py OLD_DIR NEW_DIR N  (planner_svgs.py outputs; N letters whose
SVG changed, sampled evenly; the letters rung_check.py found misread are listed separately)"""
import json, sys, os, shutil, tempfile, hashlib
from multiprocessing import Pool
from pathlib import Path
from lxml import etree

def plan(svg):
    from click.testing import CliRunner
    from cli_anything_inkstitch.cli import root
    from cli_anything_inkstitch.artifact.design_model import extract_stitch_blocks
    d = Path(tempfile.mkdtemp()); s = d / "t.svg"; shutil.copy(svg, s)
    proj = str(d / "t.json"); run = CliRunner().invoke
    run(root, ["document", "open", "--project", proj, "--svg", str(s)])
    out = d / "plan.svg"
    r = run(root, ["--json", "preview", "generate", "--project", proj, "--out", str(out)])
    p = extract_stitch_blocks(out.read_bytes())
    return [[(round(x, 3), round(y, 3)) for x, y in path] for b in p["blocks"] for path in b["paths"]]

def one(name):
    import math
    a, b = plan(os.path.join(OLD, name)), plan(os.path.join(NEW, name))
    fa, fb = [p for s in a for p in s], [p for s in b for p in s]
    dev = max((math.dist(p, q) for p, q in zip(fa, fb)), default=0.0) if len(fa) == len(fb) else None
    # "same": same drops to 0.01 px (0.003 mm); the rewrite rounds rung ends to 0.001 px
    return name, dev is not None and dev < 0.01, len(fa), len(fb), None if dev is None else round(dev, 4)

OLD, NEW = sys.argv[1], sys.argv[2]
if __name__ == "__main__":
    MIS = {"C059-Bold_J__15.svg", "C059-Bold_J__8.svg", "C059-Bold_r_8.svg", "Inter-Bold_j_15.svg",
           "Inter-Bold_t_15.svg", "LiberationSans-Bold_j_15.svg", "NimbusSans-Bold_j_15.svg"}
    changed = [n for n in sorted(os.listdir(OLD)) if n not in MIS and
               [e.get("d") for e in etree.parse(os.path.join(OLD, n)).iter() if e.get("d")] !=
               [e.get("d") for e in etree.parse(os.path.join(NEW, n)).iter() if e.get("d")]]
    k = int(sys.argv[3]); sample = changed[::max(1, len(changed) // k)][:k]
    with Pool(4) as p:
        res = p.map(one, sample + sorted(MIS))
    same = [r for r in res[:len(sample)] if r[1]]
    print(f"{len(changed)} letters' SVG changed (besides the misread 7); sampled {len(sample)}: same plan (to 0.003 mm) {len(same)}, largest move {max(r[4] for r in res[:len(sample)] if r[4] is not None):.4f} px")
    for r in res[:len(sample)]:
        if not r[1]: print("  differs:", r)
    print("misread 7:"); [print("  ", r) for r in res[len(sample):]]
