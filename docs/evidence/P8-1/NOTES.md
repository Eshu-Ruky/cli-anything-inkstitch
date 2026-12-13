# P8-1: 3D puff mode

`tools puff --ids …` (commands/puff.py, rules in embroidery/puff.py) and
`skills/3d-puff/SKILL.md`. Tests: tests/test_puff.py (24, engine tests
differential).

## What it writes, and the engine reader of each

| Write | Reader |
|---|---|
| `zigzag_spacing_mm=0.18` | satin_column.py zigzag_spacing (peak to peak = same-rail penetration gap, measured 0.18) |
| contour/zigzag underlay off, `center_walk_underlay` on, `_stitch_length_mm=4`, `_repeats=1` | satin_column.py center_walk_underlay* |
| `pull_compensation_mm=0`, `_percent=0` | satin_column.py pull_compensation |
| `max_stitch_length_mm` removed | satin_column.py max_stitch_length_px |
| `short_stitch_distance_mm=0.12` | satin_column.py _get_offset_px |
| cap `random_width_decrease_percent="0 40"` | satin_column.py random_width_decrease (get_split_float_param; 2nd value = 2nd rail, measured) |
| `stop_after=True` on the last flat element | element.py stop_after → stitch_plan.py |

## Measurements (controls first, CLAUDE.md 4a)

* Rail gap: 0.40 mm at the default, 0.18 mm after puff.
* Short stitches: a straight 4 mm column at 0.18 spacing with the engine's
  0.25 mm short-stitch distance has 60+ penetrations pulled 15 % off the rail
  (the control); with 0.12 mm, none.
* Caps: stitches reach x = 4.5 / 35.5 on a 5-35 column (0.5 mm past each
  end); the outer ends sit on one line (sd < 0.02 mm), the inner ends scatter
  (sd > 0.1 mm). Without caps nothing passes x = 4.95.
* Stop: one thread colour, DST colour changes + stops go up by exactly 1
  with the stop (DST writes a STOP as a colour change).

## Evidence

`sheet.png`: the whole plan of `puff_demo.svg` (built by `build_demo.py`):
arc, T (stem joined to the bar: no cap there), 9 mm block (warned), over a
flat fill and outline that sew first. Bottom: a bar end before and after.

## Open

* Sew-out on Ruky's machine with real foam: cap depth 1.5 mm and 0.18 mm
  spacing are starting points (no published cap depth).

## Lessons for an auto-digitizer

* Puff is a property of a column, not a stitch type: decide per column by
  width (3-7 mm), and never puff a fill.
* A dense satin needs its short-stitch distance moved with its spacing, or
  the engine insets every other stitch on a straight edge (silent: the count
  looks right).
* Every open column end needs a cap; detect joins geometrically (the point
  just past the end lies on another puff column) instead of capping
  everything.
* Puff sews last, after an explicit stop, even when the thread colour
  doesn't change.
* The schema cache in a fresh container is the bootstrap one until
  `schema extract` runs; it lacks many satin params, so validate only the
  names it knows and prove the rest with engine tests.
