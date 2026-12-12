# P8-4: raised satin for lettering

`tools raise-lettering` (commands/raised.py, rules in embroidery/raised.py).
Tests: tests/test_raised.py (16), plus TestCompanions in tests/test_puff.py.

* `--style padded`: Wilcom's raised satin (3-4 satin layers, 0.3 mm top
  spacing, 7 mm or narrower, no underlay; Bernina: lower-density base).
  Padding = copies of the column narrowed with a negative
  `pull_compensation_percent` (engine reader satin_column.py
  pull_compensation_percent; measured -20 % on 4 mm: 10.8-13.2), 10 % a side
  per layer below the top, so the stack is domed and pad penetrations stay off
  the top's rail.
* `--style puff`: `tools puff` on the letters' columns.

## Measurements

DejaVu Sans Bold "PUFF", 25 mm, text-to-satin (`puff_letters_input.svg`):
densest 0.5 mm cell 28/mm² before; padded 3 layers 36 (error line 35),
4 layers 44, every hotspot at an F junction. With the padding cut 0.5 mm
short of the earlier column of the letter: 28, no hotspot. The engine test
`test_junction_padding_does_not_stack` repeats the comparison on a T.

First version cut each rail on its own: an F's middle bar overlaps the stem's
right rail by 0.2 mm, so that rail was cut 2 mm earlier than the left and the
stem's padding sewed diagonal stitches (seen on the whole-letter render, not
in any count). Cutting across the column at stations fixed it.

## puff on lettering

auto_satin routes letters with travel runs (`inkstitch:path_type=
"satin-underpath"`, lib/stitches/auto_satin.py). `tools puff` first counted
them as flat elements, so the stop landed on a letter's travel run and the
puff columns were moved after it, away from their letter. They now travel
with the puff (`travel_with_puff`).

## Evidence

`sheet.png`: before, padded, puff (whole line).

## Lessons for an auto-digitizer

* Padding must not stack at junctions: clip it where a column runs onto an
  earlier one, across the column, never per rail.
* A router's travel runs belong to the columns they connect: any reordering
  (puff last, stops) must carry them along. The engine marks them.
* Raised satin and puff are per-column decisions within a letter: wide or
  thin strokes stay flat and are reported.

## Open

Sew-out on Ruky's machine: pad step 10 %, 3 layers and 0.3 mm top are
starting points.
