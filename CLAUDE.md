# CLAUDE.md

Stateful CLI for machine-embroidery digitization with Ink/Stitch — writes `inkstitch:*` XML attributes onto SVG elements, then delegates stitch generation / preview / export to the Ink/Stitch binary.

## Engine contract discipline (non-negotiable)

This tool's entire value is fidelity to the Ink/Stitch engine, and the engine
**fails silent**: invalid attr values, unknown command names, and unconnected
markers produce a perfectly valid stitch file that quietly ignores them. We
shipped three such bugs (invented `fill_start`/`fill_end` command names, a
command `<use>` structure the engine never reads, GUI-label dropdown values
where the engine stores indexes) — all plausible, all invisible to exit codes,
stitch counts, and our own unit tests. The engine source is checked out at
`./inkstitch` (also the schema-extraction source). Rules:

1. **No write without a read.** Before writing anything the engine consumes —
   attr names/values, XML structures, metadata keys, command names — find the
   engine-side READER in `./inkstitch/lib/` and cite it (file + symbol) in a
   code comment. If you cannot find the reader, stop and say so; do not
   interpolate a plausible format. Good examples: `svg/document.py` metadata
   helpers (cites `lib/metadata.py`), `svg/commands.py` (cites
   `lib/commands.py find_commands`).
2. **Enumerable engine facts are mined, never hand-written.** Params, command
   names, dropdown options and their value encodings come from
   `schema/extract.py` AST extraction. A hand-maintained list of engine facts
   is a bug (the bootstrap command list was one).
3. **Behavioral proof, not success signals.** Engine-facing changes ship with
   a differential test: drive the input two ways and assert the stitch plans
   differ (or are identical when they must be). Templates:
   `tests/test_extractor.py::TestEngineReadContract` (declared type vs read
   contract) and `tests/test_svg_commands.py::TestCommandsChangeStitchPlan`
   (marker moves must change the plan). Binary-backed tests use the
   `discover() is None` skipif pattern.
4. **Verify by looking, not counting.** For geometry/visual output, check the
   produced stitch geometry (segment-length distributions, rendered plan)
   or a screenshot — a plausible stitch count proved nothing when a satin's
   zigzag swept across the whole shape. **Look at the whole design, not a
   crop**: two defects shipped from three-letter zooms (protruding lock tails
   on all 60 elements; a period rebuilt on the wrong axis).
4a. **A measurement of engine output is itself unverified code.** Run it
   against a control whose answer you already know before quoting a number
   from it. One session produced six confident, wrong measurements, each of
   which read as plausible:
   * counting only `JUMP` misses travel the engine **stitches through** —
     anything shorter than `collapse_len` never becomes a jump, so the thread
     it lays between shapes appears in no jump or trim count;
   * a satin's own zigzag looks exactly like long travel;
   * filtering `JUMP` records out of the command stream makes the stitches
     either side of a jump look adjacent (a 46 mm "connector" that was a jump);
   * lock stitches are short, so they drag any local-median test down and make
     ordinary stitches look like outliers — more trims then "found" more
     defects;
   * mapping CSV (0.1 mm) to SVG (px) by bounding box is far too coarse for a
     1 mm column and reported most of a design as thread on bare fabric;
   * grid "revisited late" tests false-positive on arcs, whose two ends fall in
     the same cell.
   The density map is not a correctness check either: it passed a twisted satin
   column and preferred the lock style with the most visible tails. It answers
   "will this damage the fabric", not "is this right".
5. **Engine tools write px space; never read raw `d` from their output.**
   Extensions compute geometry in px and attach the inverse viewBox/ancestor
   transform (`lib/svg/path.py get_correction_transform`); some carry it as a
   `transform` attribute (fill_to_stroke), some bake it (auto_run). In a
   non-px-unit document the raw coordinates are off by the document scale
   (measured ×3.78) even though the SVG renders correctly — a transform-
   ignoring reader silently mis-measures everything (this cost a full design
   rebuild). All tool wrappers must go through `svg/units.py`:
   `bake_transforms` after every engine invocation, `check_scale_drift` as
   the backstop, `unit_scale_warning` at document open/prep. Prefer px-unit
   documents (viewBox = width/height at 96 px/inch) so the correction is
   identity. Related: never feed `autorun-underpath` elements back into
   `auto_run` — the router treats every stroke as art
   (`lib/stitches/auto_run.py autorun`) and re-routes travel, doubling the
   design; `tools auto-run` strips them (`_strip_stale_underpaths`).

## Chroma .rde conversion (`tools/rde_to_inkstitch.py`)

Same discipline, different source of truth. The converter reads a proprietary
format that no spec exists for, so its facts are **mined from the 127-design
corpus**, not reasoned out — and, like the engine, the format fails silent: a
wrong guess produces a valid SVG that is quietly the wrong design (a hand-set
name-field width cost two letters their outlines, and they came out as hairy
traces of their own stitches without erroring anywhere).

