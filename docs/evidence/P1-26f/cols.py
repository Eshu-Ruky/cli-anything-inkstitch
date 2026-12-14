"""Per-column geometry of a planned letter. python cols.py FONT CH H"""
import sys
from cli_anything_inkstitch.regress import census as C
from cli_anything_inkstitch.trace import glyph_columns as gc
font, ch, h = sys.argv[1], sys.argv[2], float(sys.argv[3])
lt = gc.plan_text(str(C.find_font(font)), ch, h)[0]
print("ok", lt.ok, {k: v for k, v in lt.check.items() if k in ("micro_dropped", "pinch_clamped")})
for k, c in enumerate(lt.columns):
    w = c.widths()
    xs = [p[0] for p in c.left + c.right]; ys = [p[1] for p in c.left + c.right]
    print(k, "closed" if c.closed else "open", "rungs", len(c.left), "centre %.2f" % gc._centre_length(c),
          "width med %.2f max %.2f" % (sorted(w)[len(w)//2], max(w)), "bbox %.2f x %.2f at (%.2f,%.2f)" % (max(xs)-min(xs), max(ys)-min(ys), min(xs), min(ys)))
