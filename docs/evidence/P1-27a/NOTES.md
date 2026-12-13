# P1-27a: the planner decided on float ties

Before: a <= 1e-8 relative nudge of a glyph outline (what another CPU's arithmetic does to the same
input) moved 467 of the 1,612 census letters; 152 changed column count, 45 flipped between satin and
fill (`../P9-2j/NOTES.md`). The census ratchet held each letter's noise envelope so CI stayed honest.

After: **every census letter plans identically under all eight nudges** (+-1e-12, +-1e-10, +-1e-9,
+-1e-8), compared on the whole plan (ok/fill, column count, every rail point to 1e-6 relative), not
on the fault counts: `sweep.py sweep_after_all.json all` -> `letters moved: 0` (`sweep_after_all.json`
is `{}`). The rebuilt ratchet lists 2 `unstable` letters, folds only, whose plans are identical
under every nudge: satin_sim's stitch count steps on a 1e-9 rail change (../P1-26d/NOTES.md).

## How the ties were found

`stages.py` re-runs plan_text's per-letter stages under each nudge and names the first stage whose
output differs. `retdiff.py` then traces every planner function's return value (sys.settrace,
planner/ and trace/ only) and stops at the first one that differs beyond 1e-6 relative: the
decision taken on a tie. (`branch.py`, the same at line level, is too sensitive: it stops at benign
splits such as shapely's coordinate order.) Three ties, fixed at the source:

1. **Medial-axis numbering** (`autostrokes.medial_axis`). Qhull numbers Voronoi vertices and ridges
   in an order the nudge reshuffles, and where four outline samples are cocircular (evenly sampled
   parallel edges, a symmetric letter) one vertex comes out as two at the same place, one way or
   the other. Junctions were resolved in that order (`_piece_strokes` walks `ends` as numbered, an
   earlier junction trims pieces a later one measures, and the junction search's ordinals follow
   it): C059 Bold "K" 15 mm planned 9 or 10 strokes. Now only vertices inside the letter are
   numbered, by position on a 0.1 um grid (`AXIS_GRID_MM`), coincident ones merged, ridges sorted;
   `_adjacency`, `_branches` and `_largest_component` walk in sorted order. Far vertices
   (1e13-1e15 mm, outside anyway) are left out: they came and went with the noise and shifted every
   number (Inter "o", rings).
2. **Nearest outline segment at a corner** (`autostrokes._edge_dir_at`). A free end at a corner is
   equally near two segments: Lora "W" 15 mm's first stroke started with a horizontal or a
   perpendicular cut. Ties (within `TIE_MM` 1e-6 mm) now take the segment most square to the stroke
   (the caller passes its direction), else the longest.
3. **Douglas-Peucker on a straight run** (`columns._simplify`). Every inner pair of a straight edge is
   off by the same rounding-level amount, so which one was "worst" (and kept) was noise: Lato Regular
   "X" 15 mm came out with 14, 13 or 12 rungs. Errors within `TIE_REL` (1e-9) of the worst are a tie,
   broken by place (the pair nearest the middle of the span).

Controls (`tests/test_float_ties.py`, each fails on main): the axis of one outline started at another
point index is the same numbered graph; a corner's direction follows the stroke whichever side the
noise puts nearer; a flat bulge with 1e-13 mm noise per seed keeps the same pairs; and Lato "X",
Lora "W"/"T", Inter Bold "o" plan identically under +-1e-12 and 1e-9.

## What it did to the plans

The old plan of an unstable letter was a coin toss (Qhull's order on this machine); the new one is
geometric, so letters moved both ways. Against main's own plan (one plan per letter, eps 0,
`check.py`), P1-27a alone: 125 letters worse on some fault, 117 better; totals about even
(filled 93 -> 96, folds 1998 -> 2033, bare -0.6 %, off -0.8 %, travel -0.6 %, micro 31 -> 28).
Junction order is not what moved them: resolving junctions top-down or by size instead of left to
right gave the same totals within 0.2 %, and so did undoing the merge, the corner rule or the
Douglas-Peucker rule one at a time. With P1-26d on top (the whole branch) the census is better
overall than main: see ../P1-26d/NOTES.md.

## Roadmap / agent log text (for the coordinating thread)

* P1-27a done: three float ties removed at the source (medial-axis vertex numbering, the nearest
  outline segment at a corner, Douglas-Peucker on straight runs). All 1,612 census letters plan
  identically under every nudge (was 467 moving, 152 changing column count). The ratchet keeps the
  envelope as a tripwire; it is now flat. Evidence docs/evidence/P1-27a/.

## Lessons (auto-digitizer)

* A planner that walks a graph in the order a geometry library numbered it inherits that library's
  float noise: number by position (on a grid well above float noise) before deciding anything.
* "Pick the worst/nearest" over values that are equal by construction (a straight edge, a corner)
  is a coin toss: give ties a geometric rule.
* Find a tie by tracing return values with a tolerance between a run and a nudged run; tracing
  executed lines stops at harmless reorderings.
