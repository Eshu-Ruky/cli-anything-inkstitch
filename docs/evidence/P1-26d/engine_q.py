"""Lato Black "Q" at 8 and 15 mm sewn by the engine (raw plan, underlay and locks off; the harness of
../P1-26a/engine69.py), pinch clamp off vs on. Per column: the engine's within-column crossings,
satin_sim's count from the plan, and the engine's crossing clusters with depth (mm). Repo root."""
import importlib.util, json, sys, tempfile
from pathlib import Path
from cli_anything_inkstitch.regress import census as C
spec = importlib.util.spec_from_file_location("engine69", Path(__file__).resolve().parents[1] / "P1-26a" / "engine69.py")
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
font = str(C.find_font("Lato-Black.ttf")); out = {}
for h in (8.0, 15.0):
    for clamp in (False, True):
        with tempfile.TemporaryDirectory() as d:
            r = m.sew(font, "Q", h, clamp, Path(d))
        out[f"Q {h:g} clamp={'on' if clamp else 'off'}"] = r
        print(h, clamp, [c["crossings"] for c in r["engine"]], "sim", r["sim"],
              "deepest", [max([x["depth_mm"] for x in c["clusters"]] or [0]) for c in r["engine"]],
              "stitches", [c["stitches"] for c in r["engine"]], r["pinch_clamped"], flush=True)
json.dump(out, open(Path(__file__).with_name("engine_q.json"), "w"), indent=1)
