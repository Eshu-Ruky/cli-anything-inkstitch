# P8-10c — Import edge cases left by P8-10b

For the coordinating thread to fold into docs/AGENT_LOG.md, docs/ROADMAP.md
and the auto-digitizer lessons (this thread leaves those files alone).
Branch `claude/project-thread-lhces2`, from main c5b405c (after PR #62). PR: #63.

## Ground truth, wider than ALEXANDER

P8-10b checked against one file. Here every rule was measured on 19 designs
whose every stitch is labelled by the element that sewed it, plus the two
other reference files:

- 14 font-batch files regenerated from shipped fonts, byte-identical to the
  committed ones where those exist (004-ALEXANDER.dst): Barstitch Bold (8
  names, contour underlay, hand junction runs), DejaVu Serif (3, many short
  columns sewn on from each other), Excalibur KOR (3, zigzag underlay);
- the 5 reference designs (tests/fixtures/reference) sewn from their sources;
- the same 19 sources sewn again with every satin's underlay off (a control
  population with no underlay connector at all);
- summit.dst and 001-Bo_on_navy_cap.pes (no source; re-sew measure only).

`make_corpus.sh` rebuilds all of it in /tmp/p810c; `truth.py` (P8-10b's,
now colouring fills and satins whose colour is inherited) sews each source
one colour per element and labels file stitches by position; `diag.py`
labels every row of every imported satin.

## The three items, as found

1. **Hook rung.** In 263 of 432 imported satins the first row was not a top
   stitch. It is the engine's connector: `satin_column.py to_stitch_groups`
   sews the underlay, then `connect_and_add -> add_running_stitches` runs
   from the underlay's last point to the top's first. Contour underlay ends
   on the second side at the column's start (`do_contour_underlay`), center
   walk on the centre line (`do_center_walk`), so the connector runs back
   across the column against the first rung and `segment()` took it for a
   row. One rail then started at the underlay's inset (Barstitch: 0.7 mm in),
   and the engine also took that rail as its first, so the re-sewn top began
   at the wrong side and the contour underlay ran its sides in the wrong
   order.
2. **A line leaving along the rows.** `_trim_ends` accepted an end row up to
   1.6x + 0.3 mm the row two on. Over the kept column ends, true end rows
   reach 1.29x (776 of them); of 672 end rows that came from another element,
   99 were longer than the row two on, up to 1.79x, and all passed.
3. **Columns merged.** 83 imported satins held two source columns. The main
   cause was not a column sewn straight on but a **travel stitch that happened
   to reverse** and joined two places' zigzags into one (long blue lines across
   the baseline in `dejavu_quick_brown_rails.png`, before).

## What changed (`embroidery/machine_import.py`)

- **`_drop_underlay_connector`**: when a run before a satin is fitted as its
  engine underlay (P8-10b), the satin's first row starts at that run's last
  point, and that point is off both rails of the rows after it (> 0.15 mm,
  the fit's own on-rail tolerance), the row is the connector and goes.
- **`_split_column_breaks`** (in `segment`, before `_trim_ends`): the engine
  plots a satin's needle points walking both rails forward
  (`plot_points_on_rails`; `do_satin` sews a0 b0 a1 b1), so each stitch moves
  one side by about the spacing. Two stitches in a row that each move their
  side by more than 3x the spacing of the rows around them are a travel
  stitch: cut there and drop it. Inside a column, measured over 19094 labelled
  row pairs: 1.25x at the 99th percentile, 2.92x at most. The spacing is
  local because a zigzag underlay runs on into the top with no break at
  several times the top's spacing (a first version with the median spacing
  cut wide_shape's underlay into single rows; `test_wide_shape_...` caught
  it). Tatami rows are left alone.
- **`END_ROW_MAX_RATIO` 1.35, slack 0.1 mm** (was 1.6x + 0.3 mm): stops 29 of
  the 99 long foreign end rows and no true end row.

### Tried and dropped

- **Split where the column turns back** (advance summed over 5 rows changing
  sign): it separated ALEXANDER's 4 short columns sewn back over the previous
  one (31 → 35 satins, the source count), but against the labels it was wrong
  295 of 416 times: most column starts turn back over their first ~5 rows.
  My first check had excluded windows touching unlabelled rows, which is
  exactly where column starts are. So **item 3's "short column sewn straight
  on" is not fixed**: ALEXANDER is still 31 satins of 35.
- **Removing rungs that share a rail point** (a guard after the turn-back split
  wrote a satin the engine refused): 171 column ends have such a pair and sew
  fine; removing them cost small_lettering 30-90 mm both ways (two variants). Gone with the
  split that needed it.

## Measurements

Labels (`labels_before.txt` → `labels_after.txt`, 19 labelled designs):

| | before | after |
|---|---|---|
| imported satins (source 544) | 432 | 472 |
| first row not a top stitch | 263 | 84 |
| end rows from another element | 385 | 186 |
| rows inside a satin from another element | 1128 | 708 |
| satins holding two source columns | 83 | 60 |

Re-sew (`regress_table.txt`; excess + missing as P8-10b, 0.35 mm needle-drop
match both ways; thread ratio; holes):

| | before | after | after, connector kept | after, no travel split | after, old end rule |
|---|---|---|---|---|---|
| Σ excess + missing (21 files) | 97.3 m | 95.4 m | 96.1 m | 96.6 m | 95.5 m |
| Σ \|thread ratio − 1\| | 1.29 | 0.99 | 1.17 | 1.09 | 1.03 |
| Σ holes | 72 mm² | 47 | 41 | 62 | 49 |

