"""Each letter twice: auto_satin's pieces as the engine writes them (repair off, drift check off) and
after svg/route_repair.py; the source columns' rails (before routing) in grey under the whole stitch
plan. python draw_compare.py OUT.png FONT:CH:H ..."""
import sys, json, os
from pathlib import Path
from PIL import Image, ImageDraw
from lxml import etree
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../P1-26f"))
import engine_whole as E
import cli_anything_inkstitch.svg.units as U
import cli_anything_inkstitch.svg.route_repair as R
import cli_anything_inkstitch.commands.tools as T
from cli_anything_inkstitch.artifact.gate import flatten_path
U.check_scale_drift = lambda *a, **k: None
real_repair = R.repair_routed_satins
seen = {}
orig = T.run_tool_core
def rtc(ctx, proj, ext, ids, args, **kw):
    seen["before"] = Path(json.loads(Path(proj).read_text())["svg_path"]).read_bytes()
    return orig(ctx, proj, ext, ids, args, **kw)
T.run_tool_core = rtc

def rails_mm(xml):
    out = []
    for e in etree.fromstring(xml).iter():
        if isinstance(e.tag, str) and (e.get(E.NS + "satin_column") or "").lower() == "true":
            rd = U.satin_rails_d(e.get("d")) or e.get("d")
            for c in rd.replace("M", "\x00M").split("\x00"):
                if c.strip(): out.append([(x / E.K, y / E.K) for x, y in flatten_path(c)])
    return out

tiles = []
for spec in sys.argv[2:]:
    f, ch, h = spec.split(":")
    for label, rep in (("engine's cut", lambda *a, **k: {}), ("repaired", real_repair)):
        R.repair_routed_satins = rep
        proj, svgp = E.make(f, ch, float(h), [])
        src = rails_mm(seen["before"])
        st = E.stitches(E.plan(proj))
        pts = [p for s in st for p in s] + [p for r in src for p in r]
        xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
        s = 110 * 8 / float(h); x0, y0 = min(xs) - .5, min(ys) - .5
        im = Image.new("RGB", (int((max(xs) - x0 + .5) * s), int((max(ys) - y0 + .5) * s) + 20), "white"); d = ImageDraw.Draw(im)
        P = lambda p: ((p[0] - x0) * s, (p[1] - y0) * s + 20)
        for path in st:
            d.line([P(p) for p in path], fill=(60, 90, 200), width=1)
            for p in path:
                x, y = P(p); d.ellipse([x - 1.5, y - 1.5, x + 1.5, y + 1.5], fill=(60, 90, 200))
        for r in src:
            d.line([P(p) for p in r], fill=(230, 60, 40), width=2)
        d.text((3, 3), f"{f[:14]} {ch} {h}mm  {label}  {sum(map(len, st))} st", fill=(0, 0, 0))
        tiles.append(im)
R.repair_routed_satins = real_repair
cols = 2; rows = [tiles[i:i + cols] for i in range(0, len(tiles), cols)]
W = max(sum(t.width for t in r) + 8 * len(r) for r in rows); H = sum(max(t.height for t in r) + 8 for r in rows)
out = Image.new("RGB", (W, H), (235, 235, 235)); y = 0
for r in rows:
    x = 0
    for t in r: out.paste(t, (x, y)); x += t.width + 8
    y += max(t.height for t in r) + 8
out.save(sys.argv[1])
