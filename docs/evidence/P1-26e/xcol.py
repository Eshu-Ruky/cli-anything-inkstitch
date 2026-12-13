"""Caladea X 8 mm column 4 on the old planner: engine stitches vs satin_sim stitches."""
import json, sys, tempfile
from pathlib import Path
from click.testing import CliRunner
from lxml import etree
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.artifact.design_model import extract_stitch_blocks
from cli_anything_inkstitch.regress import census as C
from cli_anything_inkstitch.trace import glyph_columns as gc, satin_sim as ss
NS = "{http://inkstitch.org/namespace}"; K = 96/25.4
d = Path(tempfile.mkdtemp()); h = 8.0; font = str(C.find_font("Caladea-Regular.ttf"))
w = 3*h+10; svg = d/"t.svg"
svg.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}mm" height="{w}mm" viewBox="0 0 {w*K:.4f} {w*K:.4f}"></svg>')
proj = str(d/"t.json"); run = CliRunner().invoke
assert run(root, ["document","open","--project",proj,"--svg",str(svg)]).exit_code == 0
r = run(root, ["--json","tools","text-to-satin","--project",proj,"--font",font,"--text","X","--height-mm",str(h),"--fallback","satin","--no-keep-curves","--end-style","engine","--no-one-pass","--no-route"], catch_exceptions=False)
assert r.exit_code == 0, r.output
(lt,) = gc.plan_text(font, "X", h)
tree = etree.parse(json.loads(Path(proj).read_text())["svg_path"]); ids = []; ds = {}
for e in tree.getroot().iter():
    if (e.get(NS+"satin_column") or "").lower() == "true":
        for a in ("contour_underlay","center_walk_underlay","zigzag_underlay"): e.set(NS+a,"False")
        e.set(NS+"ties","3"); ids.append(e.get("id")); ds[e.get("id")] = e.get("d")
m = d/"m.svg"; tree.write(str(m)); mp = str(d/"m.json")
assert run(root, ["document","open","--project",mp,"--svg",str(m)]).exit_code == 0
k = int(sys.argv[2]); cid = ids[k]
with tempfile.NamedTemporaryFile(suffix=".svg") as f:
    run(root, ["--json","preview","generate","--project",mp,"--out",f.name,"--id",cid], catch_exceptions=False)
    plan = extract_stitch_blocks(Path(f.name).read_bytes())
eng = [(x/K, y/K) for b in plan["blocks"] for p in b["paths"] for x, y in p]
c = lt.columns[k]
sim = ss.stitches(c.left, c.right)
out = {"id": cid, "d": ds[cid], "left": c.left, "right": c.right, "engine": eng, "sim": sim,
       "engine_x": ss.self_crossings(eng), "sim_x": ss.self_crossings(sim),
       "transform": tree.getroot().find(".//{http://www.w3.org/2000/svg}path[@id='%s']" % cid).getparent().get("transform") if False else None}
json.dump(out, open(sys.argv[1], "w"), indent=0)
print(cid, "engine", len(eng), out["engine_x"], "sim", len(sim), out["sim_x"])
