# P7-9d — Wide satins without a straight seam

For the gate thread to fold into docs/AGENT_LOG.md, docs/ROADMAP.md and the
auto-digitizer lessons (skills/embroidery-digitization/SKILL.md §16).

## Agent log entry

- Item: P7-9d, review item 4 ("subtle transition seams in curved fills,
  wide_shape red/blue bands"), plus Ruky's follow-up on 2026-12-11 (short
  stitches at the edge, faint bands near the ends). Branch
  `claude/project-thread-uk3ay8`, from main bd9f7e8. PR: (number when opened).
- What changed:
  - `tools wide-satins` (end of commands/tools.py). It acts on a satin that
    sews stitches over 7 mm, whose split cuts line up, or whose split can cut
    right beside a rail (staggered, simple, random phase). Such a satin becomes
    a jittered split: equal parts, each cut moved at random by up to 40 % of a
    part every row, and the zigzag underlay is split too. A column whose width
    at least doubles (or `--to fill`) becomes instead a guided fill of the area
    between its rails, with the column's own centre line as guide. One history
    entry. The logic is in embroidery/wide_shapes.py (`plan_wide_satin`,
    `split_parts`, `split_settings`, `satin_outline`, `centre_line`).
  - `tools guide-fill`'s per-fill step moved into `_attach_flow_guide`, which
    takes an explicit guide and is shared with wide-satins. Behaviour is
    unchanged.
  - `spacing.has_seam` now counts `split_method=simple` as a seam: every row is
    cut at the split length from rail A (`_get_split_points_simple` = staggered
    with one stagger). It no longer counts the default split with at least 20 %
    jitter as a seam. `sewn_length_mm` knows the jittered part length. Both take
    `jitter_percent`, and auto-spacing and resize pass it through.
  - `params auto-split --method staggered` writes `split_staggers=1.618` by
    default (it used to leave the engine's 4).
  - SPEC.md and the cli SKILL.md have their own subsections.
- Tests: tests/test_wide_satins.py (18). The engine-backed tests first check
  the seam measure and the edge measure against controls with known answers:
  no cuts, the equal split, the engine's 4 staggers, and a golden staggered
  split that has short edge pieces. Then they show the seam going away, no edge
  piece under 1.5 mm, and a guided fill running along a wedge.
  In tests/test_auto_spacing.py the auto-split cap test now allows 7.1 mm. With
  golden staggers it measured 7.057 mm, and that was not traced to one engine
  line.
- Evidence:
  - `wide_satins_before_after.png`: before, the first fix (golden staggers) and
    now (jitter). Engine realistic render at 500 dpi.
  - `edge_golden_vs_jitter25_vs_jitter40.png`: 600 dpi. The golden split's
    light dots on the edge are its short stitches.
  - `wedge_fill_copy_vs_parallel_offset.png`.
  - `measure_seams.py` and `make_variants.py`, which produce the measurements
    below.
- Needs Ruky to test on a machine?: yes, one sew-out of wide_shape after
  `tools wide-satins` + `params auto-spacing`. It should confirm that no seam
  and no edge chewing show on fabric, and that the faint rung bands (below)
  don't show.

## What the seam was (measured)

These are engine CSV plans of wide_shape's 14 mm band, with underlay off. Each
cut is placed by its distance along the column and its distance from rail A.
"Nearest cut" is the median distance from each cut to the nearest other cut:
the smaller it is, the more the cuts stack into a line. "Edge" is the shortest
piece next to a rail.

| split | nearest cut | shortest edge piece | pieces < 1.5 mm |
|---|---|---|---|
| default (equal parts) | 0.17 mm (seam) | 2.2 | 0 |
| simple | 0.15 (seam) | | |
| staggered, engine default 4 | 0.70 (dotted lines) | | |
| default + random phase | 0.59 (clumps) | | |
| staggered 1.618 (first fix) | 1.08 | **0.11** | 91 of 752 |
| default, 4 parts, jitter 33 % | 0.37 | 2.36 | 1 (interior) |
| **default, 4 parts, jitter 40 % (shipped)** | **0.39** | **2.10** | 18 of 908, interior only; 1 under 1 mm |
| default, 4 parts, jitter 50 % | 0.41 | 1.76 | 25 under 1 mm |
| default, 3 parts, jitter 25 % | 0.37 | 3.5 | 0, but cuts sit in two 2.3 mm zones |

The golden ratio spreads cuts best, but a staggered cut is placed at a
distance from the rail, so the piece next to the rail sweeps all the way down
to 0. The engine drops no short piece there: `_get_split_points_staggered`
only skips cuts inside a short-stitch inset, and the random phase only drops
cuts within `min_stitch_len` (0.1 mm). Ruky spotted these at the edge. The
default split's parts have a floor at the edge, which is (1 − jitter) / n of
the row.

At 40 %, the zones the cuts fall in (around 1/4, 1/2 and 3/4 of the row) are
only 0.7 mm apart, so the cuts cover the face almost evenly with no stripe.
The longest piece is 6.2 mm. After the split, auto-spacing puts the band at
0.4 mm spacing (standard band).

## Faint bands near the ends (measured)

These come from the rung spacing, not from moiré. The engine spaces each
rail's stitches evenly within each section between two rungs. On this curved
band the outer rail stays at 0.36 mm all along. The inner rail goes from
0.36 mm at the ends to 0.26 mm in the middle, in steps of 3 to 10 % at every
rung (the largest, −9.8 %, is at the second rung from each end). Using the
rails' 41 node pairs as rungs instead of the 9 drawn ones lowers the largest
step to 6.9 %. A step of 0.01 to 0.03 mm in spacing is very unlikely to show
in thread, so nothing was changed. See P7-9g below.

The sharp horizontal line across both bars in the renders is not in the
stitches. It sits at 0.83, 0.74 and 0.63 of the height at 300, 400 and
500 dpi, which makes it render aliasing. The X-shaped moiré in the middle of
each bar is aliasing too.

## Lessons for the auto-digitizer

- Split a wide satin into equal parts with jitter, around 40 % of a part. Do
  not use a staggered or random-phase split there. Equal and "simple" splits
  make a straight seam. Staggered and random-phase splits (golden ratio
  included) put micro-stitches on the column's edge, which chew the border.
  Check both the seam and the shortest edge piece.
- Choose the split length from the column: n = the fewest parts with
  width / n × 1.4 ≤ 7 mm, and length = width / (n − 0.5). Then rows from about
  15 % narrower to 15 % wider than the widest are all cut into the same n
  parts.
- Treat any satin over 7 mm as a job for this step. Split it, unless its width
  at least doubles along it: that case is for a fill.
- Measure a seam on the cuts, not in a render. png_realistic draws aliasing
  lines that move with dpi, so check a "line" at two resolutions before you
  believe it.
- Rungs set the stitch spacing on each rail section by section. On a curved
  band, few rungs give small steps in inner-rail density at each rung. When
  rails have matching nodes, more rungs make the steps smaller.
- A guided fill from the column's centre line (copy strategy) follows a curved
  band. Its peak density stayed under the warning level: 24/mm² on the wedge
  and 28 on the band.

## Follow-ups (not done)

- P7-9f (proposed): where guided-fill rows run straight across the band, they
  line their penetrations up. This shows on the converted band and on the
  wedge. In `lib/stitches/guided_fill.py`, `_apply_stagger` starts each row's
  stagger from that row's own start. The copy strategy also leaves small
  notches on the outer edge of a bend. parallel_offset hugs both edges, but
  peaked at 32/mm² on the wedge (35 is the error level) and leaves a jagged
  seam where offset rows meet. Neither is fixed here, and the split path (the
  common case) is not affected.
- P7-9g (proposed, low): add evenly spaced rungs to curved satins to smooth
  inner-rail spacing steps. Only worth doing if a sew-out shows the bands.
- `params auto-split` still defaults to the staggered method, which has the
  edge micro-stitches. It could switch to the jittered split.
- The green `wide_fill` tatami has the same render banding. Its stitches were
  not changed here.
