# P8-10e — Machine-import leftovers after P8-10d

For the coordinating thread to fold into docs/AGENT_LOG.md, docs/ROADMAP.md
and the auto-digitizer lessons (this thread leaves those files alone).
Branch `claude/project-thread-8u9hlc`, from main de062ae (after PR #67).
PR: pending.

## Ground truth

P8-10c's corpus, rebuilt with `../P8-10c/make_corpus.sh` (19 designs labelled
stitch by stitch, plus underlay-off copies, in /tmp/p810c; 7.5 min). The
P8-10d after-state reproduces exactly: 521 satins of 544, 26 merged, 205
foreign rows, 277 end rows from another element (`labels_before.txt`), and
the old re-sew measure 93.7 m / 0.858 / 46 mm².

## First: the re-sew measure was misaligned

`../P8-10c/regress.py` (and `tests/test_machine_import.py _unmatched_mm`)
place the re-sew on the file by the corner of the stitches' bounding box.
Dropping one foreign end row on wide_shape moved that corner by one DST step
(0.1 mm); the whole re-sew shifted with it and a dense run sitting on the
0.35 mm threshold read **1.4 m worse**, though nothing near it had changed
(`where`: all of the change was in the wide_fill run, x 20-50 mm, far from
the satin touched). Searching the 3 × 3 one-step shifts around the corner
match: off 2321 mm at (+0.1, 0), on 2275 mm at (+0.1, −0.1); at the corner
match itself 2349 vs 3766.

`regress.py` here takes the best of those nine shifts (same shift for excess
and missing; `REGRESS_BBOX=1` gives the old alignment). Controls: a file
against itself and against itself moved one step give the same value; a
different design is > 5 m off. The floor (a file against itself is not 0,
e.g. wide_shape 1851 mm each way) is the first stitch after each jump, which
the measure counts because a jump's end is not a needle drop; it cancels in
every before/after.

**The old numbers were mostly misalignment**: P8-10d's after-state is 36.3 m
under the new measure, not 93.7 m. cap_logo was 16 288 mm and is 447;
round_patch 39 373 → 461; summit 11 058 → 9645. Every P8-10b-d number quoted
as "excess + missing" carries this offset; differences between runs on the
same file mostly survive it (the corner moves only when an end stitch does),
which is why it went unseen. Thread ratio, holes and outline p95 do not
depend on the alignment.

## What changed (`embroidery/machine_import.py`)

