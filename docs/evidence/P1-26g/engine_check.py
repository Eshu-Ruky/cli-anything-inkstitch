"""Judge routed pieces with the engine's own reader (Ink/Stitch v3.3.0 from source, ./inkstitch):
for each letter's before / engine / repaired SVGs (repair_sweep.py with REPAIR_SVGS=DIR), every output
satin's rails as SatinColumn.rails reads them must lie on one source column's two rails (0.1 mm), and
together the pieces must cover every source rail. Control: the engine's own output for the five
letters P1-26f found must fail. $INKSTITCH_SRC_PYTHON engine_check.py DIR"""
import os, sys, glob, json
SRC = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../inkstitch"))
HERE = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../src/cli_anything_inkstitch"))
sys.path.insert(0, SRC); sys.path.append(os.path.join(HERE, "_headless"))
os.environ["INKSTITCH_OFFLINE_SCRIPT"] = "true"
d = os.path.abspath(sys.argv[1]); os.chdir(SRC)
sys.argv = [os.path.join(SRC, "inkstitch.py"), "--extension=noop"]
import inkex
from shapely.geometry import LineString, Point
from shapely.ops import unary_union
from lib.elements import SatinColumn
TOL = 0.1 * 96 / 25.4   # these documents are px-unit (viewBox = mm size at 96 dpi)

def satins(path, skip=()):
    doc = inkex.load_svg(path).getroot()
    return [SatinColumn(n) for n in doc.iter() if isinstance(n.tag, str) and n.get("id") not in skip
            and n.get(inkex.addNS("satin_column", "inkstitch")) in ("True", "true")]

def pts(line, step=0.25):
    n = max(2, int(line.length / step) + 1)
    return [line.interpolate(i / (n - 1), normalized=True) for i in range(n)]


def judge(before, after):
    src = satins(before)
    ids = {s.node.get("id") for s in src}
    # the reference is the rails as written (text-to-satin writes a column's two rails first, then
    # its rungs), not as the engine reads the source: rung_check.py finds 7 planned columns the engine
    # itself misreads (C059 Bold "r" 8 mm: a rung that misses a curved rail is read as one)
    rails = [[LineString(r) for r in s.filtered_subpaths[:2]] for s in src]
    misread, covered = 0, [[[] for _ in (0, 1)] for _ in src]
    for o in satins(after, ids):
        orails = [LineString(r) for r in o.rails]
        home = None
        for i, sr in enumerate(rails):
            hit = [min(range(2), key=lambda k: max(sr[k].distance(p) for p in pts(r))) for r in orails]
            ok = all(max(sr[k].distance(p) for p in pts(r)) < TOL for k, r in zip(hit, orails))
            if ok and sorted(hit) == [0, 1]:
                home = i; break
        if home is None:
            misread += 1; continue
        for k, r in zip(hit, orails):
            covered[home][k].append(r.buffer(TOL))
    bare = 0.0
    for i, sr in enumerate(rails):
        for k in (0, 1):
            cov = unary_union(covered[i][k]) if covered[i][k] else None
            bare += sr[k].length if cov is None else sr[k].difference(cov).length
    return misread, round(bare / (96 / 25.4), 2)

out = {}
for b in sorted(glob.glob(os.path.join(d, "*_before.svg"))):
    stem = b[:-len("_before.svg")]
    out[os.path.basename(stem)] = {"engine": judge(b, stem + "_engine.svg"), "repaired": judge(b, stem + "_repaired.svg")}
    print(os.path.basename(stem), "engine: misread %d, bare %.2f mm" % out[os.path.basename(stem)]["engine"],
          "| repaired: misread %d, bare %.2f mm" % out[os.path.basename(stem)]["repaired"])
with open(os.path.join(d, "engine_check.json"), "w") as fh:
    json.dump(out, fh)
