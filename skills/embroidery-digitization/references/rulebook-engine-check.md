# Digitizing rulebook, checked on the engine (K-1)

Ruky's "Digitizing rulebook" (20 December 2026, 217 entries from public
sources; the numbers below are its own) says of itself that nothing in it has
been sewn. This is the part a stitch plan can settle, run on Ink/Stitch 3.3.0 on
2026-12-24. Nothing here is a sew-out: entries about how fabric behaves are
still open. Coverage is counted with thread 0.4 mm wide.

## Doesn't hold in Ink/Stitch

| Entry | What it says | What the engine does |
|---|---|---|
| B1, I4 | Blend with three layers at a third of the density each, same angle | Same angle and spacing means the same rows. 3 × 0.75 mm leaves 44 % bare, one layer alone 45 %. Turn each layer (0/30/60: 9 %) or use a gradient fill |
| B7 | Layers at 0.4, 0.8 and 1.2 mm | At one angle the open layers land in rows of the first (44 % of drops share a hole). Turn them |
| Q4 | More than 6 needle holes in a 1 mm square is a fault | A normal 20 mm fill with underlay averages 1.9 and reaches 18 at its start corner. Use `preview density` (warns by area, error from 35/mm²) |
| I11 | No motif, embossed or hand-stitch look, photo stitch or foam settings | True of Ink/Stitch's own menus. This CLI builds them: `motif`, `tools carve`, `tools hand-stitch`, `photo`, `tools puff` |
| L10 | Shortened inside stitches switch off under 2 mm | The engine shortens at any width (`satin_column.py _get_offset_px` tests only the distance between stitches) |
| I13 | Contour fill packs too tightly at the default | It sewed fewer stitches than a tatami fill on a disc (443 vs 483) and a star (295 vs 411), with no denser cell. The spiral strategies leave more bare (1.7-4 %) |

## Holds, with numbers

| Entry | Result |
|---|---|
| C11, I12 | Pull fill underlay in from the edge. The engine's default is 0 and it shows; 0.4 mm hides it. Now in every `set-fabric` preset |
| X3, X12 | Shorten satin ends. `push_compensation_mm` does it, underlay included |
| X10 | Gap where two groups of rows meet: `gap_fill_rows` adds rows at the join only |
| I14 | Rows along a narrow shape, or skip-last, avoid very short stitches: 151 vs 467 stitches on a 3 × 40 mm bar. Skip-last thins the edge, so only under a border |
| O17 | Longer underlay stitches: 3 → 5 mm took 10 % off a 30 mm fill's total (1632 → 1472) |
| S5, I2 | Ragged edge on one side of a satin: `random_width_decrease_percent "0 50"` moved 96 % of the drops on one edge and 5 % (the usual few) on the other. Fills have no such setting |

## Needs a sew-out, not a stitch plan

- Fill rows: the rulebook's sources sit at 0.35-0.40 mm for 40 wt, our presets
  at 0.25-0.35. On paper 0.35 already covers a 20 mm square fully with 0.4 mm
  thread and 0.40 leaves 2 %. Q6 (the maintainer) says 0.25. Fewer stitches
  mean less stiffness and puckering, so this is the most useful one to sew.
- Fleece and terry density (F1, F2, F32), pull compensation on small letters
  (L7 against L25), and push compensation amounts per fabric.