1. **`_split_at_corners`** (`SPLIT_CORNERS`, `CORNER_DOT = -0.35`): engine
   satin rows reverse against each other (`do_satin` sews a, b, next a); an
   open zigzag underlay turns the same large angle every row. One row at
   about a right angle between two reversals is the step into another
   column sewn on from its corner (DejaVu's L stem → foot, E/Z arms), which
   `segment()` took in as an open-zigzag row. Labelled corpus, every
   non-reversing joint inside imported satins (`corner_stat.py`, rule off):
   isolated ones 16 between two source columns, 3 at a column end, 1 inside
   one column (0.11); boundary joints −0.31..0.30, all other non-reversing
   joints −0.39 and below.
2. **`_trim_extra_pieces`** (`TRIM_PIECES`), for satins with no fitted
   underlay: the engine cuts a row into pieces only when longer than
   `max_stitch_length_mm` (`_get_split_points_default` →
   `split_segment_even_dist`) and the way back reuses that count
   (`split_segment_even_n`). A first row sewn as 2+ stitches, beside a
   neighbour and a row two on that are one stitch each, and no longer than
   the row two on, is a running line that reversed into the column. Drops
   32 first rows on the corpus: 29 from another element, 3 start lock
   stitches (labelled the column's own; the engine re-adds ties), no rung
   (`pieces_stat.py`). Last rows are left alone: a split last rung is real
   (wide_shape, 3 pieces).
3. **`_fit_past_connector`** (`FIT_PAST_HOOK`): `fit_satin_underlay` fits the
   run against the host's rails, and while the connector (underlay end →
   top start, `connect_and_add`) is still the first row, rail A starts at
   the underlay's inset and the contour no longer lies along it: the fit
   failed, so P8-10c's connector drop never ran. Example McKenzie's closed
   `e`: fit with the hook None, without it contour (inset 0.70). Now, when
   the plain fit fails and the first row starts at the run's last point, the
   fit is tried against the rows after it, and kept only if that row is
   then dropped as the connector. McKenzie: satins with their contour
   underlay 19 → 25 of 26.

## Measurements

Labels (`../P8-10d/diag_all2.py`; `labels_before/after*.txt`):

| | before (P8-10d) | after |
|---|---|---|
| imported satins (source 544) | 521 | 525 |
| end rows from another element | 277 | 252 |
| first rows from another element | 146 | 123 |
| rows inside a satin from another element | 205 | 151 |
| satins holding two source columns | 26 | 26 |
| underlay-off copies: satins | 455 | 470 |
| underlay-off: merged | 84 | 72 |
| underlay-off: foreign rows | 1488 | 1063 |

Barstitch first-row hooks: McKenzie 7 → 0, ALEXANDER 5 → 0, Jo Ann 5 → 2,
Christopher 10 → 4. DejaVu first-row hooks went up (15 → 29 over the three
files): the corner split makes new column ends, and some of those start
with the corner's own row.

Re-sew, 21 files, best-shift measure (`regress_before.json`,
`regress_after.json`, each rule off alone in `regress_after_no*.json`):

| | before | after | corner off | pieces off | fit-past-hook off |
|---|---|---|---|---|---|
| Σ excess + missing | 36.33 m | 36.00 m | 36.13 | 36.14 | 36.06 |
| Σ \|thread ratio − 1\| | 0.858 | 0.795 | 0.809 | 0.808 | 0.811 |
| Σ holes | 46 mm² | 35 | 38 | 35 | 38 |

Per file, excess + missing before → after: McKenzie 959 → 895 (thread
1.043 → 1.033), Christopher 660 → 635, Jo Ann 548 → 523 (holes 5 → 0),
FOX JUMPS 823 → 807, DejaVu ALEXANDER 577 → 545 (59 → 62 satins, holes
6 → 4), Velvety 559 → 544, Excalibur Velvety 1390 → 1364, wide_shape
5345 → 5220 (thread 1.009 → 1.001), summit 9645 → 9614.

Moved the wrong way: Barstitch QUICK BROWN 940 → 962 (fit-past-hook; thread
1.024 → 1.020, closer), VELVETY WHIZ 760 → 765, DejaVu QUICK BROWN
589 → 592 (the corner split costs 21 mm there: 571 with it off, thread
0.988 → 0.994, closer), round_patch 461 → 467 (pieces). All under 25 mm;
the thread ratio is closer to 1 or unchanged on every one of them.

Figures, whole designs (grey = the file, blue = imported rails, red = each
satin's first rung; before = the three rules off): `dejavu_alexander_rails.png`
(the L's stem and foot no longer share rails cutting across the corner),
`mckenzie_jo_ann_rails.png` (short first rungs McKenzie 9 → 2, Jo Ann 6 → 3:
the hooks in M, c, e, z, A, n gone).

## Tests (`tests/test_machine_import.py`)

- Rules, no binary: `TestCornerSplitRule` (L built the way the file sews it
  comes back as two satins; control rule-off one; an open zigzag is cut the
  same with the rule on and off); `TestHookRules` (a first row in two
  stitches is dropped, control keeps it; the retry leaves a plain fit alone).
- Engine differentials (`TestP810eEngine`, best-shift measure with its own
  controls): DejaVu ALEXANDER corner split on/off, +3 satins and lower by
  > 20 mm (545 vs 583); McKenzie fit-past-hook on/off, ≥ 5 more satins with
  contour underlay (25 vs 19), fewer short first rungs, lower (895 vs 906);
  Christopher pieces trim on/off, fewer short first rungs, lower by > 10 mm
  (635 vs 658). `dejavu_ALEXANDER.dst` is committed here (font batch output
  of the engine's own DejaVu font) for the corner test.

## Not fixed (measured)

- **DejaVu serif pairs, 4 + 4 rows** (`path9688…` + `path34266…`/`path24392…`):
  the serif's second piece starts on the first's last rung and walks back.
  Advance-direction flips (`advance_flip_stat.py`) fire 88 times between two
  columns and 65 times inside one (column starts and ends), so not a
  signal; both pieces are under MIN_ROWS anyway, so a split would turn
  them into running pieces.
- **51 first-row hooks after an unfitted underlay run**: short columns
  (2-3 mm) whose underlay is 3-4 points, too few for either fit. Without a
  fit the connector cannot be told from a first rung: the distance from the
  first row's start to the second row's end separates nothing
  (`hook_shape_stat.py`: at 0.4 × width, 77 true first rungs vs 60 hooks).
- **Junction-patch rows at a column end** (Barstitch running zigzags,
  half-width rows): not separated by the end-row length rule; no new signal
  found.
- **Contour underlay cut at a nearest point** (Bo's B bowls): the engine's
  `do_contour_underlay` with an end point sews it in four pieces; the fit
  expects one change of side. Only files made with nearest-point on; our own
  imports write it off for end-to-end columns (P8-10b). Unchanged.
- **Real satin halves** still need the jump records the engine's import
  drops (P8-10d).

## ROADMAP line

- [x] **P8-10e** Import leftovers after P8-10d. *Needs: P8-10d* — done
  2026-12-13 (PR #…). The re-sew check aligned by bounding-box corner and one
  0.1 mm step there read as 1.4 m; now best of the nine one-step shifts, and
  the P8-10d state measures 36.3 m, not 93.7. Three rules, each cited to the
  engine: a near-square row between two reversing runs is a corner between
  two columns (16 of 17 such joints on the labels); a first row sewn in
  more stitches than the engine would split it is a running line, not a
  rung (29 of 32 foreign, 3 ties); the underlay fit is retried past the
  connector hook that made it fail (McKenzie contour satins 19 → 25 of 26).
  Labelled designs: foreign rows 205 → 151, first-row hooks 146 → 123,
  satins 521 → 525; 21 files: 36.3 → 36.0 m, thread ratio error 0.86 →
  0.80, holes 46 → 35. Not fixed: DejaVu 4 + 4 serif pairs, hooks on
  2-3 mm columns, junction rows, nearest-point contour. docs/evidence/P8-10e

## AGENT_LOG entry

2026-12-13 — P8-10e (PR #…). Found the re-sew measure was aligning by
bounding-box corner: one dropped stitch moved it 0.1 mm and a whole design
read 1.4 m worse; most of the old 93.7 m total was this. With a best-shift
alignment, added a corner split, a split-count test for first rows, and an
underlay fit that looks past the hook that was breaking it. Small, steady
gains on every measure; the remaining leftovers have no signal in the file.

## Lessons for the auto-digitizer

- Check the measure before believing a regression. A 1.4 m loss from
  dropping one stitch was the measure moving its origin by 0.1 mm. A
  measure that aligns by an extreme point moves with any change at the
  extreme.
- A rule can fail to fire because an earlier defect hides its input: the
  connector drop needed a fitted underlay, and the connector itself broke
  the fit. Retry the fit without the suspect, and keep the result only if
  the suspect is then removed by the original rule.
- The engine's split counts are a fingerprint: rows are cut only by length,
  and the way back reuses the count. A row cut into more pieces than a
  longer row beside it came from somewhere else.
