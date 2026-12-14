# P1-26f: the foot-serif "knots" were a measurement artifact; a drift-check false positive fixed

Roadmap: P1-26e left "foot pieces just over 0.5 mm still sew as 17-stitch knots (Lora "m" 8 mm)",
to be fixed with a better line than centre length.

## The 17 stitches came from how they were counted

P1-26e's `micro_engine.py` generated each column **alone** (`preview generate --id`). The engine locks
only a sewn section's first and last element: a tie-in after a jump longer than `collapse_len`, a
trim, or at the start, and a tie-off before (`lib/stitch_plan/stitch_plan.py stitch_groups_to_stitch_plan`,
`need_tie_in` / `add_lock`). A column sewn alone is its own section, so every one got a tie-in and a
tie-off it never gets in the letter.

Three measurements of the same Lora "m" 8 mm foot piece (0.65 mm long, 0.47 mm across, centre-walk
underlay), each run on a control first:

| how | drops | control |
|---|---|---|
| alone, ties as written (P1-26e's count) | 17 | — |
| alone, ties off (`inkstitch:ties=3`, reader `lib/elements/element.py lock_stitches`) (`per_col.py`) | 9 (6 zigzag + 3 centre walk, one shared) | 5.3 mm stem: 30 top-layer drops, the 2 per 0.4 mm spacing expected |
| the whole letter without that element, difference (`engine_whole.py`) | 6-9 per foot piece | stems 27-29 |

`dump_one.py` prints the drops: three upright zigzag passes 0.40 and 0.25 mm apart, the engine's
default spacing, the same density as the stems. A foot piece in place is an ordinary small satin, not
a knot. P1-26e's Liberation Serif "m" 245 -> 200 was the same per-element sum (its pieces under
0.5 mm were still worth leaving out on bare-fabric grounds, which that change already required).

## What is real: the letter's own locks landing in a foot piece

`short_survey.py` (-> `short_survey_1.json`): 111 census letters (of 1,612) plan an open column under 1 mm, all serif fonts at
8 mm bar a few. `inplace_locks.py` (-> `inplace_locks_main.json`) sews each whole letter (text-to-satin defaults) and finds where
each section's tie-in and tie-off sit. Control: on Lora "m" it reports the start in the first foot
piece and the end in the last, which the stitch plan drawing shows (`images/starts_ends.png`, green =
first 6 drops, orange = last 6).

* 97 of 223 short pieces carry a lock: 57 tie-ins, 42 tie-offs. Only 4 letters have more than one
  section, so nearly all are the letter's own start and end. 80 of the 99 are letters routed through
  auto_satin, which, with no command, starts at the far-left node and ends at the far-right one
  (`lib/stitches/utils/autoroute.py find_node`): in a serif letter, a serif.
* Needle drops within 0.5 mm of a lock (whole plan): in a short piece median 9.5 (p90 13, max 15),
  anywhere else median 6 (p90 9, max 13). The letters' own 95th percentile, over every drop, is 9.

So a lock in a foot piece adds about three drops to an already busy spot: a real but small effect,
and of the same size as a lock at any junction.

### Tried and not shipped: pinning the route's ends

The engine's own `autoroute_start` / `autoroute_end` commands move auto_satin's ends
(`lib/extensions/auto_satin.py get_point`). Three ways to choose them, all measured with the engine:

1. Pin only where the default would land on a short piece. The default can't be predicted from the
   plan: in Lora "m" the route begins at a foot piece's inner end, not the far-left node (the path
   starts there, then travels, `find_path` sews branches on the way back).
2. Pin to the far-left / far-right ends of long columns. In serif letters those ends sit beside the
   same foot pieces; the engine snaps to the nearest graph node and the lock stays there.
3. Pin to the long-column ends with the fewest other columns nearby. Over the 82 routed letters
   (`inplace_locks_main.json` vs `inplace_locks_pin.json`; the pinning code itself was not kept): total drops near locks 1653 -> 1540
   (median 8 -> 7), p90 and max unchanged (12, 15), 30 letters better, 20 worse (Caladea "b" 11 -> 13,
   DejaVu Serif "a" 8 -> 13), 109 more stitches.

