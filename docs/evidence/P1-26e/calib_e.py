"""satin_sim (main, saved first with: git show eb5c11c:src/cli_anything_inkstitch/trace/satin_sim.py > ss_main.py) vs this branch against the engine, per open column: random census letters, raw
plan (no curves, engine ends, no one-pass, no route), underlay and ties off. Writes JSON.
python calib_e.py out.json SEED N"""
import json, sys, random, tempfile, importlib.util
from pathlib import Path
from multiprocessing import Pool
from click.testing import CliRunner
from lxml import etree
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.artifact.design_model import extract_stitch_blocks
from cli_anything_inkstitch.regress import census as C
from cli_anything_inkstitch.trace import glyph_columns as gc, satin_sim as ss
spec = importlib.util.spec_from_file_location("ss_main", str(Path(__file__).with_name("ss_main.py")))
ssm = importlib.util.module_from_spec(spec); spec.loader.exec_module(ssm)
NS = "{http://inkstitch.org/namespace}"; K = 96 / 25.4

def job(a):
    font, ch, h = a
    d = Path(tempfile.mkdtemp()); path = str(C.find_font(font))
    try:
        w = 3 * h + 10; svg = d / "t.svg"
        svg.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}mm" height="{w}mm" viewBox="0 0 {w*K:.4f} {w*K:.4f}"></svg>')
        proj = str(d / "t.json"); run = CliRunner().invoke
        run(root, ["document", "open", "--project", proj, "--svg", str(svg)])
        r = run(root, ["--json", "tools", "text-to-satin", "--project", proj, "--font", path, "--text", ch, "--height-mm", str(h),
                       "--fallback", "satin", "--no-keep-curves", "--end-style", "engine", "--no-one-pass", "--no-route"], catch_exceptions=False)
        (lt,) = gc.plan_text(path, ch, h)
        if not lt.ok:
            return {"spec": a, "fill": True}
        tree = etree.parse(json.loads(Path(proj).read_text())["svg_path"]); ids = []
        for e in tree.getroot().iter():
            if (e.get(NS + "satin_column") or "").lower() == "true":
                for k in ("contour_underlay", "center_walk_underlay", "zigzag_underlay"): e.set(NS + k, "False")
                e.set(NS + "ties", "3"); ids.append(e.get("id"))
        m = d / "m.svg"; tree.write(str(m)); mp = str(d / "m.json")
        run(root, ["document", "open", "--project", mp, "--svg", str(m)])
        if len(ids) != len(lt.columns):
            return {"spec": a, "err": f"ids {len(ids)} cols {len(lt.columns)}"}
        cols = []
        for cid, c in zip(ids, lt.columns):
            if c.closed:
                continue
            with tempfile.NamedTemporaryFile(suffix=".svg") as f:
                run(root, ["--json", "preview", "generate", "--project", mp, "--out", f.name, "--id", cid], catch_exceptions=False)
                plan = extract_stitch_blocks(Path(f.name).read_bytes())
            pts = [(x / K, y / K) for b in plan["blocks"] for p in b["paths"] for x, y in p]
            po, pn = ssm.stitches(c.left, c.right), ss.stitches(c.left, c.right)
            cols.append({"engine": [len(pts), ss.self_crossings(pts)], "main": [len(po), ssm.self_crossings(po)],
                         "branch": [len(pn), ss.self_crossings(pn)]})
        return {"spec": a, "cols": cols}
    except Exception as ex:  # noqa: BLE001
        return {"spec": a, "err": repr(ex)[:120]}

if __name__ == "__main__":
    random.seed(int(sys.argv[2]))
    specs = [(random.choice(C.FONTS), random.choice(C.CHARS), random.choice([4.0, 6.0, 8.0, 10.0, 15.0])) for _ in range(int(sys.argv[3]))]
    with Pool(4) as p:
        res = p.map(job, specs)
    json.dump(res, open(sys.argv[1], "w"), indent=0)
    n = sum(len(r.get("cols", [])) for r in res)
    for side in ("main", "branch"):
        ex = sum(1 for r in res for c in r.get("cols", []) if c[side][1] == c["engine"][1])
        st = sum(1 for r in res for c in r.get("cols", []) if c[side][0] == c["engine"][0])
        print(side, f"crossings exact {ex}/{n}", f"stitch count exact {st}/{n}")
