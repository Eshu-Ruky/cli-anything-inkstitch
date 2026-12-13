# P8-5: texture effects

`tools carve` and `tools hand-stitch` (commands/texture.py, rules and engine
readers in embroidery/texture.py). Tests: tests/test_texture.py (13).

## Carving and emboss = the engine's pattern markers

Ink/Stitch already ships the carving stamp: a stroke marked with
`marker-start:url(#inkstitch-pattern-marker)` next to an element in the same
group adds a penetration at every stitch crossing (lib/patterns.py
_apply_stroke_patterns); a marked filled shape removes the split points
inside it (_apply_fill_patterns). Its own extension (selection_to_pattern)
is a GUI dialog, so the CLI writes the marker style and
`pattern_interval`/`pattern_offset` itself. A pattern applies to every
element of its `svg:g`, so the target is wrapped in a group of its own.

Measured (controls first):
* satin 4 x 30 mm, horizontal lines 1.5 mm apart: points on the lines in the
  middle band 0-9 without carving, 150+ with.
* 30 x 20 mm tatami, 10 mm emboss circle: 50+ points inside without it, under
  10 with it, longest stitch 16 mm (a row crossing the circle plus a stitch
  either side), hence the float warning.

## Hand stitch

Wilcom's hand stitch varies stitch length and angle. The engine varies
running stitch length natively (enable_random_stitch_length), but has no
angle jitter for runs, so `--angle` > 0 writes the points ourselves as a
manual stitch (force_lock_stitches, because manual stitches drop their
locks). Satins use the engine's random width and spacing; fills its random
stitch length. Measured: an even 4 mm run has step sd < 0.05 mm; hand-stitch
> 0.3, points 0.1-0.4 mm off the line.

## Evidence

`sheet.png` (from `build_demo.py`): plain fill vs carved + embossed; carved
satin; hand-stitch satin and run.

## Lessons for an auto-digitizer

* Look for an engine mechanism before building geometry: carving stamps are
  Ink/Stitch "patterns", and they are invisible to anything that reads only
  params (they're markers on sibling elements).
* Grouping is part of the contract: a pattern hits every element of its
  group, so isolate the target.
* An emboss area makes floats; bound them (here: warn past 7 mm).

## Open

Sew-out: carving spacing 3 mm, hand-stitch jitter 25 %, angle 6° are
starting points.
