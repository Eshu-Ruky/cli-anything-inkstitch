# Letters that still failed the puff checks, and puff for filled shapes

All of this is simulated on Ink/Stitch's own stitches. Nothing here has been
sewn. No limit in `tools puff-check` was loosened; one got stricter (an end
0.8 to 1 mm wide now needs a cap).

## Letters

Method as in `docs/evidence/puff-check/NOTES.md`: A-Z, 0-9 and & at 25 mm,
`text-to-satin`, `raise-lettering --style puff`, `puff-check`.

| Letters with no error (of 37) | main be28462 | now |
|---|---|---|
| DejaVu Sans Bold | 31 | 37 |
| Lato Black | 34 | 36 |
| DejaVu Serif Bold | 19 | 25 |
| all 111 | 84 | 98 |
| ... and no thin piece left flat | 78 | 91 |

`before_after.png` shows seven that failed before. What was wrong:

1. **V and other slanted strokes: a foot sewed crossed over.** auto_satin leaves a slanted piece
   wider than it is long. The engine's automatic rail direction is a near tie
   there and can turn one rail round, so every stitch crosses in the middle and
   the outer edge stays bare (`lib/elements/satin_column.py
   _get_rails_to_reverse`). `svg/route_repair.py _set_direction` now writes
   `reverse_rails` where the engine would guess wrong. Flat lettering had the
   fault too. Caps on slanted ends had it as well.
2. **B: one end rung ran 21.6 mm across the letter** (`trim_spiked_ends`).
3. **8 in the bold serif: a column folded across itself** (100 crossings as
   sewn) and still passed the flat check (`_recut_crossed`: now 0).
4. **B, G, 4: an end ran on far over another column**, two layers of thread on
   the foam (`trim_covered_ends`), or stuck out of its join by a corner with no
   cap (`exposed_cap`).
5. **Caps on slanted ends had their holes too far apart** to cut the foam
   (`cap_spacing`: the engine measures spacing square to the stitch).
6. **9: its bowl read as 0.7 mm wide** where it touches its own stem
   (`width_profile`); an "8" got a rung across its hole (`even_rungs`).
7. A closed satin ring stopped `tools puff` with an internal error.

Flat lettering was compared in seven fonts at 8 and 25 mm: 2 and 3 changed only
letters that crossed themselves or had the spike, each for the better (one B
leaves 3.2 % bare instead of 3.0 %).

Still failing: serif D, G, H, K, X, Y, 9 and Lato 3 (the lettering planner falls
back to a fill), serif A, F, R (slivers at the serifs) and serif 0, 6 (hairlines
of 2.0 and 1.8 mm, rightly refused). A bold serif at 25 mm has serifs of about
2 mm: use a bold sans serif for puff.

## Filled shapes (`tools puff --fills`)

Sources and the split are in `embroidery/puff_fill.py`. Checked without errors:
disc, ring, square, heart, five-pointed star, ten-pointed sun, a sun with
separate rays, and rotated, scaled and mirrored shapes (`shapes.png`).

* The fill first ran 0.8 mm under the border. Its row ends then made holes
  through the middle of the border: 1.4 to 2.3 per mm² where `foam_perforated`
  allows 0.8. It now runs 0.5 mm under, next to the border's own inner holes.
* A notch (a heart's top) needs rungs that fan round its corner; with one rung
  there the stitches slanted across 5.8 mm of uncut edge.
* A thin separate ray ends 1 mm wide instead of in a needle point, so it can
  take a cap.
* Left as warnings: the border's sharp corners, and about 2 mm of overlap where
  a ray runs under the border.
