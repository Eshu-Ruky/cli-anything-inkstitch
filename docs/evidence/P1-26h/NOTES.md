# P1-26h: the C059 Bold "J" ball terminal, sewn as a satin dot

## What was wrong

The planner cut the "J"'s ball terminal as one column whose inner rail is a short arc in the ball's
throat and whose outer rail runs all the way round the ball (`images/plans.png`, "before"). By
`column_checks.fans` it is 84 % fan at 8 mm and 83 % at 15 mm (6.3 mm of outer rail over 0.2 mm of
inner). P1-26g made the engine sew it as planned; as planned, every top-layer stitch starts at the
throat. Engine plan of the whole letter (`engine_render.py`, `images/engine_whole.png`): the densest
0.5 mm disc of needle drops in the letter is at that pivot, 12 drops at 8 mm and 16 at 15 mm
(`pile.py`), and the rim gets long sparse spokes.

Found on the way: the planner left the glyph bare between the ball and the end of the hook, 1.26 mm2
at 15 mm and 0.34 mm2 at 8 mm (joins._bare, outline inset 0.15 mm), there with the fan too. The
census had it as part of the "J"'s bare_pct (3.5 % / 4.1 %).

## The fix

`trace/glyph_columns.py dot_ball_columns`, run last in `plan_text` (after the pinch clamp) and in
`plan_shapes` (after the end ease; hand-placed rungs are left alone):

* a column is a ball candidate when its fans cover at least half its long rail (`BALL_FAN_SHARE`);
* its area (rung-to-rung quads) is grown by the bare glyph pieces touching it (`_ball_area`): the
  slivers between its chords and the round outline, and the gap under the ball;
* `ball_dot` splits that area's outline at its two ends along the axis square to its narrowest
  direction (whole degrees), so both halves are the rails, and puts pairs every 0.3 mm along the axis,
  0.05 mm short of each end;
* refused when the area is not a ball: area / convex hull under 0.85, narrowest / widest extent
  under 0.5 (DejaVu Sans Bold "s" 15 mm: its spine is 76 % fan too, but 0.26), or an outline half
  doubles back along the axis;
* kept only if the dot has no fan, `satin_sim` counts no more top-layer crossings, and bare fabric
  grows by no more than `joins.BARE_TOL_MM2`; otherwise the dot over the column's own area is tried.

No engine contract changes: the dot is an ordinary planned column, written by `satin_d_curves`
(rails-first, P1-26g).

## Results

* Plans (`images/plans.png`): the ball's stitches run parallel across it, rails on the outline, the
  dot butting the hook's end. Bare: 8 mm 0.34 -> 0.00 mm2, 15 mm 1.26 -> 0.005 mm2.
* Engine, whole letter (`images/engine_whole.png`): no fan; stitch count 147 -> 143 and 278 -> 265.
  Densest 0.5 mm disc (`pile.py`): at 15 mm 16 drops at the throat -> 12, and that 12 is the hook's
  inner turn, not the ball; at 8 mm 12 at the throat -> 11 where the dot's end meets the hook's end
  (two column ends and their ties; an ordinary tie cluster in place is ~9.5, P1-26f).
* Census (`regress census`, all 13 fonts, 1,612 letters): only C059 Bold "J" 8 and 15 mm change,
  both better (fans 1 -> 0, bare_pct 4.1 -> 1.1 and 3.5 -> 0.9, seams 0, off_pct and piled
  unchanged); 0 worse. The ratchet takes the improvement.
* `ballsurvey.py`: the only other columns at least 30 % fan are DejaVu Sans Bold "s" 15 mm (a spine,
  refused by roundness; the letter fails and is filled anyway) and C059 Bold "g" 15 mm (42 %, failing
  letter). `fansurvey.py`: 21 fanned columns in 19 letters before; the rest are short pivots
  (about 2 mm of long rail) inside ordinary strokes, left as they are.
* shapes-to-satin: the same "J" outline drawn as art (`plan_shapes`) is dotted at 15 mm (63 % fan),
  not planned with a fan at 8 or 30 mm.

Tests: `tests/test_ball_dots.py` (synthetic fan disc -> parallel stitches; the "s" spine refused; the
"J" at both sizes; the gap covered; plan_shapes; engine differential: the throat pile goes and the
stitch count drops).

## Scripts

`draw.py` (plans, `:off` for before), `engine_render.py` (whole-letter engine plans, before and
after), `pile.py` (densest needle-drop disc), `fansurvey.py` and `ballsurvey.py` (census surveys).
