# P7-8 Multi-hoop splitting with alignment marks

Agent-log entry and auto-digitizer lessons for the main thread to fold into
`docs/AGENT_LOG.md`, `docs/ROADMAP.md` and `skills/embroidery-digitization/SKILL.md` §16
(parallel Phase 7 threads leave those shared files alone).

## What shipped

`multihoop split` (new group, `commands/multihoop.py`; logic in
`embroidery/multihoop.py`). For a design larger than the sewing field it plans
the hoopings, cuts what no hooping can hold, and writes `hoop_<n>.svg` (plus a
machine file per `--format`) and `hoops.json`. The project is not changed.

* Frames: fewest hoopings covering the design with at least `--overlap-mm`
  (20) between neighbours, spread evenly, sewn row by row.
* Seams: one per overlap, where it crosses the fewest objects. Objects that fit
  one hooping whole are never cut. The rest are cut on the seam, each side on
  a line shifted `--seam-overlap-mm`/2 (0.5 mm) into the other hooping, so
  the pieces overlap 1 mm and a small rehooping error leaves no gap. Fills and
  runs: `svg/knife.py`. Satins: the engine's `cut_satin` via
  `_knife_satins`; a ring the seam crosses twice is handed over as one
  segment per crossing (`cut_satin` skips a line that meets a rail twice).
* Origin: one global `origin` command per hooping at the frame centre
  (`lib/output.py get_origin`), so every file's 0,0 is the hoop centre and
  `move_mm` is the fabric move between hoopings.
* Alignment marks: two 6 mm crosses per overlap, traced in one pass, own
  thread colour. Earlier hooping sews them last, later hooping first (the
  colour change stops the machine to check them). Placed on bare fabric when
  the overlap has any; otherwise flagged `clear_of_stitching: false` with a
  warning.
* Check: each exported file is decoded and must lie inside the field around
  the origin (`fits_field`).

## Evidence

The reference `cap_logo` resized to 170 mm (fill circle, satin ring, satin
lettering), split two ways. Left: the original exported as one file. Right:
every hooping's machine file placed back by its frame centre, one colour per
hooping, frames drawn, marks circled. `render_reassembled.py` draws them
from `hoops.json`.

* `two_hoopings_130x180.png`: 2 hoopings, move 44.08 mm. Seam at x 104.1 mm
  passes between A and P (cuts only the fill and the ring). Marks clear of
  the stitching, above and below the circle. 23 915 + 22 747 stitches
  against 44 806 in one file (the 1 mm seam overlap, the marks and the cut
  ends' ties account for the rest). `c2_hoops.json`.
* `four_hoopings_100x100.png`: 2 × 2, moves 74.08 mm. Every file inside its
  field. The 30 mm overlaps of a full circle have no bare fabric, so all 8
  marks sit on stitching and the command warns. The lettering is 32 mm tall
  and the overlap 30 mm, so the horizontal seam has to cut letters.
  `c4_hoops.json`.

Tests (`tests/test_multihoop.py`, 15): layout, seam choice, cuts and their
1 mm overlap, transformed groups, termination on a 2 × 2 grid, origin,
mark order, commands following their element; engine-backed: the marks that
hooping 1 sews last land within DST resolution of where hooping 2 sews them
first after the `move_mm` shift, and without the origin command (control)
they miss by more than 5 mm; a satin ring crossed twice is cut by the engine
and its halves meet across the seam.

## Bugs found on the way (all fixed before the PR)

1. Pieces cut on a seam reach 0.5 mm past it (the seam overlap), so they
   still "crossed" it and were cut again forever (2 × 2 split hung). A
   crossing now means reaching past the seam band.
2. `artifact/gate.py flatten_path` takes an SVG arc to its endpoint only, so
   a circle drawn with two `A` commands measured as a flat line. Paths are
   normalised to M/L/C/Z (`transform_d`) before flattening.
3. Satin pieces from `cut_satin` are refit as beziers, which overshoot the
   rail by about 0.2 mm, so a piece that touches the frame edge "did not
   fit". Fits allow 0.5 mm (`FIT_TOL_MM`); the decoded-file check uses the
   same tolerance.
4. A design exactly as wide as the field asked for two near-identical
   hoopings (flattening noise). Within 1e-6 it fits.

## Lessons for an auto-digitizer

* Split only what must be split: an object that fits one hooping whole
  should sew whole, even across the seam line. Put the seam where it
  crosses the fewest objects; between letters, not through them.
* Overlap cut pieces across the seam (1 mm here) rather than butting them:
  rehooping is never exact, and a gap shows bare fabric while an overlap
  only thickens the seam.
* Alignment marks need bare fabric inside the overlap. A design that fills
  its overlaps (a solid circle split 2 × 2) leaves none: prefer a layout
  with fewer, longer hoopings (2 × 130x180 instead of 2 × 2 × 100x100), or a
  wider overlap, before accepting marks on the stitching.
* Every hooping's file needs its origin at the hoop centre; the engine's
  default origin (the plan's bbox centre) differs per hooping and the
  pieces would not line up. Proven by the control test.

## Follow-ups (not done)

* When no clear spot exists, the fallback marks go to the overlap ends on the
  seam line; a smarter fallback would pick the spots with the least
  stitching, or place them outside the design but inside both frames.
* Satin pieces of a closed ring keep the ring's start/end as a piece
  boundary, so a ring can come back as three pieces (two on one side).
  They sew correctly; joining them would save one tie-off.
* The layout is a regular grid; a staggered layout could keep tall
  lettering out of a horizontal seam.
* Sew-out on a real machine (needs Ruky's machine), like P3-7.
