# P8-10b — Underlay recognition in machine-file import

For the coordinating thread to fold into docs/AGENT_LOG.md, docs/ROADMAP.md
and the auto-digitizer lessons (this thread leaves those files alone).
Branch `claude/project-thread-fdan4f`, from main 2325218. PR: (number when opened).

## Ground truth first

004-ALEXANDER.dst is `font batch` output (P6-1) of Barstitch Bold, a font
shipped with Ink/Stitch (`fonts/src/barstitch_bold`). Re-running the batch
gives a byte-identical DST and the source SVG, so for once the import can be
checked against the real elements. `truth.py` sews that source with one
colour per element (one colour block each), once as is and once with the
satins' underlay off, which labels every stitch of the file. The source is:

- 35 satin columns, **every one with contour underlay** (default inset 0.4,
  stitch 3 mm, pull compensation 0.3) and `start_at_nearest_point` /
  `end_at_nearest_point` **False**;
- 40 hand-drawn running elements between them: travel runs inside the
  columns and small **zigzag-shaped running paths at the junctions**
  (Barstitch's own junction patches, rows ~2 mm, 0.4-1.1 mm apart).

Thread in the file: satin top 4475 mm, contour underlay 601, running
elements 817.

What the P8-10a import did with it (47 satins): the 10 junction zigzags came
back as satin columns (twisted: rails through a hook), three of them merged
as "halves" into real columns (the source has no halves: nearest-point is
off), 21 satins got no underlay and 6 got contour + center walk (the hand
runs inside them read as center walk), and every column was re-sewn with the
engine's nearest-point defaults, so the engine cut each one near its
neighbours and stitched a travel run inside it. Per element, re-sew top
thread ran 5-25 % over the file. **The excess was mostly not underlay**:
it was the junction patches as satins plus the nearest-point travel.

## What changed (`embroidery/machine_import.py`)

- **`fit_satin_underlay(host, pts)`**: a running piece before a satin is
  that satin's underlay only when it has the engine's shape
  (`lib/elements/satin_column.py _do_underlay_stitch_groups`):
  - contour (`do_contour_underlay`): the points stay on one rail, then
    switch once to the other; each side at a steady inset (spread ≤ 0.3 mm
    or 20 % of the width: the rails here run through needle points, with
    pull compensation and short-stitch insets in them) and running most of
    the column;
  - center walk (`do_center_walk`): within 0.3 mm / 20 % of the centre line,
    end to end; passes counted → `center_walk_underlay_repeats`.

  It tries each suffix, so a hand run that leads into the underlay is cut
  off and kept. The inset is **measured** from the import's rails and
  written as `contour_underlay_inset_mm` (ALEXANDER reads 0.6-0.7 = the
  source's 0.4 plus its pull compensation, because the rails are the needle
  points); `contour_underlay_stitch_length_mm` is the longest stitch less one
  DST step, rounded up to 0.1 mm.
- **A piece that does not fit stays a running element** (`keep`, note
  "underlay run"), in its place in the sewing order. The engine would never
  sew it, so dropping it loses thread and absorbing it set the wrong flag.
- **`_covered_satins`** (before the halves merge): a satin-like zigzag whose
  stitches all lie under later tops of the block is kept as running stitch
  through its needle points. Nothing of it shows, so it cannot be a top. It
  runs before `_merge_satin_halves`, so a patch next to a column is no longer
  merged into it as a half.
- **Whole columns get `start_at_nearest_point` / `end_at_nearest_point`
  False** (`satin_column.py` params, default True, `to_stitch_groups` /
  `_split_top_layer`). Merged halves keep the defaults (P8-10a: the engine
  splits them again).
- `_split_underlay_tails` now runs before every satin, not only merged halves.
  P8-10a narrowed it because the cut tail was absorbed with the wrong flag
  (ALEXANDER 1.129 → 1.144); with the fit, a tail that is not an engine
  underlay stays a running element, so the cut is safe.
- Merged halves keep the P8-10a classification (their underlay is sewn
  split at the cut, a shape the fit does not model).

## Measurements

`regress.py` imports each reference file, re-sews it with the engine, and
prints the check plus thread off the file **both ways**: excess (re-sew thread
with no file needle drop within 0.35 mm) and missing (file thread with no
re-sew needle drop within 0.35 mm). Full output: `regress.txt`.

**The one-way measure from P8-10a ("unmatched" = excess) is biased and must
not be quoted alone.** It counts only thread the re-sew adds, so an underlay
left out reads as better, and so does one moved onto the rails, next to the
top's needle drops. On ALEXANDER: inset as measured 435 mm, inset 0.1 → 274,
contour off entirely → 269. Both ways: 801 (measured), 905 (0.1),
912 (0.4). Controls for the measure itself are P8-10a's (self 0, 1 mm shift
~all thread).

