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

* **Staggered fill seams.** Every seam a tatami fill crosses is cut on a
  staggered line (`staggered_seam`), up to 1.5 mm either side of the seam
  (`--seam-stagger-mm 3`, 0 = straight). Band offsets come from a
  golden-ratio sequence, so neighbouring bands always differ and no
  pattern repeats.
  * Where the rows cross the seam (30° or more), the bands are 2 mm long
    (`--stagger-band-mm`), joined by steps that run along the rows. Each
    row still meets the seam once, and the row ends spread over 3 mm.
  * Where the rows run along the seam (under 30°), a step along the rows
    can't leave the band. Steps go straight across instead, and the bands
    are 10 mm long (`--parallel-band-mm`, 0 = straight). Each step cuts
    the rows near it into a tab the engine has to travel into, so long
    bands keep the tabs few.
* **Wider fill overlap.** Fill pieces overlap 2 mm across the seam
  (`--fill-seam-overlap-mm`). Satins and runs keep `--seam-overlap-mm`
  (1 mm). Tatami rows pull in at their ends, so 1 mm is mostly used up
  before the fabric moves at all.
* The payload gains `fill_seams`: per fill cut, the axis, the seam
  position, the angle the rows cross it at, whether it was staggered, the
  band length, and the overlap.
* Engine facts are read, not guessed: the row direction is
  `(cos a, -sin a)` for `inkstitch:angle` a
  (`lib/elements/fill_stitch.py FillStitch.angle`,
  `lib/stitches/fill.py intersect_region_with_grating`), and is taken in
  document space (`lib/svg/path.py apply_transforms`: the element's own
  transform moves the shape, not the rows). Only the default fill method
  staggers (`schema/probe.py fill_method_aliases`, mined).
* History: the first cut of this thread left seams the rows run along
  straight (variant `vertical_only`). Ruky's review of it: "the horizontal
  split between the top and bottom hoops is still a flat line". Long bands
  stepped across fixed that for +0.6% stitches.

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
engine CSV per hooping) → `summary.json`. Rows run horizontally, so they
cross the vertical seam and run along the horizontal one. Vertical seam:
rows y 20 to 80 mm. Horizontal seam: hoopings 1 and 3, x 20 to 80 mm.

| variant | vertical seam: row-end range | horizontal seam: edge range | overlap | gap if the next hooping lands 1.5 / 2.0 mm off (vertical / horizontal seam) | stitches (4 hoopings) | fill travel | jumps + trims | travel on top |
|---|---|---|---|---|---|---|---|---|
| old (P7-8: straight, 1 mm) | 0 | 0 | 1 mm | 100% / 100% both | 37 352 | 730 mm | 24 | 0 |
| straight, 2 mm | 0 | 0 | 2 mm | 0% / 0% both | 37 744 | 733 mm | 24 | 0 |
| vertical_only (first cut) | 2.9 mm | 0 | 2 mm | 0% / 0% both | 38 325 | 816 mm | 24 | 0 |
| **staggered (default)** | 2.9 mm | 2.3 mm | 2 mm | 0% / 0%, and 0% / 3% | 38 543 (+3.2%) | 925 mm | 24 | 0.6 mm* |

\* At the corner where the two seams cross, inside hooping 1's overlap
with hooping 4, which sews later over it.

* `seam_zoom.png` and `hseam_zoom.png` (`render_seam.py`, with `h` for the
  horizontal seam): each seam reassembled with the later hooping landing 0,
  +1.5 mm (away: gap) and -1.5 mm (towards: ridge) off. Green = earlier
  hooping only, orange = later hooping only, brown = both.
  * Old: a bare white line at +1.5 mm and one straight ridge at -1.5 mm.
  * Staggered: no gap, and the ridge breaks into offset blocks on both
    seams (2 mm blocks on the vertical seam, 10 mm on the horizontal).
* `whole_staggered.png`: the whole patch reassembled. Both seams are
  staggered, and every file fits its field.
