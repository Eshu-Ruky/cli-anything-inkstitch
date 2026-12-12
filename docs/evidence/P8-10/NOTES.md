# P8-10 Import DST/PES back into editable elements

Agent-log entry, docs text and auto-digitizer lessons for the Phase 8 thread
to fold into `docs/AGENT_LOG.md`, `docs/ROADMAP.md`, `skills/*/SKILL.md`,
`SPEC.md` and the lessons file (this thread leaves those shared files alone).

PR: pending (number goes here once Ruky OKs the push).

## What shipped

`document import-machine --project P --file X.pes` (`commands/machine_import.py`,
registered on the `document` group from `cli.py`; logic in
`embroidery/machine_import.py`).

1. **The engine reads the file.** `--extension=input`
   (`lib/extensions/input.py` -> `lib/stitch_plan/generate_stitch_plan.py`)
   gives one manual-stitch path per run, one group per colour block,
   trims/stops as commands (`lib/svg/rendering.py color_block_to_paths`).
   `--exact` stops here: the result re-sews the file needle drop for
   needle drop (p95 0.1 mm = DST rounding, thread ratio 1.000).
2. **Each run is cut by stitch pattern** (straight strokes; zigzag groups of
   rows that reverse) and rebuilt as the engine's own type:
   * rows sharing end points -> `satin_column`. Rails go through the row
     ends; each kept row is a rung (equal node counts, which
     `satin_column.py _synthesize_rungs` pairs). `zigzag_spacing_mm` is
     measured the way `satin_column.py _stitch_distance` measures it
     (across the previous stitch, outside of a curve). Rows sewn as
     several stitches set `max_stitch_length_mm` (split satin, the
     longest piece rounded up). Pull compensation 0: the rails are the
     needle points.
   * rows joined by a short turn stitch -> tatami fill. Outline from the
     row ends (grown half a row), `angle` = atan2(-dy, dx) mod 180
     (`fill.py intersect_region_with_grating`, `Point.rotate`),
     `row_spacing_mm` across the rows, `max_stitch_length_mm` from the
     95th percentile row stitch. Sections of one fill (the engine sews a
     fill in sections joined by travel) are unioned when they share angle
     and spacing and lie within 4 rows of each other.
   * the rest -> running stitch (`running_stitch_length_mm` median,
     bean repeats detected).
3. **Underlay, travel, ties.** Running pieces and sparse zigzags inside the
   next object become its underlay: center walk vs contour by distance
   from the centre line, zigzag underlay with its spacing and split length,
   fill underlay with one angle per layer (`fill_underlay_angle` takes a
   space-separated list). Running pieces inside an object's area are its
   travel and are dropped (the engine routes its own). Short back-and-forth
   pieces are ties and are dropped (the engine ties). Trims/stops move to
   the surviving element (`trim_after` / `stop_after`).
4. **Origin and colours.** One global `origin` command at the file's
   origin, so export writes the design where the file had it
   (`lib/output.py get_origin`: without it the engine centres on the plan's
   bounding box). Thread colours come from the file (the engine's import
   darkens light threads via `visible_on_white`, right for a preview, wrong
   for the design); DST has none, so a fixed palette (the engine picks
   random colours, which made every import differ).
5. **`check` payload**: the result is re-sewn by the engine and compared
   with the file as the engine read it, per colour block:
   `outline_within_0_5mm`, `outline_p95_mm`, `thread_ratio`, `holes_mm2`,
   `excess_mm2`.

Every attribute written is checked against the mined param table
(`check_param_names`, `schema/engine_params.json`); a wrong name raises.

## Results

`python docs/evidence/P8-10/compare.py OUT FILE...` draws the file, the
imported elements and the engine's re-sew side by side (`*_compare.png`,
`summary.json`):

| file | satin | fill | running | outline p95 | thread | holes |
|---|---|---|---|---|---|---|
| cap_logo.dst | 9 | 1 | 0 | 0.22 mm | 1.016 | 1 mm² |
| round_patch.dst | 1 | 1 | 0 | 0.28 mm | 1.014 | 0 |
| small_lettering.dst | 30 | 1 | 0 | 0.14 mm | 1.091 | 5 mm² |
| tight_curves.dst | 2 | 1 | 0 | 0.30 mm | 1.040 | 2 mm² |
| wide_shape.dst | 4 | 1 | 0 | 0.22 mm | 1.009 | 0 |
| summit.dst (P5-4) | 14 | 5 | 0 | 0.32 mm | 1.066 | 3 mm² |
| 001-Bo_on_navy_cap.pes (P6-8) | 18 | 6 | 1 | 0.30 mm | 1.103 | 2 mm² |
| 004-ALEXANDER.dst (P6-1) | 50 | 0 | 0 | 0.30 mm | 1.129 | 8 mm² |

