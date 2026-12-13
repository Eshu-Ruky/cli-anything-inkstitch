import sys, json
from sweep import sig, diff
from cli_anything_inkstitch.regress import census as C
from cli_anything_inkstitch.trace import glyph_columns as gc
keys = json.load(open(sys.argv[1]))
for k in keys:
    font, h, ch = k.split(" "); h = float(h)
    f = gc.static_font(str(C.find_font(font)), None)
    with C._nudged(0.0): (a,) = gc.plan_text(f, ch, h)
    out = {}
    for e in C.JITTERS[1:]:
        with C._nudged(e): (b,) = gc.plan_text(f, ch, h)
        d = diff(sig(a), sig(b))
        if d: out[f"{e:g}"] = d
    print(k, out or "stable", flush=True)
