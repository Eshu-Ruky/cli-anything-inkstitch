# P1-26e: the pinch threshold calibrated, micro columns, satin_sim's rung test

Roadmap: leftovers of P1-26d. (a) calibrate the provisional 0.8 mm pinch depth; (b) the `micro`
fault (foot-serif columns under 0.5 mm sew as a knot); (c) satin_sim disagreed with the engine on
Caladea "X" 8 mm's malformed column before the tuck fix (23 vs 0 crossings).

Container note: C059 and Nimbus need `fonts-urw-base35`; without it `census.find_font` returns None
and the census silently skips both fonts (my first survey here did).

## (a) The threshold: 0.8 -> 0.65 mm

**What the measure reads, on known answers** (`controls.py`). A column that runs on, comes round
and butts its own earlier part (the "6" geometry), stopping `d` inside the earlier band's edge:

| overlap d | 0.0 | 0.2 | 0.4 | 0.6 | 0.8 | 1.0 | 1.2 |
|---|---|---|---|---|---|---|---|
| depth | 0.18 | 0.38 | 0.58 | 0.78 | 0.98 | 1.18 | 1.38 |

Exactly d + 0.18 (the earlier band's pull compensation). The same joint (d = joins.KEEP_MM 0.4) with
the counter-side rail spiking on along the stroke: +0.2 mm -> 0.79, +0.4 -> 0.96, +0.6 -> 1.26. An
end laid lengthwise over its own start (the ring / Lato Black "Q" geometry) reads about the overlap,
quantised by the stitch spacing (0.6 -> 0.48, 0.8 -> 0.84). So the planner's designed joint reads
0.58, and 0.8 let a 0.2 mm spike through.

**The census, judged at full size** (`depths_now.py` -> `depths_main.json`, all 1,612 letters on main,
clamp on and off; `crops2.py`; `whole.py` for the whole letter, rule 4):

* `images/crops_0.38-0.8_main.png` (clamp on, everything from 0.38 mm): seam touches where a bowl
  closes onto its stem ("6", "9", "b" at 0.38-0.54, the same picture as the designed-joint control),
  "Q" tails crossing the bowl where the art crosses, and Liberation Serif "D" 15 mm at **0.61** (the
  stem's end on the foot bar; the bar fans there, a separate fault, but the overlap is a joint).
* `images/crops_0.6-1.0_clamp_off.png` (clamp off, 0.6-1.0, with the three controls): DejaVu Serif
  "9" 0.97, "6" 0.81, "b" 0.80, C059 Bold "6" 8 mm 0.77 and Caladea "9" 15 mm **0.72** are the same
  spike at different depths: the end's last rungs stand up into the earlier band. Lora "g" 8 mm
  (0.77) is the link laid diagonally over the lower loop's start, whose first stitches fan under it
  (the blind P1-26a thumbnails called it a pinch too). Lato Black "Q" 15 mm (0.71, after P1-26d's
  re-cut) is the ring's end lying about 0.7 mm over its start, against a designed 0.4.

Liberation Serif "D" 15 mm unclamped (0.70) is the stem's end run 0.1 mm further into the bar than
the clamped plan's 0.61; it is the borderline case, and the clamp takes it to 0.61 either way.
Benign up to 0.61, pinches from 0.70: **PINCH_DEPTH_MM = 0.65.** Two census letters crossed it
on main, and with the clamp now seeing them the existing tries fix both (`engine_e.py`,
`engine_e.json`; raw plan, underlay and ties off, the P1-26a harness):

| letter | main | branch | deepest cluster | stitches |
|---|---|---|---|---|
| Lora "g" 8 mm | 26 | 3 | 0.77 -> 0 mm | 182 -> 180 |
| Lato Black "Q" 15 mm | 66 | 29 | 0.71 -> 0.12 mm | 270 -> 268 |

satin_sim predicted all four counts exactly. Bare fabric +0.02 and +0.03 mm2.
`images/lora_g8_latoblack_q15_before_after.png`.

Found on the way: `satin_sim.column_pinches` bound PINCH_DEPTH_MM as a default argument at import,
so a changed threshold reached the census but not the clamp's own gate. It reads it when called now.

## (c) The satin_sim miss: one crossing counted twice

`xcol.py` (run on dbfe6cb, main before PR #69) -> `xcol_old.json`. The malformed arm is three node
pairs; its left rail doubles back at the middle node. satin_sim sewed 24 stitches with 23 crossings,
the engine 18 with 0.

The engine synthesizes one rung from the middle pair, scaled 1.1, and ignores a rung "cutting a
rail multiple times" (`lib/elements/satin_column.py flattened_sections`: a MultiPoint of more than
two). A synthesized rung ends at rail nodes, where two segments of each rail meet; on the planner's
floats shapely returned each of those crossings twice, a float apart, so satin_sim saw four points,
dropped the rung and sewed both rail segments as one section. The engine reads the path as written
(`glyph_columns.satin_d`: px, three decimals, on the page) and there the tie fell the other way:
it kept the rung, and the doubled-back section sews nothing. satin_sim fed the written `d`
reproduced the engine stitch for stitch.

Fix: `satin_sim._distinct` counts points closer than the writer's rounding (0.001 px) as one.
satin_sim on the planner's floats now gives the engine's 18 stitches and 0 crossings.
Calibration (`calib_e.py`, `calib_e.json`, 160 random census letters at 4-15 mm, 420 open columns):
crossings exact on 420/420 both before and after (the tie is rare: only this column changed), stitch
count exact on 417/420 both (C059 Bold "F" 15, "m" 4, "B" 4 mm: 2-3 stitches short, no crossings).
Only 12 of those columns cross at all, so the crossing count is weakly tested by this sample; the
P1-26c/d engine comparisons cover the crossing cases.

## (b) Micro columns: left out

At 8 mm the planner cuts slab foot serifs into pieces a few tenths of a millimetre long. The engine
sews each as its own satin, underlay and ties included (`micro_engine.py`): Liberation Serif "m" 8 mm,
three pieces of 15 stitches inside 0.37 x 0.81 mm, a knot each.

`glyph_columns.drop_micro_columns` (in plan_text, before the pinch clamp; `drop_micro=False` turns it
off) leaves out an open column shorter than MICRO_MM (0.5, now defined there; the census imports it)
when that leaves at most joins.BARE_TOL_MM2 more bare fabric, one at a time. Engine, Liberation
Serif "m" 8 mm: 245 -> 200 stitches, the three knots gone, every other element the same.
`images/libserif_m8_before.png`, `_after.png`.

Census `micro` 29 -> 0. The cost is bare_pct on 17 letters (8 mm Lora K f k m n p, Liberation Serif
b h j k m n q u w x, C059 Bold i): +0.6 to +2.6 points, each a serif fragment no longer sewn
(`images/micro_main.png` vs `micro_branch.png`, the whole letters). Lora "m" also has 3.7 mm more
census travel (12.0 -> 15.7): the dropped pieces were stepping stones in the order estimate.

**Not done:** pieces just over 0.5 mm are knots too. Lora "m" 8 mm after the drop still sews four
foot pieces of 17 stitches each inside about 0.7 x 0.9 mm. A better line is a column whose own
zigzag is outnumbered by its locks and underlay; that needs its own calibration (follow-up P1-26f).

## Census

`census_check.py` (one plan per letter) against the ratchet: 24 better, 17 worse (the bare_pct
letters above, no other fault), none new. Totals vs main: folds 1846 -> 1786, pinch_clusters 0 -> 0
(at the new threshold main would have had 2), micro 29 -> 0, bare 3086 -> 3107 (sum of %), seams
178 -> 176, travel 3918 -> 3907 mm, piled 383.9 -> 383.7. Baseline rebuilt with
`../P9-2j/rebase.py` (accepting the 17 named letters). Its envelope lists one `unstable` letter,
Caladea "f" 8 mm (folds), the satin_sim step sensitivity P1-26d described (Lora "p" 8 mm, the other
one listed there, no longer is).

## Tests

Full suite: all passed except two. `test_join_passing_letters.py::test_a_join_that_folds_is_kept_split`
compared column counts that the micro drop now changes in the split plan (Liberation Serif "i" 4 mm);
it runs with `drop_micro=False` now. `test_machine_import.py::TestP810cEngine::test_travel_split_reaches_the_engine`
fails the same way on main in this container (855 vs 859 + 40 mm); machine import uses none of the
code changed here.

## Roadmap / agent log text

* P1-26e done: pinch threshold calibrated 0.8 -> 0.65 mm on controls (the measure reads overlap +
  0.18 mm at a butt, so the designed 0.4 mm joint reads 0.58) and full-size census crops (seam
  touches up to 0.61, spikes from 0.70); the clamp now also fixes Lora "g" 8 mm (engine 26 -> 3)
  and Lato Black "Q" 15 mm (66 -> 29). satin_sim's miss on the old Caladea "X" was its rung test:
  one crossing at a rail node returned as two points dropped a rung the engine kept; points within
  the writer's rounding now count once (engine match 18/0). Micro serif pieces under 0.5 mm are
  left out where bare fabric allows: census micro 29 -> 0, 17 letters +0.6-2.6 % bare. Follow-up
  P1-26f: foot pieces just over 0.5 mm still sew as 17-stitch knots.

## Lessons (auto-digitizer)

* Calibrate a defect threshold on the geometry the planner itself designs: measure the planned
  joint as a control, and set the line above it, not at a round number.
* A synthesized rung ends on rail nodes, so "how many times does it cut the rails" is a float tie
  there; count crossings closer than the file's own rounding as one.
* A satin piece shorter than about a stitch spacing or two is mostly lock and underlay stitches: a
  knot, not a shape. Leave it out at small sizes.
* A default argument bound to a module constant at import ignores later changes to it.
