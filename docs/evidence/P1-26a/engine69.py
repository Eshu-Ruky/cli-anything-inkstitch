"""C059 Bold "6" and "9" at 15 mm sewn by the engine (raw plan: no curve refit, no end easing, no
one-pass, no route; underlay and locks off), pinch clamp off vs on. Prints per column the engine's
within-column crossings, satin_sim's count from the plan, and the engine's crossing clusters with
their depth (mm). Run from the repo root."""
import json, sys, tempfile
from pathlib import Path
from click.testing import CliRunner
from lxml import etree
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.artifact.design_model import extract_stitch_blocks
from cli_anything_inkstitch.regress import census as C
from cli_anything_inkstitch.trace import glyph_columns as gc, satin_sim as ss

NS = "{http://inkstitch.org/namespace}"
K = 96 / 25.4


def sew(font, ch, h, clamp, d):
    d.mkdir(parents=True, exist_ok=True)
    w = 3 * h + 10
    svg = d / "t.svg"
    svg.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}mm" height="{w}mm" viewBox="0 0 {w*K:.4f} {w*K:.4f}"></svg>')
    proj = str(d / "t.json"); run = CliRunner().invoke
    assert run(root, ["document", "open", "--project", proj, "--svg", str(svg)]).exit_code == 0
    real = gc.clamp_letter_pinches
    if not clamp:
        gc.clamp_letter_pinches = lambda p: p
    try:
        r = run(root, ["--json", "tools", "text-to-satin", "--project", proj, "--font", font, "--text", ch,
                       "--height-mm", str(h), "--fallback", "satin", "--no-keep-curves", "--end-style", "engine",
                       "--no-one-pass", "--no-route"], catch_exceptions=False)
        (lt,) = gc.plan_text(font, ch, h)
    finally:
        gc.clamp_letter_pinches = real
    assert r.exit_code == 0, r.output
    tree = etree.parse(json.loads(Path(proj).read_text())["svg_path"]); ids = []
    for e in tree.getroot().iter():
        if (e.get(NS + "satin_column") or "").lower() == "true":
            for a in ("contour_underlay", "center_walk_underlay", "zigzag_underlay"):
                e.set(NS + a, "False")
            e.set(NS + "ties", "3"); ids.append(e.get("id"))
    m = d / "m.svg"; tree.write(str(m)); mp = str(d / "m.json")
    assert run(root, ["document", "open", "--project", mp, "--svg", str(m)]).exit_code == 0
    cols = []
    for cid in ids:
        with tempfile.NamedTemporaryFile(suffix=".svg") as f:
            r = run(root, ["--json", "preview", "generate", "--project", mp, "--out", f.name, "--id", cid], catch_exceptions=False)
            plan = extract_stitch_blocks(Path(f.name).read_bytes())
        paths = [[(x / K, y / K) for x, y in p] for b in plan["blocks"] for p in b["paths"]]
        pts = [p for path in paths for p in path]
        cols.append({"id": cid, "stitches": len(pts), "crossings": ss.self_crossings(pts),
                     "clusters": [{k: c[k] for k in ("n", "depth_mm")} for c in ss.crossing_clusters(pts)],
                     "bbox_mm": [round(min(p[0] for p in pts), 2), round(min(p[1] for p in pts), 2),
                                 round(max(p[0] for p in pts), 2), round(max(p[1] for p in pts), 2)]})
    sim = [ss.column_crossings(c) for c in lt.columns]
    return {"engine": cols, "sim": sim, "pinch_clamped": lt.check.get("pinch_clamped")}


if __name__ == "__main__":
    font = str(C.find_font("C059-Bold.otf")); out = {}
    for ch in "69":
        for clamp in (False, True):
            r = sew(font, ch, 15.0, clamp, Path(tempfile.mkdtemp()))
            out[f"{ch}_{'clamp' if clamp else 'off'}"] = r
            print(ch, "clamp" if clamp else "off", "sim", r["sim"], "clamped", r["pinch_clamped"])
            for c in r["engine"]:
                print("   engine", c["stitches"], "st", c["crossings"], "x", c["clusters"], c["bbox_mm"])
    json.dump(out, open(sys.argv[1] if len(sys.argv) > 1 else "engine69.json", "w"), indent=1)
