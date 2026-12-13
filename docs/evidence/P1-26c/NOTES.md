# P1-26c — join split strokes in letters that pass as planned

## Result

`glyph_columns._join_text_seams` now runs on **every** letter, not only on
letters the junction search re-cut, behind one new test: the joined plan must
not sew more top-layer self-crossings than the plan it replaces. The count comes
from `trace/satin_sim.py`, the engine's satin zigzag re-done from the plan, step
by step (readers cited in its docstring: `_synthesize_rungs`,
`flattened_sections`, `plot_points_on_rails`, `do_satin`,
`inset_short_stitches_sawtooth`, `offset_points`, `cut_multiple`).

Survey (`survey.py`: 10 fonts × A–Z a–z 0–9 × 6 and 4 mm, plus DejaVu Sans
Bold, Liberation Sans Bold and Inter Bold at 10/20/30 mm, 1,798 plans):
**10 letters change, 0 newly failing, failures 80 → 80** (`survey_changed.json`).

## Why the earlier attempt stopped, and what separates the bad joins

Allowed everywhere with no new test, the join changes 18 letters
(`joinall.py`). Sewn by the engine with the plan written as planned
(`xin.py`: `--no-keep-curves --end-style engine --no-one-pass --no-route`,
underlay and lock stitches off), **7 of 18 sewed new within-column crossings**
(`join18_engine_raw.json`):

| letter | within-column, split → joined | whole letter |
|---|---|---|
| Caladea c 6 mm | 0 → 21 | 2 → 21 |
| Nimbus Sans Bold u 6 mm | 0 → 11 | 30 → 27 |
| Inter Bold m 6 mm | 0 → 3 | 57 → 25 |
| Inter Bold 1 4 mm | 0 → 3 | 12 → 3 |
| DejaVu Serif i 4 mm | 0 → 3 | 12 → 11 |
| Liberation Sans Bold m 4 mm | 0 → 1 | 26 → 13 |
| Liberation Sans Bold m 10 mm | 0 → 1 | 77 → 60 |

`images/rejected_folds_engine.png` shows the first three sewn by the engine
(crossings circled): the c's ball terminal, the u's bowl corner and the m's
right shoulder each fold at one point.

Plan-geometry measures were tried first and **none** separated these
(`quads.py`, `feat2.py`, `feat3.py`; written against an early `JOIN_PASSING` switch, now always on): non-convex rung quads,
neighbouring rungs that cross (0 everywhere), fan count (0 everywhere), worst
rail turn (u 178°, but Inter "1" 169° with no crossing when curves are kept),
long/short rail ratio over 1 mm (c 209, but Liberation m 4 mm 15 with none), a
hub rule (short rail step < pull comp × rung rotation: fired on 4 clean
letters). P1-26b's equal-step zigzag estimate had 5 of 19 directions wrong.

So the test follows the engine instead. **Calibration (rule 4a), against
engine counts measured the same way:**

* the 36 join plans (18 letters × split/joined): satin_sim's count equals the
  engine's **36 of 36**, so it accepts and rejects exactly the letters above;
* 200 random letters from the survey fonts at 4/6/10 mm (`calib4.py`,
  `an4.py`, `calib_random200.json`): of 181 letters made only of open
  columns, **175 exact**, 178 agree on zero vs not; rings (closed columns,
  8 letters) are exact on 4: the ring seam's deliberate 0.3 mm overlap makes
  the engine's rung-drop rule ("a rung that cuts the rails more than twice is
  ignored") turn on float noise. The join only builds open columns, and a ring
  that is not joined is the same plan on both sides of the comparison.
* Two bugs found by the controls on the way: the engine adds one last stitch
  at the rails' ends (missing at first: Nimbus "9" 0 vs 20), and it writes a
  closed column's rails open, not closed.

Before calibrating I had also counted with the default one-pass plan; that
splits a satin's top layer at its exit (`end_at_nearest_point`,
`_split_top_layer`) and accounted for most of the first-run gaps (Caladea "X"
10 mm 73 → 1 without it). The join test is about the zigzag, so the
calibration is without one-pass.

**Caladea "E" 6 mm** is the one borderline case: in the letter's own font
frame satin_sim counts one crossing on the joined plan; placed in the
document, the engine sews 0. The join is rejected (conservative).

## The 10 letters that are now joined

Caladea L, n (6 mm); DejaVu Sans Bold 3 (4 mm); DejaVu Serif l (4 mm);
FreeSans 5 (6 mm); Inter Bold B (6 and 10 mm), f (10 mm); Liberation Serif m
(6 mm), l (4 mm). Whole-letter crossings (engine, raw plan): L 21 → 10, n 41 →
28, 3 28 → 12, l 12 → 8, 5 27 → 7, B 6 mm 70 → 55, m 25 → 10, l 11 → 6, B 10 mm
154 → 101, f 74 → 74. Within-column: none rose.

Looked at, sewn by the engine with default settings (curves, end easing,
one-pass), underlay and ties off, split | joined: `images/joined_1.png`,
`joined_2.png`, `joined_3_10mm.png`. The Inter Bold "B" 6 mm waist tangle (the
P1-26c headline, 144 crossings) is gone; the bowl is one column. L's foot runs
into its serif, n's arch is one stroke, 5's flag and bowl read as one, the 10 mm
B's bowls are one column each. Nothing looked worse.

## Tests

`tests/test_join_passing_letters.py`:
* satin_sim known answers: a straight bar (0 crossings, 26 pairs at 0.4 mm over
  10 mm, first stitch 2 + 2 × 0.2 mm wide), a rail that doubles back (> 0);
* DejaVu Serif "i" 4 mm stays split, and joins with the gate off;
* DejaVu Sans Bold "3" 4 mm (passes as planned) is joined;
* engine differential: the gated "i" sews 0 crossings, the ungated one 3, and
  satin_sim equals the engine on both; the joined "3" sews fewer whole-letter
  crossings than the split one.

`tests/test_junction_search.py` passes unchanged.

## Text for the roadmap thread

ROADMAP P1-26c line:

> — done 2026-12-13 (PR pending), branch claude/project-thread-x7zeaf: the join
> runs on every letter, kept only if the engine's zigzag, re-done from the plan
> (`trace/satin_sim.py`), would not cross itself more. satin_sim matched the
> engine on all 36 join plans and on 175 of 181 random open-column letters.
> It rejects the 7 joins that sew new folds (Caladea c 0 → 21, Nimbus u 0 → 11)
> and keeps 10 (Inter Bold B 6 mm tangle gone). Survey 0 newly failing.
> Evidence docs/evidence/P1-26c/.

AGENT_LOG: same, plus "plan-geometry measures (quad convexity, rail turn, fan
ratio, hub rule) all misjudged some letters; only following the engine's own
satin steps worked."

Lesson for the auto-digitizer file: *When a geometry rule can't tell good
plans from bad ones, re-do the engine's own algorithm on the plan and measure
its output; calibrate it against the engine on letters with known answers
before trusting it.*
