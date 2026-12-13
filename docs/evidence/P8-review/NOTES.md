# Ruky's review of PR #44 (P8-1b, P8-1c, P8-5a, P8-5b)

`sheet.png`, engine plans drawn from the exported DST (needle drops joined, 0.1 mm):

1. `puff_demo.svg` (docs/evidence/P8-1/build_demo.py) after `tools puff`: the
   arch's rungs rebuilt square to its centre line every 1 mm, so the stitch
   angle turns smoothly through the crown (no left/right split); caps full
   width, feathered only past the ends.
2. DejaVu Sans Bold "PUFF" (docs/evidence/P8-4/puff_letters_input.svg) after
   `tools raise-lettering --style puff`: the whole line.
3. The U's top legs: the column keeps its full width up to the cap; the cap
   overhang is the only feathered edge. (Before: caps tapered 20 % inward and
   feathered the inner rail, which read as a pinch on the curved legs.)
4. A 30 x 20 mm tatami with a 10 mm emboss dot after `tools carve --emboss dot
   --no-lines --split-floats`: three split lines through the dot; measured float
   16 mm -> 7 mm.

Found while checking 1: rebuilding the rungs from a 12-point-per-curve copy of
the rails put corners in the rails and the arch's stitches kinked into wedges
at every corner (only visible zoomed on the whole arch); the rails are now kept
as drawn and only the rungs replaced (test `test_even_rungs_keep_the_rails_own_curves`).

Knockout at export (P8-5b): tests/test_export_knockout.py. The under fill's
colour block spans 30 mm with `--knockout false` and 20.5 mm (0.5 mm underlap)
by default; the design file is byte-identical after the export.
