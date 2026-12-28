---
name: "3d-puff"
description: >-
  How to digitize 3D puff (foam) embroidery with cli-anything-inkstitch: which shapes can puff, column width limits, the puff satin settings, end caps, the stop to lay the foam, sequencing, and what to check on the sew-out. Use whenever a design (usually cap lettering or a logo) should be raised with puff foam, or the user asks for 3D, puff, foam, raised or padded embroidery or lettering. Every number is a starting point with its source; confirm on a sew-out.
---

# 3D puff embroidery

Puff is dense satin stitching over a layer of foam: the needle cuts the foam
along both edges of every column, the thread wraps over it, and the foam left
outside the stitching is torn away. Ink/Stitch has no puff mode, so everything
here is this CLI's own rules written onto ordinary satin params. Read
`embroidery-digitization` for general parameter wisdom and `cap-digitizing`
when the puff goes on a cap (the usual case).

## The workflow

```bash
P=--project=/abs/p.json
# 1. flat parts first, as for any design (fills, outlines, small text),
#    INCLUDING their order: tools sequence --cap, then tools optimize-trims
# 2. check the puff columns' widths and see the plan
cli-anything-inkstitch tools puff $P --ids P,U,F1,F2 --dry-run
# 3. apply
cli-anything-inkstitch tools puff $P --ids P,U,F1,F2
# 4. check it: is the foam cut all round, covered, and free of loose thread?
cli-anything-inkstitch tools puff-check $P
# 5. export, then look at the whole plan
cli-anything-inkstitch export file $P --format dst --out /abs/logo.dst
cli-anything-inkstitch preview stitch-sim --dst /abs/logo.dst --out /abs/sim.png
```

**Sequence before you puff.** `tools puff` moves the puff columns to the end
and puts a stop on the last flat element. `tools sequence` keeps to its side of
that stop but can put end caps on top of their columns, and any other
re-ordering can put a flat part over the foam:
`tools puff-check` reports it, and running `tools puff` again repairs it (a
re-run rebuilds caps, settings, order and stop, and changes nothing else).

`tools puff` does steps the digitizer would otherwise do by hand:

