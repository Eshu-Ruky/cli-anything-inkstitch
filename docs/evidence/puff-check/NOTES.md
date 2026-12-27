# Stricter 3D puff checks (`tools puff-check`), and what they found

`embroidery/puff_check.py`, command `tools puff-check`, tests
`tests/test_puff_check.py` (each fault is put into a design that passes without
it). Limits and sources: `skills/3d-puff/SKILL.md`.

## Method

A-Z, 0-9 and & in three bold fonts at 25 mm (111 letters: DejaVu Sans Bold,
Lato Black, DejaVu Serif Bold), `text-to-satin`, then `raise-lettering --style
puff`, then the check on Ink/Stitch's own stitches. Old = main 76ecb04, both
judged by the same checker.

| Letters with | Old | New |
|---|---|---|
| puffed at all | 95 | 98 |
| puffed, no error | 56 | 83 |
| an end with no cap | 30 | 2 |
| a piece left flat next to raised ones | 30 | 8 |
| untrimmed thread over loose foam | 44 | 7 |

No errors, by font (of 37): DejaVu Sans 22 to 31, Lato 24 to 34, DejaVu Serif
10 to 18. `before_after.png` shows eight DejaVu Sans letters.

## What was wrong in `tools puff`, now fixed

1. A column was judged by its narrowest sample, so the thin tip of a slanted
   end (K, S, V, X, Y) left the whole stroke flat (`split_tips`).
2. The cap was dropped when the centre line came out tilted: rails of unequal
   length were paired by length alone, not at the rungs as the engine does
   (`column_centre`). A D's stem had no caps.
3. Slanted ends whose rail follows the end edge counted as points and got no
   cap (`_slanted_cap`).
4. A piece short enough to get exactly two rungs sewed sideways: with two rails
   and two rungs the engine takes the two longest as rails
   (`lib/elements/satin_column.py rail_indices`). An E's foot.
5. Running puff again pushed every joined bar another 0.8 mm into its stem.
6. No trim between puff columns that don't touch (23 mm of thread over the foam
   on the P8-1 demo).
7. One wide corner (over 10 mm) split every row of its column; now only the
   rows over 10 mm.
8. A loop that returns to its start (an 8) could get its second rail the wrong
   way round.

## Still weak

* The remaining errors mostly start in the lettering before puff: a gap at
  the foot of a V, a B and a G planned with overlapping pieces.
* Bold serif fonts: serifs and thin strokes are under 3 mm.
* Solid filled shapes don't puff (satin only). Wilcom: a fill can sit on foam
  with a satin border to cut it.
* The numbers marked "starting point" need a sew-out.
