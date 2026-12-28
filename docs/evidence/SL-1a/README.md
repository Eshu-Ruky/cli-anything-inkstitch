# SL-1a: small light serif letters set from a font

`before_after.png`: `tools text-to-satin`, each line before (top) and after (bottom), drawn from the DST
files the engine wrote: Liberation Serif 6 mm, Lora 5 mm, FreeSerif 5 mm, Liberation Serif 5 mm.
Thread drawn 0.3 mm wide. Simulated, not sewn.

A-Z, a-z, 0-9 and "&" (63 letters) in five serif fonts (Caladea, DejaVu Serif, FreeSerif, Liberation
Serif, Lora) at 4, 5, 6 and 8 mm, 1,260 plans:

| | before | after |
|---|---|---|
| letters with a bare piece 0.6 mm or longer | 729 | 226 |
| area of those pieces, mm² | 481 | 61 |
| letters sewn as a fill (the plan failed) | 87 | 31 |

A bare piece is what no column covers, after slivers under 0.12 mm along the edges are taken away.

Letter census (13 fonts, 8 and 15 mm): only Liberation Serif, Lora, Caladea and DejaVu Serif change,
and one DejaVu Sans Bold letter that got better. There, 58 letters have less bare fabric, 9 fewer folds
and 3 fewer fills; the added feet raise `travel_mm` on 29 and `piled` on 23. The baseline was re-based
for those four fonts.
