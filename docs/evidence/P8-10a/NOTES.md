# P8-10a — Satin halves and short-stitch ticks in machine-file import

For the coordinating thread to fold into docs/AGENT_LOG.md, docs/ROADMAP.md
and the auto-digitizer lessons (this thread leaves those files alone).
Branch `claude/project-thread-tsc1jj`, from main 3cfd115. PR: (number when opened).

## What the engine does (read, then seen in the files)

- **Halves.** `lib/elements/satin_column.py to_stitch_groups` handles a
  column that its next element leaves in the middle (`end_at_nearest_point`,
  on by default, with `start_at_nearest_point`). `_split_top_layer` cuts the
  top layer at the end point and `_sort_stitch_groups` orders it: start →
  cut, travel to the far end, far end → cut. Read back from a machine file,
  that is two satins meeting at the cut, the second sewn back towards the
  first. tight_curves (one satin in its source) came back as two.
- **Ticks.** `inset_short_stitches_sawtooth` / `_get_offset_px` inset by
  `short_stitch_inset` (15 %) along its row any rail point nearer than
  `short_stitch_distance_mm` (0.25) to the last full point. That happens to
  every other point on the inside of a tight curve. Rails drawn through the
  needle points carried the insets as a sawtooth.

## What changed (`embroidery/machine_import.py`)

- `_merge_satin_halves` runs after `_merge_fills`. Two top satins, with no
  other top object between them, merge when all of these hold:
  - their cut ends meet within one column width;
  - the second half's far end is at least 1.5 widths from the cut;
  - the second runs back along the first (advance directions within 35° of
    opposite);
  - the spacing matches within 30 %;
  - the first has no trim or stop.

  The rows at the cut (a half row, the end-path stitch) are left out of the
  test and of the rails. A stub first half (cut next to its start) has to lie
  on the second half's line. The merged column takes the second half's place,
  so underlay sewn before either half still goes to it. The re-sew needs no
  start/end commands: with the engine's defaults it splits the column again
  from its neighbours.
- `_split_underlay_tails` runs only in front of a merged column. When the
  file runs the previous element's travel straight into the first half's
  underlay, it cuts that running piece where it enters the column, so the
  underlay goes to the column. Otherwise the merged column's own underlay
  sewed it a second time (s1 test column thread 1.065 → 1.015). Applied
  everywhere, it made ALEXANDER worse (1.129 → 1.144), so it stays narrow.
- `_drop_short_stitch_dents` runs in `satin_attrs` before `_keep_rungs`. It
  drops a rail point that sits inward of its neighbours' chord by 6-50 % of
  its row, when the neighbours do not, along its own row (row within ~37° of
  square to the chord), where the rail points crowd (neighbours ≤ 1 mm
  apart). Only runs of at least 3 on one rail count; a single dent is a
  corner. Pairs of dents side by side (where two halves join, or the parity
  flips) are dropped inside such a run. The engine adds its own insets back
  when it sews.

## Measurements

Every number below is the engine's re-sew of the import compared with the
file. The variants script is `variants.py`, the unmatched measure
`unmatched.py`, and the full table `regress.txt`.

"Unmatched" is the re-sew thread whose stitch ends lie more than 0.35 mm
from every needle drop of the file. Its controls: the file against itself
gives 0 mm; tight_curves shifted 1 mm gives 3239 mm (nearly all of it); a
0.3 mm shift stays under 100 mm.

| file | satins | thread ratio | holes mm² | outline p95 |
|---|---|---|---|---|
| tight_curves.dst | 2 → 1 | 1.040 → 0.991 | 2 → 0 | 0.30 → 0.30 |
| 004-ALEXANDER.dst | 50 → 47 | 1.129 → 1.118 | 8 → 8 | 0.30 → 0.33 |
| 001-Bo_on_navy_cap.pes | 18 → 18 | 1.103 → 1.096 | 2 → 2 | 0.30 |
| small_lettering.dst | 30 → 30 | 1.091 → 1.096 | 5 → 4 | 0.14 |
| summit.dst | 14 → 14 | 1.066 → 1.066 | 3 → 2 | 0.32 |
| cap_logo, round_patch, wide_shape | unchanged | unchanged | unchanged | unchanged |

On tight_curves, unmatched thread went 1445 → 1425 mm with the merge alone
and 1256 mm with the smooth rails too.

**ALEXANDER's 1.13 is not the halves.** P8-10 blamed them, but merging the
three pairs found moves it only 1.129 → 1.118. Of the re-sew thread, 893 mm
has no file needle drop within 0.35 mm (`alexander_unmatched_resew.png`).
Most of it is underlay runs along the stems and bar ends, where the import
gives a column contour underlay the file did not sew the same way, plus the
junction pieces of L, E and R. P8-10's "straight jump between halves" did
not show as any stitch over 4.5 mm in the halves cases measured here. The
merge's value is one editable column per source column, and the closed gap
at the cut (tight_curves holes 2 → 0).

Evidence:

- `tight_curves_rails_before_after.png`: the import's rails, before (two
  satins, sawtooth inner rails) and after (one satin, smooth rails).
- `alexander_unmatched_resew.png`.

## Tests (`tests/test_machine_import.py`, 9 new)

- Rule (no binary), on synthetic zigzags: halves merge into one column
  with ordered rungs from end to end. An L (the second column square to the
  first) and a column that carries on from the first (no travel back) stay
  two.
- Engine: the unmatched measure's controls.
- Engine: tight_curves comes back as one satin where the merge-disabled
  control gives two; it re-sews no worse (outline p95, holes).
- Engine: dent control. Drawn through the needle points, the rails have at
  least 20 sawtooth dents; after the fix, at most 2. The smooth rails re-sew
  closer to the file (unmatched under 93 % of the dented rails').

## Open (suggested P8-10b)

- Underlay recognition decides most of ALEXANDER's excess thread: contour
  vs centre walk, and underlay the file split across halves or junctions.
- Pre-existing, seen here: an imported satin's first or last rung can be the
  stitch arriving from travel (the far end of a second half keeps a short
  hook in its rails). Also, a straight running line that leaves a satin in
  the rows' direction, with its ties, can be read as satin rows.
  `_trim_ends`'s 1.6× length tolerance lets an end-path stitch through.

## ROADMAP line

- [x] **P8-10a** Merge satin halves split by `start_at_nearest_point`;
  smooth inner-rail short-stitch ticks. *Needs: P8-10* — done 2026-12-13
  (PR #NN). `document import-machine` joins the two halves the engine sews
  a column in when it leaves it in the middle (tight_curves 2 satins → 1,
  ALEXANDER 50 → 47). It also drops the engine's short-stitch insets from
  the rails, which re-sew closer to the file (tight_curves thread 1.04 →
  0.99, unmatched 1445 → 1256 mm). ALEXANDER's 1.13 turned out to be mostly
  underlay (893 mm of re-sew thread off the file; halves moved it only to
  1.118), which is P8-10b. docs/evidence/P8-10a

## Lessons for the auto-digitizer

- A satin that comes back as two halves meeting end to end, the second
  sewn back towards the first, is one column. The engine split it because
  its neighbour left it in the middle. Join it; the engine splits it again
  when it sews.
- Rails go through full-width needle points only. On a tight curve the
  engine insets every other inner point (15 % of the row) and adds the inset
  itself at sew time. Keeping the insets in the rails makes a sawtooth edge
  that sews the inset twice.
- Before you blame a re-sew's excess thread on one cause, map it. Mark the
  re-sew stitches that have no file needle drop near them and look at where
  they are. ALEXANDER's excess was underlay, not the halves the first guess
  named.