Each rule carries its own weight except the end-row limit, which moves the
sums little (it is the roadmap's named item; the labels show what it stops).

Per file, thread ratio before → after: BO 1.044 → 1.023, Jo Ann 1.061 →
1.022, McKenzie 1.087 → 1.052, ALEXANDER 1.036 → 1.013, Christopher 1.071 →
1.040, QUICK BROWN 1.085 → 1.053, FOX JUMPS 1.050 → 1.016, VELVETY 1.067 →
1.022; DejaVu Q.B. excess + missing 1202 → 780 mm, Velvety 922 → 629.
Unchanged within noise: cap_logo, round_patch, tight_curves, wide_shape,
summit, Bo cap, the Excalibur files.

**One file moved the wrong way on one measure, ALEXANDER: excess + missing
801 → 840 mm** (thread 1.036 → 1.013, holes 10 → 4). The connector rule is
what moves it (763 without it). Looking at the stitches: with the rule the
re-sewn contour underlay runs its sides in the file's order (without it, the
wrong order), but its running stitches land 0.3-0.5 mm off the file's along
the rail and so count as missing at a 0.35 mm match. On McKenzie the same rule
is 1239 → 1138, and over the 21 files 96.1 → 95.4 m. A phase-sensitive
measure, noted rather than tuned to.

Figures (whole designs; grey = the file, blue = imported rails, red = each
satin's first rung): `mckenzie_alexander_rails.png` (short first rungs 20 → 8
and 26 → 8), `dejavu_quick_brown_rails.png` (44 → 54 satins, the travel
"rungs" across the baseline gone; short first rungs 37 → 10).

## Tests (`tests/test_machine_import.py`, 8 new)

- Rule, no binary: the connector after a contour underlay is not a rung
  (first rung on both rails); control with the rule off keeps the hook at the
  underlay's end; a column with no underlay keeps its first rung. Two columns
  joined by a travel stitch come back as two (one with the rule off); zigzag
  underlay running into the top is not travel. A line leaving across the rows
  at 1.47x the width is not the last rung (it is with the old 1.6x + 0.3).
- Engine (differential, both-ways measure): McKenzie with the connector rule
  vs without — short first rungs 8 vs 20, and excess + missing lower by > 50
  mm (measured 1138 vs 1239); ALEXANDER with the travel split vs without —
  lower by > 40 mm (840 vs 917).
- The P8-10a/b tests all still pass.

## Open

- A short column sewn straight on from the previous one, back over its end
  (Barstitch A feet, X and R ends): still merged (ALEXANDER 31 of 35). Needs
  a signal that tells it from a column's own start; the turn-back sum is not
  one.
- Hooks without underlay (a hand-drawn run ending inside the column, then the
  top): the connector rule needs a fitted underlay to know the row is not a
  rung; 84 first rows remain, mostly these.
- Junction-patch rows at a column's end (Barstitch's running zigzags, rows
  half the width) still join it: `_row_like` allows shorter rows down to a
  quarter for tapers.
- Contour underlay split at a nearest-point cut, `holes_mm2` on ALEXANDER
  (now 4): carried from P8-10b.

## ROADMAP line

- [x] **P8-10c** Import edge cases left by P8-10b. *Needs: P8-10b* — done
  2026-12-13 (PR #63). Checked on 19 designs labelled stitch by stitch
  (regenerated Barstitch/DejaVu/Excalibur batches + the reference designs,
  each also sewn without underlay). The hook was the engine's underlay-to-top
  connector read as the first rung (263 of 432 satins): dropped when the run
  before is a fitted underlay. A travel stitch that reversed joined two
  places into one satin: cut where two stitches each move their side by > 3x
  the local spacing. End rows now ≤ 1.35x the row two on (was 1.6x + 0.3).
  21 files: thread ratio error 1.29 → 0.99, excess + missing 97.3 → 95.4 m,
  holes 72 → 47 mm²; first-row hooks 263 → 84, merged satins 83 → 60. Not
  fixed: a short column sewn back over the previous one's end (ALEXANDER
  still 31 of 35; the turn-back split tried for it was wrong 295 of 416
  times). docs/evidence/P8-10c

## AGENT_LOG entry

2026-12-13 — P8-10c (PR #63). Built a 19-design labelled corpus from shipped
fonts and the reference sources (plus underlay-off copies) and labelled every
row of every imported satin. Found the hook is `connect_and_add`'s
underlay-to-top connector and most merges are reversing travel stitches;
fixed both with engine-cited rules and tightened the end-row limit from the
measured distribution. A turn-back split looked clean on a filtered sample
and was wrong 295 of 416 times on the full one; dropped.

## Lessons for the auto-digitizer

- Every stitch between two engine stitch groups is a connector the engine
  will make again (`connect_and_add`). When reading a file back, take it out
  of the object it touches; leaving it in makes it part of the geometry (a
  rail that starts at the underlay's inset) and flips which rail the engine
  starts from.
- A sample filtered to "clean" rows can hide where a rule fails. The
  turn-back split never fired inside a clean labelled column, because the
  filter dropped column starts, which is where it fired 295 times.
- Judge a step by the rows around it, not the object's median: zigzag
  underlay and the top it runs into share one zigzag at very different
  spacings.
- A 0.35 mm needle-drop match is phase-sensitive for running stitch: the
  right underlay side order can score worse than the wrong one. Read it with
  the thread ratio and holes, and look at the stitches before believing a
  single file's move.
