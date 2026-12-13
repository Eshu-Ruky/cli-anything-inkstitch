# P1-26d: the pinches the P1-26a clamp did not reach

Roadmap: Lato Black "Q" 8 and 15 mm (tail laid along the ring), Caladea "X" 8 mm and "A"/"V"/"Y"
apexes (13 letters carried a pinch in the census ratchet, most only under some outline nudges).
Done on top of P1-27a (../P1-27a/NOTES.md), which removed the nudges' effect: with one plan per
letter only three pinched (Lato Black "Q" 8 and 15, Caladea "X" 8). The apex pinches were
nudge-only plans and are gone with the ties. **Census pinch clusters: 3 -> 0.**

## Lato Black "Q": the end rung laid over the start at an angle

`images/latoblack_Q15.png` (before), `images/latoblack_Q_zoom_before_after.png` (8 and 15 mm, before
and after), `images/latoblack_Q15_after.png`, `images/latoblack_Q8_after.png`.
The ring is one open column that starts on the tail's inner part (a diagonal across the ring band)
and runs round back to it. Its last rung is cut along that diagonal but about 9 degrees off it, so
the end band lies up to 1 mm over the start and the two zigzags cross in one patch. Neither end of
that rung lies inside the start (its outer end runs on below the start's flat first rung), so
`clamp_pinch`, which pulls a spiking rung end back along its rung, doesn't apply.

Fix: `glyph_columns.recut_pinched_end`, a third try in `clamp_letter_pinches` after the two clamps.
For a column with a pinch, each end of its first and last rung is slid along its rail by a share of
the rail's last segment (`RECUT_STEPS`, -1 to 0.75: negative runs on past the end, so the rung can
turn to lie along the start's edge), after dropping up to `RECUT_DROP` = 2 end pairs. Each try is
judged on satin_sim (the engine's zigzag re-done): fewest pinch clusters, then least bare fabric (to
0.05 mm2), then fewest crossings, then least moved; a try leaving more than `joins.BARE_TOL_MM2`
bare is not taken. Bare before crossings is deliberate: a gap crosses nothing, and ranking crossings
first chose the try that opened the widest wedge (8 mm bare 2.3 -> 4.1 %).

Engine (`engine_q.py`, `engine_q.json`; raw plan, underlay and locks off, the P1-26a harness):

| letter | clamp off | on | deepest cluster | stitches |
|---|---|---|---|---|
| Lato Black "Q" 8 mm | 82 | 15 | 1.156 -> 0.187 mm | 134 -> 128 |
| Lato Black "Q" 15 mm | 199 | 66 | 1.298 -> 0.708 mm | 248 -> 242 |

satin_sim predicted all four counts exactly. Census bare_pct 2.3 -> 2.8 % (8 mm) and 2.9 -> 3.0 %
(15 mm): the ring's end now stops at the start's edge plus the joint overlap.

### Found on the way: the bare-fabric gates saw no glyph on Lato Black "Q"

`joins._outline` took the first contour as the outline and the rest as holes. Lato Black lists the
Q's counter first, so its outline had **zero area** and every bare-fabric gate on it (the P1-26a
clamp, the joins) passed whatever it left bare; a two-piece letter ("i") would have had its dot cut
out as a hole. It now builds the glyph as `glyph_polygon` does (outer rings add, rings they contain
cut out). Tests: `tests/test_pinch_recut.py::TestOutline`.

## Caladea "X" 8 mm: a stroke tucked at both ends doubled back

`images/caladea_X8.png` (before), `images/caladea_X8_after.png`.
`columns._tuck_butting_ends` runs a straight stroke's slanted butting ends on into the stroke they
meet. It named the end by its index, `len(line) - 1`, computed before the start was tucked; tucking
the start prepends a point, so the "end" was then the point before it. The end extension was
measured from there and appended after the real end, the centreline ran back on itself, and the end
rung, cast square to the reversed tangent, swapped sides and ran 2.5 mm along the diagonal (the
upper-right arm of the X; the lower-left arm the same, less visibly). Fix: the end is index -1.
Control: `tests/test_pinch_recut.py::TestDoubleTuck` (a bar sampled coarser than its tuck; fails on
main).

**Honest caveat:** this was not a pinch where the engine sews. `engine_x.py` (main vs this branch,
`engine_x.json`): the engine sewed 0 crossings in every column on main too, where satin_sim counted
23 in that arm; the engine output changed by 2 stitches and 0.1-0.25 mm of bbox. So the census
pinch here was a satin_sim miss (one of the cases where it disagrees with the engine, P1-26c's
175/181), triggered by a malformed column the engine reads differently. The planner fix stands (the
rails really did double back), but the census number for this letter overstated the defect.
satin_sim's disagreement on such a column is left open.