| file | satins | thread ratio | outline p95 | holes mm² | excess + missing mm |
|---|---|---|---|---|---|
| 004-ALEXANDER.dst | 47 → 31 | 1.118 → 1.036 | 0.33 → 0.14 | 8 → 10 | 893+548 → 435+366 |
| small_lettering.dst | 30 → 30 | 1.096 → 0.999 | 0.14 → 0.14 | 4 → 5 | 265+112 → 112+116 |
| 001-Bo_on_navy_cap.pes | 18 → 18 | 1.096 → 1.067 | 0.30 | 2 → 1 | 3438+3114 → 3199+3057 |
| summit.dst | 14 → 14 | 1.066 → 1.041 | 0.32 | 2 → 2 | 6034+5570 → 5623+5397 |
| cap_logo.dst | 9 → 9 | 1.016 → 1.005 | 0.22 | 1 → 0 | 8268+8123 → 8189+8149 |
| round_patch.dst | 1 → 1 | 1.014 → 1.006 | 0.28 | 0 → 0 | ~same (fill rephase) |
| wide_shape.dst | 4 → 4 | 1.009 → 1.008 | 0.22 | 0 → 0 | 2409+2938 → 2370+3020 |
| tight_curves.dst | 1 → 1 | 0.991 → 0.991 | 0.30 | 0 → 0 | unchanged |

Fill designs carry thousands of mm both ways because fills rephase their
rows; only the change means anything there. wide_shape's missing rose 82 mm
(its 5 running pieces stay as elements now); everything else moved toward
the file.

ALEXANDER, rebuilt per element against the truth: re-sew satin top 4598 mm
(file 4475), underlay 511 (601), running 890 (817). 31 satins of 35: the
four missing are short columns the file sews straight on from the previous
column (an A foot, X and R ends), which `segment()` reads as one zigzag.
Contour is recognized on 24 of the 31; no center walk (the source has none).

Evidence: `004-ALEXANDER_compare.png` (whole design: file, imported
elements, engine re-sew). `truth.py` + `breakdown.py` (per-element truth),
`regress.py`, `regress.txt`.

## Tests (`tests/test_machine_import.py`, 9 new)

- Rule (no binary), on a synthetic column: contour recognized with its inset;
  a hand run leading into the contour is cut off (k > 0); center walk counts
  2 passes; a diagonal run and a one-sided contour are not underlay; an
  unfitted run inside a column stays a running element; a covered zigzag
  sewn before its column is a running element, and the same zigzag sewn
  after it stays a satin.
- Engine (ALEXANDER): 30-35 satins, contour on ≥ 60 %, no center walk,
  thread ratio < 1.06, p95 ≤ 0.2, excess < 600 mm. Differentials: removing
  the nearest-point flags raises excess by > 100 mm (the engine reads them);
  setting the measured inset to 0.1 raises excess + missing by > 50 mm
  (measured 801 vs 905).

## Open (not done here)

- The two pre-existing items the ROADMAP line names are not fixed: an
  imported satin's first or last rung can be the stitch arriving from travel
  (a short hook in the rails), and a straight running line leaving a satin
  along its rows, with its ties, can read as satin rows (`_trim_ends`' 1.6×
  length tolerance). Neither moved any number above; suggest P8-10c.
- A short column sewn straight on from the previous one (no travel between)
  comes back merged into it (ALEXANDER: 4 of 35). Same P8-10c.
- Contour underlay split at a nearest-point cut (start/end_at_nearest True:
  `do_contour_underlay` with an end point sews four pieces) is not fitted;
  it stays a running element (Bo's B bowls). Faithful, not editable.
- `holes_mm2` on ALEXANDER rose 8 → 10 while every other measure improved;
  not traced.

## ROADMAP line

- [x] **P8-10b** Underlay recognition in `document import-machine`. *Needs:
  P8-10a* — done 2026-12-13 (PR #NN). A running piece before a satin becomes
  its contour or center-walk underlay only when it has the engine's shape,
  with the inset measured; anything else (a digitizer's hand run, a junction
  zigzag under later columns) stays a running element where the file sewed
  it. Columns the file sewed end to end get start/end_at_nearest_point
  False, so the engine stops cutting them and travelling inside. Checked
  against ALEXANDER's real source (Barstitch Bold): thread 1.118 → 1.036,
  outline p95 0.33 → 0.14 mm, satins 47 → 31 (source 35); small_lettering
  1.096 → 0.999. The hook rung and running-as-rows items move to P8-10c.
  docs/evidence/P8-10b

## AGENT_LOG entry

2026-12-13 — P8-10b (PR #NN). Rebuilt ALEXANDER's source from the shipped
font (byte-identical DST) and labelled every stitch by element. The excess
thread was the font's junction zigzags read as satin columns and the
engine's nearest-point cuts on columns the file sewed whole, more than
underlay. Added an engine-shape underlay fit, kept non-fitting runs and
covered zigzags as running elements, set nearest-point off on whole columns.
Found the one-way "unmatched" measure from P8-10a rewards missing underlay;
the regression now reports excess and missing.

## Lessons for the auto-digitizer

- When the design came from a source you can regenerate (a shipped font, our
  own batch output), rebuild it and label the file's stitches by element
  before guessing. One colour per element gives one colour block per
  element in the engine's output.
- A run sewn inside a column is that column's underlay only if it has the
  shape the engine sews: contour is one rail then the other at a steady
  inset, center walk is the centre line end to end. Hand-drawn runs and
  junction zigzags are the digitizer's own elements; keep them where they
  were.
- Measure the contour inset from the rails you write. When the rails are
  needle points, the inset includes the source's pull compensation
  (Barstitch: 0.4 + 0.3 → 0.7).
- A column sewn end to end must say so (`start/end_at_nearest_point`
  False), or the engine cuts it near its neighbours and stitches a travel
  run inside it.
- A distance-to-file measure that counts only added thread rewards leaving
  things out. Measure both ways: thread added and thread missing.
