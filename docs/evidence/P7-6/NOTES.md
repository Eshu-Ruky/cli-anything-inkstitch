# P7-6 Production worksheet (PDF)

For the main thread to fold into docs/ROADMAP.md, docs/AGENT_LOG.md and the
digitizing skill's lessons section. This thread did not edit those files.

## What shipped

`export worksheet --project <p> --out <abs.pdf> [--format] [--title] [--spm]`:
a one-page A4 sheet for the machine operator. The design drawn to scale in
its hoop or cap-frame sewing area; size, stitches, colours and colour
changes, trims, run time, file format, fabric, backing; a thread-order table
(swatch, name, number, brand, hex, stitches per thread, a blank needle box);
ruled notes and a sign-off.

* Code: `src/cli_anything_inkstitch/embroidery/worksheet.py` (parsing, data,
  PDF), `commands/export.py` (`worksheet` subcommand, appended at the end).
* Tests: `tests/test_worksheet.py` (18 tests; 5 need the engine binary).
* Docs: own subsection in `skills/cli-anything-inkstitch/SKILL.md` (Export)
  and `SPEC.md` §2.11.
* Samples here: `cap_logo_worksheet.pdf/.png` (palette set, structured cap
  on a standard frame, fabric and backing recorded) and
  `wide_shape_no_palette.pdf/.png` (no palette, no fabric, an 80 mm hoop the
  design does not fit: blank lines, hex-only threads and the red flag).

## Engine reads (CLAUDE.md rule 1)

* Thread order, names, numbers, manufacturer, hex, sewn size, plan stitch
  count: `lib/extensions/thread_list.py ThreadList.effect / get_threadlist`.
  It matches colours to the `thread-palette` metadata with
  `ThreadCatalog.match_and_apply_palette`, the same matching the PES/JEF
  writers get. Parsed by line shape, not label, because the labels go
  through `_()` and are translated.
* Stitches, trims, colour changes, stitches per thread: the machine file the
  `output` extension writes, decoded by pyembroidery (same path as
  `export file`).
* Hoop (`session.hoop`), cap frame (`cap.limits`), fabric and backing
  (`session.context`) are our own project facts. P7-1's `fabric` preset key
  is read when present; nothing breaks without it.

## Proof (rule 3)

* Differential: setting the palette metadata turns empty thread names into
  Madeira names, with identical per-thread stitch counts.
* Differential: recolouring an element changes the sheet's hex column.
* Control (rule 4a): the sheet's total equals `export file`'s count and
  `decode_machine_file`'s; per-thread counts sum to the total; size agrees
  with the decoded bounding box within 0.5 mm.
* Looked at the whole rendered page for both samples, not a crop.

## Agent-log entry

2026-12-11, P7-6: `export worksheet` writes the production worksheet PDF.
Counts from the machine file, names and size from the engine's thread list.
Branch `claude/project-thread-ksqey3`, PR number to fill in.

## Lessons for a future auto-digitizer

1. The engine's Thread List prints `None #None - None` for a colour with no
   palette match (Python `str(None)` in an f-string). Treat the literal
   `None` as empty, or the sheet tells the operator to load a thread called
   "None".
2. The plan stitch count (4885 on cap_logo) and the machine file's count
   (4874 in DST) differ. The operator's machine shows the file's count, so
   the sheet prints that one and keeps the plan count in the payload only.
3. Per-thread trims are not reliable from a machine file: a format can store
   the trim that ends one thread after the colour change that starts the
   next (DST put all 3 cap_logo trims in the last block). The sheet reports
   trims as a total only.
4. White thread vanishes on a white or cream panel. The design picture draws
   near-white thread with a faint grey edge so it stays visible.
5. A cap on a cap driver is not hooped. The frame on the sheet is the cap
   frame's sewing area (cap.py limits), and a cap hooped flat falls back to
   the hoop.
