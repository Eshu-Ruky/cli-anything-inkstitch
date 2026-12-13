# P9-2h: Which element each stitch came from

Done 2026-12-13, branch `claude/project-thread-7i0wtm` (from main 3cfd115).
P9-2g (`preview trims`) is built on this; see `../P9-2g/NOTES.md`.

## The engine-side route (rule 1)

The engine drops the element as soon as it has the stitches:
`lib/stitch_plan/stitch_group.py StitchGroup` holds colour, stitches,
trim/stop flags and lock settings, and no element. The frozen binary therefore
cannot answer the question at all, and per-element `--id` exports are not the
same plan (each element's stitching depends on the previous element's last
stitch and on the next element: `Element.embroider(last_stitch_group,
next_element)`).

The one place both are in hand is `lib/extensions/base.py
InkstitchExtension.elements_to_stitch_groups`, which calls
`element.embroider()` once per element in stitch order. `engine_trace.py`
(runs inside an Ink/Stitch source runtime) wraps each element's `embroider`
there and adds a tag to every stitch it returns, then runs the engine's own
export unchanged (`lib/extensions/output.py Output.effect`):

* tags reach the plan because `lib/stitch_plan/stitch.py Stitch.__init__`
  copies the tags of the Stitch it is built from, and `ColorBlock.add_stitch`
  builds every plan stitch that way (the tie-in jump included);
* lock stitches are new Stitch objects (`StitchGroup.get_lock_stitches`), so
  each traced group's `get_lock_stitches` is wrapped to tag them too;
* TRIM / STOP / COLOR_CHANGE stitches are built from coordinates only, so they
  follow the group before them, which is where `stitch_groups_to_stitch_plan`
  adds them;
* machine stream: `lib/output.py write_embroidery_file` adds one pattern stitch
  per plan stitch (`get_command`, `add_stitch_absolute`), and
  `pystitch/EmbEncoder.py Transcoder.transcode_main` appends each encoded
  stitch while `self.position` names its source. Both are recorded.

Engine quirk found on the way: a stitch loaded from the engine's stitch cache
holds `tags` as a list (`Stitch.__getstate__` stores `list(tags)`, there is no
`__setstate__`), so `Stitch.add_tag` raises on it. The trace converts to a set
first (`engine_trace._tag`). The engine never adds tags after the cache, so it
never hits this.

## Runtime

The trace needs Ink/Stitch run from source. Routes, in order
(`binary.py run_trace`): `INKSTITCH_WARM_REMOTE`, `INKSTITCH_WARM_SOCKET`
(new warm-worker request `element_map`), else a one-shot child
`$INKSTITCH_SRC_PYTHON warm_worker.py trace SVG FMT [IDS]` with `INKSTITCH_SRC`
(or the schema extractor's source search, so this repo's `./inkstitch`
checkout is found). There is deliberately no binary fallback.

`scripts/setup_engine_source.sh [VENV]` builds the Python (inkex 1.4 without
its deps, because its metadata pulls PyGObject; Ink/Stitch 3.3.0's
requirements minus wxPython). Ink/Stitch imports its GUI at load, so
`warm_worker.py` now falls back to a headless `wx` stand-in shipped in
`src/cli_anything_inkstitch/_headless/wx` when wxPython is not importable.
`doctor` reports a `trace_engine` check (warning when not configured).

## Command

`export stitch-map --project P --out MAP.json [--format dst] [--file OUT.dst]
[--plan] [--id ...]`. `machine[i]` = record i of the file **as pyembroidery
reads it** (`[x_mm, y_mm, command, element index]`), because that is what our
checkers read. `elements[]` gives id, type, stitch count, first/last record,
bbox. `--file` writes the machine file the map describes (same bytes as
`export file`). `--plan` adds the plan rows in simulator/CSV numbering.

Readers do not give back what the encoder wrote, so read records are matched
to encoded ones by needle position (`plan_trace.align_records`):

| format | what the reader changed (seen while building the alignment) |
|---|---|
| DST | a STOP read as COLOR_CHANGE (puff demo); a zero-length JUMP folded into the stitch after it (SUMMIT) |
| PES | re-centred (constant offset) with a leading JUMP; TRIM, COLOR_CHANGE, JUMP read back as COLOR_CHANGE, TRIM, JUMP (SUMMIT) |
| JEF | a TRIM + JUMP read back as one JUMP (SUMMIT) |
| EXP | not inspected record by record; aligned on all four designs |

The map says `aligned: false` (and where) if any encoded stitch or read record
goes unmatched; it never guesses past that.

## Evidence (rule 3 / 4a)

* `../P9-2g/parity.py` on 4 designs (control, puff demo, SUMMIT, round patch)
  × DST/PES/JEF/EXP, output in `../P9-2g/parity_output.txt`: the traced file is
  byte-identical to the binary's export for DST, PES and EXP; JEF differs in
  byte 21 only, which is the header's write time (seconds). Every map aligned,
  0 encoded stitches skipped, per-element stitch counts equal between the
  encoded stream and the file read back, 0 unattributed plan stitches.
* Control with a known answer (`tests/test_engine_trace.py
  ::test_every_stitch_lies_in_its_own_element`): on a 4-element design each
  element's stitches fall inside its own shape (within 0.3 mm; measured
  exact), and the file's stitch runs come out sqA, runB, runC, sqD in
  document order.

## Text for ROADMAP / AGENT_LOG (for the coordinating thread)

ROADMAP P9-2h: `- [x] **P9-2h** Which element each stitch came from. *Needs: P9-2* — done 2026-12-13 (PR #NN): `export stitch-map` maps every record of the machine file (as pyembroidery reads it) to its element. The binary cannot (StitchGroup carries no element), so `engine_trace.py` runs Ink/Stitch from source and tags stitches at `lib/extensions/base.py elements_to_stitch_groups`; the traced DST/PES/EXP are byte-identical to the binary's export. Needs INKSTITCH_SRC_PYTHON (`scripts/setup_engine_source.sh`) or a warm engine. tests/test_engine_trace.py.`

AGENT_LOG: what changed = new `engine_trace.py`, `embroidery/plan_trace.py`,
`export stitch-map`, warm-worker `element_map` + `trace` mode, headless wx
stand-in, `scripts/setup_engine_source.sh`, doctor `trace_engine`. Why = P9-2
(zigzag `convert --objects`); checkers can name the shape behind a fault.
Evidence = parity table above.

Skill reference (`skills/cli-anything-inkstitch/references/commands.md`,
export section) — suggested entry:

> `export stitch-map --project <p> --out <abs.json> [--format dst] [--file <abs.dst>] [--plan] [--id ...]` (P9-2h): which element every record of the machine file came from. `machine[i]` is record i as pyembroidery reads the file: `[x_mm, y_mm, command, element]`; `elements[]` has id, type, stitches, first/last record, bbox. `aligned: false` means the reader's records could not all be matched to the encoder's (the map says where). Needs the engine from source: `scripts/setup_engine_source.sh`, then `INKSTITCH_SRC_PYTHON` (or a warm engine); `doctor` shows `trace_engine`.
