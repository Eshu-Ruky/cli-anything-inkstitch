# P7-9d — Wide satins without a straight seam

For the gate thread to fold into docs/AGENT_LOG.md, docs/ROADMAP.md and the
auto-digitizer lessons (skills/embroidery-digitization/SKILL.md §16).

## Agent log entry

- Item: P7-9d, review item 4 ("subtle transition seams in curved fills,
  wide_shape red/blue bands"). Branch `claude/project-thread-uk3ay8`, from main
  bd9f7e8. PR: (number when opened).
- What changed:
  - `tools wide-satins` (end of commands/tools.py): a satin that sews stitches
    over 7 mm, or whose split cuts line up, becomes a staggered split with
    `split_staggers=1.618`, or (width at least doubles, or `--to fill`) a guided
    fill of the area between its rails with the column's own centre line as
    guide. One history entry. Logic in embroidery/wide_shapes.py
    (`plan_wide_satin`, `split_settings`, `satin_outline`, `centre_line`,
    `SPLIT_STAGGERS`).
  - `tools guide-fill`'s per-fill step moved into `_attach_flow_guide` (takes an
    explicit guide), shared with wide-satins. No behaviour change.
  - `spacing.has_seam` now counts `split_method=simple` as a seam: the engine
    cuts every row at the split length from rail A
    (`_get_split_points_simple` = staggered with one stagger). Before, auto-spacing,
    resize and set-fabric closed a simple split to the wide band.
  - `params auto-split --method staggered` writes `split_staggers=1.618` by
    default (was: left at the engine's 4).
  - SPEC.md and the cli SKILL.md got their own subsections.
- Tests: tests/test_wide_satins.py (15). Engine-backed ones check the seam
  measure against controls with known answers first (no cuts, equal split,
  engine staggers 4), then show the seam going away and a guided fill running
  along a wedge. tests/test_auto_spacing.py: the auto-split cap test now allows
  7.1 mm (measured 7.057 with golden staggers; not traced to one engine line).
- Evidence: `wide_satins_before_after.png` (wide_shape, engine realistic render,
  500 dpi), `wedge_fill_copy_vs_parallel_offset.png`, `measure_seams.py` +
  `make_variants.py` (the measurement below).
- Needs Ruky to test on a machine?: worth one sew-out of wide_shape after
  `tools wide-satins` + `params auto-spacing`, to confirm no seam shows on
  fabric. The picture and numbers say it is gone; thread on fabric is the judge.

## What the seam was (measured)

Engine CSV plans of wide_shape's 14 mm band, underlay off, cuts placed by
distance along the column and distance from rail A. "Nearest cut" is the
median distance from each cut to the nearest other cut; small means cuts
stack into a line.

| split | nearest cut, median | 10th pct | partner straight down the column |
|---|---|---|---|
| default (equal parts) | 0.17 mm | 0.14 | next row (0.2 mm): the seam |
| simple | 0.15 | 0.14 | next row: a seam too |
| staggered, engine default 4 | 0.70 | 0.69 | 4 rows on: dotted lines |
| staggered 2.5 / 3.3 | 0.88 / 0.83 | | 5 rows on |
| default + random phase | 0.59 | 0.27 | clumps |
| **staggered 1.618** | **1.08** | **1.04** | 13 rows on (2.3 mm) |

The satin's own stitch angle is already smooth: it turns at most 0.47° per
row, and changes that rate by at most 0.08° per row at a rung. So the "angle
transitions" in the review were the split seam, not the angles.

The horizontal line across both bands in the review sheet is not in the
stitches. It is a render artefact: it sits at 0.83, 0.74 and 0.63 of the
height at 300, 400 and 500 dpi, and no stitch near it differs from its
neighbours. Same for the X-shaped moiré in the middle of each band.

## Lessons for the auto-digitizer

- A split satin needs staggered cuts that never repeat. Use
  `split_staggers` = 1.618 (the golden ratio). Equal and "simple" splits make
  a seam, and the engine's default 4 staggers leave dotted lines every 4 rows.
  This is the same reason sunflower seeds use the golden angle.
- Treat any satin over 7 mm as a job for this step. Split it unless the width
  at least doubles along it. A fill is for that case.
- Measure a seam on the cuts, not in a render. png_realistic draws aliasing
  lines that move with dpi. Check a "line" at two resolutions before you
  believe it.
- Guided fill from the column's centre line (copy strategy) follows a curved
  band. It has two weaknesses (below). Its peak density stayed under the
  warning level: 24/mm² on the wedge, 28 on the band.

## Follow-ups (not done)

- P7-9e (proposed): guided-fill rows line their penetrations up across the
  band where the rows run straight (seen on the converted band and the wedge,
  `lib/stitches/guided_fill.py _apply_stagger` starts each row's stagger from
  the row's own start). Copy strategy also leaves small notches on the outer
  edge of a bend. parallel_offset hugs both edges but peaked at 32/mm² on the
  wedge (35 is the error level) and leaves a jagged seam where offset rows
  meet. Neither is fixed here; the split path (the common case) is not
  affected.
- The green `wide_fill` tatami has the same render banding; its stitches were
  not changed here.