1. **The tuned constants are measurements. Do not round them.**
   `HOLE_THREAD_DENSITY_MAX` (0.25) sits in a gap in a bimodal distribution
   over 346 nested contours; `TRIM_MIN_JUMP_MM` (3.0) is the engine's own
   `collapse_len` default; the contour block's `8 + 2*len(name)` offset holds
   for all 15476 objects in the corpus. Changing any of them means re-running
   the measurement, not picking a rounder number.
2. **Re-measure the corpus before and after every change.**
   `tools/rde_regress.py record` then `check` reports which designs moved.
   Every moved design should be one you can name.
3. **Prefer the engine's own tool over a rule of our own.** Where Ink/Stitch
   ships the same decision — `lib/extensions/jump_to_trim.py` for trims — the
   converter's output is expected to match it element for element, and
   `tests/test_rde_convert.py::TestAgainstTheEngine` asserts that.
4. **Look at the art, not the stitch count.** Judge output against the source
   artwork (the .ai/.svg the design was drawn from), rendered as vectors. A
   stitch-plan render hides geometry bugs, and a plausible count proved
   nothing when every counter in the design was filled solid.

`tests/rde_synth.py` builds .rde files from source so the rules stay under
test in CI; the corpus itself is licensed artwork and is gitignored, so every
corpus-backed test skips there.

5. **Settings the engine reads live in the SVG's `<metadata>`, not our project
   JSON.** `collapse_len_mm` and `min_stitch_len_mm` are read as
   `self.metadata[...]` (`lib/extensions/density_map.py:41-42`, same in
   `element_info.py`, `batch_lettering.py`). Recording them in `proj.session`
   alone is a no-op the engine never sees — and a silent one, because a gap
   under the default `collapse_len` is stitched through rather than jumped.
   `tests/test_engine_settings.py` pins the contract.

## Running tests

```bash
pip install -e '.[dev]'
pytest tests/ -n auto          # full suite on every core (what a change must pass; CI runs this)
pytest tests/ -n auto --fast   # everyday run: skips engine-backed tests and @pytest.mark.slow
```

Most of a full run is Ink/Stitch startups (~0.85 s each). `--fast` makes `binary.discover()`
return None, so engine tests skip through their own `discover() is None` marks; a new engine test
needs nothing extra. In CI only the `pytest (engine, py3.12)` job installs Ink/Stitch; the other jobs
skip every engine test, so a red engine job is the only CI signal that a rule stopped reaching the
engine. Mark a test `@pytest.mark.slow` only if it takes over ~10 s without the engine.
`ruff check` must pass (CI runs it): undefined and unused names only, rules in `pyproject.toml`.
The letter census plans in worker processes (`regress census --jobs`, default one per CPU).

## Code layout

