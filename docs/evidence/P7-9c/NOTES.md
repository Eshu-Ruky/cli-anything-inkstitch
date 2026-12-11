# P7-9c Hide multi-hoop seams in fills

Agent-log entry and auto-digitizer lessons for the gate thread to fold into
`docs/AGENT_LOG.md`, `docs/ROADMAP.md` and `skills/embroidery-digitization/SKILL.md` §16
(this thread leaves those shared files alone).

Source: Ruky's review of the P7-9 gate, item 3 ("Multi-hoop splitting",
6.0/10): straight-line splits across solid tatami fills show small
rehooping shifts as visible gaps or ridges, and long travel lines in the
base fill could telegraph. Asked for: overlapping or staggered/feathered
split edges, and travel sewn strictly beneath the fill.

## What shipped

`multihoop split` (`embroidery/multihoop.py`, `commands/multihoop.py`):

* **Staggered fill seams.** A tatami fill whose rows cross a seam at 30° or
  more is cut on a staggered line (`staggered_seam`) instead of a straight
  one. The seam runs in 2 mm bands (`--stagger-band-mm`). Each band sits up
  to 1.5 mm either side of the seam (`--seam-stagger-mm 3`, 0 = straight),
  with offsets from a golden-ratio sequence (neighbouring bands always
  differ, no repeating pattern). Bands are joined by steps that run along the
  rows, so each row still meets the seam once.
* **Wider fill overlap.** Fill pieces overlap 2 mm across the seam
  (`--fill-seam-overlap-mm`). Satins and runs keep `--seam-overlap-mm`
  (1 mm). Tatami rows pull in at their ends, so 1 mm is mostly used up
  before the fabric moves at all.
* **Rows along the seam stay straight.** There the seam is the side of a
  row, not where rows end. A stagger would cut the rows near it into short
  sections (measured below).
* The payload gains `fill_seams`: per fill cut, the axis, the seam
  position, the angle the rows cross it at, whether it was staggered, and
  the overlap.
* Engine facts are read, not guessed: the row direction is
  `(cos a, -sin a)` for `inkstitch:angle` a
  (`lib/elements/fill_stitch.py FillStitch.angle`,
  `lib/stitches/fill.py intersect_region_with_grating`), and is taken in
  document space (`lib/svg/path.py apply_transforms`: the element's own
  transform moves the shape, not the rows). Only the default fill method
  staggers (`schema/probe.py fill_method_aliases`, mined).

## Travel: already under the fill, now guarded

Measured before changing anything: **0 mm of fill travel lies on top in any
hooping**, nor in the one-file original. The long diagonals in the review's
render are underpath travel. The engine sews it first and lays the top rows
over it (`lib/stitches/tatami_fill.py find_stitch_path`: "tends to do travel
stitches before the rows in that area"; `path_to_stitches` drops underpath
edges under rows already sewn). The renderer draws every line the same
weight, so travel under 0.25 mm rows looks like it sits on top. The new
seams keep it at 0 mm (all variants below). The engine test asserts it.

`tests/multihoop_measure.py exposed_travel`: travel is thread more than 12°
off both the rows and their perpendicular, at least 1 mm long. It counts as
exposed where no later stitch passes within 0.4 mm. Controls in
`tests/test_multihoop.py::TestMeasure`: travel sewn before rows (0 exposed),
after rows (all exposed), and slanted row turns (not travel).

## Evidence

`run_seams.py OUT` (round_patch, resized to 150 mm, 2 × 2 in a 100x100 hoop,
engine CSV per hooping) → `summary.json`. Vertical seam, rows y 20 to 80 mm:

| variant | row-end spread | overlap | rows with a gap if hooping 2 lands 1.5 / 2.0 / 2.5 mm off | stitches (4 hoopings) | travel on top |
|---|---|---|---|---|---|
| old (P7-8: straight, 1 mm) | 0.0 mm | 1.0 mm | 100% / 100% / 100% | 37 352 | 0 |
| straight, 2 mm | 0.0 mm | 2.0 mm | 0% / 0% / 100% | 37 744 | 0 |
| **staggered, 2 mm (new default)** | 2.9 mm range | 2.0 mm | 0% / 0% / 75% | 38 325 (+2.6%) | 0 |