Not a clear improvement, so no route change. Where a lock goes in a small serif letter is a sew-out
question (does three more drops in a 1 mm spot show?), not one the plan answers.

## Found on the way: text-to-satin refused correct routing (fixed)

The survey's engine runs failed outright on 8 of its letters at 8 mm (Lora b d G Y, Caladea d, C059 a d f):
`auto_satin rescaled the design (width span 27.0 -> 23.0 user units, x0.851); output discarded`.
`drift_dump.py` on Lora "b": every satin after routing lies inside the letter as written (13.97-20.08
mm). The input's bound was wrong: `svg/units.py art_bbox` measured paths with `path_bbox`, which
bounds a cubic by its control points. text-to-satin's keep-curves rails are cubics whose handles
reach past the curve (the "b" bowl's by ~1 mm), auto_satin writes them back as polylines, and the
same geometry then read 15 % narrower.

Fix: `art_bbox` bounds the flattened curve (`artifact/gate.flatten_path`, 12 points per cubic; arcs
still go through `path_bbox`, which samples them). This also corrects `document resize` and the
batch-lettering template box, which read curvy art as larger than it is.

`drift_sweep.py`: every census letter through text-to-satin with the drift check spied, run once on main
(`drift_sweep_main.json`) and once on this branch (`drift_sweep.json`), the ratio being what the
check itself computed. Of the 723 letters text-to-satin routes, main refused **36** (text-to-satin
failed on each; 8 and 15 mm, 10 of the 13 fonts), the branch 5, all 5 also refused on main.

Still refused: Lora "Y" and C059 Bold "f" at 8 mm, where auto_satin really changes the extent,
and Caladea "v" 15, Inter Bold "t" 15, C059 Bold "A" 8 mm, not yet looked at. In "Y" the left arm's rails run 0.6 mm past its last rung (slanted end, `--end-style path`)
and the routed column stops at that rung; in "f" a routed piece reaches 0.8 mm above the hook. New
follow-up P1-26g.

Tests (`tests/test_glyph_columns.py TestScaleGuardIgnoresRungs`, all three fail on main):
`test_bbox_is_the_curve_not_its_handles` (known answer: humps peaking at 3/4 of the handle height),
`test_curved_and_polyline_rails_read_the_same_extent` (the same letter with keep-curves and without
must bound the same: the differential the drift check relies on), `test_routed_serif_letter_is_not_refused`
(engine-backed: Lora "b" 8 mm routes).

## Roadmap / agent log text

* P1-26f closed, no planner change: the 17-stitch "knots" were each foot piece sewn alone, which gives
  it a tie-in and tie-off it never gets in the letter; in place a Lora "m" 8 mm foot piece sews 9
  drops at the stems' density. The real residue is the letter's own lock landing in a foot piece (97
  of 223 short pieces; ~3 more drops within 0.5 mm than a lock elsewhere); pinning auto_satin's ends
  moved it but didn't reduce it reliably (30 better, 20 worse). Found on the way: art_bbox bounded
  bezier rails by their handles, so the drift check refused auto_satin's correct output and
  text-to-satin failed on 36 of the 723 census letters it routes (5 after); it now bounds the curve. Follow-up P1-26g:
  auto_satin shortens a slanted column end past its last rung (Lora "Y", C059 Bold "f" at 8 mm).

## Lessons (auto-digitizer)

* Sewing an element alone is not sewing it in place: the engine locks every section's first and
  last element, so a per-element count includes ties the design never sews. Count in place, or
  with ties off, and check the count against a part whose answer you know.
* A bezier's control points are not its extent. Compare geometry written two ways (curves and
  polylines) only after flattening both.
* Where a small serif letter's locks land is set by the router's start and end, not by the plan's
  pieces; moving them shifts the pile to the next junction.
