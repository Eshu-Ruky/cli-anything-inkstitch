# P8-7 Fishbone satin

Agent-log entry and auto-digitizer lessons for the Phase 8 gate thread to
fold into `docs/AGENT_LOG.md`, `docs/ROADMAP.md` and
`skills/embroidery-digitization/SKILL.md` §16. Shipped with P8-6 in PR
_pending_.

## What shipped

`fishbone apply` (group `fishbone` in `commands/motif.py`; geometry in
`embroidery/fishbone.py`). Turns satin columns into fishbone satins written
as manual stitch paths (same engine contract as P8-6: `stroke_method=
manual_stitch` + `force_lock_stitches`, readers in `lib/elements/stroke.py`).

* **Why not the engine.** SatinColumn's methods are satin_column, e_stitch,
  s_stitch and zigzag (`lib/elements/satin_column.py _satin_methods`). The
  community request (inkstitch#2946, a herringbone border) was closed pointing
  at satin-guided ripples, which scale the pattern by one factor in x and y
  with the column width, so the stitch spacing grows where the leaf is wide.
* **Geometry.** Stitch k leaves the edge on alternating sides at s_k = k ×
  spacing along the centre and ends `overlap` past the centre, further along
  by delta. The move back out to the other edge is put exactly on the next
  stitch (hidden under it); collinearity fixes `tan(angle) = spacing / (2 ×
  overlap)` whatever the width, so the user gives `--angle` (default 40) or
  `--overlap-mm`. Each side gets parallel stitches every 2 × spacing, laid
  twice from edge to centre, crossing in a braid down the middle.
* **Ends.** Within two tilts of a square end the tilt ramps down to square
  across (no fan into the end; the triangle by the centre at the start is
  covered). Pointed ends (under a quarter of the widest width) need no ramp.
* **Rails.** Paired the engine's way: rails and rungs chosen like
  `SatinColumn.rail_indices`; sections cut where rungs cross the rails; a
  two-rail satin's node pairs used as rungs (`_synthesize_rungs`); a reversed
  rail turned round by the engine's ten-point test (`_get_rails_to_reverse`).
* **Underlay.** Edge walk 0.4 mm inside each rail, out along one and back
  along the other, then the fishbone (`--no-underlay` to skip).
* `warning` when a stitch is over 7 mm (Wilcom's split length, as
  `tools wide-satins`).

## Evidence

* `satin_vs_fishbone.png`: the same 12 mm leaf through the engine as a satin
  column (12 mm stitches) and after `fishbone apply` (8.1 mm at 40°, and the
  command warns at that width).
* `leaf_zoom.png`, `curved_band.png`: the demo's 14 mm leaf (pointed ends)
  and 7 mm curved band (square ends, ramped). The short ticks at the edges are
  the needle drops 0.4 mm outside the underlay line.
* `whole_demo.png`: the whole P8-6/P8-7 demo design through the engine.

Tests (`tests/test_motif.py`): the hidden return lies on the next stitch
(to 1e-6) and the overlap follows the angle; long stitches cross the centre
and returns never do; a reversed rail gives the same stitches; rails and
rungs pair at the rung's crossings. Engine-backed: the fishbone's node steps
are what the engine sews, the satin's plan is not; the engine's longest
fishbone stitch equals the reported one and is under 0.85 of the satin's.

## Lessons for an auto-digitizer

* A fishbone halves the stitch length of a satin on the same shape: consider
  it for leaves too wide for a satin (8–14 mm) before splitting the satin.
* Make the return stitch lie on the next stitch; then the angle is not free:
  tan(angle) = spacing / (2 × overlap).
* Square ends need the tilt ramped down, or every stitch near the end fans
  into one point; pointed ends do not.
* At 40° a 12 mm leaf already sews 8 mm stitches; wider leaves want a smaller
  angle or two columns.
