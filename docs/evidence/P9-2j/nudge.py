import sys, numpy as np
from cli_anything_inkstitch.planner import columns as col
from cli_anything_inkstitch.regress import census as C
from cli_anything_inkstitch.trace import glyph_columns as gc
orig=col.glyph_outline
font=str(C.find_font("Lora[wght].ttf"))
for eps in [0, 1e-12, -1e-12, 1e-10, 1e-9]:
    def go(fp,ch,h,eps=eps):
        cs,a,k=orig(fp,ch,h); return [c*(1+eps) for c in cs],a,k
    col.glyph_outline=go
    out=[]
    for ch,h in (("W",15.0),("X",15.0),("u",8.0)):
        (lt,)=gc.plan_text(font,ch,h); f=C.letter_faults(lt); out.append((ch,h,f["folds"],f["travel_mm"],f["columns"]))
    print(eps,out)
