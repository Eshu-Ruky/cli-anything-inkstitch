"""Census letters (all fonts, CHARS, SIZES_MM) with open columns shorter than LIM mm along the centre,
as plan_text ships them. Writes short_survey.json: [font, ch, h, [centre lengths], n columns]."""
import json, sys
from multiprocessing import Pool
from cli_anything_inkstitch.regress import census as C
from cli_anything_inkstitch.trace import glyph_columns as gc
LIM = float(sys.argv[1]) if len(sys.argv) > 1 else 1.0
def one(a):
    f, ch, h = a
    try:
        (lt,) = gc.plan_text(str(C.find_font(f)), ch, h)
    except Exception as e:
        return None
    if not lt.ok: return None
    L = [round(gc._centre_length(c), 3) for c in lt.columns if not c.closed]
    s = [x for x in L if x < LIM]
    return [f, ch, h, s, len(lt.columns)] if s else None
if __name__ == "__main__":
    jobs = [(f, ch, h) for f in C.FONTS if C.find_font(f) for h in C.SIZES_MM for ch in C.CHARS]
    with Pool() as p: out = [r for r in p.map(one, jobs, chunksize=8) if r]
    json.dump(out, open(f"short_survey_{LIM:g}.json", "w"))
    print(len(jobs), "letters,", len(out), "with short columns")
    import collections
    print(collections.Counter((r[0], r[2]) for r in out))
