# P7-9f — Guided-fill rows keep their stagger

For the coordinating thread to fold into docs/AGENT_LOG.md, docs/ROADMAP.md
and the auto-digitizer lessons (this thread leaves those files alone).
Branch `claude/project-thread-tsc1jj`, from main 3cfd115. PR: (number when opened).

## Cause (read in the engine, then measured)

The roadmap guessed `_apply_stagger` restarting per row. It does start each
row at its own offset, `(i / staggers % 1) * max_stitch_length` along the
row (`lib/stitches/guided_fill.py _apply_stagger`), and that alone is the
normal tatami stagger. The fault is the next step. With the engine's default
`stitch_position_method="flexible"` the row is handed to
`running_stitch.even_running_stitch(..., adapt_to_length=True)`, which
divides each curve into equal stitches (`stitch_curve_evenly`). Every row
then gets its own stitch length, and the offsets wash out over the row. The
penetrations bunch into lines across the band. `"flexible_stagger"`
(`adapt_to_length=False`, `stitch_curve_evenly_strict`) keeps the stitch
length, so the offsets survive. The reader is
`lib/elements/fill_stitch.py FillStitch.stitch_position_method`, options
`flexible` / `flexible_stagger`, both mined.

## What changed

- `tools guide-fill` writes `stitch_position_method="flexible_stagger"`.
  A new option `--stitch-position flexible_stagger|flexible` controls it, and
  the default is flexible_stagger.
- `tools wide-satins` writes it on every satin it turns into a guided fill.
- Both go through `_attach_flow_guide(position=...)`, validated against the
  schema.
- `schema/bootstrap.py` lists `stitch_position_method` under guided_fill, and
  `schema/engine_params.json` is regenerated. Its mined entry is the only
  diff: combo, default `flexible`, options `flexible`, `flexible_stagger`.
  Without the entry `params set` refused the param on a guided fill. **Merge
  note for P8-3a:** that item also edits this table. Regenerate it with
  `write_param_table(extract_schema(Path("inkstitch")))` after both merge,
  rather than hand-merging the JSON.

## Measurements

Measure: the median distance from each inner penetration to its nearest
other penetration, in mm, row ends left out (`tests/test_guided_stagger.py
nearest_penetration_mm`).

Controls (known answers, a tatami rectangle with 4 mm stitches and 0.25 mm
rows):

| control | expected | measured |
|---|---|---|
| staggers 4 | 1.0 mm (the row four on) | 1.0 |
| staggers 1 | 0.25 mm (the next row) | 0.25 |

Results:

| fill | flexible (engine default) | flexible_stagger |
|---|---|---|
| wide_shape band, `wide-satins --to fill` (3 mm stitches, lattice 0.79 mm) | 0.38 | 0.75 |
| test arc band (14 mm, bent like ")") | 0.26 | 0.94 |

Evidence:

- `wide_shape_guided_before_after.png`: the engine's realistic render.
  Before, there are horizontal bands of penetrations across both converted
  satins. After, it is an even tatami texture. The chevron moiré near the
  middle is render aliasing (P7-9d found that it moves with dpi).
- `needle_points_flexible_vs_stagger.png`: needle points of the red band,
  shown left before and right after.

## The outer-edge notches (second half of the item): measured, not changed

The copy strategy translates the guide, so along a bend the rows do not
stay parallel to the edges. Where the outermost row leaves the edge at a
shallow angle, the edge recedes until the next row takes over. Sampled
every 0.2 mm along wide_shape's converted band outline, against the stitch
centre lines:

- No boundary point is farther than 0.4 mm from thread.
- 46 of 549 points are 0.20-0.26 mm from thread. That is one row spacing at
  most, in three stretches (about 18, 28-32 and 41 mm down the band), and
  these are the notches in the render.

A 0.4 mm thread covers about 0.2 mm either side of its centre line, so what
shows is a step under about 0.06 mm deep. Rows in any fill that meet an edge
at a shallow angle do the same. `parallel_offset` hugs both edges but peaked
at 32/mm² on the wedge (P7-9d). Nothing changed here. If a sew-out shows the
steps, an edge run (as `laydown --edge` does) would cover them.

## Tests

`tests/test_guided_stagger.py` (4):

- The mined options and the default.
- The tatami controls above.
- The differential: the same bent band with only stitch_position_method
  changed. flexible is under 0.5 mm and flexible_stagger over 0.65 mm.
- guide-fill writes flexible_stagger by default and `flexible` on request.

`tests/test_wide_satins.py` is unchanged and passes.

## ROADMAP line

- [x] **P7-9f** Guided-fill rows that line their penetrations up. *Needs:
  P7-9d* — done 2026-12-13 (PR #NN). The engine's default stitch positions
  ("flexible") stretch each row's stitches to fit and undo the stagger.
  `tools guide-fill` (`--stitch-position`, default flexible_stagger) and
  `tools wide-satins` now write `stitch_position_method=flexible_stagger`.
  Nearest penetration on wide_shape's band went 0.38 → 0.75 mm (the tatami
  lattice is 0.79). The outer-edge notches are at most one row spacing
  (0.26 mm from the thread's centre line, none past 0.4 mm). They were
  measured and left alone. docs/evidence/P7-9f

## Lessons for the auto-digitizer

- For guided fills, set `stitch_position_method=flexible_stagger`. The
  engine's default, "flexible", makes each row's stitches equal by
  stretching them, which lines the penetrations up across the fill.
- Judge a fill's stagger by the nearest-penetration distance. Check it on
  tatami controls first: staggers 4 gives 1.0 mm and staggers 1 gives
  0.25 mm, at 4 mm × 0.25 mm. A stitch count or a thread length does not
  show this defect.

## SKILL.md / SPEC.md text to fold in

Under `tools guide-fill`, add: `--stitch-position flexible_stagger|flexible`
(default flexible_stagger) sets the engine's `stitch_position_method`.
flexible_stagger keeps each row's stagger. The engine's own default,
flexible, stretches every row's stitches to fit and lines the penetrations
up across the fill. Under `tools wide-satins`: a satin turned into a guided
fill gets `stitch_position_method=flexible_stagger`.
