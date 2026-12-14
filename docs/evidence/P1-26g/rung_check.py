"""Which planned satins the engine reads with a rung for a rail: text-to-satin writes each column as
its two rails, then its rungs, so the engine's SatinColumn.rail_indices (v3.3.0 from source) must be
[0, 1]. Also per satin whether every rung crosses both rails as the engine flattens them.
$INKSTITCH_SRC_PYTHON rung_check.py DIR  (planner_svgs.py output)"""
import os, sys, glob, json
SRC = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../inkstitch"))
HERE = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../src/cli_anything_inkstitch"))
sys.path.insert(0, SRC); sys.path.append(os.path.join(HERE, "_headless"))
os.environ["INKSTITCH_OFFLINE_SCRIPT"] = "true"
d = os.path.abspath(sys.argv[1]); os.chdir(SRC)
sys.argv = [os.path.join(SRC, "inkstitch.py"), "--extension=noop"]
import inkex
from shapely.geometry import LineString
from lib.elements import SatinColumn
letters = sats = misread = short_rungs = 0
bad = []
for f in sorted(glob.glob(os.path.join(d, "*.svg"))):
    doc = inkex.load_svg(f).getroot(); letters += 1
    for n in doc.iter():
        if not (isinstance(n.tag, str) and n.get(inkex.addNS("satin_column", "inkstitch")) in ("True", "true")):
            continue
        s = SatinColumn(n); sats += 1
        paths = [LineString(p) for p in s.filtered_subpaths if len(p) > 1]
        if len(paths) < 3:
            continue
        miss = sum(1 for r in paths[2:] if not (r.intersects(paths[0]) and r.intersects(paths[1])))
        short_rungs += miss
        if sorted(s.rail_indices) != [0, 1]:
            misread += 1; bad.append((os.path.basename(f), n.get("id"), s.rail_indices, miss))
print(letters, "letters,", sats, "satins; rail misread:", misread, "; rungs missing a rail:", short_rungs)
for b in bad: print(" ", *b)
