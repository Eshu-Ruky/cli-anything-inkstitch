"""P8-10a: import each machine file without and with the halves merge + dent drop, re-sew with the engine, print the check. python variants.py FILE..."""
import sys, tempfile, json
from pathlib import Path
from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.embroidery import machine_import as mi
B=discover()
orig_m, orig_d = mi._merge_satin_halves, mi._drop_short_stitch_dents
def run(f, merge, dents, out=None):
    mi._merge_satin_halves = orig_m if merge else (lambda s: s)
    mi._drop_short_stitch_dents = orig_d if dents else (lambda p: p)
    tree, pay = mi.import_machine_file(B, f)
    ref = pay.pop("_reference")
    svg = out or tempfile.mktemp(suffix=".svg")
    tree.write(svg)
    c = mi.replan_check(B, svg, ref)
    return pay["elements"]["satin"], {k: c[k] for k in ('outline_p95_mm','thread_ratio','holes_mm2','excess_mm2')}
for f in sys.argv[1:]:
    for m,d in ((0,0),(1,1)):
        print(Path(f).name, 'merge' if m else '-', 'dents' if d else '-', *run(f,m,d))
