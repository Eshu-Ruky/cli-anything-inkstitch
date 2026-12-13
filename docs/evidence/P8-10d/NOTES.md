# P8-10d — A short column sewn back over the previous one's end

For the coordinating thread to fold into docs/AGENT_LOG.md, docs/ROADMAP.md
and the auto-digitizer lessons (this thread leaves those files alone).
Branch `claude/project-thread-tjn1cv`, from main 9121d07 (after PR #64). PR: #66.

## Ground truth

P8-10c's corpus, rebuilt with `../P8-10c/make_corpus.sh` (19 designs labelled
stitch by stitch, each also sewn with every satin's underlay off, in
/tmp/p810c). The DSTs match their truth files (99.6-100 % of needle drops
labelled). Label counts reproduce P8-10c's `labels_after.txt` except the
three Excalibur files, which now count more hooks and foreign rows (P8-10c
recorded 0 for two of them, which looks like a labelling miss then); the
before/after below are both from this rebuild. The re-sew measure reproduces
P8-10c's after exactly (95.4 m, 0.99, 47 mm²).

## Signal: a turn stitch inside a satin

The engine sews a satin so that each row shares its end point with the next:
`do_satin` adds a, the split points to b, b, then the split points back to
the next a (`lib/elements/satin_column.py do_satin`); the zigzag underlay
walks its points the same way. A separate short stitch between two rows (what
`segment()` accepts as a tatami turn) therefore never occurs inside one
engine column.

Where a short column is sewn back over the previous one's end (Barstitch A
feet, X and R ends), the file goes: column A's last rows, the next column's
underlay and ties (short strokes, some joined by turns), column B's rows
running back toward A. The rows on both sides reverse against each other,
so `segment()` read them as one zigzag.

Measured over every joint between consecutive rows of every imported satin
(`gapstat.py`, 19 designs × with/without underlay): of 227 joints through a
turn stitch, 134 were between two source columns, 91 at a column end with
unlabelled rows (ties, underlay, connectors), and 2 inside one column
(tight_curves, a cusp). The P8-10c turn-back sum fired at almost every
column start (295 of 416); this one fires only at turns, which a column
start does not have.

## Second cause: the satin halves join (P8-10a)

With the turn split in, 24 of the remaining merges in the labelled files
(and 19 in the underlay-off copies) were made by `_merge_satin_halves`.
Against the labels (`halves.py`, `halves_labelled.txt`) it accepted 45
pairs; **43 were two different columns** (serifs either side of a stem,
a stroke the font split at a junction, a short column sewn back to the
previous one) and only 2 were real halves (tight_curves, with and without
underlay). The join then draws one satin across the gap between them.

Checked for an engine signal that tells real halves from two columns, and
found none:

- ties: the engine adds them only at a jump (`stitch_plan.py
  stitch_groups_to_stitch_plan`), so two columns closer than collapse_len
  are stitched through like one column's halves; a tie-like revisit (a
  needle point repeated within 6 short stitches) was found between 1 of the
  43 pairs, so ties do not separate them;
- shared cut point: both real halves end at the split point
  (`_split_top_layer`), but two font columns meet at a shared rung too
  (min end-point distance 0.0-0.22 mm for the 43, 0.1 for the real pair);
- the run between: the next column's underlay either way
  (`_sort_stitch_groups`), its length ≈ the second piece's length in both.

Ruky chose to turn the join off (decision card, 2026-12-13):
`MERGE_SATIN_HALVES = False` in `machine_import.py`. The code stays, and
the P8-10a tests switch it on to pin what it does.

## What changed (`embroidery/machine_import.py`)

- **`_split_at_turns`** (in `segment`, before `_split_column_breaks`): a
  satin-like zigzag (turns under half the joints, as the travel split) is cut
  at every row joined to the one before through a separate turn stitch.
  Tatami rows are left alone.
- **`MERGE_SATIN_HALVES = False`**: `recognize_block` no longer joins satin
  halves.

## Measurements

Labels (`diag_all2.py`; 19 labelled designs, the gt set):

| | before (P8-10c) | turn split | + halves off |
|---|---|---|---|
| imported satins (source 544) | 472 | 496 | 521 |
| satins holding two source columns | 72 | 49 | 26 |
| rows inside a satin from another element | 1106 | 859 | 205 |
| end rows from another element | 282 | 277 | 277 |
| first row not a top stitch | 144 | 146 | 146 |

Underlay-off copies: satins 408 → 455, merged 115 → 84.

Barstitch ALEXANDER: **31 → 35 satins (source 35)**; Christopher 24 → 31
(source 31).

Re-sew, 21 files (`regv.py` wraps `../P8-10c/regress.py`; excess + missing
at 0.35 mm, thread ratio, holes):

| | before | turn split | + halves off |
|---|---|---|---|
| Σ excess + missing | 95.4 m | 95.0 m | 93.7 m |
| Σ \|thread ratio − 1\| | 0.99 | 0.92 | 0.86 |
| Σ holes | 47 mm² | 46 | 46 |

