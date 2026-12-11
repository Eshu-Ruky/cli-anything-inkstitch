# P8-6 Motif runs and fills

Agent-log entry and auto-digitizer lessons for the Phase 8 gate thread to
fold into `docs/AGENT_LOG.md`, `docs/ROADMAP.md` and
`skills/embroidery-digitization/SKILL.md` §16 (parallel Phase 8 threads leave
those shared files alone). Shipped together with P8-7 (fishbone) in PR
_pending_.

## What shipped

New groups `motif` (`list`, `run`, `fill`) in `commands/motif.py`; geometry in
`embroidery/motif.py`. cli.py gets its own import + two `add_command` lines at
the end of the file (the second is `fishbone`, P8-7).

* **Engine contract.** Ink/Stitch 3.3 has no motif stitch. The CLI places the
  needle points and writes a manual stitch path: `stroke_method=manual_stitch`
  (reader `lib/elements/stroke.py Stroke._get_paths`: the nodes of each
  subpath, control points stripped; `to_stitch_groups`: one StitchGroup per
  subpath, no resampling) plus `force_lock_stitches=true` (manual stitch turns
  ties off "unless they force them", same function). Fill chains carry
  `trim_after` (`lib/elements/element.py`). `tests/test_motif.py
  test_written_params_are_the_engines` pins all four against a fresh AST
  extraction.
* **Run.** The motif is bent along the line point by point: (u, v) of the unit
  cell lands at arc length (k + u) × repeat, offset v × width along a normal
  smoothed over ±repeat/4 (a polyline's own normal jumps at every flattened
  node). Whole repeats are fitted to the line. Long motif strokes are split
  (`--max-stitch-mm`, 3) before bending, so they follow the curve. Two-pass
  motifs (`diamond`, `lens`) sew one half out and the other back, so no stitch
  runs down the middle and the run ends where it began. The line's own path is
  kept in `data-cli-source`; re-running restyles from it.
* **Fill.** Rows at `--angle`, phase-locked to one origin so motifs line up
  (`--stagger` for brick), clipped segment by segment (shapely's whole-line
  intersection re-nodes a self-overlapping two-pass row and loses its order),
  sewn nearest-first. Between pieces the needle travels only along the
  shape's edge (rows end on it), never across the open fill; further than
  `--max-travel-mm` (30) it starts a new path, trimmed. With `--edge` (default)
  each ring is run round the first time the needle reaches it. The shape is
  built the engine's way (`lib/elements/fill_stitch.py original_shape`:
  largest subpath outline, rest holes; `make_valid`).
* **Built-ins:** wave, zigzag, square, scallop, diamond, lens, vine, heart,
  loop. `--motif-from ID` takes any drawn path.

## Evidence

* `ripple_vs_motif_run.png`: why not the engine's guided ripple. Left: a 6 × 4
  mm diamond pattern copied along a 20 mm-radius arc by the engine's
  stroke-guided ripple (manual placement, `scale_end` 100, line count fitted
  so copies chain). `_generate_guided_helper_lines` turns copy k by the chord
  from copy k-1 to k, a whole repeat behind: every diamond is tilted outwards
  and there is a step and a connector stitch at each join. Right: `motif run`,
  same motif and arc, through the engine: bent with the arc, joined at the
  tips. Satin-guided ripples were also ruled out: they scale the pattern by
  one factor in x and y (`..._with_constant_pattern_distance`), so a motif's
  length, and the density, change with the column width.
* `whole_demo.png`: one design through the engine (`make_demo.py` builds the
  SVG; commands in the notes below): hearts on a closed ring, a vine on a wave,
  a diamond fill on an annulus with a hole, and the two P8-7 fishbones. Red
  lines are jumps between objects. The fill sews in two paths with one trim
  (a rows' piece beyond 30 mm of edge travel) and no stitch crosses the open
  fill. An earlier version joined the hole's edge run to the outer edge with a
  straight travel across the fill, visible in the whole-design render and not
  in any count; the edge run is now sewn when the needle first reaches each
  ring.

```
motif run  --ids ring  --motif heart   --length-mm 6 --width-mm 4
motif run  --ids wave  --motif vine    --length-mm 7 --width-mm 6
motif fill --ids patch --motif diamond --length-mm 6 --width-mm 4
```

Tests (`tests/test_motif.py`, 19): fitting, two-pass return, bending on a
circle (every point within the band), stitch-length bounds, drawn motifs,
fill stays inside (to the 0.03 mm sagitta of edge travel), long travel splits
chains, the CLI layer (source kept, re-run, undo, group + trims, redo from
the group). Engine-backed differentials: the motif's node steps appear
contiguously in the engine's stitches, and with `stroke_method` removed
(control) they do not; with `force_lock_stitches` the plan gains ties and
without it has none; fill paths sew node for node with exactly chains-1
trims.

## Lessons for an auto-digitizer

* A motif along a curve must bend with it. Rigid copies turned by the chord
  to the previous copy lag one repeat of curvature: on a 20 mm radius a 6 mm
  motif is visibly tilted and steps at every join.
* A two-pass motif (half out, half back) avoids a running stitch down the
  middle of a chain of closed shapes, and ends the run at its start.
* An open (motif) fill shows its travel. Keep all travel on the edge and
  outline the edge, so the travel reads as a deliberate border; trim rather
  than cross open fabric.
* Clip motif rows at the edge, but keep the motif's corners: when a cut point
  falls within 0.5 mm of a corner, drop the cut point, not the corner.
* A stitch count, trim count or "stays inside" test passed while a 30 mm
  straight travel crossed the fill. Only the whole-design render showed it.