## Liberation Serif "9" 15 mm: joined column that folds

Not in the roadmap item, but the census's `joined_folds` gate failed it on every run, main
included (outside the ratchet; CI doesn't install Liberation). The P1-26c join gate kept a join
whose crossings dropped (12 -> 9) although the joined column itself folded. The census rule (Ruky's
review of P9-2j) is that a joined column sews no fold at all; the join gate now says the same
(`_join_text_seams`), so this letter stays split (0 + 12).

Tests moved with it: `tests/test_join_passing_letters.py` used DejaVu Sans Bold "3" 4 mm, whose
joined column sews 1 fold (now refused); it uses DejaVu Serif "f" 15 mm instead (engine: within 0,
between columns 74 -> 66). `tests/test_stacked_columns.py` used DejaVu Sans Bold "G" 6 mm as the
letter still stacked after the junction search; with P1-27a's order the G plans cleanly, so it uses
"Q" (76 % stacked).

Full suite: all passed apart from those, and `test_puff.py::TestEngine::test_puff_column_is_dense_with_a_clean_edge`
failed once with an Ink/Stitch "unexpected error" (no SVG written) and passed on two reruns: the
engine's intermittent failure under load (P1-19), not this change (puff doesn't use the planner).

## Census (all 13 fonts, 8 and 15 mm, one plan per letter)

Against main's own plan (`../P1-27a/check.py`, eps 0), this branch: filled 93 -> 92, folds 1998 ->
1846, pinch_clusters 3 -> 0, bare 3104 -> 3086 (sum of %), off 930 -> 922, piled 375.6 -> 383.9,
seams 171 -> 178, fans 13 -> 14, travel 3924 -> 3918 mm, micro 31 -> 29. By letter 202 better,
155 worse on some fault (most of the churn is P1-27a's: the old plans were Qhull's coin toss).
Against the old ratchet (an envelope over nudges) 284 better and 65 worse; the 65 are listed in
`census_vs_old_ratchet.txt`. Fill fallbacks past the old envelope: C059 Bold "r" 8 mm and "H" 15 mm
(the old ratchet's worst never filled them; four other letters went from fill to satin).
Baseline rebuilt with `../P9-2j/rebase.py`. Its envelope lists 2 `unstable` letters (Lora "p" 8 mm,
Caladea "f" 8 mm, `folds` only): their plans are identical under every nudge (to 1e-6), but
satin_sim's stitch count steps on a 1e-9 rail change at -1e-9 (0 vs 2 folds), as the engine's own
step count would. That is the measure's sensitivity, not a planner tie; the envelope absorbs it.

## Left (not done here)

* The 0.8 mm pinch threshold stays **provisional**: no census letter now has a cluster over it, so
  the zoomed calibration (0.6-0.8 mm seam touch vs mild pinch) is still to do.
* The `micro` fault (foot-serif columns under 0.5 mm: Liberation Serif "m"), planner fix not made.
* satin_sim vs the engine on Caladea "X" 8 mm before the tuck fix (23 vs 0).

## Roadmap / agent log text (for the coordinating thread)

* P1-26d done: census pinch clusters 3 -> 0. Lato Black "Q": the ring's end rung lay over its start
  at an angle; `recut_pinched_end` re-cuts it along the start's edge, judged on satin_sim (engine
  82 -> 15 and 199 -> 66 crossings, deepest 1.16 -> 0.19 and 1.30 -> 0.71 mm, matched exactly).
  Caladea "X": a stroke tucked at both ends doubled back (stale end index in
  `_tuck_butting_ends`); the engine had sewn no pinch there (satin_sim miss). Also fixed:
  `joins._outline` (zero area when a font lists the counter first, so bare gates passed anything)
  and the join gate now refuses a joined column that folds (Liberation Serif "9"). Apex pinches
  were nudge-only and went with P1-27a. Left: 0.8 mm threshold calibration, `micro`.

## Lessons (auto-digitizer)

* A column end that comes back to its own start should end along the start's edge: cut the last
  rung on that edge (plus the joint overlap), not at the angle the outline happens to give.
* When ranking candidate fixes by "fewer crossings", rank bare fabric first: a gap crosses nothing.
* An index into a list you are prepending to goes stale; name the end -1.
* A gate that measures against the glyph outline is only as good as the outline: check its area.