Per file, excess + missing before → after: Barstitch ALEXANDER 840 → 775 mm
(thread 1.013 → 1.009), Christopher 928 → 696 (1.040 → 1.018), McKenzie
1138 → 973, QUICK BROWN 1119 → 940, VELVETY 913 → 760, Jo Ann 605 → 548;
DejaVu ALEXANDER 852 → 640, QUICK BROWN 780 → 589; Excalibur 1849 → 1829,
1770 → 1581, 1610 → 1390. Unchanged: BO, cap_logo, round_patch, wide_shape,
summit, Bo cap (−15).

Moved the wrong way:

- **tight_curves: 1 → 2 satins, 2513 → 2539 mm (+1 %)**, thread 0.991 →
  0.987. The two real halves are no longer joined; that is the cost of the
  halves join being off.
- **small_lettering: 181 → 197 mm**, thread 0.983 → 0.990 (closer), same
  31 satins. The turn split dropped 1-2 end rows of three columns; the
  labels say those rows were foreign (hooks 5 → 1, foreign 1 → 0). The
  0.35 mm needle-drop match is phase-sensitive (P8-10c's lesson), so this is
  noted rather than tuned to.

Figures, whole designs (grey = the file, blue = imported rails, red = each
satin's first rung; before = turn split off and halves on, the P8-10c
import): `barstitch_rails.png` (ALEXANDER feet and X/R ends now their own
columns; Christopher h, t, p junctions no longer bridged),
`dejavu_alexander_rails.png`. Christopher's count of short first rungs went
7 → 10: the columns that were merged now show their own first rung, and some
of those start with a hook (the "hooks without underlay" item below).

## Tests (`tests/test_machine_import.py`)

- Rule, no binary (`TestTurnSplitRule`): a column sewn back over the
  previous one's last 2 mm with a turn stitch between comes back as its own
  satin; control with the rule off merges them; one column is not cut; tatami
  rows (a turn every row) stay a fill.
- Engine differential (`TestP810dEngine`): ALEXANDER with the turn split vs
  without, 35 vs 31 satins and excess + missing lower by > 40 mm (775 vs
  840); Christopher with the halves join off vs on, 3 more satins and lower
  by > 100 mm (696 vs 879).
- Adjusted: P8-10c's travel-split differential now holds the turn split off
  (on ALEXANDER both rules cut at the same places, so the travel rule alone
  moved nothing); P8-10a's tight_curves halves test switches the join on;
  its dent test, now on the two-satin import, measured 1358 → 1272 mm
  (was 1425 → 1256 joined), limit 0.95x (was 0.93x).

## Open

- 26 merged satins remain in the labelled set, mostly DejaVu serif pairs of
  4 + 4 rows with no turn between, and one Excalibur pair.
- Hooks without underlay (a hand-drawn run ending inside the column, then
  the top), junction-patch rows at a column end, the contour underlay's
  nearest-point cut: carried from P8-10c.
- Real satin halves (an Ink/Stitch file whose column was entered or left in
  the middle) now import as two satins. A signal for them would need the
  jump records, which the engine's import drops
  (`lib/svg/rendering.py color_block_to_point_lists` leaves jumps out of the
  path).

## ROADMAP line

- [x] **P8-10d** Import still merges a short column sewn straight on from
  the previous one, back over its end. *Needs: P8-10c* — done 2026-12-13
  (PR #66). The engine's satin rows always share end points
  (`do_satin`), so a separate turn stitch inside a satin-like zigzag is a
  column boundary (225 of 227 such joints on the labelled corpus): cut
  there. The P8-10a halves join was wrong 43 of 45 times against the labels
  (it bridged two different columns); off by Ruky's decision. Labelled
  designs: satins 472 → 521 (source 544), merged 72 → 26, foreign rows
  1106 → 205; ALEXANDER 31 → 35 (source 35). 21 files: excess + missing
  95.4 → 93.7 m, thread ratio error 0.99 → 0.86. Costs: tight_curves 2
  satins (+1 %). docs/evidence/P8-10d

## AGENT_LOG entry

2026-12-13 — P8-10d (PR #66). Found the signal P8-10c lacked: an engine
satin never has a separate turn stitch between rows, and every sewn-back
column join had one. Split there. Checking the remaining merges against the
labels showed the P8-10a halves join was wrong 43 of 45 times; Ruky turned
it off. ALEXANDER now imports as 35 satins, the source count.

## Lessons for the auto-digitizer

- Look for a stitch the engine never makes, not a shape that is merely
  unusual. Column starts turn back too (the P8-10c failure). No engine
  satin has a separate turn stitch between rows, so finding one is a
  boundary every time.
- Check an old rule against labels when the labels arrive. The halves join
  passed its own one-file test (tight_curves) and was wrong 43 of 45 times
  on a labelled corpus built later for something else.
- When nothing in the file tells two cases apart, say so and let the owner
  choose. Ties, shared cut points and the run between all fail to separate
  real halves from two columns. The choice was made on the 43:2 count.
