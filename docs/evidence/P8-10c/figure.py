"""P8-10c figure: the file's needle path (grey) with the imported satins'
rails drawn over it (blue), first rung of each satin red, before (all three
P8-10c rules off = the P8-10b import) and after. Whole designs.
python figure.py OUT.png FILE.dst [FILE.dst ...]"""
import sys
import pyembroidery as pe
from PIL import Image, ImageDraw
from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.embroidery import machine_import as mi

B = discover()
S = 9   # px per mm


def objs(path):
    tree = mi.run_engine_import(B, path)
    blocks, size = mi.read_engine_import(tree)
    out = []
    for b in blocks:
        runs = [[mi._mm(p) for p in r.points] for r in b.runs]
        out += mi.recognize_block(runs, [(r.trim_after, r.stop_after) for r in b.runs])
    pts = [mi._mm(p) for b in blocks for r in b.runs for p in r.points]
    return out, [[mi._mm(p) for p in r.points] for b in blocks for r in b.runs], pts


def panel(path, label):
    seq, runs, pts = objs(path)
    x0, y0 = min(p[0] for p in pts) - 2, min(p[1] for p in pts) - 2
    x1, y1 = max(p[0] for p in pts) + 2, max(p[1] for p in pts) + 2
    im = Image.new("RGB", (int((x1 - x0) * S), int((y1 - y0) * S) + 16), "white")
    d = ImageDraw.Draw(im)
    T = lambda p: ((p[0] - x0) * S, (p[1] - y0) * S + 16)
    for r in runs:
        d.line([T(p) for p in r], fill=(205, 205, 205), width=1)
    n = short = 0
    for o in seq:
        if o.kind != "satin":
            continue
        pairs = o.pairs if o.pairs is not None else mi._row_pairs(o.rows)
        pairs = mi._keep_rungs(mi._drop_short_stitch_dents(pairs), mi.RAIL_TOL_MM)
        for s in (0, 1):
            d.line([T(p[s]) for p in pairs], fill=(30, 80, 200), width=2)
        d.line([T(pairs[0][0]), T(pairs[0][1])], fill=(220, 30, 30), width=3)
        n += 1
        if len(pairs) > 2 and mi._len(mi._sub(*pairs[0])) < 0.85 * mi._len(mi._sub(*pairs[1])):
            short += 1
    d.text((4, 2), f"{label}: {n} satins, {short} with a short first rung (rail starts inside)", fill=(0, 0, 0))
    return im


def main():
    out, files = sys.argv[1], sys.argv[2:]
    saved = (mi._drop_underlay_connector, mi.BREAK_STEP_SPACINGS, mi.END_ROW_MAX_RATIO, mi.END_ROW_SLACK_MM)
    ims = []
    for f in files:
        mi._drop_underlay_connector = lambda h, e: False
        mi.BREAK_STEP_SPACINGS, mi.END_ROW_MAX_RATIO, mi.END_ROW_SLACK_MM = 1e9, 1.6, 0.3
        ims.append(panel(f, f.split("/")[-1] + " before"))
        mi._drop_underlay_connector, mi.BREAK_STEP_SPACINGS, mi.END_ROW_MAX_RATIO, mi.END_ROW_SLACK_MM = saved
        ims.append(panel(f, f.split("/")[-1] + " after"))
    W = max(i.width for i in ims)
    sheet = Image.new("RGB", (W, sum(i.height for i in ims)), "white")
    y = 0
    for i in ims:
        sheet.paste(i, (0, y))
        y += i.height
    sheet.save(out)


if __name__ == "__main__":
    main()
