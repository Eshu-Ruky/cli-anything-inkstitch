"""Caladea "X" 8 mm sewn by the engine (raw plan, underlay and locks off; ../P1-26a/engine69.py's
harness). Run once on main and once on this branch (PYTHONPATH=<main checkout>/src for main):
python engine_x.py LABEL. Appends to engine_x.json."""
import importlib.util, json, sys, tempfile
from pathlib import Path
from cli_anything_inkstitch.regress import census as C
spec = importlib.util.spec_from_file_location("engine69", Path(__file__).resolve().parents[1] / "P1-26a" / "engine69.py")
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
with tempfile.TemporaryDirectory() as d:
    r = m.sew(str(C.find_font("Caladea-Regular.ttf")), "X", 8.0, True, Path(d))
print(sys.argv[1], "engine", [c["crossings"] for c in r["engine"]], "sim", r["sim"],
      "deepest", [max([x["depth_mm"] for x in c["clusters"]] or [0]) for c in r["engine"]],
      "stitches", sum(c["stitches"] for c in r["engine"]))
p = Path(__file__).with_name("engine_x.json")
doc = json.loads(p.read_text()) if p.exists() else {}
doc[sys.argv[1]] = r
p.write_text(json.dumps(doc, indent=1))
