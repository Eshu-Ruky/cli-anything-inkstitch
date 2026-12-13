# P9-2i: machine profiles

Branch `claude/project-thread-kk885t`, commit e92610f (from main 3cfd115).

## What shipped

* `document list-machines [--brand B] [--search S] [--fits WxH]` and
  `document set-machine NAME [--hoop WxH] [--keep-min-stitch]`, or for a
  machine of your own `document set-machine LABEL --hoops 360x200,150x150
  --format dst [--min-stitch-mm 0.4]`. Code: `embroidery/machines.py`,
  `commands/machine.py` (registered from cli.py; document.py untouched).
* Profiles: zigzag's `src/machine/profiles.json` (simpsoka/zigzag 89012b5,
  91 machines), vendored unmodified as `src/cli_anything_inkstitch/data/
  machine_profiles.json`, Apache-2.0 notice in THIRD_PARTY_NOTICES.md. Only 5
  entries are sewn-out by zigzag (`tested`); every other entry is a maker's
  spec page, and set-machine says so in `warnings`.
* set-machine sets, as ONE undo step: the hoop (default hoop unless
  `--hoop`), `machine_target` (export/worksheet format), the `machine`
  record, and, when the profile has a shortest stitch (3 of 91: Brother PR,
  Melco Summit, commercial-dst, all 0.4 mm), the engine's
  `min_stitch_len_mm` in the SVG metadata. A profile whose format the engine
  cannot write (Brother Skitch, `.pen`) is refused.
* `validate lint` with a machine set: `machine.smallest_hoop` in the payload
  (with `rotated` when only the turned fit works), error `machine_hoop` when
  no hoop holds the design, warning `machine_stitch_record` for stitches
  longer than one record of the machine's format.

## Engine facts and proofs

* Record limits are mined from pyembroidery's writer modules
  (`MAX_STITCH_DISTANCE`, 0.1 mm): DST 12.1, EXP/JEF 12.7, VP3 25.5, PES 204.7
  mm. The engine writes through pystitch, its frozen fork of pyembroidery
  (`lib/output.py write_embroidery_file`). Proven: the same 15 mm satin keeps
  15 mm stitches in the engine's PES and has none over 12.1 mm in its DST,
  same longest thread (tests/test_machines.py
  `test_record_limit_is_what_the_engine_writes`).
* Shortest stitch: `lib/extensions/output.py` reads
  `metadata['min_stitch_len_mm']`; `lib/stitch_plan/color_block.py
  filter_duplicate_stitches` drops stitches of that length or less (lock
  stitches exempt). Proven: a 0.3 mm manual run loses its stitches with
  brother-pr set and keeps them with `--keep-min-stitch`.
* No lint check for short stitches: the ones the engine keeps that short are
  lock stitches (CLAUDE.md 4a), so it would only make noise.

## Bug fixed on the way

`session undo` of `document set-collapse-len` / `set-min-stitch-len` reverted
only the project JSON; the SVG metadata the engine reads kept the new value.
`commands/session.py _set_session_keys` now syncs both keys into the SVG
(test_set_machine_is_one_undo_step checks it).

## Tests

tests/test_machines.py, 13 tests (5 against the engine), all pass.

## Text for the shared docs (coordinating thread)

ROADMAP, replace the P9-2i line:

  - [x] **P9-2i** Machine profiles. *Needs: P9-2* — done 2026-12-13 (PR #__):
    `document set-machine` / `list-machines` from zigzag's 91 profiles
    (Apache-2.0, vendored, notice in THIRD_PARTY_NOTICES.md; 5 sewn-out, the
    rest maker specs, flagged): hoop, export format and the engine's
    `min_stitch_len_mm` in one undo step; `--hoops/--format` for your own
    machine. Lint names the smallest hoop the design fits (`machine_hoop`
    error when none) and flags stitches over one record of the format
    (`machine_stitch_record`; limits mined from pyembroidery's writers, proven
    on the engine's DST vs PES). Also: undo now restores collapse_len /
    min_stitch_len in the SVG metadata, not only the session. docs/evidence/P9-2i.

AGENT_LOG: one entry with the above plus "the profile data is not an engine
fact: 86 of 91 entries come from product pages".

SKILL references/commands.md, under `document`:

    document list-machines [--brand B] [--search S] [--fits WxH]
    document set-machine NAME [--hoop WxH] [--keep-min-stitch]
    document set-machine LABEL --hoops WxH,WxH --format FMT [--min-stitch-mm MM]

and under `validate lint`: "with a machine set: `machine.smallest_hoop`,
`machine_hoop` (error), `machine_stitch_record` (warning)".