```
src/cli_anything_inkstitch/
    cli.py                  # Click root group + global flags (--json, --project, --verbose)
    commands/               # One file per command group
        document.py
        element.py
        params.py
        commands_group.py
        tools.py            # engine-tool pipeline (run_tool_core) + engine tool commands; re-exports
        tools_lettering.py  #   the split-outs: shapes-to-satin/review/text-to-satin,
        tools_layout.py     #   laydown/overlap/knockout/letter-spacing/wide-satins,
        tools_lineart.py    #   digitize-lineart
        validate.py
        editor.py           # editor install (logic: editor_install.py): editor_app/ onto a site
        artwork.py          # check / fix / batch: the stitches against the original artwork
        open_fills.py       # tools trapunto / ripple-fill; cutwork.py: tools cutwork; knots.py: knots group
        learn.py            # mistakes / propose / approve / list / rollback
        preview.py
        export.py
        schema_group.py
        session.py
        font.py             # Font command group (Click orchestration; pure logic lives in
                            # embroidery/ and font_format/, re-exported here for back-compat)
        font_check.py       #   split-outs: validate/adjust-advances/set-field/align,
        font_imports.py     #   import/import-bx-pack/import-sheet (font.py re-exports them)
        artifact.py         # Artifact command group: open/poll/reply/gate/end/stop.
                            # `poll` stdout IS the human's message — run it tracked,
                            # never `>/dev/null &` (see SKILL.md "Polling discipline")
    artifact/               # Digitizing-artifact correction loop (docs/digitizing-artifact-spec.md)
        sessions.py         # session store: project-path identity, queued feedback, end semantics
        server.py           # stdlib HTTP server: long-poll, SSE, presence, live reload
        design_model.py     # design→editor JSON; edit ops routed through the project layer
        design_edit.py      #   split-outs: editor write side (ops, knife, convert, undo),
        design_route.py     #   entry/exit overlay (design_model.py re-exports them)
        gate.py             # stitchability audit (rung pairing, widths, self-crossing, handles)
        editor/editor.html  # self-contained browser editor (canvas, Tier-1/2 preview, chat)
    embroidery/             # Pure logic: embroidery file I/O + analysis (no Click)
        files.py            # file discovery, filename→character parsing, DST/SVG unit constants
        analysis.py         # baseline detection, exit-advance detection, stitch→SVG paths
        bx.py               # Embrilliance BX binary parsing + descender thresholds
        needle_path.py      # thread path per colour block from a machine file; DST split
                            # stitches (jump + stitch) labelled "split", not travel
        lettering.py        # font compose: font lookup + layout of font folders / custom fonts;
                            # lettering_engine.py sets fonts (shipped and folders) through the engine's Batch Lettering
        shapes_plan.py      # shapes-to-satin: the plan (no project, no SVG); shapes_write.py writes it
        artwork_check.py    # compare + score (calibration: docs/evidence/A-1; re-run it after any change)
        artwork_fix.py      # the fix loop, on a private copy; OUTSIDE_CHECKS can veto a pass
        artwork_batch.py    # folder run + report.html
        pucker.py           # pull / pucker risk rules
        learned.py          # mistakes log, proposals, data/learned_defaults.json
        puff_fill.py        # tools puff --fills: a filled shape as fill + satin border + satin rays
        puff_relief.py      # the raised look of puff in previews (G-1); knots.py: French knots (G-4)
        thread_weight.py    # thread weight per colour + needle size (T-1), spacing to match; sources in its docstring
        coverage.py         # thread coverage of the art (preview density)
        design_import.py    # browser-editor design (tatami-project JSON) → engine elements (ED-1)
        machine_import.py   # machine file → editable design (recognisers); machine_replan.py holds
                            # the replan check + engine pipeline (re-exported)
    font_format/            # Pure logic: Ink/Stitch font directory format (no Click)
        svg_build.py        # →.svg building/loading/saving, guides, path x-range helpers
        metadata.py         # font.json load/save/defaults
    svg/                    # lxml helpers (namespace registration, attr get/set, element dispatch,
                            # geometry incl. SVG transform support)
        path.py             # split_subpaths: THE subpath splitter (re-anchors relative `m`)
        units.py            # document scale (engine get_viewbox_transform mirror), bake_transforms,
                            # satin_parts: THE rails/rungs reader (never "the first two subpaths")
        cascade.py          # specified: THE paint reader (style, stylesheet, attribute, parents), as the
                            # engine resolves it; never read `fill`/`stroke` off the element alone
        attrs.py            # engine_bool: booleans as get_boolean_param reads them
    trace/                  # image/glyph → stitchable geometry (glyph_columns + its split-outs
                            # glyph_svg/glyph_route, thin_parts (feet of light serifs), satinize, rungs,
                            # image_import, photo_stitch, engrave, sfumato, lineart); raster.py open_image is
                            # THE picture opener (EXIF turn, plain error for a wrong file)
    planner/                # satin column planning for lettering (columns + its split-outs caps/
                            # checks/builtin_tables, autostrokes, art_columns); self-contained
    regress/                # letter census + regression harness (developer tool)
    schema/                 # INX/param schema extraction and cache. Degraded states surface as
                            # a schema_warning payload field: bootstrap fallback, or extracted
                            # schema version != installed binary version (read from the VERSION
                            # file shipped with the binary). INKSTITCH_SOURCE env var sets source.
    project.py              # ProjectFile dataclass, load/save, filelock
    history.py              # Patch types, apply/reverse, ring buffer, one entry per command
    history_files.py        # large undo XML as gzip files in .undo/<project file>/ next to the project
    binary.py               # Ink/Stitch binary discovery and invocation
    engine_output.py        # judge engine calls by output, not exit code (it exits 0 on
                            # errors): machine-file decode, zip contents, plan-layer checks,
                            # engine_check (troubleshoot warnings in the export payload);
                            # read_machine_file is the ONE pyembroidery reader (JEF settings)
    repl.py                 # Interactive REPL loop
```

The browser editor's source is `editor/` (TypeScript, its own tests; read `editor/README.md` and
`editor/NOTICE.md`: it is not under this repository's license). After a change there run
`npm run build:site`, which writes `src/cli_anything_inkstitch/editor_app/`, and commit both. Never
edit `editor_app/` by hand. `tests/fixtures/editor/` is written by the editor's tests.

## Dependencies worth knowing

- **Pillow** (`Pillow>=10.0`) — required by `preview stitch-sim`. Added to `pyproject.toml`; install automatically via `pip install -e '.[dev]'`.
- **reportlab** (`reportlab>=4.0`) — required by `export worksheet` (the production worksheet PDF, P7-6).

## BX test fixtures

`tests/fixtures/bx/*.bx` files are **not committed** — they are licensed commercial embroidery fonts. BX-dependent tests in `tests/test_font.py` are decorated with `@pytest.mark.skipif` and skip silently when the fixtures are absent. The suite passes fully without them.

## Key reference files

- `SPEC.md` — full technical specification (command surface, project JSON schema, binary invocation, error model)
- `skills/cli-anything-inkstitch/SKILL.md` — agent-facing usage doc (every command, every flag, examples)
- `skills/embroidery-digitization/SKILL.md` — parameter-decision wisdom (stitch type selection, fabric-specific starting numbers, failure-mode diagnosis)
- `skills/cap-digitizing/SKILL.md` — cap and beanie workflow (context, size checks, presets, small text, sequencing); `cap.py` holds the limits and their sources
