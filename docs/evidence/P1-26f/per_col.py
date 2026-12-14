"""Each column element sewn alone with ties off (inkstitch:ties=3, reader lib/elements/element.py
ties / lock_stitches), as written and with its underlay off, so the stitches split into top layer
and underlay. Control: a long stem must come out ~2 drops per zigzag_spacing of length.
python per_col.py FONT CH H"""
import json, sys, tempfile, hashlib
from pathlib import Path
from lxml import etree
import engine_whole as E
NS = E.NS
UL = ("center_walk_underlay", "contour_underlay", "zigzag_underlay")
font, ch, h = sys.argv[1], sys.argv[2], float(sys.argv[3])
proj, svgp = E.make(font, ch, h, sys.argv[4:])
orig = Path(svgp).read_bytes()
ids = [e.get("id") for e in etree.fromstring(orig).iter() if (e.get(NS + "satin_column") or "").lower() == "true"]
def alone(cid, ul_off):
    t = etree.fromstring(orig)
    for e in list(t.iter()):
        if ((e.get(NS + "satin_column") or "").lower() == "true" or e.get(NS + "path_type")) and e.get("id") != cid:
            e.getparent().remove(e)
    el = [e for e in t.iter() if e.get("id") == cid][0]
    el.set(NS + "ties", "3")
    ul = [u for u in UL if (el.get(NS + u) or "").lower() == "true"]
    if ul_off:
        for u in UL: el.set(NS + u, "false")
    Path(svgp).write_bytes(etree.tostring(t))
    st = E.stitches(E.plan(proj)); pts = [p for s in st for p in s]
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    return len(pts), ul, (max(xs) - min(xs), max(ys) - min(ys))
for cid in ids:
    n, ul, bb = alone(cid, False); n0, _, _ = alone(cid, True)
    print(json.dumps({"id": cid, "all": n, "top": n0, "underlay": n - n0, "ul": ul, "bbox_mm": [round(bb[0], 2), round(bb[1], 2)]}))
Path(svgp).write_bytes(orig)
