# A-1: what the artwork score means

`artwork check` scores the stitches against the original artwork from 1 to 10;
8 passes. This is how the scale was set, and how to check it again.

Six designs with known artwork: the five reference designs
(tests/fixtures/reference; `make_art.py` draws the picture each one was meant to
be) and `river_logo`, a picture traced by the CLI. small_lettering and river_logo
were run through `artwork fix` first, because the check found real faults in them:
an uncut 40 mm move, a lost "i" dot and a "w" sewn as a line.

`calibrate.py` plants a fault in the planned thread and scores it. "Should" was
set by us before scoring, not by an experienced digitizer: *pass* for what every
good design has, *fail* for what one would send back, *either* where people differ.

| planted | should | cap_logo | river_logo | round_patch | small_lettering | tight_curves | wide_shape |
|---|---|---|---|---|---|---|---|
| as made | pass | 10.0 | 10.0 | 10.0 | 9.9 | 10.0 | 10.0 |
| needle wobble of 0.1 mm | pass | 10.0 | 9.7 | 10.0 | 9.8 | 10.0 | 10.0 |
| all of it 0.3 mm off the page | pass | 10.0 | 10.0 | 10.0 | 9.6 | 10.0 | 10.0 |
| a slightly lighter thread | pass | 10.0 | 10.0 | 10.0 | 9.9 | 10.0 | 10.0 |
| a loose thread across it | fail | 5.0 | 4.3 | 5.5 | 1.8 | 3.2 | 3.4 |
| one colour wrong | fail | 3.0 | 1.0 | 4.0 | 1.0 | 4.0 | 4.0 |
| stretched 10% one way | fail | 1.0 | 1.0 | 1.0 | 2.9 | 1.0 | 1.0 |
| mirrored | fail | 4.1 | 1.0 | same picture | 1.0 | 2.9 | 1.0 |
| turned by 5 degrees | fail | 4.2 | 1.0 | same picture | 1.0 | 1.0 | 1.0 |
| a 3 mm band left unsewn | fail | 1.0 | 7.2 | 1.1 | 3.0 | 2.0 | 2.5 |
| a 1.2 mm band left unsewn | either | 7.5 | 10.0 | 8.8 | 7.4 | 7.7 | 9.6 |
| stretched 3% one way | either | 1.0 | 8.8 | 1.0 | 9.9 | 8.3 | 4.9 |
| one shape 1 mm out of place | either | 10.0 | 7.0 | 10.0 | 7.6 | 4.2 | 3.7 |
| a loose thread of 6 mm | either | 7.5 | 8.3 | 8.4 | 6.6 | 8.0 | 8.3 |
| a shape missing (median size) | fail |  | 4.7 |  | 3.8 | 3.0 | 2.8 |
| the smallest shape missing | fail |  | 6.6 |  | 3.8 | 3.0 | 2.8 |
| a shape 2 mm out of place | fail |  | 5.9 |  | 6.7 | 1.0 | 2.7 |

- Everything that should pass scored 9.6 or more, everything that should fail 7.2
  or less. 8 lies in that gap.
- A round patch turned or mirrored is the same picture, so there is no answer.
- The *either* rows show what 8 lets through: a 1.2 mm gap, a 6 mm thread end or a
  shape 1 mm out of place can pass on a big design. Look at the picture too.
- The faults that set the finer rules came from real output, not from this table:
  thread between close letters (`short_thread`), a bold letter sewn as a line
  (`thin`: 67% covered, against 90% or more for every good shape), and pull
  compensation doubled by the fit (`FIT_COMP_MM`).
- The SUMMIT cap logo (docs/evidence/P5-4), reviewed by Ruky, scores 9.3.

Not covered: photos, gradients, designs whose artwork is a photo of a product, and
artwork redrawn on purpose for sewing. They will score low without being wrong.

Again:

```
python docs/evidence/A-1/make_art.py tests/fixtures/reference/cap_logo.svg /tmp/cap_logo.art.svg
cli-anything-inkstitch document open --svg /tmp/cap_logo.svg --project /tmp/cap_logo.json   # a copy of the reference
python docs/evidence/A-1/calibrate.py /tmp/cap_logo.json=/tmp/cap_logo.art.svg
```
