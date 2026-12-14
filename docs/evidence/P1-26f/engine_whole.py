"""Whole-letter engine plan (text-to-satin defaults, trims and routing as shipped), and for each
column element: the plan's stitch count without it (the differential cost of that element in place,
locks included only if the engine adds them there). python engine_whole.py FONT CH H [text-to-satin args]
Prints JSON lines: total, then per element id: own centre-ish bbox, delta stitches."""
import json, sys, tempfile, copy
from pathlib import Path
from click.testing import CliRunner
from lxml import etree
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.artifact.design_model import extract_stitch_blocks
from cli_anything_inkstitch.regress import census as C
NS = "{http://inkstitch.org/namespace}"; K = 96 / 25.4
run = CliRunner().invoke

def make(font, ch, h, extra):
    d = Path(tempfile.mkdtemp()); w = 3 * h + 10
    svg = d / "t.svg"; svg.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}mm" height="{w}mm" viewBox="0 0 {w*K:.4f} {w*K:.4f}"></svg>')
    proj = str(d / "t.json")
    run(root, ["document", "open", "--project", proj, "--svg", str(svg)])
    r = run(root, ["--json", "tools", "text-to-satin", "--project", proj, "--font", str(C.find_font(font)), "--text", ch,
                   "--height-mm", str(h), "--fallback", "satin"] + extra, catch_exceptions=False)
    assert r.exit_code == 0, r.output
    return proj, json.loads(Path(proj).read_text())["svg_path"]

def plan(proj):
    import hashlib
    j = json.loads(Path(proj).read_text()); j["svg_sha256"] = hashlib.sha256(Path(j["svg_path"]).read_bytes()).hexdigest()
    Path(proj).write_text(json.dumps(j))
    with tempfile.NamedTemporaryFile(suffix=".svg") as f:
        r = run(root, ["--json", "preview", "generate", "--project", proj, "--out", f.name], catch_exceptions=False)
        return extract_stitch_blocks(Path(f.name).read_bytes())

def stitches(p):
    return [[(x / K, y / K) for x, y in path] for b in p["blocks"] for path in b["paths"]]

if __name__ == "__main__":
    font, ch, h = sys.argv[1], sys.argv[2], float(sys.argv[3]); extra = sys.argv[4:]
    proj, svgp = make(font, ch, h, extra)
    orig = Path(svgp).read_bytes()
    base = stitches(plan(proj)); n0 = sum(map(len, base))
    print(json.dumps({"total": n0, "paths": len(base)}))
    tree = etree.fromstring(orig)
    ids = [e.get("id") for e in tree.iter() if (e.get(NS + "satin_column") or "").lower() == "true"]
    for cid in ids:
        t = etree.fromstring(orig)
        el = [e for e in t.iter() if e.get("id") == cid][0]
        el.getparent().remove(el)
        Path(svgp).write_bytes(etree.tostring(t))
        s = stitches(plan(proj)); n = sum(map(len, s))
        print(json.dumps({"id": cid, "delta": n0 - n, "paths": len(s)}))
    Path(svgp).write_bytes(orig)
