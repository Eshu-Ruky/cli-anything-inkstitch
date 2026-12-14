"""Needle drops of one column element sewn alone, ties off; argv: FONT CH H INDEX [ul_off]"""
import sys
from pathlib import Path
from lxml import etree
import engine_whole as E
NS = E.NS
font, ch, h, k = sys.argv[1], sys.argv[2], float(sys.argv[3]), int(sys.argv[4])
proj, svgp = E.make(font, ch, h, [])
t = etree.fromstring(Path(svgp).read_bytes())
cols = [e for e in t.iter() if (e.get(NS + "satin_column") or "").lower() == "true"]
keep = cols[k]
print(keep.get("d"))
for e in list(t.iter()):
    if ((e.get(NS + "satin_column") or "").lower() == "true" or e.get(NS + "path_type")) and e is not keep:
        e.getparent().remove(e)
keep.set(NS + "ties", "3")
if "ul_off" in sys.argv: keep.set(NS + "center_walk_underlay", "false")
Path(svgp).write_bytes(etree.tostring(t))
for s in E.stitches(E.plan(proj)):
    print(len(s), [(round(x, 2), round(y, 2)) for x, y in s])