* **The red lines in the review's close-up** (`parallel_rows.png`, rows at
  20°). These are stitched travel, not jumps. Every variant has the same
  24 jumps and trims per design (marks and colour changes), and 0 mm of
  fill travel lies on top. The engine reaches each tab by underpath and
  sews the rows over it. Each tab still costs some buried travel. 10 mm
  bands make about a fifth as many tabs as the 2 mm bands drawn on the
  right, and sew 2% fewer stitches (38 928 against 39 710; a straight cut
  is 38 668). Buried fill travel is about the same either way (1 122 mm
  against 1 130 mm; 951 mm straight).
* Walking the fill along the staggered edge instead (`underpath` off, so
  travel follows the outline) was considered but not tried. That travel
  would run along the cut edge, which is covered only where the
  neighbouring hooping sews later. In hooping 4 nothing sews later, so it
  would lie on top there.

Tests (`tests/test_multihoop.py`, now 34): row angle as the engine reads it,
crossing angle, the staggered line (simple, bounded, steps along the rows,
bands differ), steps straight across for rows along the seam, a staggered
cut (pieces union to the band and overlap 2 mm along all of it), long bands
on a seam the rows run along (and straight when asked), satins/runs keep
1 mm, stagger off, a 2 × 2 grid terminates with the wider reach, and the
measurement controls. Two engine-backed differentials:
* The band split with the stagger off and on: row ends span under 0.3 mm
  against over 2 mm. The median overlap is 2 mm in both, every row
  overlaps, and no travel lies on top.
* A column with rows along its seam, straight against staggered: the edge
  spans under 0.5 mm against over 2 mm. Every column overlaps, no travel
  lies on top, and the jump and trim counts are equal.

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
  Stagger the cut along the seam: about 3 mm wide, 2 mm bands, irregular
  offsets. Join the bands along the rows, so no row is cut in two.
* Where the rows run along the seam, stagger it too, but in long bands
  (10 mm) with steps straight across. A straight seam there is a straight
  ridge or gap line as soon as the hooping shifts across it. Short bands
  cut the rows into many tabs, each reached by travel. The travel is
  buried, but it adds stitches and bulk.
* Overlap fill pieces 2 mm, not 1. The overlap is the rehooping budget:
  with 1 mm, a 1.5 mm miss opened a gap on every row; with 2 mm, none did.
  Satins and runs can stay at 1 mm (they don't pull in at a cut end the way
  rows do).
* Before "fixing" travel, measure whether it is on top. A stitch-plan
  render draws underpath at full weight. The engine already sews tatami
  travel under the rows, and a seam change must keep it there. Count jumps
  and trims separately: a red line in a travel plot is not a jump.

## Follow-ups (not done)

* Satins crossing a seam are still cut straight (engine `cut_satin`, one
  rung). A ring border's cut ends sit on the seam line in both hoopings.
  Staggering satin ends needs a different tool (end-style or a slanted cut
  rung).
* Non-tatami fills (contour, meander, circular, guided) are cut straight.
  They have no straight rows to stagger by; a sew-out would tell whether
  they need it.
* The 4-way corner where both seams cross (Ruky's review). Fill thread is
  stacked four deep over 3 mm² with every hooping on target, and over
  9 mm² (about 3 × 3 mm) when hoopings 2 to 4 land 1.5 mm off towards
  hooping 1 in x and y. Three deep covers 6 and 13 mm². Measured on
  engine CSVs, 0.4 mm thread, 20 × 20 mm window. Feel it on the test
  sew. If it is stiff or deflects the needle, cut the corner so only two
  pieces overlap there (shrink the later pieces' overlap inside the
  crossing square).
* Sew-out on Ruky's machine: deliberately offset the second hooping by
  ~1.5 mm and compare old against staggered. This is the only real proof of
  "less visible".

## For the gate thread to fold in

* `skills/cli-anything-inkstitch/SKILL.md` and `SPEC.md`, `multihoop split`
  flags: `--fill-seam-overlap-mm` (2), `--seam-stagger-mm` (3, 0 = straight),
  `--stagger-band-mm` (2), `--parallel-band-mm` (10, 0 = straight), plus
  the `fill_seams` payload field (with `stagger_band_mm`). This thread
  was limited to the multihoop modules and tests, so those docs are not
  edited here.