Against the reference sources (`tests/fixtures/reference`): cap_logo comes
back as 1 tatami fill (0.25 mm, angle 0, with underlay) + satins at 0.40 mm
with contour underlay; small_lettering satins with center walk;
wide_shape's split satin with `max_stitch_length_mm` 7.1 and its plain
satin without; zigzag + contour underlay on both.

Tests: `tests/test_machine_import.py` (20). Controls pin the measurement
(self = 0 mm; 1.5 mm shift reads 1.5 mm; half-row rephase reads no
difference; a removed stripe reads as holes). Differentials: the fill
angle sews rows the file's way and +90° does not; doubling the measured
spacings halves the thread; the origin command moves the export with the
design and without it the engine re-centres. Binary-backed tests skip
without Ink/Stitch.

## Open (suggested P8-10a)

* A satin the engine sewed from the middle (`start_at_nearest_point`
  splits it in two halves) comes back as two satins; the travel between
  them becomes a straight jump. ALEXANDER shows a few such lines in the
  re-sew (thread 1.13). Merge the halves and set a starting point instead.
* Satin rails on tight curves carry the short-stitch inset as small ticks
  on the inner rail (the needle points are where the file put them). The
  re-sew is right; the rails are not smooth to edit.
* Only Ink/Stitch-style patterns are recognized (tatami with turn
  stitches, satin zigzags). Commercial files with other fills (contour,
  motif) stay running/manual-stitch: complete, but not editable as fills.
* Thread names/numbers are not carried (colours only).

## SKILL.md / SPEC.md text to fold in

`document import-machine --project P --file F [--svg-out S] [--exact] [--no-check] [--force]`
Turn a machine file (any format the Ink/Stitch importer reads) back into
editable elements: satin columns, tatami fills and running stitch with
measured parameters and underlay, one layer per colour block, an origin
command at the file's origin. `--exact` keeps the engine's manual-stitch
import (re-sews exactly, not editable). The payload's `elements`,
`absorbed` (underlay/travel/ties dropped into objects) and `check` (re-sew
vs file: `outline_within_0_5mm`, `outline_p95_mm`, `thread_ratio`,
`holes_mm2`, `excess_mm2`) say how faithful the result is; read `check`
before editing, and use `--exact` for anything that must sew unchanged.

## Lessons for a future auto-digitizer

1. **Read stitches as rows, not points.** Straight strokes (consecutive
   stitches within 12°) are the unit: a tatami row is one stroke however
   many stitches split it, a satin row is one stitch. Zigzag = strokes that
   reverse; tatami = reversing rows joined by a turn stitch about one row
   spacing long; satin = rows sharing their end points. That single
   distinction (turn stitch or not) separated every fill from every satin
   in the corpus.
2. **Measure parameters the way the engine places them.** Satin spacing
   measured between row midpoints read 0.36-0.41 for a 0.40 satin; the
   engine's own `_stitch_distance` rule (across the previous stitch, larger
   end) reads 0.40-0.41 on straight bands and 4 mm curves alike.
3. **Underlay is the sparse thing sewn just before, inside.** Zigzag
   underlay runs straight into the top zigzag with no break: cut a zigzag
   group where the cycle advance jumps across 1.2 mm.
4. **Ends lie.** The first/last "row" of a group is often travel arriving
   at the column or a tie; one such row pinched the rails of a 14 mm satin
   into a V. Drop end rows that don't look like the row two on.
5. **Fills come in sections.** The engine sews a fill as several sections
   joined by travel, some only 3-5 rows long. Missing the short ones left a
   bare stripe across the sun that every outline-based check passed,
   because a running line still crossed it. Check density (holes) as well
   as outlines.
6. **A measurement needs a control.** The first coverage metric read 0.95
   for a 1.5 mm shift. Outline p95 with a shift control, and a hole count
   with a removed-stripe control, are what the tests pin.
7. **Readers disagree about where a design sits.** pyembroidery reads this
   PES from (0, 0), the engine (pystitch) centred; comparing against
   pyembroidery reported a 35 mm error that did not exist. Use the engine's
   reading as the reference, and keep the origin with an origin command.
