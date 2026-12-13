"""Engine stitches per column for one letter, text-to-satin defaults (underlay, ties as written).
python micro_engine.py FONT CH H"""
import json, sys, tempfile, math
from pathlib import Path
from click.testing import CliRunner
from lxml import etree
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.artifact.design_model import extract_stitch_blocks
from cli_anything_inkstitch.regress import census as C
from cli_anything_inkstitch.trace import glyph_columns as gc
NS = "{http://inkstitch.org/namespace}"; K = 96 / 25.4
font, ch, h = sys.argv[1], sys.argv[2], float(sys.argv[3])
d = Path(tempfile.mkdtemp()); path = str(C.find_font(font)); w = 3*h+10
svg = d/"t.svg"; svg.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}mm" height="{w}mm" viewBox="0 0 {w*K:.4f} {w*K:.4f}"></svg>')
proj = str(d/"t.json"); run = CliRunner().invoke
run(root, ["document","open","--project",proj,"--svg",str(svg)])
r = run(root, ["--json","tools","text-to-satin","--project",proj,"--font",path,"--text",ch,"--height-mm",str(h),"--fallback","satin"] + sys.argv[4:], catch_exceptions=False)
assert r.exit_code == 0, r.output
tree = etree.parse(json.loads(Path(proj).read_text())["svg_path"])
ids = [e.get("id") for e in tree.getroot().iter() if (e.get(NS+"satin_column") or "").lower()=="true" or e.get(NS+"stroke_method")]
tot = 0
for cid in ids:
  with tempfile.NamedTemporaryFile(suffix=".svg") as f:
    run(root, ["--json","preview","generate","--project",proj,"--out",f.name,"--id",cid], catch_exceptions=False)
    plan = extract_stitch_blocks(Path(f.name).read_bytes())
  for b in plan["blocks"]:
    for p in b["paths"]:
        print(cid, end=" ")
        pts = [(x/K, y/K) for x, y in p]; tot += len(pts)
        xs=[q[0] for q in pts]; ys=[q[1] for q in pts]
        print(len(pts), "stitches  bbox %.2f x %.2f mm" % (max(xs)-min(xs), max(ys)-min(ys)), "at (%.2f, %.2f)" % (min(xs), min(ys)))
print("total", tot, "paths", sum(len(b["paths"]) for b in plan["blocks"]))
