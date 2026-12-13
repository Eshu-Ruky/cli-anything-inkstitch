# P9-2l: simplify-design report

Branch `claude/project-thread-kk885t`, commit 4c59721.

## What shipped

`tools simplify [--threads N] [--no-cleanup] [--no-trims] [--min-jump-mm 2]
[--fill-threshold-mm2 5] [--stroke-threshold-mm 1.35] [--satin-threshold-mm
1.35] [--format F] [--spm 800] [--knockout/--overlay] [--dry-run]`. Code:
`embroidery/simplify.py`, `commands/simplify.py` (tools.py untouched).

1. Threads: the engine's stitch plan gives each thread colour and its
   stitches; plan colours are matched to the element colours they came from
   (an imported `#2846c8` sews as `#2846c7`); the closest pair (CIEDE2000)
   merges into the one that sews more, until N remain; fill/stroke colours
   are recoloured.
2. Small details: the engine's Cleanup, but only its list of removed ids is
   used; its document is not (see below).
3. Short gaps: `optimize-trims`' trim economy.
4. Table: threads, colour changes, trims, jumps, stitches, run time (stitches
   / spm), before and after, decoded from the machine file the engine writes
   through the same knockout copy `export file` uses.

All on a scratch copy; without `--dry-run` the result replaces the SVG as
one undo step.

## Measured

Demo (docs/evidence/P9-2l/demo_source.png imported with `document
import-image --colors 6`, then `tools simplify --threads 3`):

| | before | after |
|---|---|---|
| threads | 4 | 3 |
| colour changes | 3 | 2 |
| trims | 0 | 0 |
| jumps | 7 | 6 |
| stitches | 5647 | 5639 |
| run time (800 spm) | 7.1 min | 7.0 min |

`demo_before_after.png` is the whole design's stitch plan (render_plan.py).
The two blues are one thread after. Where they were a colour change there is
now a short travel the engine stitches through (the left edge, under
collapse_len): merging threads can turn a colour change into visible travel.
It shows in the render, not in the jump count (CLAUDE.md 4a).

Ruky asked for a warning (2026-12-13): `steps.threads.new_connections` lists
every colour change a merge removes, with its length and both ends in mm and
whether the engine sews it through (shorter than `collapse_len_mm`, read from
the SVG metadata) or jumps it; a sewn-through one also goes into `warnings`.
On the demo it reports the 2.45 mm join at x 52.5 mm, the line visible in the
render. Checked against the engine's plan of the result
(`test_merge_reports_the_travel_it_creates`): at a 1.5 mm gap the plan has
one needle-down stitch between the reported ends; at 10 mm (control) it has
none.

## Checks on the measurement (rule 4a)

* Control: every step off -> each row identical before and after, file
  unchanged.
* The "after" row equals what `export file` of the result decodes to
  (colour changes, trims, jumps, stitches).
* Found while checking: taking the engine Cleanup's whole output changed the
  demo's stitch count 5647 -> 7041 with nothing removed. Its output adds its
  own `inkstitch:inkstitch_svg_version` 4 next to the importer's plain `3`,
  and the engine then reads the document differently. So simplify takes only
  the removed ids. Not fixed here, for the coordinating thread to weigh:
  `trace/image_import.py`, `trace/lineart.py` and `trace/photo_stitch.py`
  stamp `inkstitch_svg_version` 3 on new documents while writing current
  params, and any engine tool whose document we keep (`tools cleanup` via
  run_tool_core) re-stamps them. The plain-3 document and a hand-made
  plain-4 one sewed the same here (5647), so the plain stamp alone was not
  the cause; the double stamp was.

## Bug fixed on the way

`embroidery/trims.py plan_trim_economy` divided user units by a fixed
96/25.4, so in an mm-unit document every jump read 3.78x short and trims over
open fabric could be stripped as "short". Now `mm_per_user_unit(root)`.
Control: the same layout as a px document and as an mm document both read
21.0 mm (the mm one read 5.56 before). Affects `tools optimize-trims` too.

## Tests

tests/test_simplify.py, 8 tests (5 against the engine), pass;
tests/test_trim_economy.py still passes.

## Text for the shared docs

ROADMAP:

  - [x] **P9-2l** Simplify-design report. *Needs: P9-2* — done 2026-12-13
    (PR #__): `tools simplify --threads N` merges the closest threads
    (CIEDE2000, into the one that sews more), drops details too small to sew
    (engine Cleanup's removals only) and sews short gaps through
    (optimize-trims economy); before/after table of threads, colour changes,
    trims, jumps, stitches and run time decoded from the engine's machine file
    (same knockout as export); `--dry-run`; one undo step. Demo 4 -> 3
    threads, 3 -> 2 colour changes. Warns where a merge turns a colour
    change into travel the engine sews through (under collapse_len). Also fixed: optimize-trims measured jumps
    3.78x short in mm-unit documents. docs/evidence/P9-2l.

Follow-up to log: importer/lineart/photo-stitch stamp inkstitch_svg_version 3,
and an engine tool's kept output adds a second (4) stamp that changes
stitching (see above).

SKILL references/commands.md, under `tools`: the usage line above, plus
"merging threads can turn a colour change into travel the engine stitches
through; look at the plan".
