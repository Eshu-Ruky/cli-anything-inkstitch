# P8-2 Appliqué conversion — notes

PR: (set when opened). Branch `claude/project-thread-37fi8u`.

## What was done

New command group `applique` (`commands/applique.py`, logic in
`embroidery/applique.py`):

* `applique convert --ids a,b` replaces filled shapes with appliqué: for every
  outline of every shape (holes included) a **placement line** (running
  stitch), a **tack-down** (zigzag stroke, or `--tackdown run`) and a **cover**
  satin centred on the outline. The last placement line and the last
  tack-down carry `stop_after`; earlier ones carry `trim_after`. `--sequence
  together` (default) costs two stops in all; `each` two per shape. The shapes
  stay in the document with `display:none` (not sewn), so `applique remove`
  and a re-run can find them again.
* `--cut-file` writes the fabric pieces as an mm-unit SVG for a cutting
  machine (`--mirror-cut` for fabric cut face down).
* `tools sequence` treats an appliqué group as a route (`sequence.is_route`):
  it never reorders placement / tack-down / cover inside it.

Engine readers (cited in the module docstring): `element.py stop_after /
trim_after`, `stitch_plan.py` adding the stop stitch, `output.py` writing
`STOP`; `nodes.py node_to_elements` (display:none is not sewn; stroke without
fill is a Stroke); `stroke.py stroke_method=zigzag_stitch / simple_satin /
zigzag_spacing`; `element.py stroke_width` (style width times the composed
transform incl. viewBox, so widths are written in the parent's user units);
`satin_column.py rail_indices / flattened_sections / ClosedPathWarning`
(closed rails written without `Z`).

Defaults were measured from the engine's own appliqué font
`fonts/emilio_20_applique` (scale 1.0): tack-down zigzag 1.48 mm wide
(median of 102 columns) at spacing 1.0, centred on the placement line; cover
3.39 mm (median of 539) at spacing 0.3, pull compensation 0.3, zigzag
underlay, also centred; placement run 2.5 mm. The font uses a colour change
in place of each stop; we use `stop_after` so all three steps can share one
thread.

## Evidence

`demo_source.svg` (heart, donut with a hole, star, plus a black bar left as
a normal fill), converted with `applique convert --ids heart,donut,star`,
exported to PES, plotted per stop / colour change with `plot_phases.py`:
`phases.png`. Part 1 = all placement lines, STOP, part 2 = all tack-downs,
STOP, then the covers (red, blue, green: colour changes) and the bar. DST
writes each stop as a colour change (DST has no stop code): decoded 5 colour
changes, 0 stops; PES keeps STOP, STOP. The engine's troubleshoot pass
reports 0 errors, 0 warnings.

`heart_cover_rungs.png`, `star_cover_rungs.png` (`plot_cover_rungs.py`):
the cover's rails (red), rungs (blue), seam (green) over the engine's
stitches (grey).

Tests: `tests/test_applique.py` (15). Differentials with the binary: stops
present with `stop_after` and absent in the control with it removed; the
placement line is on the outline (control for the plan/SVG alignment),
tack-down points 0.75 mm either side, cover points within 1.7 mm + pull comp
and on both sides of the edge, median cover stitch ~ the column width;
`--tackdown run` lies on the outline where the zigzag does not. The
`tools sequence` test fails without the `is_route` change.

## Lessons for a future auto-digitizer

1. **Look at the cover around corners, not the stitch count.** The first
   version passed every count and the engine check, and the whole-design plot
   showed two defects:
   * a heart's cleft grew a 6 mm spike into the fabric: the shrunk (inner)
     rail was offset with mitre joins, and a mitre at a sharp inward notch
     runs out to mitre_limit x half the width. Round joins fixed it.
   * on a star the stitches cut diagonally across tips and notches: rungs only
     every 3 mm, none at the corners, so the engine paired the rails in
     proportion between them. A rung on each corner's bisector (convex: from
     the shrunk rail's point to the grown rail's arc; concave: the reverse)
     fixed it, placed before the square rungs, which only fill in where they
     agree with the corners.
2. **Probe each rail on its own side.** Looking for the nearest crossing of a
   two-sided probe missed a rail's sharp point exactly on the bisector (the
   intersection comes back empty) and took a crossing on the far side of the
   shape. Rays toward each rail, with a 0.01 mm graze tolerance, fixed it.
3. **Start a ring satin where the column is plain width.** The middle of the
   longest edge was next to a star tip, where the shrunk rail had already
   turned; the rails' start fell on the tip and its rung was cut by the seam
   clearance. The seam is now the first edge midpoint where both rails lie
   half the width away along the normal.
4. **A cover as wide as a point fans from one rung.** A 3.4 mm cover on a star
   whose arms are ~3 mm wide near the tips is a fan there, by geometry. A
   digitizer would narrow the cover for small stars; `convert` takes
   `--cover-width-mm`, and refuses shapes too narrow anywhere for the width.
5. **One thread for what is hidden.** Placement and tack-down are under the
   cover, so they share one thread (the first cover's); covers of that
   thread sew first. Three shapes in three colours then cost two stops and
   two colour changes, not nine changes.

## Not done / open

* Sew-out on Ruky's machine (does the machine pause on the PES STOP? DST
  pauses as a colour change).
* Shapes that are not `<path>` (rect, circle) must be converted to paths
  first; the command says so.
* No E-stitch or double-run tack-down variants yet.
