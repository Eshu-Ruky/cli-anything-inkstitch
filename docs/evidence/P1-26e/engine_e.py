"""Engine vs satin_sim for letters (raw plan, underlay and ties off; ../P1-26a/engine69.py harness).
PYTHONPATH=<tree>/src python engine_e.py LABEL out.json FONT:CH:H ..."""
import importlib.util, json, sys, tempfile
from pathlib import Path
from cli_anything_inkstitch.regress import census as C
spec = importlib.util.spec_from_file_location("engine69", str(Path(__file__).resolve().parents[1] / "P1-26a" / "engine69.py"))
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
p = Path(sys.argv[2]); doc = json.loads(p.read_text()) if p.exists() else {}
for a in sys.argv[3:]:
    font, ch, h = a.split(":")
    with tempfile.TemporaryDirectory() as d:
        r = m.sew(str(C.find_font(font)), ch, float(h), True, Path(d))
    k = f"{font} {ch} {h}"
    doc.setdefault(k, {})[sys.argv[1]] = {"engine": [c["crossings"] for c in r["engine"]], "sim": r["sim"],
        "deepest": [max([x["depth_mm"] for x in c["clusters"]] or [0]) for c in r["engine"]],
        "stitches": sum(c["stitches"] for c in r["engine"]), "clamped": r["pinch_clamped"]}
    print(sys.argv[1], k, doc[k][sys.argv[1]])
p.write_text(json.dumps(doc, indent=1))
