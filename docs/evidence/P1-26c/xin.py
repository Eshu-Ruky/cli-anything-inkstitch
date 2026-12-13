"""python xin.py out.json listfile : whole-letter top-layer crossings (underlay+ties off), join off vs on (JOIN_PASSING)."""
import json, sys, tempfile, os
from pathlib import Path
from multiprocessing import Pool
from click.testing import CliRunner
from lxml import etree
from shapely.geometry import LineString
from shapely.strtree import STRtree
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.artifact.design_model import extract_stitch_blocks
from cli_anything_inkstitch.trace import glyph_columns as gc

def count(font, ch, h, join, d):
    d.mkdir(parents=True, exist_ok=True)
    k = 96 / 25.4; W = 3 * h + 10
    svg = d / "t.svg"; svg.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}mm" height="{W}mm" viewBox="0 0 {W*k:.4f} {W*k:.4f}"></svg>')
    proj = str(d / "t.json"); run = CliRunner().invoke
    run(root, ["document", "open", "--project", proj, "--svg", str(svg)])
    gc.JOIN_PASSING = join; gc.JOIN_SEWN_GATE = not os.environ.get("NOGATE")
    r = run(root, ["--json", "tools", "text-to-satin", "--project", proj, "--font", font, "--text", ch, "--height-mm", str(h), "--fallback", "satin"] + (["--no-keep-curves"] if os.environ.get("NOKC") else []) + (["--end-style", os.environ["ENDSTYLE"]] if os.environ.get("ENDSTYLE") else []) + (["--no-one-pass", "--no-route"] if os.environ.get("NOPASS") else []), catch_exceptions=False)
    NS = "{http://inkstitch.org/namespace}"
    tree = etree.parse(json.loads(Path(proj).read_text())["svg_path"]); ids = []
    for e in tree.getroot().iter():
        if (e.get(NS + "satin_column") or "").lower() == "true":
            for a in ("contour_underlay", "center_walk_underlay", "zigzag_underlay"): e.set(NS + a, "False")
            e.set(NS + "ties", "3"); ids.append(e.get("id"))
    m = d / "m.svg"; tree.write(str(m)); mp = str(d / "m.json")
    run(root, ["document", "open", "--project", mp, "--svg", str(m)])
    tot = 0; allsegs = []
    for cid in ids:
        with tempfile.NamedTemporaryFile(suffix=".svg") as f:
            run(root, ["--json", "preview", "generate", "--project", mp, "--out", f.name, "--id", cid], catch_exceptions=False)
            plan = extract_stitch_blocks(Path(f.name).read_bytes())
        for b in plan["blocks"]:
            for path in b["paths"]:
                segs = [LineString([path[i], path[i+1]]) for i in range(len(path)-1) if path[i] != path[i+1]]
                allsegs.append(segs)
                t = STRtree(segs)
                tot += sum(1 for i, s in enumerate(segs) for j in t.query(s) if int(j) > i + 1 and s.crosses(segs[int(j)]))
    between = 0
    for a in range(len(allsegs)):
        for b in range(a+1, len(allsegs)):
            t = STRtree(allsegs[b])
            between += sum(1 for s in allsegs[a] for j in t.query(s) if s.crosses(allsegs[b][int(j)]))
    return [tot, between, tot + between, len(ids)]

def job(a):
    n, spec = a
    font, ch, h = spec.rsplit(":", 2)
    base = Path(tempfile.mkdtemp())
    o = count(font, ch, float(h), False, base / "o"); w = count(font, ch, float(h), True, base / "n")
    return {"spec": spec, "off": o, "on": w}

if __name__ == "__main__":
    specs = [l.strip() for l in open(sys.argv[2]) if l.strip()]
    with Pool(4) as p: res = p.map(job, list(enumerate(specs)))
    json.dump(res, open(sys.argv[1], "w"), indent=0)
    for r in res: print(r["spec"].split('/')[-1], r["off"], r["on"], "WORSE" if r["on"][2] > r["off"][2] else "")
