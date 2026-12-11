# P7-5 — laydown (knockdown) stitch

`python docs/evidence/P7-5/run_laydown.py` sets the reference lettering and
logo to `towel`, then sews them with no laydown, a grid laydown (the towel
preset: 1.5 mm crossed rows, 1.5 mm margin) and an open one, exported by the
engine. The sheets draw them side by side, whole, at 8 px/mm, with the
laydown in a light colour (`--color` for the picture only; by default it
sews in the design's first thread and adds no colour change).

| design | none | grid | open | laydown area |
|---|---|---|---|---|
| small_lettering | 1426 st, peak 20 | 2055 st, 32 | 1745 st, 28 | 676 mm² (2 pieces) |
| cap_logo | 5012 st, 36 | 6194 st, 36 | 5623 st, 36 | 2205 mm² |

The laydown adds 300-1200 stitches, inside the 800-1500 vendor guides quote
for a towel monogram. It sews first and reaches 1.5 mm past the art on every
side, so the pile is down before the first letter.

First version: the footprint was closed by 3 mm (`bridge_mm`) to press the
gaps between letters as well. On small_lettering that joined the two lines
with an irregular blob under the middle of the gap and left the sides open:
the margin already joins letters closer than 3 mm. The default bridge is now
1 mm (it only smooths the notches); `--bridge-mm` closes wider gaps on
purpose.

The grid laydown first put small_lettering's peak at 36/mm² (one cell); with
the P7-9 small-fill rule (no cross-hatch under 5 mm) it is 32. cap_logo's 36
is the towel preset's own (P7-1b).

P7-9 gate changes (re-run 2026-12-11): a footprint in separate parts is
written as one path per part (`laydown`, `laydown_part1`), each trimmed after.
As one path the engine sewed the parts in one go and dragged a 25 mm thread
from one text line to the other. The sheets still use `--color` for the
picture; by default the laydown now takes the garment colour from the design
context.
