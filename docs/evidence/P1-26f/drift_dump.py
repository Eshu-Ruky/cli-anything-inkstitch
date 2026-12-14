"""text-to-satin with the drift check spied (not enforced): art bbox before/after auto_satin and
every path's flattened x/y extent, both sides. python drift_dump.py FONT CH H"""
import sys, json, math
from pathlib import Path
from lxml import etree
import engine_whole as E, inplace_locks as I
import cli_anything_inkstitch.svg.units as U
import cli_anything_inkstitch.commands.tools as T
seen = {}
U.check_scale_drift = lambda name, b, a, tol: seen.update(b=b, a=a)
orig = T.run_tool_core
def rtc(ctx, proj, ext, ids, args, **kw):
    seen["before"] = Path(json.loads(Path(proj).read_text())["svg_path"]).read_bytes()
    return orig(ctx, proj, ext, ids, args, **kw)
T.run_tool_core = rtc
proj, svgp = E.make(sys.argv[1], sys.argv[2], float(sys.argv[3]), [])
print("art bbox px", seen["b"], "->", seen["a"])
def dump(xml):
    for e in etree.fromstring(xml).iter():
        if isinstance(e.tag, str) and etree.QName(e).localname == "path" and e.get("d"):
            pts = [p for r in I.rails(e.get("d")) for p in r]
            xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
            print("  ", e.get("id"), e.get(E.NS + "path_type") or ("satin" if e.get(E.NS + "satin_column") else "-"),
                  "x %.2f-%.2f y %.2f-%.2f" % (min(xs), max(xs), min(ys), max(ys)), "subpaths", len(I.rails(e.get("d"))))
print("BEFORE"); dump(seen["before"]); print("AFTER"); dump(Path(svgp).read_bytes())