| What | Value | Source |
|------|-------|--------|
| Stitch type | satin columns; a filled shape is skipped unless `--fills` (below) | Hatch: satin has no stitches inside to flatten the foam |
| Column width | 3-7 mm ideal; under 3 or over 7 warned; under 2 or over 20 refused; thin tips of slanted ends don't count | Wilcom: 3 mm minimum, 2 mm over-compresses, 10-12 mm max; Hatch: about 7 mm |
| Spacing | 0.18 mm (Ink/Stitch peak to peak) | Wilcom 0.18, Hatch 0.16, both 0.45 x their default; Ink/Stitch's default is 0.4 |
| Underlay | none, except one centre run at 4 mm stitches (the tack-down) | Hatch: underlay pushes the foam down; one centre run holds it |
| Pull compensation | 0 | Wilcom: no pull compensation |
| Split | off | Hatch: auto split off; a split would perforate the foam mid-column |
| Stitch shortening | only on tight curves (distance 2/3 of the spacing) | Wilcom: use with caution; the engine's 0.25 mm default insets every other stitch of a straight 0.18 mm column (measured) |
| End caps | a small satin on each open end, stitches along the column, built square to the column's own centre line: full column width from the cap start (1.5 mm inside the end) to the end, feathered only past the end, out to 0.5 mm; never tapered inward | Wilcom: 0.5 mm past the end. Hatch feathers inward; Ruky's review of the first version (curved U legs pinched) overrides that: full width up to the end, feather only outside, same rule on curved stems |
| Cap spacing and order | 0.28 mm, no feather, sewn before its column so the column's end covers the cap's inner part | Ruky's 2nd review: a standard tight cap (0.25-0.30 mm) tucked under the column tears cleanest; 0.18 mm and a feather over-perforated the end. On a slanted end the spacing drops (never under 0.16 mm) so the holes along the edge stay 0.28 mm apart |
| Covered tails | an end that runs on far across another puff column is cut back to 0.8 mm inside it; an end that sticks out of its join by 1 mm or more gets a cap on that part | two layers flatten the foam, and the hidden end cuts it in the middle of the other column (a B's bowl ran 17 mm on) |
| Junctions | a bar that runs into a stem is extended 0.8 mm into it and sews before it | Ruky's 2nd review: foam compression and pull open a gap at T-junctions; the stem covers the overlap |
| Over 10 mm | split, cuts moved 40 % every row | Wilcom: about 10-12 mm max; Ruky's 2nd review: split so the machine doesn't snag, never one straight cut through the foam |
| Rungs | rebuilt every 1 mm square to the centre line (`--keep-rungs` keeps the drawn ones) | Ruky's review: the stitch angle must turn smoothly through an arch's crown, no left/right split |
| Order | puff columns sew last | Melco: the puffed part must be the last section to sew |
| Stop | `stop_after` on the last flat element | Hatch/emblibrary: stop and place the foam before the satins |

The cap depth (1.5 mm into the column) has no published number: it is a
starting point. Change it with `--cap-depth-mm`.

## Shapes that puff

* **Satin columns 3-7 mm wide.** Narrower columns crush the foam; wider ones
  sew long, loose stitches that snag and let the foam bulge. 7-10 mm is
  warned, not split; over 10 mm the column is split with cuts that move
  every row, so no straight line of holes cuts the foam in half.
* **Density** 0.18 mm by default; Ruky's sew-out advice is 0.18-0.22 mm
  depending on the thread weight (`--spacing-mm`).
* **Open ends need caps.** Without one the foam pokes out of the column end.
  An end that runs into another puff column (a T's stem under its bar) needs
  none, and neither does a closed ring (an O) or a pointed end (under
  0.8 mm wide).
* **Avoid sharp corners and small counters.** Foam trapped in a small closed
  area (the eye of an e) does not tear out cleanly; open the letter or sew
  that part flat.
* **Puff lettering:** pick a bold block font whose strokes are 3-7 mm at the
  chosen size (Wilcom: the stroke width decides, not the letter height), set
  it with `tools text-to-satin`, then `tools raise-lettering --style puff`.
  Strokes that run into each other get no cap at the join.

## Solid filled shapes: `--fills`

A sun, a badge or a heart is wider than any satin. `tools puff --fills` turns
each filled shape in `--ids` into three kinds of part, in this order: a **fill**
(0.2 mm rows, 5 mm stitches, no underlay), **rays** (parts too thin or pointed
for a border, such as a sun's rays, as satin columns) and a 3 mm satin
**border** along every edge, which is what cuts the foam.

```bash
cli-anything-inkstitch tools puff $P --ids sun --fills --dry-run   # then without
cli-anything-inkstitch tools puff-check $P
```

**The sources disagree, so it is never done unasked.** Wilcom allows it with a
satin edge to cut the foam ("Q&A from 3D Puff Embroidery Webinar"); Marina
Belova sewed one, denser and without underlay, and it stood nearly as high as
satin (forum.embroideres.com, "Tatami fill on 3D Puff"); Hatch says satin only,
because holes inside a shape push the foam down. Expect the middle to sit a
little lower than the border. The fill's numbers are starting points: sew a test.

It refuses, and says why: a shape that is satin width everywhere (make it a
satin column), one with an outline of its own (remove the outline), and one
with a neck too thin for two borders. A border turning a sharp corner is
reported as `sharp_corner` and the foot of each ray as `stacked`: both are
warnings to look at on the sew-out.

## Raised satin without foam

`tools raise-lettering --style padded` (default) gives lettering height
without foam: every column sews over padding satins, each narrower than the
one above (Wilcom "Raised satin": 3-4 layers, 0.3 mm top spacing, 7 mm or
narrower, no underlay). Padding stops short of a column it runs onto, so an
F's junctions don't stack thread. Use it where foam is impractical (small
text, knits) or for a softer, rounded look; check `tools density-map`.

## Foam and machine

* 3 mm (or 4 mm) dense embroidery foam, colour matched to the thread. Craft
  foam is too soft; never thicker than 4 mm, never two layers (Wilcom).
* 75/11 sharp needle, polyester thread, slower speed (about 650-750 spm),
  slightly looser top tension (Wilcom, Hatch).
* Hold the foam with a light spray adhesive or tape at its corners.
* After sewing, tear the foam away from the edges; a heat gun shrinks the
  little bits left at the ends.

## `tools puff-check`

Run it after `tools puff`, after any later change, and on plain satin columns
before puffing (`--ids`, shape checks only). It changes nothing. Each finding
says what is wrong, where (`at`, page mm from the top left) and how to repair
it; `fix.auto` is true when the given command can simply be run. `ok` is false
on any `error`.

| Check | Limit | Source |
|---|---|---|
| `too_narrow`, `narrow`, `wide`, `wide_split`, `too_wide` | 2, 3, 7, 10, 20 mm, held for 1 mm of the column | as above |
| `sharp_corner` | 75 degrees within one column width | geometry: the inner radius is under a quarter of the width |
| `narrow_gap` | 1.27 mm between puffed parts | Printful |
| `small_counter` | a closed hole under 2 mm across | starting point |
| `stacked` | columns overlapping by more than 1.2 mm | joins overlap 0.8 mm |
| `left_flat` | a flat satin piece touching a raised one of the same letter | |
| `open_end` | an end with no cap and no join | Hatch, Melco |
| `spacing_too_open`, `spacing_too_tight` | 0.22 mm (error over 0.30), 0.16 mm | Ruky's advice; Hatch |
| `underlay_on`, `no_tack_down`, `pull_compensation_on`, `split_on` | the puff settings were changed | as above |
| `foam_stop_missing`, `flat_over_foam`, `flat_after_puff`, `stop_inside_puff`, `cap_over_column` | order | Melco |
| `foam_not_cut` | an edge stretch with needle holes over 0.35 mm apart | measured on the stitches |
| `foam_shows` | over 0.5 mm² without thread | measured |
| `foam_perforated` | over 0.8 holes per mm² in the middle of a column | measured |
| `holes_crowded` | over 28 holes within 0.4 mm | calibrated on three alphabets |
| `travel_sewn_over_foam`, `travel_loose_over_foam` | over 1 mm of thread on loose foam | measured |

It can't feel the foam: a clean report means the file follows the rules, not
that the sew-out is good.

**Pick the font for puff.** In three bold alphabets at 25 mm, the sans serifs
(DejaVu Sans Bold, Lato Black) puffed cleanly in most letters; a bold serif
(DejaVu Serif Bold) often doesn't: its serifs and hairlines are about 2 mm, too
thin to stand up. If a letter fails, change to a bold sans serif or set it
larger; don't loosen the check.

## What to check

1. `tools puff-check`, and the `tools puff` findings: every `warning`/`error` names the column and why.
   Then confirm the order in the SVG (or `element list`): every flat element
   before the one with `stop_after`, every puff column and cap after it.
2. The whole stitch plan, not a crop: each puff column dense from rail to
   rail, a straight edge, caps on the ends you expect and none where columns
   join.
3. The machine file pauses before the puff: in DST a stop is written as a
   colour change, so the count goes up by one.
4. **Sew-out** on the real fabric and foam: the edge of every column must cut
   the foam cleanly and no foam may show at the ends. If foam shows, raise the
   cap depth or lower the spacing towards 0.16 mm; if the thread breaks or the
   fabric puckers, widen the spacing towards 0.2 mm.

## Lessons

* A stop is not a colour change: a puff column in the same thread as the
  flat part still needs the stop, or the machine sews straight over bare
  fabric where the foam should be.
* Dense satins trigger the engine's stitch shortening on straight edges.
  Check the rail penetrations, not just the count.