* `seam_zoom.png` (`render_seam.py`): the seam reassembled, with hooping 2
  landing 0, +1.5 mm (away: gap) and -1.5 mm (towards: ridge) off. Green =
  hooping 1 only, orange = hooping 2 only, brown = both. Old: a bare white
  line at +1.5 mm and a straight 2.5 mm ridge at -1.5 mm. Staggered: no gap
  at +1.5 mm, and the ridge breaks into short offset blocks instead of one
  straight line.
* `whole_staggered.png`: the whole patch reassembled. The vertical seam is
  staggered and the horizontal seam is straight (rows run along it), and
  every file fits its field.
* `whole_a20.png` and `parallel_rows.png`: the same patch with rows at 20°.
  They cross the vertical seam at 70° (staggered) and the horizontal one at
  20° (straight). Forcing the stagger on the 20° seam cut the rows near it
  into teeth, each reached by its own travel (red in `parallel_rows.png`).
  Stitches went +2.7% (39 710 against 38 668) and hooping 2's fill travel
  +50% (312 mm against 207 mm). That is the measurement behind the 30° rule.

Tests (`tests/test_multihoop.py`, now 30): row angle as the engine reads it,
crossing angle, the staggered line (simple, bounded, steps along the rows,
bands differ), a staggered cut (pieces union to the band and overlap 2 mm
along all of it), rows along the seam cut straight, satins/runs keep 1 mm,
stagger off, a 2 × 2 grid terminates with the wider reach, the measurement
controls. Engine-backed differential: the same band split straight and
staggered. Row ends span < 0.3 mm against > 2 mm, the median overlap is
2 mm in both, every row overlaps, and no travel lies on top.

## Bugs found on the way (fixed before the PR)

1. A staggered cut leaves pieces whose farthest vertex can sit on the wrong
   side of the straight seam line. `_side_of` would hand them to the wrong
   hooping. Fill pieces are now sided by a point inside them, against the
   half-plane of the actual cut polyline (`_piece_side`).
2. A staggered piece reaches up to overlap/2 + stagger/2 past its seam. The
   "crosses the seam" test and the seam's clearance from the overlap edges
   now include that, or the 2 × 2 grid would cut the pieces again forever
   (the P7-8 bug 1, back in a new form).
3. My first travel measurement reported 14 to 30 mm of exposed travel per
   hooping with rows at 20°. Looking at where it was: all on the cut edge.
   They were the 0.26 mm turns between rows, not travel. Fixed with the 1 mm
   floor, and the control test pins it (CLAUDE.md 4a).

## Lessons for an auto-digitizer

* Where a fill's rows end on a hoop seam, don't let the row ends line up.
  Stagger the cut along the seam (about 3 mm wide, 2 mm bands, irregular),
  joining the bands along the rows so no row is cut in two.
* Where the rows run along the seam, cut straight. A stagger there cuts
  every row near the seam into short pieces and adds travel (+50% in one
  hooping here). It gains nothing, because no row ends there.
* Overlap fill pieces 2 mm, not 1. The overlap is the rehooping budget:
  with 1 mm, a 1.5 mm miss opened a gap on every row; with 2 mm, none did.
  Satins and runs can stay at 1 mm (they don't pull in at a cut end the way
  rows do).
* Before "fixing" travel, measure whether it is on top. A stitch-plan
  render draws underpath at full weight; the engine already sews tatami
  travel under the rows, and a seam change must keep it there.

## Follow-ups (not done)

* Satins crossing a seam are still cut straight (engine `cut_satin`, one
  rung). A ring border's cut ends sit on the seam line in both hoopings.
  Staggering satin ends needs a different tool (end-style or a slanted cut
  rung).
* Non-tatami fills (contour, meander, circular, guided) are cut straight.
  They have no straight rows to stagger by; a sew-out would tell whether
  they need it.
* Sew-out on Ruky's machine: deliberately offset the second hooping by
  ~1.5 mm and compare old against staggered. This is the only real proof of
  "less visible".

## For the gate thread to fold in

* `skills/cli-anything-inkstitch/SKILL.md` and `SPEC.md`, `multihoop split`
  flags: `--fill-seam-overlap-mm` (2), `--seam-stagger-mm` (3, 0 = straight),
  `--stagger-band-mm` (2), plus the `fill_seams` payload field. This thread
  was limited to the multihoop modules and tests, so those docs are not
  edited here.
