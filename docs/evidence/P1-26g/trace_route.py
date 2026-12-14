"""Run the engine's auto_satin pipeline from source (v3.3.0, ./inkstitch) on an SVG and print each
operation: which satin, the normalized start/end, and the extent of what to_satin() returns.
INKSTITCH_SRC_PYTHON=... $INKSTITCH_SRC_PYTHON trace_route.py SVG"""
import os, sys
SRC = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../inkstitch"))
HERE = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../src/cli_anything_inkstitch"))
sys.path.insert(0, SRC); sys.path.append(os.path.join(HERE, "_headless"))
os.environ["INKSTITCH_OFFLINE_SCRIPT"] = "true"
svg = os.path.abspath(sys.argv[1]); os.chdir(SRC)
sys.argv = [os.path.join(SRC, "inkstitch.py"), "--extension=noop"]
import inkex
from lib.elements import SatinColumn
from lib.stitches import auto_satin as A

doc = inkex.load_svg(svg).getroot()
els = [SatinColumn(n) for n in doc.iter() if isinstance(n.tag, str) and n.get(inkex.addNS("satin_column", "inkstitch")) in ("True", "true")]
for e in els:
    print("IN", e.node.get("id"), "rungs", len(e.rungs), "center %.2f px" % e.center_line.length)
g = A.build_graph(els); A.add_jumps(g, els, False)
s, t = A.get_starting_and_ending_nodes(g, els, False, None, None)
ops = A.collapse_sequential_segments(A.path_to_operations(g, A.find_path(g, s, t)))
def ext(el):
    xs = [p[0] for r in el.rails for p in r]; ys = [p[1] for r in el.rails for p in r]
    return "x %.2f-%.2f y %.2f-%.2f" % (min(xs), max(xs), min(ys), max(ys))
for o in ops:
    if isinstance(o, A.SatinSegment):
        el = o.to_satin()
        print("SATIN", o.satin.node.get("id"), "%.3f-%.3f" % (o.start, o.end), "rev" if o.reverse else "", ext(el) if el else "-> None")
    elif isinstance(o, A.RunningStitch):
        print("RUN", o.original_satin.node.get("id") if hasattr(o, "original_satin") else "")
    else:
        print("JUMP")
