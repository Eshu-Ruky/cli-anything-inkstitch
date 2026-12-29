# Agent Log

Newest entries at the bottom. Every agent adds one entry per task. Keep entries short; this is how the next agent learns what you know.

## Template

```
### <TASK-ID> — <short title>
- Date / agent: 
- Branch / PR: 
- Status: done | blocked | partial
- What changed: 
- How it was verified (tests, evidence folder): 
- Lessons / gotchas for future agents: 
- Follow-up tasks added to ROADMAP: 
- Needs Ruky to test on a machine?: yes/no — what to check
```

---

<!-- Entries go below this line -->

### P0-1 — Dev environment, Ink/Stitch install, full test suite
- Date / agent: 2026-12-09 / Claude Code (cloud session 01TBisgkDngJeUEA18NxKjV6)
- Branch / PR: `claude/inkstitch-cli-setup-99ou31` / no PR
- Status: done
- What changed: no code. Added `docs/ROADMAP.md`, `docs/WHITEPAPER.md`, `docs/AGENT_LOG.md` (supplied by Ruky; they did not exist in the repo before). Environment set up as below.
- Versions:
  - Python 3.13.18 (Ubuntu 24.04 container), pip 24.0; `pip install -e '.[dev]'` → cli-anything-inkstitch 0.1.3, pyembroidery 1.5.1, shapely 2.2.0, scipy 1.18.1, svgelements 1.9.6, fonttools 4.69.1, vtracer 1.0.0 (broken, see below → downgraded to 0.6.15).
  - Ink/Stitch **v3.3.0** (linux-x86_64, built 2026-07-31), release asset `inkstitch-3.3.0-linux-x86_64.tar.xz` extracted to `~/.config/inkscape/extensions/inkstitch/` (a `binary.discover()` search path). `detect_binary_version` → 3.3.0.
  - Engine source: `git clone --depth 1 --branch v3.3.0 https://github.com/inkstitch/inkstitch ./inkstitch` (gitignored). `schema extract` → schema-3.3.0.json, 19 stitch types, 145 params; matches the binary, so no `schema_warning`.
  - Inkscape: **not installed** (only needed for `--raster` previews / `preview rasterize`).
- How it was verified:
  - Full suite (`pytest tests/`): **1044 passed, 1 failed, 13 skipped, 2 xfailed**.
    - FAILED `tests/test_lineart.py::TestDigitizeLineartEndToEnd::test_raster_becomes_verified_routed_design` — `module 'vtracer' has no attribute 'convert_image_to_svg_py'`. vtracer 1.0.0 dropped that function; `pyproject.toml` pins only `vtracer>=0.6`. With `vtracer==0.6.15` all of `tests/test_lineart.py` passes. → P1-8.
    - SKIPPED: 5 BX font fixtures + 5 .rde corpus fixtures (licensed, gitignored — expected); 1 planner smoke test (`stitchpilot` not installed — expected, optional); 2 `TestShippedFonts` — **not expected**: binary is installed but `shipped_fonts_dir` only knows the macOS layout. → P1-9.
  - Engine smoke test (control with a known answer): a 140 px (= 37.04 mm) square, `document open` → `export file --format dst`, decoded with pyembroidery: 2281 stitches, 2 jumps, 0 trims, 0 color changes, bounds exactly ±18.5 mm (37 × 37 mm). Plotted the decoded stitches: a full tatami fill with underlay, no stray travel outside the shape.
- Lessons / gotchas for future agents:
  - **The Linux binary crashes on every extension until `libwayland-server0` is installed** (`ImportError: libwayland-server.so.0` from bundled wx, imported via `lib/extensions/__init__ → about → gui`). Exit code 1 with a traceback, so the CLI reports a `BinaryError` — at least it's not silent. `ldd` lists ~14 other missing libs in the bundle; none are on the extension import path, don't chase them.
  - The release asset name is `inkstitch-3.3.0-linux-x86_64.tar.xz` (no `v`); the GitHub releases API is blocked in this sandbox but the download URL works.
  - Don't start a full-suite run before the binary works: binary-backed tests fail rather than skip when `discover()` finds a binary that can't start.
  - CLI usability notes for P0-4 (AUDIT): every path (`--project`, `--svg`, `--out`) must be absolute; the root-level `--project` flag is not inherited by `document open` (it needs its own `--project`).
  - Setup script (tested from the checkout's parent dir; run it by hand in a fresh container — saving it as the cloud environment's setup script needs Ruky to approve from claude.ai or a current app):
    ```bash
    apt-get install -y -q libwayland-server0 || (apt-get update -q && apt-get install -y -q libwayland-server0)
    if [ ! -x "$HOME/.config/inkscape/extensions/inkstitch/bin/inkstitch" ]; then
      mkdir -p "$HOME/.config/inkscape/extensions"
      curl -sSL https://github.com/inkstitch/inkstitch/releases/download/v3.3.0/inkstitch-3.3.0-linux-x86_64.tar.xz | tar -xJ -C "$HOME/.config/inkscape/extensions"
    fi
    (cd cli-anything-inkstitch && pip install -q -e '.[dev]') && pip install -q 'vtracer==0.6.15'
    [ -d cli-anything-inkstitch/inkstitch ] || GIT_LFS_SKIP_SMUDGE=1 git clone -q --depth 1 --branch v3.3.0 https://github.com/inkstitch/inkstitch cli-anything-inkstitch/inkstitch
    ```
- Follow-up tasks added to ROADMAP: P1-8 (vtracer 1.0 breaks line-art tracing), P1-9 (shipped Ink/Stitch fonts not found on Linux/Windows).
- Needs Ruky to test on a machine?: no — setup only, no stitch output changed. (Worth knowing: if your own machine is Linux or Windows, `font fonts` / shipped-font lettering likely doesn't work there either — P1-9.)

### P0-2 — Reference test designs + render script
- Date / agent: 2026-12-09 / Claude Code (cloud session 01TBisgkDngJeUEA18NxKjV6)
- Branch / PR: `claude/inkstitch-cli-setup-99ou31` / no PR yet
- Status: done
- What changed:
  - `tests/fixtures/reference/`: five px-unit, already-digitized SVGs per WHITEPAPER §6 — `cap_logo` (50 mm: tatami disc, 3 mm satin ring, 9 mm "CAPS" satin text), `small_lettering` (6 mm and 4 mm cap height), `round_patch` (75 mm, 4 mm satin border), `wide_shape` (14 mm band as plain satin / engine split satin / tatami), `tight_curves` (3.5 mm satin through 4 mm-radius turns; six-petal fill). README lists what each exercises.
  - `tools/reference_designs.py`: `build` regenerates the fixtures through the public CLI (geometry here, every param via `params set` / `tools text-to-satin`); `render [--out DIR]` exports DST + CSV, the engine stitch-plan SVG, a needle-path PNG, and `stats.json` (stitches, jumps, trims, color changes, longest stitch, size), decoded from the files. ~30 s for all five.
  - `tests/test_reference_designs.py`: fixture contract (px units, the params each design exists to test), a control pattern for the decoder (known 14 mm stitch: CSV keeps it, DST splits it), and a binary-backed differential test — the same band sews >13 mm stitches as plain satin and ≤7.5 mm with split satin.
- How it was verified:
  - Looked at every whole-design render, then zoomed only on what looked wrong. Sizes match the drawn geometry (cap_logo 50.0 × 50.0 mm, round_patch 75.0 × 75.0 mm). Renders are byte-identical across two runs (md5 of every CSV/DST). Rebuild reproduces 4/5 fixtures byte-for-byte; `small_lettering` differs only in the random ids auto_satin assigns.
  - Plan stats (engine CSV): cap_logo 4874 st / 6 jumps / 3 trims / 2 color changes; small_lettering 1529 / 18 / 16 / 0; round_patch 9104 / 2 / 0 / 1; wide_shape 2627 / 3 / 0 / 2 (longest 14.01 mm = the plain satin, as designed); tight_curves 1668 / 2 / 0 / 1.
  - Full suite: **1054 passed, 0 failed, 13 skipped, 2 xfailed** in 188 s (P0-1 setup, incl. the vtracer 0.6.15 workaround for P1-8). vs P0-1: +9 new tests, +1 the lineart test now passing on vtracer 0.6.15; the skips are the same 13 as P0-1.
  - No stitch output of the CLI changed, so no `docs/evidence/P0-2/` (P0-3 stores the baseline).
- Lessons / gotchas for future agents:
  - **DST stats lie about long stitches.** DST caps a stitch at ~12.1 mm; pyembroidery writes each longer stitch as JUMP-to-midpoint + STITCH. wide_shape: plan 3 jumps / longest 14 mm, DST 360 "jumps" / longest 7 mm — same sewing. Measure the engine's decisions from the CSV export; use DST only for "what the machine file holds". Relevant to P1-5 and P2-1.
  - **Engine split satin doesn't split its zigzag underlay.** `max_stitch_length_mm=7` on a 14 mm satin still left 62 underlay stitches at 13.7 mm; `zigzag_underlay_max_stitch_length_mm` (read in `lib/elements/satin_column.py`) must be set too — text-to-satin already pairs them (`commands/tools.py` ~l.1207). For P4-2/P4-3; the digitization skill's "> 10 mm: don't satin" advice doesn't mention split satin at all (left for P4-3).
  - `small_lettering` shows a real text-to-satin defect at 6 mm (twisted lower bowl of "B", stray zigzag on "r") — kept as is; it's what the reference is for.
  - `preview stitch-sim` paints every thread in the first color; the stitch-plan SVG from `preview generate` has the real colors but needs Inkscape to rasterize (not installed).
  - Small extra items for P0-4: `skills/cli-anything-inkstitch/SKILL.md` lists `text-to-satin` twice (two identical table rows); Ink/Stitch 3.3 ships fonts as `font.json.xz` / `*.svg.xz`, which may be a second cause of P1-9.
- Follow-up tasks added to ROADMAP: P1-10 (text-to-satin twisted "B"/"r" at 6 mm), P2-7 (stitch-sim colors and DST long-stitch display).
- Needs Ruky to test on a machine?: not yet — P3-7 is the planned test-stitch. Optional now: stitch `build/reference/wide_shape/wide_shape.dst` on scrap twill to see plain vs split satin vs fill at 14 mm side by side.

### P0-3 — Baseline outputs
- Date / agent: 2026-12-09 / Claude Code (cloud session 01TBisgkDngJeUEA18NxKjV6)
- Branch / PR: `claude/inkstitch-cli-setup-99ou31` (stacked on P0-2, not yet merged) / no PR yet
- Status: done
- What changed:
  - `docs/evidence/baseline/`: the five reference designs rendered at commit `aec56d5` with Ink/Stitch 3.3.0 — per design `.dst`, `.csv` (engine plan), `.plan.svg`, `.sim.png`, `stats.json`; plus `summary.md` (table), `summary.json`, `manifest.json` (versions + sha256 of each fixture), `README.md` (how to compare, known issues, when to re-record). 2.5 MB.
  - `tools/reference_designs.py render`: project/lock/svg work files now go to a temp dir; writes `manifest.json` and `summary.md`; renumbers the random ids the engine puts in the stitch-plan SVG (`object7309` → `object-n1`, references rewritten) so renders are byte-identical.
  - `tests/test_reference_designs.py`: `normalize_ids` unit test; `test_baseline_was_taken_from_the_current_fixtures` fails if a fixture changes without re-recording the baseline.
- How it was verified:
  - Two full renders compared file by file: all 27 output files byte-identical (manifest excluded — it carries the commit).
  - Numbers identical to the P0-2 render (plan: cap_logo 4874/6/3/2, small_lettering 1529/18/16/0, round_patch 9104/2/0/1, wide_shape 2627/3/0/2, tight_curves 1668/2/0/1 — stitches/jumps/trims/color changes).
  - Guard test fails when one color in `round_patch.svg` is changed by one digit (then restored).
  - Full suite: **1056 passed, 0 failed, 13 skipped, 2 xfailed** in 199 s (+2 vs P0-2: the id-normalizing test and the baseline guard).
- Lessons / gotchas for future agents:
  - The stitch-plan SVG from `preview generate` gets fresh random ids every run (`object…`, `use…`); without renumbering, every comparison shows the whole file as changed.
  - **For P1-5:** in `small_lettering` the engine's plan travels from "NY" to "EST" with an untrimmed jump, and the DST writer inserts a trim there on its own (plan 16 trims → DST 17, `sJs` → `sTJJJs`). So trim counts depend on the export format, not just the engine; check PES/JEF the same way.
  - DST jump counts in the baseline (e.g. wide_shape 298) are mostly long stitches split by the format, not travel — use the `plan` row.
- Follow-up tasks added to ROADMAP: none.
- Needs Ruky to test on a machine?: no.

### P0-4 — Audit
- Date / agent: 2026-12-09 / Claude Code (cloud session 01TBisgkDngJeUEA18NxKjV6)
- Branch / PR: `claude/inkstitch-cli-setup-99ou31` / no PR yet
- Status: done
- What changed: `docs/AUDIT.md` only (no code). Pipeline overview, 8 High / 7 Medium / 7 Low findings each with a reproduction, "checked and fine", a recommended top 3 for P1-6, and what wasn't covered.
- How it was verified: every High finding was reproduced by driving the CLI and decoding its output (probe dir in the session scratchpad); the density and pull-comp skill claims checked against SKILL.md line numbers and the 3.3 schema. No code changed, so the test suite is unaffected (last full run: P0-3, 1056 passed).
- Lessons / gotchas for future agents:
  - The worst bugs here are *silent*: unknown `--id` exports the whole design (H1); out-of-range values are clamped by the engine (`row_spacing -1` → 0.1 mm, 2.5× density, H3); broken satins export with exit 0 (H4). Always decode the output file and compare to a known answer.
  - SPEC.md §2.9 promises `validate static` range checks; they don't exist. Don't trust SPEC as a description of behavior without trying it.
  - **Correction to my P0-2 entry:** the `.xz` font files are *not* a second cause of P1-9 — `lettering.py` reads them (`_read_maybe_xz`); only the folder-layout lookup is wrong.
  - `preview stats` counts are right (they match the CSV plan); a surprising 4760 during probing came from my own `-1` row-spacing test, not a stats bug.
- Follow-up tasks added to ROADMAP: P1-11 (JSON errors for Click usage errors), P1-12 (README: libwayland-server0), P1-13 (Needs Ruky: relative paths), P1-14 (Needs Ruky: enable CI). Recommended P1-6 top 3: H1 unknown ids, H3 range checks, H4 engine warnings at export.
- Needs Ruky to test on a machine?: no. Needs Ruky to read AUDIT.md for the P0-6 gate.

### P0-5 — Upstream PR review
- Date / agent: 2026-12-09 / Claude Code (cloud session 01TBisgkDngJeUEA18NxKjV6)
- Branch / PR: `claude/inkstitch-cli-setup-99ou31` / no PR yet
- Status: done
- What changed: `docs/UPSTREAM_PRS.md` (6 open upstream PRs, each with a merge/skip recommendation and the evidence); `docs/evidence/P0-5/` (#27 vs main lettering renders). No code.
- How it was verified:
  - Open list + descriptions from the GitHub PR pages (6 open: #6, #19, #25, #26, #27, #57; 56 closed). Our `main` already contains upstream `main` (ef46565).
  - Every PR: `git merge-tree` against our main (all conflict except #57), `git cherry` (no commit already applied), `git grep` for each PR's key functions on main (none present).
  - #19: merged into a scratch worktree, resolved the one SPEC.md conflict, full suite 1037 passed / 0 failed.
  - #26: its own two regression tests pass on our main and fail on the code just before its fix — the bug is already fixed here.
  - #27: "Brooklyn NY" at 6 mm with main vs #27, decoded and drawn: B much better, N worse (fan wedges piling at junctions), Y similar.
- Lessons / gotchas for future agents:
  - **The checkout is shallow.** `git merge-base` against PR refs silently returned nonsense (my own claim commit) until `git fetch --unshallow origin`. Unshallow before any history comparison.
  - The GitHub API is not available for the upstream repo from this sandbox; `git ls-remote <url> 'refs/pull/*'` gives every PR's head (a `refs/pull/N/merge` ref means open and mergeable at last check), and the web-fetch agent reads titles/descriptions.
  - To test whether an old PR's fix is still needed, run its tests against both our main and the PR's base — a test that fails on the base and passes on main means "already fixed".
- Follow-up tasks added to ROADMAP: none yet — proposed P1-1a (merge #19) and P1-1b (port #26's tests) are in UPSTREAM_PRS.md for Ruky to approve at P0-6; #27 is input for P1-10, #25 for P4-6.
- Needs Ruky to test on a machine?: no. Needs Ruky's decisions at P0-6: approve #19 / #26-tests; #25 end style (can wait for P4-6); do you use Chroma `.rde` files (#6)?

### P0-6 — Gate: Ruky's decisions
- Date / agent: 2026-12-09 / recorded by Claude Code (cloud session 01TBisgkDngJeUEA18NxKjV6); decisions by Ruky
- Branch / PR: `claude/inkstitch-cli-setup-99ou31` / PR #4
- Status: done
- Decisions (Ruky's words in brackets):
  - Upstream PRs ["do what you think is best"] → as recommended in UPSTREAM_PRS.md: P1-1a merge #19; P1-1b port #26's tests only; #27 is input for P1-10; #57 skip.
  - Chroma ["I will touch chroma in the future"] → keep `tools/rde_to_inkstitch.py` maintained; #6 (ODI) deferred, revisit only for other brands' native formats.
  - P1-6 top 3 ["so far yes"] → P1-6a unknown ids (H1), P1-6b range checks (H3), P1-6c engine warnings at export (H4).
  - P1-13 / P1-14 ["use best judgement"] → P1-13 relative paths approved (backward compatible). P1-14 stays with Ruky: only the repo owner can enable Actions; do it after P1-8 + new P1-15 so the first run is green.
  - #25 slanted column ends ["wait"] → parked in P4-6; ask Ruky when it starts.
- Found while deciding: CI pins Ink/Stitch source v3.2.2 vs the 3.3.0 binary (→ P1-15). The Actions settings API is blocked from this sandbox, so whether Actions is disabled was inferred from "workflow active, zero runs ever".
- Follow-up tasks added to ROADMAP: P1-1a, P1-1b, P1-6a–c, P1-15; P1-13 un-gated; P1-14 now needs P1-8 + P1-15.
- Phase 1 is open. Next task by the rules: P1-1a.

### P1-1a — Merge upstream #19 (square pairing rungs for hand-edited satins)
- Date / agent: 2026-12-09 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10) (open one only when Ruky asks)
- Status: done
- What changed:
  - Merged upstream PR #19 (b02881a) unchanged as a merge commit: `trace/rungs.py pairing_rungs` / `pair_unpaired_rails`, `artifact/gate.py rail_node_count`, editor `set_path` adds rungs to rung-less satins with unequal rail node counts (result carries `rungs_added`), `tests/test_pair_rungs.py` (8 tests, incl. a binary-backed differential one).
  - SPEC.md conflict: kept our `gate` row (`--engine` text) and inserted #19's twist-risk explanation.
  - Starting-point comments on `PAIR_RUNG_STEP_MM` 2.5, `PAIR_RUNG_OVERSHOOT_MM` 0.3, `PAIR_RUNG_SQUARE_DEG` 20 (what each trades off, where it came from).
  - CLI skill: artifact `gate` row mentions twist risk and the automatic pairing rungs.
- How it was verified:
  - Engine readers #19 cites all exist in the 3.3.0 source: `lib/elements/satin_column.py` `rungs`, `_synthesize_rungs`, `rail_indices`, `TwoRungsWarning`.
  - `docs/evidence/P1-1a/hand_edited/`: a 4 mm arch edited through `apply_edits` so its rails have 13 vs 7 nodes. Engine zigzag slant off square, median: **59.8° before → 4.3° after** (31 rungs added); unedited control 0.0°; a slanted-rung control reads its known 26.6°. Looked at the whole-design plots: before sweeps diagonally along the arch, after matches the control.
  - Reference designs: all 26 rendered files byte-identical to the baseline (only the commit hash in summary.md differs) — expected, nothing there goes through the editor.
  - Full suite: **1064 passed, 0 failed, 13 skipped, 2 xfailed** (+8 = #19's tests; same 13 skips as P0-3).
- Lessons / gotchas for future agents:
  - `pyproject.toml` sets `addopts = "-q"`, so `pytest tests/ -q` is `-qq` and prints **no summary line**. Run plain `pytest tests/` (or `-o addopts=""`) to see the counts.
  - In a satin zigzag, half the stitches lean by one stitch spacing relative to the rungs (`atan(spacing/width)`, ~5.7° at 0.4 mm on 4 mm). A "slant" measurement must be read with that in mind — the square control's p90 is 5.5°, not 0°.
  - Evidence scripts must pass absolute paths to the CLI until P1-13 lands.
- Follow-up tasks added to ROADMAP: none.
- Needs Ruky to test on a machine?: optional — only matters if you hand-edit satins in the artifact editor. Drag/insert nodes on one side of a satin column, then check the stitch-plan overlay sews straight across instead of leaning; on fabric, a sewn edited column should look like an unedited one.

### P1-1b — Port upstream #26's regression tests
- Date / agent: 2026-12-09 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10) (open one only when Ruky asks)
- Status: done (P1-1 is now done too: P1-1a and P1-1b)
- What changed: `tests/test_satin_simplify.py` only — `KINKED_D` (a routed Lora "H" stem with a 0.1 mm rail kink and the rung auto_satin synthesized on it), `_crossings` helper, `test_rung_at_a_small_kink_still_crosses_both_rails`, `test_simplified_kinked_satin_still_renders` (binary-backed). From upstream 97b4fb1; none of its code.
- Adapted, not copied verbatim:
  - #26's `_subpaths` parsed raw M/L numbers; main's `simplify_satin_d` refits rails as beziers (`C`), so the helper now flattens through `artifact/gate.py flatten_path`. Without that the test would read control points as rail points.
  - #26 imported `_crossings` from `trace/satinize.py`, which main doesn't have; it lives in the test file, so the check is independent of the code under test.
  - Skipped #26's third test (`test_rails_still_simplified_away_from_rungs`) — not in the task, and main's `test_dense_arc_rails_shed_most_nodes` asserts the same thing.
- How it was verified:
  - Both tests pass on main. On main the kinked satin passes through **unchanged** (6 → 6 nodes): the guard that keeps it is `_rung_crossings_kept` (falls back to the original `d` when any rung/rail crossing count changes).
  - Mutation check: with `_rung_crossings_kept` forced to `True` (pytest plugin from the scratchpad, no source edit), the simplifier drops the kink node and **both tests fail** — the rung crosses a rail 0 times, and the engine returns an empty document (`XMLSyntaxError: Document is empty`), the exact upstream symptom. So the tests catch the bug on our code, not just on upstream's.
  - Full suite: **1066 passed, 0 failed, 13 skipped, 2 xfailed** (+2).
  - No stitch output changed (tests only), so no evidence folder or reference render.
- Lessons / gotchas for future agents:
  - When porting a test from an older branch, check the function it calls still returns the same shape of output (here: polylines → beziers). A test that parses the wrong format can pass for the wrong reason.
  - To prove a regression test still bites after the fix moved, mutate the current guard from a throwaway pytest plugin (`PYTHONPATH=<dir> pytest -p <module>`) instead of editing the source.
- Follow-up tasks added to ROADMAP: none.
- Needs Ruky to test on a machine?: no — tests only.

### P1-2 — Judge engine calls by output, not exit code
- Date / agent: 2026-12-09 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` (stacked on P1-1b, not yet merged) / no PR
- Status: done
- What changed:
  - New `engine_output.py`: `check_machine_file` (non-empty, decodes with pyembroidery, ≥1 stitch; write-only png/svg/txt just non-empty), `check_zip` (a file per requested format), `check_plan_svg` (`__inkstitch_stitch_plan__` present), `EngineOutputError` (subclass of `BinaryError`, exit 3) whose message ends with the engine's stderr ("Ink/Stitch says: …").
  - `binary.py`: `run_extension_full` also returns stderr; `run_extension` unchanged for every existing caller.
  - `export file` / `export zip` / `preview generate` / `preview stats`: checked before anything is written. `export file` payload gains `stitches` (decoded from the file); `export zip` gains `files`. `validate run`/`fix`: empty troubleshoot output is an error, not "ok".
  - SPEC (exit codes, §2.11, preview, §4.7 `EngineOutputError`), CLI skill, CLAUDE.md layout updated. `tests/test_raster.py` fakes now return a real plan layer.
- How it was verified:
  - Engine source: `inkstitch.py` exits 0 after `errormsg` for `InkstitchException`/XMLSyntaxError; `base.py no_elements_error`; `output.py`/`zip.py`/`stitch_plan_preview.py` effects.
  - Drove the CLI before and after on a nothing-stitchable SVG and a 37 mm square (table in `docs/evidence/P1-2/README.md`): 0-byte DST, SVG-saved-as-zip, empty zip, plan-less preview, 0-stitch stats all → exit 3 with the engine's reason, no file written; the square unchanged and decodes to 2281 stitches (the P0-1 known answer).
  - `tests/test_engine_output.py` (19 tests: checks, faked-engine commands, binary-backed differential). On the old code all 10 command-level tests fail.
  - Reference designs: 26/26 files byte-identical to baseline.
  - Full suite: **1085 passed, 0 failed, 13 skipped, 2 xfailed** (+19).
- Behaviour changes to know about: `preview stats` on a design with nothing stitchable now errors (exit 3) instead of returning 0 stitches; `export` no longer writes a file when the check fails. Exit code 3 and the JSON error shape are as before; the new `type` is `EngineOutputError`.
- Lessons / gotchas for future agents:
  - When nothing is stitchable, `zip` and `stitch_plan_preview` don't print nothing — inkex echoes **the input SVG**. A non-empty check isn't enough; check for what the result must contain.
  - Click's test runner mixes stderr into `result.output`; in `--json` error tests read `result.stdout`.
  - Many tests fake `tools_mod.run_extension` / `commands.*.run_extension` by name. Switching a call site to `run_extension_full` means moving those fakes (done here for preview; why tools was left for P1-17).
  - My probe script made a `work/` dir in the repo by using `$PWD` after a `cd`; keep probe output under the scratchpad with absolute paths.
- Follow-up tasks added to ROADMAP: P1-16 (`zip --png-realistic` gives the wrong PNG), P1-17 (tools drop the engine's reason), P1-18 (gate fill-method check skipped silently on engine failure).
- Needs Ruky to test on a machine?: no — no stitch output changed. You'll just see clearer errors: exporting a design with nothing stitchable now fails with Ink/Stitch's reason instead of producing an empty file.

### P1-3 — Fill pull compensation
- Date / agent: 2026-12-09 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` (stacked on P1-2, not yet merged) / no PR
- Status: done
- What changed:
  - No CLI code: the mined 3.3 schema already has `pull_compensation_mm` / `_percent` on `auto_fill` (tatami) only, matching the engine's `select_items`; `params set` writes them (two-value `"a b"` kept) and refuses them on contour fill.
  - `tests/test_differential_params.py::TestFillPullCompensation` (8 binary-backed tests): control is exactly the drawn 30 mm square; rows lengthen along the stitch angle only (0° → width, 90° → height); `"a b"` is per end; negative = identical plan to 0; percent scales with row length; `expand_mm` moves every side; contour fill ignores it.
  - `skills/embroidery-digitization/SKILL.md` §6: removed "Ink/Stitch has no fill pull comp — use negative `expand_mm`"; added a table of the three params by what they move, the engine facts (tatami only, negatives clamped, the ~0.13 mm rebuild), and a starting point with its reasoning. Fabric-table heading now says satins **and tatami fills**.
- No negative-`expand_mm` workaround existed in code; the `.rde` converter's positive `FILL_EXPAND_MM` closes gaps, which is the engine's intended use — kept.
- How it was verified: engine readers `lib/elements/fill_stitch.py` (650–680), `lib/stitches/tatami_fill.py` (`adjust_shape_for_pull_compensation`, `apply_pull_compensation`); measurements + picture in `docs/evidence/P1-3/`; full suite **1093 passed, 0 failed, 13 skipped, 2 xfailed** (+8).
- Lessons / gotchas for future agents:
  - **A fresh container uses the bootstrap schema until `schema extract` runs** (it lacks fill pull comp and many params, and every payload carries `schema_warning`). Run `INKSTITCH_SOURCE=$PWD/inkstitch python -m cli_anything_inkstitch schema extract` after setup. Tests are unaffected (they extract into an isolated cache).
  - Fill pull comp ≠ expand: pull comp moves row ends only (along the stitch direction); expand moves the whole outline. Don't swap one for the other.
  - Any non-zero fill pull comp adds ~row_spacing/2 per row end by itself (shape rebuild) — `0.01` is not "almost nothing", it's ~0.14 mm.
- Follow-up tasks added to ROADMAP: none. (The bootstrap schema lacking these params is by design — CLAUDE.md rule 2 forbids hand-extending engine facts.)
- Needs Ruky to test on a machine?: optional, worth doing when convenient — sew a tatami fill block butted against a satin border on cap twill with `pull_compensation_mm` 0 vs 0.15 and check whether the fill rows reach the border along the stitch direction. That gives the skill's starting number a real measurement.

### P1-4 — Density guidance from measurement
- Date / agent: 2026-12-09 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` (stacked on P1-3, not yet merged) / no PR
- Status: done
- What changed: docs only. `skills/embroidery-digitization/SKILL.md`: new §4 "Two density numbers" (average vs density-map peak, measured table by element type, how to read it); removed the "stitch count / area 0.6–1.5, > 2.0 over-stitched" rule (FAQ now points to spacing params + density-map hotspots); crest table's density column labelled as a density-map peak. `docs/evidence/P1-4/` (script, controls, results, area check picture).
- How it was verified:
  - Controls first: 37 mm tatami square area exact (1369 mm²), 1.62/mm² vs P0-1's 1.67; 30 × 4 mm satin 120 mm², 1.33/mm² vs ~1.25 estimated. Per-element renders sum to the baseline plan totals for all five designs.
  - Results: tatami + underlay 2.0–2.6/mm² average; 3–4 mm satins 1.9–2.6; satin lettering ~7.6 (narrow columns); plain 14 mm satin 0.6. Peaks 24–32 everywhere, including a single-layer default fill; `tools density-map` found zero hotspots on all five.
  - Looked at the lettering area polygons over the stitches before trusting the 7.6.
  - No code changed; last full suite (P1-3) 1093 passed.
- Lessons / gotchas for future agents:
  - "Density" means two different numbers here — say which. Average depends on stitch type and width; peak depends on cell size (0.5 mm) and is always ~10× the average.
  - A satin's average rises as it narrows (fixed penetrations per mm of length), so lettering always looks "dense" by average.
  - The reference designs have not been test-sewn; the skill says so next to the table. The only sew-out evidence for thresholds is the celtic patch (peak 32, clean).
- Follow-up tasks added to ROADMAP: none.
- Needs Ruky to test on a machine?: optional — if any reference design gets sewn (P3-7 plans the cap one), note whether any area puckers or cuts; that would put a real limit next to these numbers.

### P1-5 — Trims and color changes through DST / PES / JEF
- Date / agent: 2026-12-09 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` (stacked on P1-4, not yet merged) / no PR
- Status: done — no loss found, so nothing to fix; documented and pinned
- What changed: `tests/test_export_formats.py` (6 binary-backed tests on cap_logo: every planned trim/color change present in DST, PES, JEF at the same sequence point; JEF trims are 3 zero-jumps in the bytes; the default JEF reader's misreport pinned). `docs/evidence/P1-5/` (script, results, README). CLI skill export row: format notes + how to decode JEF. ROADMAP P2-1: JEF reader settings note.
- How it was verified: all five reference designs exported via the CLI to CSV/DST/PES/JEF and decoded; events matched by stitch index, not coordinates. Raw JEF byte count of `\x80\x02\x00\x00`×3 equals the plan's trim count (3, 16). Full suite **1099 passed, 0 failed, 13 skipped, 2 xfailed** (+6).
- Lessons / gotchas for future agents:
  - **Compare machine files by sequence position, not (x, y)**: PES uses its own origin; a coordinate match "lost" every PES event.
  - **pyembroidery's default JEF reader is wrong for Ink/Stitch files**: it drops the 3-zero-jump trim code and calls every jump > 3 mm a trim (279 phantom trims on wide_shape). Read with `{"trims": True, "trim_at": 3, "trim_distance": None}`.
  - PES adds a trim before each color change; all formats add one trim at small_lettering's untrimmed NY→EST travel.
- Follow-up tasks added to ROADMAP: none new (note added to P2-1).
- Needs Ruky to test on a machine?: **yes, when convenient** — sew `wide_shape` (the 14 mm plain satin) from DST and from JEF on your machine. Long stitches are stored as jump + stitch; if the machine is set to trim on long jumps it may cut the thread mid-satin. Tell us whether it did, and which machine/setting.

### P1-6a — Refuse unknown ids (AUDIT H1)
- Date / agent: 2026-12-09 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` (stacked on P1-5, not yet merged) / no PR
- Status: done
- What changed: `commands/_helpers.py require_ids` (names every missing id, `UserError`, exit 1; empty list still = whole design), called before the engine in `export file`, `preview generate`, `preview stats` and `tools.run_tool_core` (every engine tool: auto-satin, auto-run, convert-to-satin, satin-to-stroke, flip-satin, fill-to-satin…). SPEC §4.7 and the CLI skill note it. `tests/test_unknown_ids.py` (11 tests).
- Before (probed on wide_shape): `export file --id nope` → whole design (2627 st); `--id wide_fill --id nope` → nope silently dropped; `preview generate/stats` same; **`tools auto-satin --ids nope` re-routed the whole document (`changed: true`)**; other tools "no changes". Engine reason: `lib/extensions/base.py get_nodes` — no selection = every node.
- Already fine and left alone: `params set --id`, `element *`, `commands attach`, `suggest-rungs`, `shapes-to-satin` refuse; `params set --ids` reports bad ids per element in its payload (documented bulk behavior).
- How it was verified: probe before/after (all refuse after); tests patch the engine call to fail if reached and check the SVG is byte-identical; differential with the real binary: whole 2627 vs `--id wide_fill` 1473 stitches. On old code 10/11 tests fail. Full suite: 1109 passed + 1 flaky failure, then **1110 passed, 0 failed** on re-run.
- Lessons / gotchas for future agents:
  - Any engine call with ids: a missing id isn't an error to Ink/Stitch, it's "no selection" → whole document. For auto_satin/auto_run that means a full re-route.
  - `git stash push -- <paths>` including an untracked file fails (stashes nothing) — check `git stash list` before assuming old code is checked out.
- Follow-up tasks added to ROADMAP: P1-19 (flaky `test_dense_and_simplified_rails_stitch_the_same`).
- Needs Ruky to test on a machine?: no.

### P1-6b — Range-check param values against the engine's clamps (AUDIT H3)
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` (stacked on P1-6a, not yet merged) / no PR
- Status: done
- What changed: `schema/extract.py _engine_clamps` mines `engine_min`/`engine_max` (+ `engine_clamp_source` citation) from each reading property's clamp: 36 in v3.3.0. `schema/validate.py`: values past an engine clamp are refused (`params set`, `apply-preset`, artifact edits, param-writing tools); the old hand-picked `min`/`max` now only produce `range_warnings`. `validate static` now checks every stored value (`invalid_param_value` error / `unusual_param_value` warning), skipping the attribute that classified the element (legacy `fill_method="auto_fill"`). Bootstrap ranges that exclude the engine default are dropped (cross_stitch `fill_coverage` 0.1–1.0 refused the engine's default 50) and carried to renamed types (`tatami_fill` had no range at all). SPEC §2.4 validation + §2.9, CLI skill.
- Before: tatami `row_spacing_mm -1` / `0.05`, negative fill pull comp, `zigzag_angle 120` all written and silently clamped; `validate static` said `ok` on them.
- How it was verified: `tests/test_param_ranges.py` (28: AST shapes on synthetic source, mined facts from ./inkstitch, CLI refuse/warn, binary differential: row_spacing -1 ≡ 0.1 ≠ 0.4 and fill pull comp -0.5 ≡ 0 ≠ 0.5). `docs/evidence/P1-6b/` (clamp table, engine-behaviour table, before/after probe from a worktree of the old commit). Full suite **1139 passed, 0 failed, 13 skipped, 2 xfailed**. Reference renders byte-identical to baseline (no stitch output change).
- Lessons / gotchas for future agents:
  - Engine getters for `*_mm` params return px, so a bare `max(..., 0.01)` is 0.01 **px** (0.0026 mm); `0.1 * PIXELS_PER_MM` is 0.1 mm. Convert per getter (`_getter_scales_to_px`).
  - Every schema `min`/`max` was hand-written bootstrap carried forward, keyed by pre-3.3.0 type names, so renamed types silently lost them.
  - Tests isolate the cache dir → bootstrap schema unless a test extracts the real one (`mined_schema` fixture).
- Follow-up tasks added to ROADMAP: P1-20 (bootstrap fallback has no clamps), P1-21 (review the hand-picked usual ranges).
- Needs Ruky to test on a machine?: no.

### P1-6c — Engine warnings in the export payload (AUDIT H4)
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` (stacked on P1-6b, not yet merged) / no PR
- Status: done
- What changed: `engine_output.engine_check` runs `troubleshoot` over the export's own selection and parses the validation layer; never raises. `export file` / `export zip` add it to the payload as `engine_check` after writing (non-blocking, exit code unchanged); human mode prints one stderr `warning:` line, `--json` stays quiet on stderr; new `--no-engine-check` flag (backward compatible). SPEC §2.11, CLI skill export rows, CLAUDE.md layout.
- Before: the AUDIT H4 probe (one-rail satin + zero-area fill) exported with exit 0 / 999 stitches and nothing else.
- How it was verified: `tests/test_export_engine_check.py` (14: parser/failure modes with the engine faked, CLI payload/stderr/opt-out, binary differential: H4 probe → "Too narrow satin" + "Border crosses itself"; `--id good` → 0 issues; zip). `docs/evidence/P1-6c/` probe before/after on the H4 design and all 5 reference designs. Full suite **1153 passed, 0 failed, 13 skipped, 2 xfailed**. Reference renders byte-identical to baseline. Cost ~+1 s per export (cap_logo 2.9 vs 1.9 s).
- Lessons / gotchas for future agents:
  - Click's CliRunner mixes stderr into `.output`; any new stderr line on a success path breaks tests that `json.loads(r.output)` — keep `--json` mode stderr-quiet.
  - Troubleshoot issues carry position + `inkscape:label`, not the element id.
  - Our own reference designs carry engine warnings nobody saw (small_lettering 20).
- Follow-up tasks added to ROADMAP: P1-22 (triage reference-design warnings), P1-23 (map engine warnings to element ids).
- Needs Ruky to test on a machine?: no.

### P1-8 — vtracer 1.0 support
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` (stacked on P1-6c, not yet merged) / no PR
- Status: done (Ruky chose: port the code, don't pin)
- What changed: `trace/lineart.py trace_to_svg` uses `vtracer.convert_file(..., Config(clustering="bw", mode="spline"))` when `vtracer.Config` exists, else the 0.6 `convert_image_to_svg_py(colormode="binary")`. Comment in `build_px_document` on 1.0's relative commands / no translate. `pyproject.toml` range unchanged (`vtracer>=0.6`, comment added) — no dependency change. CLI skill row notes both versions work.
- How it was verified: old code under 1.0 fails the lineart end-to-end test (AttributeError), new code passes under both. `tests/test_lineart.py::TestVtracerVersions` (3, run without vtracer: API choice both ways; 0.6-style translate+absolute and 1.0-style relative/no-transform SVG build the same document). Measured on a richer test image (`docs/evidence/P1-8/`): IoU 0.6 vs 1.0 through our pipeline 0.9990 (11 px of ~10.5k), both ≈0.74 vs ink; measurement controls ink/ink=1.0, ink/3px-shift=0.524. `digitize-lineart` end to end: identical fills/strokes/tops/gate/684 stitches; DSTs differ in 11 records by 0.1 mm. Full suite **1156 passed, 0 failed** under both 0.6.15 and 1.0.0. Reference renders byte-identical.
- Lessons / gotchas for future agents:
  - PIL mode "1" images sum as 255 per pixel; mixing that with 0/1 counts gave a nonsense IoU — the ink-vs-ink / shifted-ink controls caught it.
  - Test a second dependency version side by side with `python -m venv --system-site-packages` + install the other version there; the editable package stays importable.
- Follow-up tasks added to ROADMAP: P1-24 (digitize-lineart silently drops small text while reporting gate_ok).
- Needs Ruky to test on a machine?: no — but if you trace your own line art on a new install, vtracer 1.0 is now fine.

### P1-9 — Shipped fonts found on Linux/Windows
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` (stacked on P1-8, not yet merged) / no PR
- Status: done
- What changed: `embroidery/lettering.py shipped_fonts_dir` mirrors the engine's reader (`lib/lettering/paths.py` → `lib/utils/paths.py get_bundled_dir`): `<extension>/fonts/src` beside `<extension>/bin` (Linux/Windows), then the macOS `Resources/fonts/src` walk it already had.
- How it was verified: `font fonts` 0 → 140 (before run from a worktree of the old commit); `font compose --font small_font --text "Ruky Caps"` → 15 elements, 1109 stitches, engine_check 0/0, whole plan rendered and inspected (`docs/evidence/P1-9/`). `TestShippedFontsLayout` (3, no binary: Linux, macOS, none). Full suite **1161 passed, 0 failed, 11 skipped** (2 fewer skips). Reference designs don't use shipped fonts, so not re-rendered.
- Lessons / gotchas for future agents: for any engine-bundled resource (fonts, tiles, palettes, symbols), resolve it the way `lib/utils/paths.py get_bundled_dir` does — the layout differs per OS.
- Follow-up tasks added to ROADMAP: none.
- Needs Ruky to test on a machine?: optional — on your Mac, `font fonts` should still list 140 (the macOS path is unchanged).

### P1-10 — text-to-satin twists "B" / "r" (diagnosed; blocked on Ruky's decision)
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10)
- Status: blocked — needs Ruky (unclaimed; no code changed)
- What was tried: rendered `Br` with routing / curve refit / one-pass each switched off — defect unchanged, so it is not downstream. Compared planned pairs to written paths per column — identical, so the defect is in `plan_text`'s junction cutting: B's upper-bowl column has its inner rail cutting across the letter (overlapping B0, 90° rung fan), the lower bowl splays at the waist, r's arm column runs a rail down inside the stem. The planner's check passes them (`_crossed` sees only consecutive rungs; overlap allowance 48 mm² on B). Built a top-layer self-crossing metric (per column, underlay stripped) and validated it on controls (plain satin 0, split 0, tight snake 4/809; with underlay left on it wrongly scored 1067 — fixed). Compared with Ink/Stitch's shipped `small_font` via `font compose`: 32/33 columns clean.
- Evidence: `docs/evidence/P1-10/` (README with options, plots, metric scripts).
- Lessons / gotchas for future agents:
  - Any stitch-crossing metric must strip underlay first: the top layer always crosses its own underlay.
  - `plan_text("B")` and `plan_text("Br")` plan different columns for the same B — compare plan vs output from the same call.
  - Before building lettering, check the 17 shipped fonts that reach ≤ 6.5 mm (`font fonts`: size_mm × scale[0]).
- Follow-up tasks added to ROADMAP: none yet — depends on Ruky's choice (options 1–3 in the evidence README).
- Needs Ruky to test on a machine?: no — needs a decision.

### P1-11 — JSON error shape for Click usage errors (AUDIT M4)
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10)
- Status: done
- What changed: `cli.py GroupedCLI.main` — with root `--json`, Click usage errors (missing required option, nonexistent `click.Path`, unknown option/command, bad type) print `{"error": {"type": "UsageError", "message", "usage"}}` on stdout + `error:` on stderr, exit 1. Without `--json`: unchanged (Click text, exit 2). SPEC §4.7, CLI skill error note.
- How it was verified: repro before (plain text, exit 2) / after; `tests/test_usage_errors_json.py` (9: five usage-error kinds, human mode unchanged, UserError unchanged, success/help/version, `--json` after the command name). Full suite **1170 passed, 0 failed**.
- Lessons / gotchas for future agents: usage errors are raised during parsing, before `Group.invoke` — an error shim in `invoke` never sees them; override `main`.
- Follow-up tasks added to ROADMAP: none.
- Needs Ruky to test on a machine?: no.

### P1-12 — README: Linux needs libwayland-server0 (AUDIT M7)
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10)
- Status: done
- What changed: README "Install (dev)": the Linux note (bundled `libgbm.so.1` links the system `libwayland-server.so.0`, not shipped; `apt-get install libwayland-server0`), the headless v3.3.0 install into the path binary discovery checks, and the optional engine-source checkout + `schema extract`.
- How it was verified: `ldd` on the bundled libs — only `libgbm.so.1` needs `libwayland-server.so.0` (owned by Debian `libwayland-server0`); other "not found" libs are optional and the engine runs without them, so they are not documented. Discovery path and `schema extract` checked in `binary.py` / `commands/schema_group.py`.
- Lessons / gotchas for future agents: `ldd` "not found" on a PyInstaller bundle overstates requirements — only document what an engine call was seen to fail without.
- Follow-up tasks added to ROADMAP: none.
- Needs Ruky to test on a machine?: no.

### P1-13 — Accept relative paths (AUDIT M5)
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10)
- Status: done (approved by Ruky at P0-6)
- What changed: `project.require_absolute` resolves relative paths and `~` against the working directory (`os.path.abspath`: collapses `..`, doesn't follow symlinks) instead of refusing; empty path → `UserError`. `to_absolute` alias. `ProjectFile.load/load_or_create` and `project_lock` now use the resolved value (they discarded it before); the REPL resolves its project once at start. SPEC §1/§2.1, CLI skill rule 4.
- How it was verified: probe — `document open --project p.json --svg design.svg` stores an absolute `svg_path`; export from a subdirectory with `../p.json` and the absolute path from `/` both work. `tests/test_relative_paths.py` (10). Full suite **1180 passed, 0 failed**. Backward compatible: every previously valid (absolute) path is unchanged.
- Lessons / gotchas for future agents: a validate-only helper whose return value callers ignore becomes a bug the moment it starts transforming — check every call site uses the return.
- Follow-up tasks added to ROADMAP: none.
- Needs Ruky to test on a machine?: no.

### P1-15 — CI engine-source pin v3.3.0
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10)
- Status: done
- What changed: `.github/workflows/ci.yml` both inkstitch checkouts `ref: v3.2.2` → `v3.3.0`.
- How it was verified: CI simulated locally (empty HOME/XDG → no binary, fresh caches; engine source at the pinned tag): v3.3.0 → 1106 passed, 0 failed, 85 skipped; v3.2.2 → 3 failed (P1-6b tests of 3.3.0-only facts). Python 3.10–3.12 not run here (3.13 local).
- Lessons / gotchas for future agents: simulate CI with `HOME=<empty dir>` + fresh `XDG_CACHE_HOME`: hides the user-dir binary and the extracted schema cache in one go.
- Follow-up tasks added to ROADMAP: none. P1-14 (Ruky enables Actions) is now unblocked — P1-8 and P1-15 are done.
- Needs Ruky to test on a machine?: no — but P1-14 needs you on GitHub.

### P1-16 — `export zip --png-realistic` sends the engine's realistic flag
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10)
- Status: done
- What changed: `commands/export.py zip`:
  - `--png-realistic` → `format-png-realistic=true` (cites `lib/extensions/zip.py`); it used to send `format-png`, pyembroidery's flat PNG.
  - New `--x-spacing-mm`; `--y-spacing-mm` default 0 → 100 (the engine's default).
  - A missing Inkscape is reported as a named `UserError`.
  - `engine_output.check_zip` requires `*_realistic.png`.
- How it was verified:
  - `tests/test_export_zip_png.py` (9 tests; 7 fail on the old code). This includes a real-engine differential: the x-spacing 30 vs 60 mm repeat widens the DST by 30 mm. A real-engine run with Inkscape checks the archive holds `*_realistic.png`.
  - Looked at both PNGs (`docs/evidence/P1-16/old_vs_new_png.png`).
  - Full suite: 1189 passed, 11 skipped. Reference plan CSVs are byte-identical to the baseline.
- Lessons / gotchas for future agents:
  - The realistic and simple PNGs shell out to Inkscape (`png_simple.generate_png`). The container has none by default; `apt-get install -y inkscape` (1.2.2) works.
  - `BinaryError` keeps only the first 500 characters of stderr, so the cause at the end of a traceback is lost.
- Follow-up tasks added to ROADMAP: P1-25 (`--y-repeats`, `--png-simple`, the DPI options are not exposed).
- Needs Ruky to test on a machine?: yes, briefly. `export zip --formats dst --png-realistic` on a machine with Inkscape; open the `_realistic.png`.

### P1-14 — GitHub Actions enabled on the fork
- Date / agent: 2026-12-10 / Ruky (recorded by Claude Code, cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: — / —
- Status: done (Ruky)
- What changed: Ruky enabled workflows on the fork's Actions tab. "Allow all actions" was already selected in Settings → Actions → General.
- How it was verified: not yet. PR #6's merge commit on main had 0 check runs, so Actions was off then. The first PR to main is the proof that it is on now. Agents can't read the Actions API through the session proxy (403), so check the PR's checks list instead.
- Lessons / gotchas for future agents: "Allow all actions" in Settings is not enough on a fork; the Actions tab has its own enable button.
- Needs Ruky to test on a machine?: no

### P1-10 — text-to-satin: catch stacked columns, fall back, point to shipped fonts (options 2 + 3)
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10)
- Status: done (Ruky chose 2 + 3; option 1 → P1-26)
- What changed:
  - `trace/glyph_columns.py`: new `column_shape`, `stacked_columns`, `flag_stacked`, and `STACKED_SHARE_MAX` 0.35 / `STACKED_MIN_OVERLAP_MM2` 0.5, both with measured reasoning. `plan_text` and `_plan_merged` fail a letter with a column stacked on another.
  - `tools text-to-satin`: adds `stacked_share` and a stderr warning in human mode that names the letter and suggests `font compose`.
  - Skills: small-lettering guidance (shipped fonts first).
  - Fixture `small_lettering.svg` rebuilt.
- How it was verified:
  - Each "B" column sewn separately with underlay off: the defect is two columns over the bowl.
  - Survey of 1,116 glyph plans in 10 fonts; 22 of the 23 flagged glyphs inspected by eye, all real defects; misses documented.
  - `tests/test_stacked_columns.py` (20 tests, with synthetic and font controls, plus an engine differential).
  - Full suite: 1209 passed.
  - small_lettering: the "B" is now fill, nothing else moved; the other 4 designs' CSVs are byte-identical.
- Lessons / gotchas for future agents:
  - `reference_designs.py render` reads the committed fixture SVGs, so a change to a tool that builds them shows up only after `build <name>`. A rebuilt fixture trips `test_baseline_was_taken_from_the_current_fixtures` (re-baseline in its own commit).
  - I first committed with `pytest … | tail && git commit`. `tail` exits 0, so a failing suite committed anyway; fixed in the next commit. Check pytest's own exit code.
  - An existing test asserted a defective plan was OK (DejaVu "E" at 20 mm, stem fanned across the arm). Look at what a test pins before trusting it.
  - Serif tucks look like stacking by share alone; the area gate separates them.
  - The planner is not translation-invariant (P1-27).
- Follow-up tasks added to ROADMAP: P1-26 (option 1 with pass rules), P1-27 (position-dependent planning), P1-28 (duplicate skill row).
- Needs Ruky to test on a machine?: optional. Run `python tools/reference_designs.py build small_lettering` (or text-to-satin "Brooklyn NY" at 6 mm in DejaVu Sans Bold) and sew it; the "B" is now a tatami fill. Compare against the same text in `small_font` via `font compose`.

### P1-7 — Phase 1 gate: reference designs vs baseline
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4); Ruky approved running it ("Ok")
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10)
- Status: done
- What changed: no code. `docs/evidence/P1-7/`.
- How it was verified:
  - The committed fixtures render byte-identical to the baseline (all 5 designs: CSV, DST, plan SVG).
  - Rebuilt with today's tools, only small_lettering changes: the P1-10 "B" fill, 1529 → 1527 stitches. I looked at the whole design.
  - Engine warnings: cap_logo 3, round_patch 1, small_lettering 20 (17 rebuilt), others 0.
- Lessons / gotchas for future agents:
  - The safety check refuses `rm $var/...`; write `"${var:?}"`.
  - Byte-identical render files were pruned from the evidence to keep the repo small (each full render is about 2.5 MB).
- Follow-up tasks added to ROADMAP: P1-29 (Needs Ruky: rebuild fixtures and re-baseline).
- Needs Ruky to test on a machine?: no

### P1-29 — Rebuild reference fixtures, re-record the baseline
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4); Ruky approved ("Yes")
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10)
- Status: done
- What changed:
  - `docs/evidence/baseline/` moved to `docs/evidence/baseline-P0-3/`, with a "superseded" note.
  - Fixtures rebuilt (`reference_designs.py build`): only `small_lettering.svg` changed, its "B" now a fill (P1-10).
  - Baseline re-recorded (`render --out docs/evidence/baseline`); its README says what changed and where the old one is.
- How it was verified:
  - 4 designs' CSVs are byte-identical to the P0-3 baseline.
  - small_lettering's CSV is byte-identical to the P1-7 gate's rebuilt render.
  - `test_reference_designs.py` (fixture-hash guard included) and `test_stacked_columns.py` pass.
- Lessons / gotchas for future agents: compare new work against `docs/evidence/baseline/` (the Phase 1 output). Folders P0-3 to P1-7 refer to `baseline-P0-3/`.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P1-17 — `tools *` passes on the engine's reason
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10)
- Status: done
- What changed:
  - `commands/tools.py run_tool_core` uses `run_extension_full`. Engine stderr goes into the payload as `engine_message` and into the no-change `note`.
  - Tests that faked `tools_mod.run_extension` now patch `run_extension_full` through `tests/engine_fakes.py`.
  - SPEC §2.8 and the CLI skill updated.
- How it was verified:
  - The engine run directly shows the errormsg on stderr with exit 0 and empty stdout.
  - `tests/test_tools_engine_message.py`: 5 tests, a real-engine differential among them; 4 of the 5 fail on the old code.
  - Full suite: 1214 passed, 11 skipped (pytest's own exit code 0).
  - Reference renders are byte-identical to the baseline.
- Lessons / gotchas for future agents:
  - Run directly, the binary needs `INKSTITCH_OFFLINE_SCRIPT=true`, and a document with no `inkstitch_svg_version` makes it want a display.
  - A first tool run after `document open` returns the version-upgraded document even when the tool did nothing (P1-30).
  - `extra_payload`'s truthiness doubles as "pre-processing changed the doc", so don't add report fields to it.
- Follow-up tasks added to ROADMAP: P1-30.
- Needs Ruky to test on a machine?: no

### P1-18 — gate fill-method check: "not checked" instead of a silent pass
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10)
- Status: done
- What changed: `artifact/gate.py` `plan_hash` returns a reason on failure. A failed render adds a `fill_method_not_checked` warning (engine stderr or exception text). SPEC gate row and the CLI skill updated.
- How it was verified:
  - `tests/test_gate_fill_method_not_checked.py` (6 tests; 4 fail on the old code, 1 runs a non-existent binary unmocked, 1 runs the real engine).
  - Full suite: 1220 passed.
- Lessons / gotchas for future agents: `check_ignored_fill_methods` imports `discover`/`run_extension_full` inside the function, so patch them on `cli_anything_inkstitch.binary`.
- Follow-up tasks added to ROADMAP: P1-31 (no-binary case).
- Needs Ruky to test on a machine?: no

### P1-19 — flaky `test_dense_and_simplified_rails_stitch_the_same`: not reproduced
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10)
- Status: ⚠ blocked: not reproducible; unclaimed
- What changed: nothing in code.
- What was tried:
  - 3 back-to-back full-suite runs: 1220 passed each.
  - 32 runs of `TestStitchPlanEquivalence` in 4 parallel workers sharing the engine's on-disk stitch-plan cache: 0 failures.
  - About 10 more full runs during P1-6b … P1-18: all passed.
  - Measured the margin: dense and simplified both give 60 stitches (ratio 1.0), so failing needs at least 3 stitches of difference, an empty plan or an engine crash.
  - Read the engine's cache (`lib/utils/cache.py`): one diskcache per user, cleared wholesale when `check()` warns. The key (`lib/elements/element.py get_cache_key`) covers params, parsed path, style and the previous stitch, so it was not shown to be the cause.
- Lessons / gotchas for future agents: when a test fails once, save its output before re-running; P1-6a didn't, and the cause can't be recovered now. Leading guess: memory pressure in that period (the suite was OOM-killed in the foreground then).
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P1-20 — engine clamps ship with the package
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10)
- Status: done
- What changed:
  - `schema extract --write-clamp-table` (new, optional flag) writes the mined clamps to `schema/engine_clamps.json`, which is shipped in the wheel. 122 clamps for v3.3.0.
  - `bootstrap_schema()` merges them into the params it lists (30 of them) and records `source.engine_clamps_from`.
  - SPEC §2.4/§3.2 and the CLI skill updated.
- How it was verified:
  - `tests/test_clamp_table.py` (12 tests): the shipped table equals a fresh extraction; on the bootstrap schema `params set --row-spacing-mm 0.05` is refused (before: written silently); `validate static` flags it.
  - `pip wheel .` contains the JSON.
  - Full suite: 1232 passed, 11 skipped, 2 xfailed (pytest exit code 0).
- Lessons / gotchas for future agents: the bootstrap schema refuses params it doesn't list, so clamps on those (fill pull comp, `zigzag_angle`) were never reachable there. Only the 30 listed ones were the gap. When moving to a new Ink/Stitch release, re-run `schema extract --write-clamp-table` or the staleness test fails.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P1-21 — usual ranges reviewed
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10)
- Status: done
- What changed:
  - Every hand-picked usual range in `schema/bootstrap.py` now has its reason beside it.
  - 10 ranges tightened (e.g. fill `max_stitch_length_mm` 0.1–10 → 1.5–7).
  - `fill_coverage`'s range dropped (wrong unit).
  - Ripple ranges marked unreviewed.
  - SPEC and the CLI skill updated.
- How it was verified:
  - `docs/evidence/P1-21/measure.py` measured engine output at each value, against known-answer controls.
  - `tests/test_usual_ranges.py` (24 tests).
  - No reference design gains a warning.
  - Full suite: 1256 passed, 11 skipped, 2 xfailed (pytest exit code 0).
- Lessons / gotchas for future agents: a test SVG declaring `inkstitch_svg_version` 3 gets `max_stitch_length_mm=3` stamped on its fills by the engine (`lib/update.py _update_to_four`), so "default" measures 3 mm, not 4. Declare version 4 in measurement fixtures.
- Follow-up tasks added to ROADMAP: P1-32 (wrong bootstrap defaults/types; ripple ranges).
- Needs Ruky to test on a machine?: no, though the bounds are starting points until a sew-out (P3-7) confirms them.

### P1-22 — reference-design engine warnings: all harmless
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10)
- Status: done
- What changed: no builder change. `tests/test_reference_designs.py::test_engine_warnings_are_the_accepted_set` pins the 21 accepted warnings, with each verdict stated next to the set.
- How it was verified:
  - Each warned element was rewritten into the form its warning asks for (closed rail broken at the start node, implied rungs drawn in, dangling rung extended) and rendered by the engine. Plans were identical across the whole design: no penetration moves more than 0.001 mm.
  - Control: sliding a rung 1 px changes the plan.
  - Two-rung rails checked against the engine's longest-two rule.
  - Whole-design renders inspected by eye.
  - Full suite: 1261 passed, 11 skipped, 2 xfailed (pytest exit code 0).
- Lessons / gotchas for future agents:
  - An element rendered alone (`stitch_plan_svg(ids=[…])`) can differ from the same element in the design in its opening tie-in, so compare whole designs.
  - The engine's rung-intersection validation is stricter than shapely on a rung that ends exactly on a rail node, while stitching still uses that rung.
- Follow-up tasks added to ROADMAP: P1-33 (ring seam tail).
- Needs Ruky to test on a machine?: no

### P1-23 — engine warnings name their element
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10)
- Status: done
- What changed:
  - New `svg/issue_owner.py`: troubleshoot position → element geometry in engine px space; ties settled by re-running troubleshoot on each tied element alone.
  - `validate run` and export `engine_check` issues now carry `id` (or `id: null` + `id_candidates`).
  - SPEC and the CLI skill updated.
- How it was verified:
  - `docs/evidence/P1-23/ground_truth.py`: per-element troubleshoot runs as truth on all 5 reference designs. 21/21 issues traced to the right element; geometry alone 0 wrong, 5 ties, all settled by the engine.
  - `tests/test_issue_owner.py` (13 tests, including a mm-unit document with a transformed group, with a raw-coordinates control).
  - Full suite: 1274 passed, 11 skipped, 2 xfailed (pytest exit code 0).
- Lessons / gotchas for future agents: a fill's area contains every point of a letter on top of it, so geometry alone can't separate them. The engine's own per-element run can. The tie-breaking runs cost about 1–2 s each; the full suite went from ~290 s to ~375 s because export tests now pay for them.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P1-24 — digitize-lineart reports ink it did not stitch
- Date / agent: 2026-12-10 / Claude Code (cloud sessions; started in 01TBisgpV3oh4rCq2wWo73Z4, finished in a follow-up session)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10)
- Status: done
- What changed:
  - `trace/lineart.py uncovered_ink`: judges each ink pixel against the strokes (registered onto the medial axis), groups leftovers, reports patches ≥ 1 mm² that reach more than a line width past stitched ink.
  - `tools digitize-lineart` payload: `uncovered_ink: [{bbox_mm, area_mm2}]` and `coverage_ok`; human-mode stderr warning; overlay paints uncovered ink magenta. `gate_ok` unchanged (report, not block).
  - CLI skill row updated.
- How it was verified:
  - `docs/evidence/P1-24/coverage_controls.py`: the test image is drawn from code, so each shape's pixels are known. base reports only the text, no_text nothing, text_free only the text.
  - base_2x reports the text and 47.6 mm² of the eye outline. Checked on the exported DST (`preview stitch-sim`): that half of the ellipse really is not sewn (cause: P1-35).
  - `tests/test_lineart.py`: `TestUncoveredInk` (10 synthetic-raster tests), `TestUncoveredInkOnTheCommand` (real engine, with/without text), and the existing end-to-end test now asserts a clean drawing reports nothing.
  - Full suite: pytest exit code 0 (1285 passed, 12 skipped, 2 xfailed; every skip is a missing fixture, Inkscape or stitchpilot).
- Lessons / gotchas for future agents:
  - The WIP note called base_2x a false positive. It was a true one: look at the sewn file before tuning a detector to stay quiet.
  - An area threshold in mm can't separate corner nubs from dropped marks: the same nub is 1 mm² at 50 mm and 4 mm² at 100 mm. Reach past stitched ink, relative to line thickness, separates them (nubs ≤ 1x, dropped letters ≥ 3.5x).
  - `pyproject` sets `addopts = "-q"`, so `pytest -q` prints no pass/fail summary line; check the exit code or pass `-o addopts=""`.
- Follow-up tasks added to ROADMAP: P1-35 (step-5 alignment deletes real strokes at higher resolution).
- Needs Ruky to test on a machine?: no

### P1-35 — digitize-lineart step 5 measures, not snaps
- Date / agent: 2026-12-10 / Claude Code (cloud session, follow-up to P1-24)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10)
- Status: done
- What changed: `lineart.stroke_offset` registers the centerlines onto the ink's distance field; step 5 of `tools digitize-lineart` applies that measured offset instead of matching bboxes. `uncovered_ink` shares the helpers.
- How it was verified:
  - Probe (`docs/evidence/P1-35/probe_offset.py`): before step 5 the engine's strokes already sat on the ink's centerline (10.5 px for a 6 px line after an 8 px margin). The measured offset is (0, 0) on all four control images.
  - base_2x: spurs removed 4 → 0; eye outline unstitched 55.6% → 0.0%; only the text reported. Whole sewn designs inspected (`preview stitch-sim`).
  - New and extended tests fail on the old step 5 and pass now.
  - Full suite: 1287 passed, 12 skipped (same environmental skips as P1-24), 2 xfailed (pytest exit code 0).
- Lessons / gotchas for future agents: "position must be measured" was right, but a bbox is the wrong measurement for centerlines, which sit half a line width inside their ink.
- Follow-up tasks added to ROADMAP: P1-36 (recovery pass stitches a chord across a thick ring).
- Needs Ruky to test on a machine?: no

### CI on main — first full CI run of the Phase 1 work
- Date / agent: 2026-12-10 / Claude Code (cloud session, follow-up to P1-24/P1-35)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #8 (merged 2026-12-10), then this entry's PR
- Status: done
- What changed:
  - PR #8: `tests/test_pair_rungs.py` imported `from tests.test_artifact_gate`. CI runs plain `pytest`, which puts `tests/` on `sys.path`, not the repo root, so collection failed on every job and PR #7 merged with no test run on CI. Now `from test_artifact_gate import make_project`, like `tests/test_engine_gate.py`.
  - `.gitattributes`: reference fixtures `-text`. On PR #8's CI, Linux py3.10–3.12 passed; Windows failed only `test_baseline_was_taken_from_the_current_fixtures` ("cap_logo.svg changed since the baseline") because the Windows checkout converted the fixtures to CRLF.
- How it was verified: plain `pytest` on test_pair_rungs.py fails before, 8 passed after. The Windows fix can only be confirmed on CI.
- Lessons / gotchas for future agents: run plain `pytest` (as CI does), not only `python -m pytest`, which adds the working directory to `sys.path` and hides bad imports. A test that hashes files breaks on Windows checkouts unless `.gitattributes` keeps them byte-exact.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P1-28, P1-25, P1-36, P1-27 — Phase 1 batch (roadmap thread)
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #10
- Status: done
- What changed:
  - P1-28: duplicate `text-to-satin` row removed from the CLI skill.
  - P1-25: `export zip` gains `--y-repeats`, `--png-simple`, `--png-simple-line-width-mm`, `--dpi-realistic`, `--dpi-simple` (names and defaults from `lib/extensions/zip.py Zip.__init__`); `check_zip` requires `*_simple.png` when asked. SPEC and skill updated.
  - P1-36: the recovery pass skips ink components thicker than its 9 px band (`RECOVER_MAX_HALF_PX`), so a thick ring is no longer "recovered" as a chord.
  - P1-27: `plan_text` plans each glyph in its own font frame and moves the result into place.
  - `tests/test_flat_joints.py` had a second `from tests.` import (only reached with the engine installed).
- How it was verified:
  - P1-25: real-engine differentials (`TestRealEngineP1_25`): y spacing moves the second row only with 2 rows; doubling DPI doubles the PNG; thicker line width puts more thread on the canvas (also checked by eye). Inkscape was installed in the container for this (`apt-get install inkscape`).
  - P1-36: controls unchanged at 1x; base_2x recovers only the tick; whole sewn design checked (`docs/evidence/P1-36/`).
  - P1-27: B plans identically at five positions; small_lettering letters keep pass/fail (`docs/evidence/P1-27/`).
  - New tests fail on the old code.
- Lessons / gotchas for future agents:
  - With Inkscape installed, tests that skipped before (realistic render) run too.
  - The lettering planner is numerically sensitive to translation. Plan in a fixed frame and move the result, or the same glyph can plan differently.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P1-30, P1-31 — document version stamp, "changed", gate without engine
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #10
- Status: done
- What changed:
  - P1-30: `document open` stamps a new document with the engine's current `inkstitch_svg_version` (4; pinned to `lib/update.py` by `tests/test_svg_version.py`), written as `inkstitch:inkstitch_svg_version` like the engine's. Unversioned documents that already carry params keep 3 (legacy). When several stamps exist, the engine-written one is kept. Tools judge `changed` by the art outside `<metadata>` and list metadata the engine wrote as `engine_metadata_written`.
  - P1-31: with no binary, the gate gives one design-level `fill_method_not_checked` warning instead of nothing.
- How it was verified:
  - Found while reproducing P1-30: the old stamp (3) made the engine run its 3 → 4 update on every new document, which writes `max_stitch_length_mm="3"` onto fills. Differential test: open → `params set auto_fill` → export sews at most 3.0 mm with the old stamp and 4.0 mm now.
  - A tool that does nothing on a fresh document now reports `changed: false`; a real engine edit (control) still reports `changed: true`.
  - Full suite: 1307 passed, 11 skipped, 2 xfailed; the one failure was a faked-engine test that echoed the unchanged document and expected `changed: true`. It now sends a real edit, and a new test pins that an echo is no change.
- Lessons / gotchas for future agents:
  - The committed reference fixtures carry version 3, so baselines don't move. Rebuilding them now stamps 4, so their fills would sew at the engine's 4 mm default instead of 3 mm. Expect that if P1-29-style rebuilds happen again.
  - The engine reads the first `inkstitch_svg_version` in document order and writes its own namespaced one, so stale plain stamps make it re-run its update forever.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no, but new designs now sew fills at 4 mm max stitch length (the engine's default) where they used to get 3 mm.

### P1-32 — mined param table; stitch types the engine never reads
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #11
- Status: done
- What changed:
  - `schema/engine_params.json` (new, written by `schema extract --write-clamp-table` next to the clamp table): type, default, unit, value_kind, options/enum/labels and gui_text of every param the bootstrap schema lists, mined from the engine. `bootstrap_schema()` lets it win over the hand values. Fixes e.g. auto_fill max stitch 3.0 → 4.0, running stitch length 1.5 → 2.5, cross_stitch fill_coverage float 1.0 → int 50, `ties` boolean → dropdown index, guided_fill_strategy labels → index.
  - `range_warnings` now also checks list-valued params (`value_kind` multi_float/multi_int). It skipped them before, also on the extracted schema, so a 0.3 mm running stitch never warned.
  - Ripple usual ranges reviewed by measurement: line_count has no fixed range (line spacing = shape size / count); exponent 0.5–2.0; skip_start/skip_end min 0, no max. `params set` warns when skip_start + skip_end >= line_count, because the engine then drops both (`lib/stitches/ripple_stitch.py _adjust_skip`).
  - Stitch-type definers: `legacy_fill` now writes `fill_method="legacy_fill"` (was `auto_fill="False"`), `manual_stitch` writes `stroke_method="manual_stitch"` (was `manual_stitch="True"`), in bootstrap and the extractor map. Switching type strips those pre-v4 attrs. `classify` recognises `stroke_method="manual_stitch"`.
  - Removed the invented `cross_stitch_half` type; half crosses are `cross_stitch` + `cross_stitch_method half_cross` (added to the bootstrap).
- How it was verified:
  - Shipped table equals a fresh extraction; every bootstrap param's contract equals the extracted one.
  - Plan differentials with the engine: `--stitch-type legacy_fill` and `manual_stitch` used to sew exactly the default tatami / running stitch on a new document; now legacy fill equals the engine's own `fill_method="legacy_fill"` plan, and manual stitch puts needles only on the path nodes. `fill_method="cross_stitch_half"` sews exactly tatami; half_cross differs.
  - Ripple measurement has a known-answer control (defaults: 10 turns, ~1 mm apart). The first version clustered radii into rings, failed its control (3 rings), and was replaced after plotting the plan: a closed ripple is one spiral.
  - New tests fail on the old code.
- Lessons / gotchas for future agents:
  - Since P1-30 stamps new documents as version 4, any attribute only `lib/update.py` reads is now dead on new documents. `legacy_fill` broke that way in PR #10; `manual_stitch` was already dead (its update runs only for versions 1–2).
  - A test document born with inkstitch attrs and no version is stamped 3 and gets 3 mm fills, so differential tests should carry a version 4 stamp.
- Follow-up tasks added to ROADMAP: P1-37 (`bean_stitch` writes a stroke_method the engine does not know).
- Needs Ruky to test on a machine?: no

### P1-33 — ring seam tie-in tail (checked: not a defect)
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #12
- Status: done (no code change)
- What changed: `tests/test_ring_seam.py` (guard: the cap_logo and round_patch rings keep every needle drop, locks included, between their rails); evidence in `docs/evidence/P1-33/`.
- How it was verified: radius of every ring needle drop in the engine's plan against the rail radii known by construction (control: max and min radius equal the outer and inner rail to 0.02 mm). Zoomed plan render around the seam.
- Lessons / gotchas for future agents: at 2 px line width, a whole-design render can make a stitch on a circle's extreme point look like it sticks out past its neighbours. Measure radii before calling it a tail.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P1-34 — faster warning attribution
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #12
- Status: done
- What changed: `svg/issue_owner.py attribute` narrows geometric ties before any confirming troubleshoot run: (a) drops candidates whose engine classes cannot raise the message, using `schema/engine_warnings.json`, mined from `lib/elements/*.py` by `extract_warning_owners` and written by `schema extract --write-clamp-table`; (b) prefers an element whose outline carries the point over one whose area contains it. `narrow=False` keeps the P1-23 behaviour, which the P1-23 evidence script now uses.
- How it was verified: `docs/evidence/P1-34/attribution.py` against the per-element known answer: 0 wrong and 0 unresolved of 21, with confirming runs down from 8 to 2. Unit tests cover both directions: a satin message drops the fill under it, and a fill-only message at the same point drops the satin. The shipped table is pinned to a fresh extraction.
- Lessons / gotchas for future agents: a satin ring's closed rails count as an area in `_geometry`, so everything inside the ring "lies on" the ring. The outline-only view (b) is what separates them.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P1-37 — bean_stitch wrote a stroke_method the engine does not know
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #12
- Status: done
- What changed: `--stitch-type bean_stitch` writes `bean_stitch_repeats="1"` (bootstrap and extractor map) instead of `stroke_method="bean_stitch"`, and keeps a non-zero repeat count the element already has. `classify` calls a running stroke (no stroke_method, `running_stitch`, or the old `bean_stitch`) with any non-zero repeats a bean stitch, otherwise a running stitch. Switching type strips the old `stroke_method="bean_stitch"`. The bootstrap bean type also gained `ties`, like running_stitch, since a beaned running stitch now classifies as bean. SPEC updated.
- How it was verified: plan differential: `--stitch-type bean_stitch` equals the engine's own `bean_stitch_repeats="1"` plan and differs from the running stitch; the old `stroke_method="bean_stitch"` alone sews exactly the running stitch. New tests fail on the old code.
- Lessons / gotchas for future agents: a first guess at a bean point-count formula (1 + 3(n-1)) was wrong because of lock stitches. Compare against the engine's own direct encoding instead.
- Follow-up tasks added to ROADMAP: none
### P1-26 — junction search for failed satin letters
- Date / agent: 2026-12-10 / Claude Code (cloud session, P1-26 thread)
- Branch / PR: `claude/project-thread-p8at56` / PR #14
- Status: partly done (rules 1, 3, 4 met; rule 2 not met literally; rule 5 shows the "B" waist still tangles)
- What changed:
  - `planner/autostrokes.py letter_strokes(choices=, options_out=)`: a junction can be cut another way: a named pair of ends runs through, or none does (a corner). With neither argument the planner is unchanged.
  - `trace/glyph_columns.py plan_text(search_junctions=True)`: a letter that fails is re-planned with each junction cut every other way (one, then two junctions, at most 160 plans). A re-cut is kept only if it passes the unchanged checks (flat_check, flag_stacked) and a quality gate (`plan_quality`, `_search_gate`): each of six measures at or under the 90th percentile of the 1,135 survey plans that already pass. A passing letter is never searched.
  - CLI skill: the text-to-satin row mentions the re-cut and its payload keys.
- How it was verified:
  - Survey (10 fonts × 62 chars × 6/4 mm, re-run on main first): 84 → 59 failing, 0 newly failing. I looked at all 25 re-cut letters; 6 are weak, and they are named in the evidence README.
  - The checks alone let 61 re-cuts through, many plainly wrong when drawn, which is why the gate exists. Each gate measure was added after a re-cut I looked at, or rule 3, caught a bad one.
  - Rule 3: 9 letters changed at 10/20/30 mm. None got worse; DejaVu Q 20 mm 44 → 0 top-layer crossings.
  - small_lettering: every non-loop column 0 crossings except one pull-comp crossing in the 4 mm "E". Ring seams were checked against a perfect-annulus control (same 4 crossings), lock stitches against ties off. Whole design looked at before and after.
  - Full suite: 1343 passed, 15 skipped, 2 xfailed. New `tests/test_junction_search.py` includes an engine differential.
- Lessons / gotchas for future agents:
  - The flat check's bare rule counts only "sewable" area, so thin serif letters pass with whole arms bare. Don't treat `plan_ok` as "looks right".
  - The stacked detector skips a column that comes out on both sides of another ("a crossing"), so a Q tail laid along the ring and out the other side passes it.
  - Top-layer crossings with ties on include the tie-in. Measure with `docs/evidence/P1-26/strip_measure.py --no-ties`.
  - The reference fixture was not rebuilt. Rebuilding makes small_lettering's "B" satin (1533 → 1546 stitches), and that needs a P1-29-style re-baseline.
- Follow-up tasks added to ROADMAP: P1-26a (seam crossings in loops, Needs Ruky), P1-26b (B waist between-column tangle, other weak re-cuts).
- Needs Ruky to test on a machine?: no

### P1-26b — the "B" waist: join split bowl pieces
- Date / agent: 2026-12-10 / Claude Code (cloud session, P1-26 thread)
- Branch / PR: `claude/project-thread-p8at56` / PR #14
- Status: done (P1-26c follow-up for letters that pass as planned)
- What changed:
  - `glyph_columns._join_text_seams` (plan_text `join_seams=True`): in a letter the junction search re-cut, strokes split at a hard seam (`column_checks.seams`) are chained, re-planned with plan_text's steps, and the joined columns' rails are laid on the outline. The result is kept only if every check and the gate pass, with fewer hard seams and no more fans. This is plan_shapes' existing artwork join, applied to text.
- How it was verified:
  - A whole-letter crossing count (within + between columns, underlay and ties off) sees the tangle: DejaVu Sans Bold "B" 6 mm 79 → 41; all its columns 0. Sewn render and whole small_lettering looked at: only the B changes.
  - Allowed on all letters, the join helped 18 of 19 and hurt Caladea "c" (4 → 19). No plan-level measure separated it; a zigzag estimate failed its engine control 5/19. So the join is limited to re-cut letters.
  - Survey unchanged (59 failing, none newly failing); 10/20/30 mm: nothing new changes. Full suite: 1364 passed, 15 skipped, 2 xfailed.
- Lessons / gotchas for future agents:
  - Within-column crossing counts move when the number of columns changes: joining two columns turns between-column crossings into within-column ones. Compare whole-letter counts for such changes.
- Follow-up tasks added to ROADMAP: P1-26c.
- Needs Ruky to test on a machine?: no

### P2-1 — validate decode
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #13
- Status: done
- What changed: `validate decode <file>` (`engine_output.decode_machine_file`): stitches, jumps, trims, color changes, stops, threads, longest stitch, longest jump, longest thread, and bounding box in mm. JEF is read with the P1-5 settings. SPEC and skill updated.
- How it was verified: known-answer patterns built with pyembroidery and written the way the engine writes them (`trims`, `full_jump`), in DST, PES, JEF and EXP. Engine export of cap_logo reproduces the P1-5 decode (4874 stitches; 3 trims in DST/JEF, 5 in PES; 2 color changes) and its 50 × 50 mm size. The JEF test also shows the default reader gets a different trim count.
- Lessons / gotchas for future agents: a stitch-to-stitch "longest stitch" says 7.09 mm for wide_shape's DST but 14.09 mm for its PES, because DST splits the 14 mm satin stitches into jump + stitch. Measure thread from needle drop to needle drop until a trim cuts it (`longest_thread_mm`, 14.09 mm in all three formats). Also: test patterns must be written with the engine's settings, or JEF holds no trims at all.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P2-2 — preview density (low / ok / high)
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #13
- Status: done
- What changed: `preview density` plus `embroidery/coverage.py`. "Low" cannot come from penetration counts (P1-4: a plain wide satin covers fully at 0.61 penetrations/mm²), so it measures thread coverage of the art instead. Each plan stitch is drawn 0.37 mm wide (the engine's realistic-render thread, `lib/svg/rendering.py stitch_height`) over the art area (fills even-odd, satins between rails). A cell is low when it is ≥ 75% art and covered < 0.37/0.6. "High" reuses the density-map hotspots.
- How it was verified: `docs/evidence/P2-2/controls.py` runs fills at row spacing 0.25–1.5 mm through the engine. Median coverage tracks 0.37/spacing (0.92 vs 0.92 at 0.4 mm; 0.46 vs 0.46 at 0.8 mm), 0.5 mm has no low cells, and 0.8 mm and wider is > 90% low. Satins flag from zigzag spacing 1.0 mm. All five reference designs: 0 low cells, 0 hotspots. Looked at the whole cap_logo map and a sparse-fill control (`cap_logo_and_sparse_fill.png`).
- Lessons / gotchas for future agents: a 7 px thread at 0.05 mm/px under-reported every coverage by ~5%, so the raster is sized so the thread is exactly 8 px. Cells that hold a non-integer number of rows alias, so unit tests use spacings that divide the cell.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P2-3 — validate lint
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #13
- Status: done
- What changed: `validate lint` (`lint.py`) runs these checks: satin width (the gate's thresholds), long stitches (> 8 mm warning, > 12 mm error, needle drop to needle drop inside each plan section), hammering runs of short stitches (4+ under 0.3 mm), tiny strokes/satins (< 1 mm), text-to-satin lettering under 4 mm cap height, and hoop fit (rotation allowed). SPEC and skill updated.
- How it was verified: every check has a document that triggers it and a control that doesn't (tests/test_validate_lint.py). Short-run threshold: on all five reference designs, runs of sub-0.3 mm stitches are at most 2 long (lock stitches), so 4 never fires on them, while a manual stitch with nodes 0.2 mm apart does. cap_logo, round_patch and tight_curves lint clean; small_lettering gets only `width_narrow` warnings (0.6–0.95 mm letter columns); wide_shape's plain 14 mm satin is the one error.
- Lessons / gotchas for future agents: the gate's satin width check calls wide_shape's split satin (14 mm column, 7 mm split stitches) unstitchable. Lint drops width_max/width_wide when the satin sets `max_stitch_length_mm` and lets the plan judge stitch length.
- Follow-up tasks added to ROADMAP: P2-8 (the same false width_max in the editor gate).
- Needs Ruky to test on a machine?: no

### P2-4 — tools cleanup options and dry run
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #13
- Status: done
- What changed: `tools cleanup` maps every option of the engine's Cleanup (`lib/extensions/cleanup.py Cleanup.__init__`: thresholds, which kinds to remove, empty groups). `--dry-run` runs the same removal on a scratch copy and returns `would_remove` ids: the engine's own dry run only prints text to stderr, which is translated and fragile to parse. Real runs report `removed` and stay one undo step.
- How it was verified: a document with one removable object of each kind next to a keeper of the same kind. The dry run lists exactly the 4 removable ids and leaves the file byte-identical; the real run removes exactly those and undo brings them back; the keep flags and thresholds change the list as the engine's code says.
- Lessons / gotchas for future agents: the old `--keep-empty-groups` in SPEC was never implemented. The command took no options at all.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P2-5 — before/after evidence script
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #13
- Status: done
- What changed: `tools/evidence_compare.py`. Takes a before and an after (SVG exported through the engine, or any machine file), writes `docs/evidence/<TASK>/compare.png` (both whole designs side by side, one scale, one colour per colour block) and `compare.json` (both decodes from `engine_output.decode_machine_file` and the difference).
- How it was verified: tests/test_evidence_compare.py (machine-file input; a 14 mm stitch DST splits is drawn as one thread; default out dir; an SVG through the engine with zero difference against itself). Sample docs/evidence/P2-5/: the P0 baseline wide_shape DST against today's export, zero difference, looked at the whole image. A sparse-fill before/after by hand showed the change (+940 stitches) where expected.
- Lessons / gotchas for future agents: draw from needle drops, not from the command stream, or DST's split satin stitches show as travel (the same trap as P2-7).
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P2-7 — stitch-sim colours and DST split stitches
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #13
- Status: done
- What changed: new `embroidery/needle_path.py` (`thread_blocks`, `split_limit_mm`) follows the thread per colour block and labels each segment stitch / split / travel / jump. `preview stitch-sim` draws from it, one colour per block, split stitches as thread, untrimmed travel dashed dark grey, cut-thread moves dashed light grey; it reports `color_blocks`, `colors`, `split_stitches`, `untrimmed_travel`, `split_limit_mm`. `tools/evidence_compare.py` uses the same module (it used a Euclidean 12.1 mm test before; pyembroidery splits per axis).
- How it was verified: tests/test_preview_stitch_sim.py: known-answer patterns written with the engine's writer settings (DST split 14 mm stitch, 8 mm untrimmed travel, trimmed move, a 10 × 11 mm diagonal DST keeps whole, PES keeps 14 mm whole, limit read from the writer). The two render tests fail on the old code. Old vs new render of the whole wide_shape DST (docs/evidence/P2-7/), and the new render of cap_logo DST (three colours, no split stitches, 3 trims).
- Lessons / gotchas for future agents: the baseline `*.sim.png` images were not produced by the old stitch-sim code; don't use them as its reference. PES snaps thread colours to its palette (#ff0000 reads back as #ed171f).
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P2-8 — gate width check on split satins
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #13
- Status: done
- What changed: `artifact/gate.py check_satin` judges the stitch the needle makes: min(width, `max_stitch_length_mm`) when the satin sets a split length (`SatinColumn.max_stitch_length_px`; 0 or unset = no split). Over 12 mm is still `width_max`, over 8 mm `width_wide`; a wide column split short enough gets a non-blocking `width_split` warning. `validate lint` drops its own special case and reuses the gate. Second fix found on the way: the bootstrap schema had no `fill_method_default`, so without an extracted schema cache (CI, fresh containers) `default_fill_method()` said `auto_fill` and the gate failed wide_shape for an explicit `fill_method="tatami_fill"`, 3.3.0's default. `engine_params.json` now carries the mined default and `bootstrap_schema()` uses it.
- How it was verified: tests/test_artifact_gate.py::TestSplitSatin (20 mm column: unsplit and split 0 error, split 7 passes with only width_split, split 10 width_wide, split 13 width_max; engine differential: the engine gate's longest stitch drops from > 19 mm to ≤ 7 mm with the split). The editor gate on wide_shape now reports only wide_satin's real width_max error and the wide_split note. The two fill-default tests fail on the old code.
- Lessons / gotchas for future agents: a schema fact missing from the bootstrap tables silently changes gate results between a machine with an extracted cache and one without. Random split jitter can stretch a split piece past the split length; the engine gate measures the real stitches.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P2-6 — Phase 2 gate
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #13
- Status: done
- What changed: CLI skill: `validate lint` and `validate decode` rows in the Validate table, `preview density` in the Preview table, stitch-sim QA notes for the new colours and travel shading, a "Before/after evidence" section for `tools/evidence_compare.py`. `docs/evidence/P2-6/run_phase2_tools.py` runs every Phase 2 tool on the five reference designs.
- How it was verified: `docs/evidence/P2-6/summary.json` and the five stitch-sim renders, looked at whole. Every finding is an expected one (wide_shape's deliberately too-wide satin; small_lettering's self-crossing letter rails, which P1-26 owns). Density: 0 low / 0 high everywhere; cleanup dry run removes nothing; evidence_compare self-diff zero.
- Lessons / gotchas for future agents: the editor gate checks rail crossings and lint does not, so small_lettering lints clean but fails the gate until P1-26 lands.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P3-1 — cap context
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #13
- Status: done
- What changed: `document set-context --cap-style structured|unstructured|trucker|beanie --cap-frame wide-angle|standard|flat`, stored as `cap_style` / `cap_frame` in the project context (so `element list` / `describe` show them) and validated when set through `--set KEY=VALUE` too. The labels are ours, not the engine's: Ink/Stitch has no notion of caps. Frame types: wide-angle = commercial ~270° cap driver, standard = ~180° cap frame, flat = hooped flat.
- How it was verified: tests/test_context.py (stored and surfaced, every choice accepted, unknown values refused both ways, undo and unset).
- Lessons / gotchas for future agents: P3-2's size limits should key off `cap_frame` (a wide-angle driver allows a wider design than a 180° frame); keep every number a tunable default with its source (WHITEPAPER 3.1).
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P3-2 — cap size and bill-seam check
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #13
- Status: done
- What changed: new `cap.py` (limits plus sources) and three `validate lint` warnings when the context names a cap: `cap_height` (structured/trucker 2.1 in = 53.3 mm, unstructured 2.0 in = 50.8 mm, beanie 50.8 mm as an unsourced assumption), `cap_width` (standard ~180° frame 4.5 in = 114.3 mm, wide-angle 5.5 in = 139.7 mm front only, flat = the hoop check), `cap_bill_gap` (under 3/8 in = 9.5 mm above the bill seam; the planned gap comes from context `cap_bill_gap_mm`, since placement is the operator's choice). Every limit can be overridden through context keys. The lint payload shows the limits in force as `cap`.
- Sources: BERNINA "JEI E 16 Cap Embroidery" (height rule, 2.10–2.25 in standard, 2.0 in low profile, 3/8–1/2 in above the seam), Melco's cap guide (same rule), OTTO Cap (front max 4.5 in wide), supplier front imprint area 5.5 in. None says what a 270° driver can wrap to the sides; that needs the machine's field spec.
- How it was verified: tests/test_cap_limits.py: each limit on both sides of its threshold, beanie skips the bill, overrides, and an engine-backed lint of cap_logo (50 × 50 mm plan: clean on a structured front, cap_height and cap_bill_gap with a 45 mm limit and a 5 mm gap).
- Lessons / gotchas for future agents: the size is the plan's needle extent, not the art's bounding box, so pull compensation and underlay are included.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no (P3-7 covers the cap sew-out)

### P3-3 — tools sequence --cap
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #13
- Status: done
- What changed: `tools sequence --cap [--dry-run]` and `embroidery/sequence.py`. Document order is stitch order (`lib/elements/utils/nodes.py iterate_nodes`). Siblings are cut into runs that sew one colour (`node_to_elements`: fill, then stroke, reversed by stroke_first), and only units inside a run move, so no colour change is added and no fill passes its outline. Inside a run: rows by vertical overlap, bottom row first; in a row, the unit nearest the design's centre line, then left outward, then right outward. `text-to-satin` letter groups and groups holding engine `*-underpath` travel are moved whole, never reordered inside (that would strand the route). After a reorder every unit but the run's last ends in `trim_after`; the last keeps the old last unit's trim state.
- How it was verified: tests/test_tools_sequence.py: two rows of three squares sew bc, bl, br, tc, tl, tr, checked in the engine's own PES output against the original order as the control; colours never pass each other; letters inside a group are ordered; dry run and undo; trims; and a two-word engine test where the longest thread goes from 22.0 mm (original order) to 4.0 mm. On the reference designs: cap_logo moves 2 letters, small_lettering 12 units, round_patch none. Looked at the whole small_lettering before/after (docs/evidence/P3-3/).
- Lessons / gotchas for future agents: reordering changes which jumps exist, so trims have to move with it. A design that relied on a long jump being read as a trim (DST: 3+ jumps) loses that trim when the jump gets shorter. PES hides it, because its reader treats long jumps as trims, so check DST.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: yes, in P3-7 (sequence on the cap reference design)

### P3-4 — cap presets
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #13
- Status: done
- What changed: built-in presets shipped in `src/cli_anything_inkstitch/presets/`: `cap-structured-satin` (contour + zigzag underlay, pull comp 0.25 mm), `cap-structured-fill` (crossed 45/-45 underlay at 1.0 mm, pull comp 0.15 mm), `cap-unstructured-satin/-fill` (contour only, 0.2 mm; one default underlay layer, 0.1 mm), `cap-beanie-satin/-fill` (knit numbers, 0.35 / 0.3 mm, cross-hatch). Each JSON carries `why` and `sources`. `params apply-preset --preset cap` picks `cap-<family>-<satin|fill>` from the context's `cap_style` (trucker counts as structured) and the element's stitch type. `list-presets` lists built-ins (`builtin: true`); a user preset of the same name wins. The bootstrap schema now lists `pull_compensation_mm` / `pull_compensation_percent` on auto_fill (`FillStitch.pull_compensation_px` / `pull_compensation_percent`, contract from engine_params.json): before, the CLI refused fill pull comp on any machine without an extracted schema.
- Sources: Melco's cap guide (light density, crossed, diagonal underlay; fill direction not parallel to the seam); cap guides on structured vs unstructured (stronger underlay and tighter pull comp on structured, softer on unstructured); the digitization skill's fabric and fill pull-comp tables. All are starting points.
- How it was verified: tests/test_cap_presets.py: every built-in validates against the schema; context and element pick the right preset; user presets win; engine differential per kind: satin 1273 → 1370 stitches, top edge +0.2 mm; fill 1273 → 1474, width 40.0 → 40.6 mm (0.15 mm + the ~0.13 mm row rebuild per end, as the skill says).
- Lessons / gotchas for future agents: a param missing from the bootstrap list is refused on every machine without an extracted schema cache (CI, fresh containers), so a preset that validates on a dev box can fail there. The preset test validates against the schema the test run loads.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: yes, in P3-7

### P3-5 — small cap text rules
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #13
- Status: done
- What changed: `cap.text_findings`, run by `validate lint` when the context names a cap, gives one warning per `text-to-satin` lettering group for each of: `cap_text_small` (capitals under 0.25 in = 6.35 mm, Printful's hat guide; `cap_min_text_mm`); `cap_text_underlay` (columns under 2 mm without center-walk underlay, or with zigzag: WHITEPAPER 3.1 center run, skill §5); `cap_text_narrow` (sewn width under 1 mm, skill §12). For a narrow column the suggested `pull_compensation_mm` is the fabric's share (0.2 mm twill, 0.35 mm beanie, `cap_fabric_pull_comp_mm`) plus half the missing width; pull comp is per side (`SatinColumn.pull_compensation_px`, "mm (each side)"). Built-in preset `cap-small-text-satin` (center walk only, pull comp 0.2 mm). `lint.lettering_heights` is shared with `text_small`.
- How it was verified: tests/test_cap_text.py: each check on both sides of its threshold, overrides, a suggestion that clears its own warning, the preset validates, and small_lettering on a structured cap ("EST 2026" 4.2 mm and "Brooklyn NY" 6.3 mm too small; its columns already have center walk; 11 "EST 2026" columns of 0.76–0.98 mm get suggestions, and setting them clears the warning). The cap presets' engine differential (P3-4) shows satin pull comp widening the plan.
- Lessons / gotchas for future agents: pull comp on a satin is per side, and the fabric's share only restores the drawn width. A suggestion that ignores that never clears its own warning.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: yes, in P3-7

### P3-6 — cap-digitizing skill
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #13
- Status: done
- What changed: new `skills/cap-digitizing/SKILL.md`: the workflow (context → presets → sequence → optimize-trims → lint → DST decode → stitch-sim), the style and frame tables with limits, what each lint finding means, the presets and when not to use them, small-lettering fixes, how the sequencing works, verification notes, what is not covered yet (3D puff, side panels, automatic fill angle), and sources. Fix found while running it: `params apply-preset --preset cap` refused a `fill_method="tatami_fill"` element; it now maps every default-fill name (`fill_method_aliases`).
- How it was verified: ran the skill's commands as written on cap_logo (docs/evidence/P3-6/): lint clean, DST 5539 stitches / 3 trims / longest thread 3.62 mm, and looked at the whole stitch-sim render. New test for the tatami case in tests/test_cap_presets.py.
- Lessons / gotchas for future agents: run a skill's example commands as written before shipping it. The first real run found a bug that every unit test had missed.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: yes, P3-7 is the cap sew-out gate

### P4-1 — satin spacing from column width
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #15
- Status: done (started before the P3-7 sew-out; Ruky asked to continue)
- What changed: `params auto-spacing [--ids] [--thread-weight] [--percent] [--overwrite] [--dry-run]` and `embroidery/spacing.py`. The engine reads one `zigzag_spacing_mm` per satin (`lib/elements/satin_column.py SatinColumn.zigzag_spacing`), so the command picks one per element from its median nearest-rail width (a split satin by its split length, as the gate does since P2-8): under 1.5 mm 0.45, 1.5–7 mm left unset (engine 0.4), 7 mm and over 0.36. Thread offsets from Wilcom's thickness table, `--percent` like Wilcom's Auto Spacing. Spacings the element already sets are kept unless `--overwrite`. One history entry. Also: `validate lint` no longer reports the engine's half-stitch lock as a `stitch_short` run (`lint._half_stitch_lock`, reading `lib/stitch_plan/lock_stitch.py half_stitch` and `get_direction_and_length`).
- Sources: Hatch help "Satin outlines" (very narrow columns need less density); Wilcom EmbroideryStudio help "Apply satin stitch with auto spacing" (narrow ~110–115 %, wide ~85–90 %, 4 mm at 0.4 mm) and "Satin auto-spacing" (thread offsets). Neither publishes its width table, so the bands are starting points.
- How it was verified: tests/test_auto_spacing.py: the rule; dry run; standard columns stay unset; undo; explicit spacings kept; split satins; engine differential measuring the rail penetration pitch, first on hand-set 0.4/0.6 mm (known answers), then 0.4 → 0.45 (narrow) and 0.4 → 0.36 (wide). On the reference designs (docs/evidence/P4-1/, whole designs): small_lettering 31 narrow columns, 1527 → 1432 stitches, same trims and longest thread; wide_shape 2627 → 2706; the rest unchanged. Lint before/after: the same findings once the lock fix was in.
- Lessons / gotchas for future agents: a half-stitch lock's step is half the last stitch, clamped to 0.5–1.5 mm, so a 0.5–0.6 mm last stitch makes four steps under 0.3 mm. Any change that shortens the last stitch of an element can make a "short run" appear. DST `longest_stitch_mm` moves when a long stitch is cut into pieces at other places; compare the engine plan for stitch length.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: yes. The bands are starting points; the narrow lettering of small_lettering is the case to sew.

### P3-7 — software check of the cap reference design (sew-out still open)
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #15
- Status: software part done; the gate itself (Ruky's sew-out) is open
- What happened: Ruky asked "Test it for me". Ran the cap skill's workflow on cap_logo and then everything that judges output: lint clean, DST and PES decode (3 trims, 2 colour changes, longest stitch 3.62 mm, 50.4 × 50.4 mm against 53.3 mm), density peak 32/mm² with no hotspots or low cells, engine troubleshoot 3 warnings (closed rail, two letters without rungs). `artifact gate --engine` failed: `satin_multi_pass` on `logo_border`, the ring sewn in two top passes (two seams). `end_at_nearest_point=False` fixes it (one pass, 5539 → 5489 stitches) but the bootstrap schema refused that param, so it could not be set on a fresh machine. Added `start/end_at_nearest_point` to the bootstrap (table regenerated) and a gate step to the cap skill. Test: tests/test_ring_passes.py.
- Lessons / gotchas for future agents: lint does not run the engine pass check; the P3-6 workflow run reported "lint clean" while the gate would have failed. Run `artifact gate --engine` before calling a design ready. A fix the gate suggests has to be settable on the bootstrap schema.
- Needs Ruky to test on a machine?: yes, this is P3-7.

### P4-2 — auto split for wide satins
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #15
- Status: done
- What changed: `params auto-split [--ids] [--max-mm 7] [--method staggered|random|simple] [--staggers] [--jitter] [--overwrite] [--dry-run]`. Ink/Stitch already splits satins, so the command only picks the columns (widest interior width over the limit) and writes the engine's settings: `max_stitch_length_mm`, `split_method`, `split_staggers`, `random_split_phase`, `random_split_jitter_percent` (readers in `lib/elements/satin_column.py`), plus `zigzag_underlay_max_stitch_length_mm` when zigzag underlay is on (`SatinColumn.zigzag_underlay_max_stitch_length`). These params were added to the bootstrap schema and engine_params.json regenerated (split_method's options mined: default/simple/staggered). `auto-spacing` and `auto-split` share `_satins`, `_satin_widths`, `_write_params` in commands/params.py.
- Sources: Wilcom EmbroideryStudio "Split satin stitches" ("Use a length of 7.00 mm to preserve the satin effect"); Ink/Stitch satin column docs (staggering avoids a "valley effect").
- How it was verified: tests/test_auto_spacing.py TestAutoSplitCommand and TestEngineSplits (known-answer control, plan capped at 7 mm including underlay, simple vs staggered split positions). wide_shape before/after (docs/evidence/P4-2/): lint and gate errors cleared, longest thread 14.09 → 7.09 mm.
- Lessons / gotchas for future agents: random phase belongs to the "default" split method (`select_items`), not a method of its own. Adding a param to the bootstrap changes what text-to-satin writes on machines without a mined schema: `_lettering_satin_params` sets `max_stitch_length_mm` on wide columns, and an unknown name used to drop all of a column's params. The full suite then failed `test_routed_E_keeps_every_move_on_the_letter`, which had only passed because of that gap (the mined schema gives the same 7 counter-crossing stitches).
- Follow-up tasks added to ROADMAP: P1-38 (bootstrap lacks `trim_after`). The routed-E test was `xfail(strict=True)` for a while; after merging main with P1-26's E re-plan (PR #14) it passes and the marker is removed.
- Needs Ruky to test on a machine?: yes, a wide split satin (staggered vs random) is worth one sample.

### P4-3 — satin, split satin or fill for wide shapes
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #15
- Status: done
- What changed: `embroidery/wide_shapes.py advise / satin_advice`; `element describe` adds `width_advice` (choice, reason, next command, widths) to every satin column. The thresholds are the tool's existing ones: the gate's 0.5 mm `width_min` and 12 mm `width_max`, the 1 mm narrow warning, and the 7 mm split length (now `spacing.AUTO_SPLIT_MAX_MM`, shared by auto-split). A column whose widest point is at least twice its narrowest goes to fill (the skill's "width varies a lot → fill"; the factor 2 is a reading, not a measurement). The skill gets the table.
- How it was verified: tests/test_wide_shapes.py (each branch; describe on one and all elements). Reference designs: wide_shape's two 14 mm satins → split_satin (the already-split one only needs auto-spacing); small_lettering's 31 columns and cap_logo's 8 → satin.
- Lessons / gotchas for future agents: there is no engine satin-to-fill tool (`lib/extensions` has fill_to_satin only), so the fill advice says to redraw.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no (advice only)

### P4-4 — rung suggestions with a preview (part 1)
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #15
- Status: in progress
- What changed: `tools suggest-rungs` already placed rungs perpendicular to the medial axis. It now takes `--spacing-mm` and `--preview PNG` (`trace/rungs.py render_rungs_preview`), works in mm in any document unit, measures the bend from the last rung, trims branch ends that run into corners (`TAPER_TRIM`), and drops rungs more than 25° off square to the outline or crossing an earlier rung.
- How it was verified: tests/test_suggest_rungs.py (new: px vs mm document give the same density, the preview draws the whole fill and its rungs; the old "curve more than twice the bar" check is replaced, since that count came from pixel jitter). The previews of wide_fill are in docs/evidence/P4-4/.
- Lessons / gotchas for future agents: summing |Δangle| over skeleton pixels measures jitter, not bend.
- Follow-up tasks added to ROADMAP: none (the open part stays on P4-4)
- Needs Ruky to test on a machine?: not yet

### Fix — Windows CI: schema files read as UTF-8
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #16
- Status: done
- What changed: main's Windows job failed after PR #15. P4-2 put the engine's first non-ASCII unit ("± %", `random_split_jitter_percent`) into engine_params.json, and `read_text()` without an encoding decodes it as cp1252 on Windows, both when reading the shipped table and when parsing the engine source. Every read and write of schema files in `schema/` (bootstrap, cache, extract, probe) now passes `encoding="utf-8"`. This is a user-facing fix too: Windows users got a garbled unit.
- How it was verified: under `LC_ALL=C PYTHONUTF8=0`, tests/test_engine_param_table.py fails 3 tests before the fix and passes all 17 after it.
- Lessons / gotchas for future agents: pass an encoding to every `read_text`/`write_text` of files that can hold non-ASCII text; Linux CI does not catch a missing one.

### P4-4 — rung suggestions (part 2, done)
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #17
- Status: done
- What changed: `trace/rungs.py suggest_rungs` skips one local half-width past the end-cap trim (the axis still bends toward the corners there) and drops a rung whose outline hits land within min_spacing of another rung's (`_edge_hits`).
- How it was verified: tests/test_suggest_rungs.py::TestFatShapes on wide_shape's `wide_fill`: rungs square, crossing the outline twice, apart (the old code left two meeting on one edge); and the engine's fill-to-satin driven by them: total turning of the satin's stitch direction 37 deg against the band's ~40 deg bend; the old rungs gave 104 deg (fanned stitches) and fail the test. Whole-design before/after in docs/evidence/P4-4/.
- Lessons / gotchas for future agents: the engine converts with rungs that meet on an edge without complaint; only the plan shows the fan. A "converted fine" check proves nothing about rung quality.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P1-19 — empty stitch-plan render now raises the engine's message
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #17
- Status: open (cause still unknown)
- What changed: the full suite caught the flaky failure once: lxml "Document is empty" in `artifact/design_model.py _render_plan`, i.e. the engine's `stitch_plan_preview` exited 0 and wrote nothing. `_render_plan` now raises `EngineOutputError("stitch_plan_preview", "wrote no SVG", stderr)` so the next occurrence carries the engine's own stderr instead of an XML parse error.
- How it was verified: tests/test_empty_plan.py (monkeypatched empty output; real engine on a nothing-to-stitch document gives stderr "no objects"). 112 parallel stress renders did not reproduce the original failure.
- Lessons / gotchas for future agents: the engine exits 0 with empty stdout; judge it by output (`engine_output.py`), never by exit code.
- Follow-up tasks added to ROADMAP: none (P1-19 stays open)
- Needs Ruky to test on a machine?: no

### P4-5 — short stitches on tight curves
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #17
- Status: done
- What changed: new `params auto-short-stitch` (commands/params.py, rules in embroidery/short_stitch.py). It plans each satin alone with the engine (underlay off), measures the spacing of stitch ends along each rail, and where any are under 0.2 mm writes the engine's second inset level, `short_stitch_inset` "15 30" (then "25 50"). The bootstrap schema gained `short_stitch_inset` and `short_stitch_distance_mm` (engine_params.json regenerated) (shapes-to-satin's twill/knit/fleece presets write the same two params).
- How it was verified: tests/test_short_stitch.py (known-answer gaps, engine control column, tight ring 16 → 0 while a 5 mm ring is left, full-plan differential). Whole-design before/after on cap_logo (26 → 0) and small_lettering (31 → 0) in docs/evidence/P4-5/.
- Lessons / gotchas for future agents: the half-stitch lock's out-and-back looks like two crowded zigzag ends (gap exactly 0); exclude retraces before counting.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: optional (a small-numeral sew-out would show it)

### P4-6 (part 1) — slanted column ends follow the slant; P1-38 — trim_after in the bootstrap
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #18
- Status: done (P4-6 finished in part 2 below); P1-38 done
- What changed: Ruky chose "follow the slant" for slanted column ends. `ease_end` takes `hold_mm` (keep the cut's angle that far before easing), and `ease_letter_ends` takes `end_style` (path/ease/engine) and `tucked`. `text-to-satin` and `shapes-to-satin` gain `--end-style`, default path. The bootstrap schema adds the engine's element params `trim_after`/`stop_after` (lib/elements/element.py) to every stitch type, so routed lettering keeps its trims and params without a mined schema.
- How it was verified: tests/test_end_style.py (slanted-bar known answer; DejaVu Bold V's free ends 8.7/11.1° → 0°; engine plans differ by style; routed E has no param_errors, which fails without the bootstrap fix). Measurement table and whole-text pictures in docs/evidence/P4-6/.
- Lessons / gotchas for future agents: at a narrow point, holding a level cut fans the stitches; the fans check rejects it, and the end falls back to the tip ease.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: a cap sew-out of slanted letters would confirm the look

### P4-6 (part 2, done) — `tools guide-fill`
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #18 (default strategy change: PR #20)
- Status: done
- What changed: new `tools guide-fill` (commands/tools.py) with `trace/rungs.py flow_guide`. The fill's centre line becomes a guide line marked by the engine's `selection_to_guide_line`, the fill becomes guided_fill (`guided_fill_strategy` written as the engine's dropdown index; default copy, the engine's: parallel_offset laid a density hotspot in wide_shape's acute corner, found at P4-7), and a fill sharing its group is wrapped in its own (lib/marker.py reads guides from the parent group).
- How it was verified: tests/test_guide_fill.py (centre line of a straight and an arc band; wrap/mark/method; skip and overwrite; undo; engine control and arc band: p90 row angle off the band 67° → under 30°). Whole-design picture and table in docs/evidence/P4-6/.
- Lessons / gotchas for future agents: the skeleton is pure Python and costs ~cells²; suggest_rungs' 2000-cell cap took 47 s on one band, and flow_guide caps at 500. A guide that stops short of the shape's ends is run on straight by the engine.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P4-7 — Phase 4 gate on the reference designs
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #20
- Status: done
- What changed: docs/evidence/P4-7/run_phase4.py runs auto-split, auto-spacing, auto-short-stitch and guide-fill on the five reference designs and compares each before/after (lint, gate, density, DST decode, whole-design picture). guide-fill now defaults to the engine's `copy` strategy.
- How it was verified: summary.json and README table. wide_shape: lint fails → ok, gate width_max → none, longest thread 14.09 → 7.11 mm. cap_logo, round_patch, tight_curves: no new findings. small_lettering: the same 3 P1-26a crossings as before, and no thread across the B's counters after guide-fill (0 segments, with a known-crossing control).
- Lessons / gotchas for future agents: run `preview density` after any fill-direction change. The plan looked fine, but parallel_offset rows piled into an acute corner.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: optional (wide_shape before/after sew-out)

### Fix — main CI after PR #18
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #19
- Status: done
- What changed: the P1-38 lettering test routed an E, and routing calls the engine, which CI doesn't have. It now sets "EE" with `--no-route`; letters are still trimmed apart, so it checks the same thing without the binary.
- Lessons / gotchas for future agents: a test that runs text-to-satin with routing needs the binary. Check new tests with the binary blocked, not just with `INKSTITCH_BINARY` pointing nowhere (discover() still returns that path).

### P5-1 — `document import-image`
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #21
- Status: done
- What changed: new `document import-image` (commands/document.py) and trace/image_import.py: flatten alpha, weighted k-means in Lab (≤ `--colors`, close centers merged), fold edge-blend clusters and slivers, drop the background (transparent, else dominant border color), largest color first with `--overlap-mm` underlap (default 0.3, the shapes-to-satin tuck), trace each color's mask with vtracer at 2–4× after a 1 px smooth, one `<g id="color_N">` per color. Payload carries per-layer area and a pixel `fidelity`; `--preview` writes source | reduced | traced. numpy added to the `trace` extra.
- How it was verified: tests/test_image_import.py (22: analytic ring/box/star IoU, JPEG, transparency, background modes, overlap only under the later color, in-between color and thin outline kept, blend and sliver folding, rasterizer on a known square, shifted-trace control, CLI, engine color blocks and `--background none` differential). docs/evidence/P5-1: three inputs at 99.8–99.9 % agreement; the rasterizer agrees with an Inkscape render on 99.9 % of pixels.
- Lessons / gotchas for future agents: our first rasterizer (PIL polygon) bloated shapes by its outline; check any measuring stick on a known square first. The plan preview recolors near-white thread (`visible_on_white`), so don't identify a white block by its preview color.
- Follow-up tasks added to ROADMAP: none (node count and specks are P5-3)
- Needs Ruky to test on a machine?: no

### P5-2 — snap colors to a thread palette
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #21
- Status: done
- What changed: embroidery/thread_match.py mirrors lib/threads/palette.py nearest_color (colormath2 Lab, CIE94 K_L=2, thread first) and the element choice of lib/extensions/apply_palette.py. New `document apply-palette --palette NAME [--ids] [--dry-run]` (one undo step, writes `thread-palette` metadata), `document list-palettes`, and `document import-image --palette`. Fixed `palettes_dir()` and `_bundled_symbol` for the Linux bundle layout (files beside `bin/`, lib/utils/paths.py get_bundled_dir); the palette index now loads only `InkStitch*.gpl`, as the engine does. colormath2 added to the dev extra for the comparison test.
- How it was verified: tests/test_thread_match.py (15: known Lab values, CIE94 asymmetry, colormath2 comparison on three palettes, which elements change, skips, ids/dry-run, collisions, command + undo, import-image --palette, engine plan colors before/after) and tests/test_palettes.py (Linux and macOS bundle layouts). docs/evidence/P5-2: 750/750 same thread as colormath2 over all 75 palettes.
- Lessons / gotchas for future agents: the plan preview nudges colors (visible_on_white), so compare plan block colors with a small tolerance. An installed-bundle path probe needs a test per OS layout; the Linux one had been silently returning nothing.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P5-3 — specks and node count
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #21
- Status: done
- What changed: trace/image_import.py `merge_specks` (8-connected regions of any color, background and transparency included, under the engine's Small Fill area of 20 px² = 1.4 mm² or thinner everywhere than 0.5 mm, take their border's majority color; bbox-local so speckled images stay fast) and `simplify_d` (outline refit with svg/curvefit within FIT_TOL_MM). `import-image` gained `--min-area-mm2`, `--min-width-mm`, `--simplify-mm`; the payload reports `specks` and `nodes`. The image-share color fold from P5-1 is off by default (it recolored a real 2 × 2 mm square). scipy added to the `trace` extra.
- How it was verified: tests/test_image_import.py (+6: known grid, known-answer specks image feature by feature, off switch, same pixels at 5× the size are not specks, node count and outline shift ≤ tolerance, engine differential: Small Fill warnings 9 with the merge off, 0 with it on). docs/evidence/P5-3.
- Lessons / gotchas for future agents: judge "too small" in mm against the engine's own warning, not as a share of the image. A 0.1 mm refit tolerance bowed straight lettering edges; 0.05 mm did not.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P5-4 — gate: PNG cap logo to DST with lint passing
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #21
- Status: done
- What changed: trace/image_import.py traces with `trace_layers` (per connected region: Gaussian blur by `smooth_px`, 0.5 iso-line by marching squares in `iso_contours`, rings nested even/odd into shell + holes by `nest_rings`, holes wound opposite to shells in `_rings_d`) instead of vtracer at 2–4×; outline refit floor `QUANT_PX` = 0.75 source px. lint.py `_hammering`: a short-stitch run that reaches 4 steps only by counting a half-stitch lock is not a `stitch_short` run. New docs/evidence/P5-4/run_gate.py.
- How it was verified: run_gate.py: 800 px transparent PNG → import-image 100 mm with Madeira Polyneon (3 threads, agreement 99.84 %) → structured cap context, cap preset on all 11 elements, `sequence --cap`, `optimize-trims` → `validate lint` ok with 0 warnings, `artifact gate --engine` ok (5603 stitches, 8 trims, 0 untrimmed moves) → DST, engine check clean, decode 5603 stitches / 2 colour changes / 90.6 × 41.4 mm. Control: the same logo as vectors with the same presets lints clean too. Whole-design sim and import preview checked by eye. Tests: tracer known answers (hole kept and wound opposite, island in a hole, 45° slope traces straight), lint lock exemption. P5-1 and P5-3 evidence regenerated with the new tracer. Full suite 1554 passed, 11 skipped, 2 xfailed.
- Lessons / gotchas for future agents: the first import warned `stitch_short` ×3 where the vector control had none: vtracer left one-pixel stair notches on 45° edges and the 45° cap underlay broke into 0.18 mm stitches along them. Compare an import against the same design drawn as vectors; a lint warning that only the import has is a trace defect. Renders with the nonzero rule fill holes whose winding matches the shell; our fidelity rasterizer is even-odd, so only looking at a render caught it.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no (the physical cap sew-out is still P3-7)

### P5-4 review round — satin lettering, fill angles
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #21
- Status: done, one open point (below)
- What changed: Ruky reviewed the sewn cap logo (tatami lettering, one fill angle everywhere, rule off balance, open-looking fills, gaps at joins). `tools shapes-to-satin` gained `--wide-as-fill` (default on; `_wide_fill_reason`): a shape with a column over 7 mm whose width at least doubles stays a fill, the embroidery/wide_shapes.py advise rule. run_gate.py now satins the lettering and rule with `--fabric cap`, gives each fill colour its own angle (15 / -60 / 60), re-balances the stand-in art, imports at 85 mm (fits the 53.3 mm cap height) and saves the engine's realistic render.
- How it was verified: run_gate.py: lint ok 0 warnings, gate ok (6099 stitches, 13 trims), DST 80 × 49.2 mm; realistic render looked at whole (docs/evidence/P5-4/source_vs_thread.png). tests/test_wide_as_fill.py (7: rule known answers; disc 18 mm stays fill, 2 mm bar satins; control: `--no-wide-as-fill` satins the disc). Full suite 1561 passed, 11 skipped, 2 xfailed. Density: fill rows are the engine default 0.25 mm (the sim only draws 1 px lines). Overlap 0.3 mm and pull comp were already in place.
- Lessons / gotchas for future agents: the engine's realistic preview is an image placed beside the page (stitch_plan_preview.py translate), so rasterizing the page shows the plain design; take the embedded PNG (run_gate.py save_plan_png). Import width covers the whole PNG canvas, margins included.
- Follow-up tasks added to ROADMAP: none. Open: the second M of SUMMIT fails the planner's outline check (4.2 % outside at 83–87 mm, no option helps) and falls back to fill; the first M passes. Same junction weakness as P1-26.
- Needs Ruky to test on a machine?: no


### P5-4 second review round — sew order, letter spacing
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #21
- Status: done, M junctions open
- What changed: `document import-image --sew-first '#rrggbb,...'` (trace/image_import.py layer_masks `first`): listed colours sew first, the rest largest first; the overlap grows under whatever sews later. The gate sews the sun first so the mountain's slope is the visible edge, and the stand-in art's letter spacing is 22 px (was 12).
- How it was verified: tests/test_image_import.py test_sew_first_puts_the_box_under_the_ring (box becomes color_1 and grows under the ring; control: default order puts the ring first). Gate: lint ok 0 warnings, gate ok, 6105 stitches; realistic render looked at whole (source_vs_thread.png). test_image_import + test_wide_as_fill: 39 passed.
- Lessons / gotchas for future agents: a raster can't say which shape is in front; largest-first put the sun over the mountain and its row ends beaded over the slope. Joint overlap and mitre options don't change a failing M plan: the outline check runs before the join tidy.
- Follow-up tasks added to ROADMAP: none. Open: M junctions (one M fails the outline check at 3.2 % outside and sews as fill; the other is satin but bulky at the top-left join). Planner junction work, P1-26 area.
- Needs Ruky to test on a machine?: a test stitch-out of out/summit.dst on a cap when convenient (with P3-7).
- Auto-digitizer notes (Ruky asked): every change this design needed is written as a rule in skills/embroidery-digitization/SKILL.md §16 "Raster logo → cap file".

### P5-4 M junctions — traced corners sharpened
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #22
- Status: done
- What changed: trace/image_import.py `sharpen_corners`, run on every traced ring when smooth_px > 0: where the direction turns > 40° across ±3 px, the rounded run is replaced by the intersection of lines fitted to 4 px of outline either side (moves at most 2.5 px; scaled by the blur radius). Circles and dots are untouched.
- How it was verified: the cause was found by comparing the same DejaVu Sans Bold "MM" traced vs text-to-path through shapes-to-satin --fabric cap: vector Ms clean (overlap 0.98 mm²), traced Ms fanned (2.0-2.6 mm²), with the refit turning each corner into a curve several px long. tests/test_image_import.py TestCorners (6): blurred rectangle's corners back within 0.2 px (control: 0.73 px off), circles r 3-20 px unchanged, traced MM fixture plans as satin with less overlap and less outside than with sharpening off. Gate: every letter satin, lint ok 0 warnings, gate ok, 5846 stitches; render looked at whole. P5-1/P5-3 evidence regenerated (agreement 99.81/99.79/99.78 %, nodes badge 8566 → 198). Full suite: 1567 passed, 1 failed: the 43° slope test, whose spread now caught a 0.47 px tilt (the sharpened acute corners carry the blur's bias), not wobble. It now measures wobble about the edge's best-fit line and separately bounds the offset (< 0.6 px from the true line); the staircase control still trips it. test_image_import: 38 passed.
- Lessons / gotchas for future agents: when a planner misbehaves on traced art, run the same shape as clean vectors first. Joint options changed nothing here because the bad cut came from the outline. A synthetic polygon M did not reproduce it; the real rendered font did, so the test uses it.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: a cap test stitch-out of out/summit.dst when convenient

### P6-1 — batch lettering fitted per name
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #29
- Status: done
- What changed: new `font batch` (commands/font.py) and embroidery/batch.py. Ink/Stitch's Batch Lettering extension does the lettering (args and output naming read from lib/extensions/batch_lettering.py); it applies one scale to every name and clamps it to the font's range, so we measure every name at one scale (decoded DST extents), render each at the largest whole-percent scale that fits the box (names sharing a scale share a call), re-decode, and step down 1 % while over (pull compensation is physical mm, so size is only nearly proportional). Names that only fit below min_scale are sewn at the minimum and flagged.
- How it was verified: tests/test_batch_lettering.py (9): name files (txt, csv column, BOM, blanks), fit logic on a fake engine with a fixed 0.4 mm term (height-bound vs width-bound, a step down, below-minimum report, shared calls), and an engine differential: the engine's single 100 % scale sews ALEXANDER over a 100 mm box (control), fitted it and BO both fit and the files on disk measure what the payload says. docs/evidence/P6-1: five names in a 100 × 20 mm box, all fit (BO 79 % height-bound, ALEXANDER 53 %), sheet.png drawn to one mm scale and looked at.
- Lessons / gotchas for future agents: the engine stitches everything in the SVG it is given, so batch runs on a blank document; empty texts are skipped but still take an index in the output names, so drop blanks before the call.
- Follow-up tasks added to ROADMAP: none (P6-2 adds better-fitting font suggestions for the names that don't fit)
- Needs Ruky to test on a machine?: no

### P6-2 — font range warnings and better-fitting font suggestions
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #29
- Status: done
- What changed: new embroidery/font_fit.py estimates a line's width from font.json the way lib/lettering/font.py lays it out (forced letter case, horiz_adv_x / default / the glyph's SVG right edge, kerning "a b" then legacy "ab", word spacing default 20 px), and the scale each shipped font needs for a box. `font batch` now marks characters the font lacks (`missing_glyphs`, `fits: false`; the engine silently sews default_glyph) and, with `--suggest N` (default 3), lists fonts for every name that doesn't fit; the top one is rendered with Batch Lettering and its decoded size stored as `verified`. New `font suggest --text --max-width-mm --max-height-mm --like` gives the estimate only. Technique fonts (applique, cross stitch, multicolor, tartan, ripple, monogram) are only suggested when the original is one.
- How it was verified: tests/test_font_fit.py (11): advances, space default, kerning keys, letter case, missing glyphs, SVG right edges in an mm-viewBox font (connector paths skipped, transformed glyph left out), limited_by, suggestion exclusions/ranking, the width margin, and an engine check on Barstitch Bold (advance table) and Bluenesia Satin (no advances). Engine differential in tests/test_batch_lettering.py: ALEXANDER over a 50 mm box at Barstitch Bold's minimum (control), the suggested font measured inside it; "BO~" flagged for "~". docs/evidence/P6-2: estimate vs engine on 21 fonts × 5 names (median +1.7 %, 92/105 within -3..+8 %, worst -6.2 %), and a 50 × 20 mm batch where four of five names can't fit Barstitch Bold and every suggestion measured 49.8 mm wide.
- Lessons / gotchas for future agents: font SVGs can have an mm viewBox (Bluenesia: 2 in, viewBox 50.8), so glyph edges must go through width/viewBox before they compare with font.json px advances (estimates were 73 % short without it). The estimate leaves out each word's first-glyph side bearing and the last glyph's trailing space, so it is a ranking tool; always measure the rendered file before promising a fit. Height uses font.json "size", which reads ~15 % under the sewn height on Barstitch Bold.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P6-3 — brand profiles
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #29
- Status: done
- What changed: new embroidery/brand.py and commands/brand.py (`brand create/list/show/apply`); `font batch --brand`. A profile holds threads (name, hex, number), fonts (primary/secondary), a default box and project context keys. The threads are written as an Ink/Stitch GIMP palette into Inkscape's palettes folder, which lib/threads/catalog.py searches before the bundled palettes; embroidery/palettes.py now reads that folder too (user_palettes_dir mirrors lib/utils/inkscape.py guess_inkscape_config_path: INKSCAPE_PROFILE_DIR, PYTHONPATH under home, the frozen binary's path before "extensions", else ~/.config/inkscape).
- How it was verified: tests/test_brand.py (9): thread specs and validation (one-word numbers, duplicate colors), palette file read back by the engine-rule parser, palettes folder resolution, create/list/show, catalog threads, apply recolors + sets context + two undo steps restore it; engine differential: the same design's zip threadlist names Madeira threads under Madeira Polyneon (control) and "Summit Navy 1743" / "Summit Orange" after `brand apply`, so the engine found the palette where we wrote it.
- Lessons / gotchas for future agents: the engine drops palette rows whose last word is missing (row split at the last space) and keys threads by color, so two brand threads of one color collapse; tests must set INKSCAPE_PROFILE_DIR and XDG_CONFIG_HOME to tmp so they never write into the real ~/.config.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P6-4 — named styles
- Date / agent: 2026-12-11 / Claude Code (cloud session, P6-4 thread)
- Branch / PR: `claude/project-thread-m5c9tg` / PR #23
- Status: done
- What changed: new embroidery/styles.py and `params save-style / apply-style / list-styles / show-style / delete-style` (commands/params.py). A style is JSON in `$XDG_CONFIG_HOME/cli-anything-inkstitch/styles/` holding params per stitch type, plus optional preset references and a brand link. `save-style` keeps, per type, the params every element of that type sets to the same value and reports the rest as `varies`; `apply-style` gives each element its own type's params as one undo step. Type-defining attributes (the mined schema's defining_attribute names) are refused, so a style never re-types an element, and every param is checked with validate_param on save and apply. Default-fill aliases (tatami_fill, auto_fill) are styled as auto_fill. Built-in styles cap-structured / cap-unstructured / cap-beanie reference the existing cap presets instead of copying them. The brand link lives in the style file, so embroidery/brand.py (P6-5's) is unchanged.
- How it was verified: tests/test_styles.py (7): built-ins resolve against the mined schema; capture keeps shared satin and fill params and reports the per-shape fill angle; dry run writes nothing; apply touches satins and fills, leaves the running stitch, keeps every type, and one undo restores all of it; `--ids` limits it; a hand-edited style that sets stroke_method or a misspelt param is refused; list/show/delete and the brand filter. Engine differential: a design styled from a saved style sews exactly the plan of the design it was learned from, and a different plan from the unstyled one.
- Lessons / gotchas for future agents: a reusable look must leave out per-shape params, or it undoes the per-colour fill angle rule; "same value on every element of the type" picks them out without a hand-kept list. Recorded as items 17-18 in skills/embroidery-digitization/SKILL.md §16.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P6-5 — colorways
- Date / agent: 2026-12-11 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/project-thread-oei3ax`, merged into `claude/eshu-ruky-cli-setup-9c4pes` / PR #29
- Status: done
- What changed: new `colorway` command group (commands/colorway.py: add, list, remove, slots, apply, export) and embroidery/colorways.py. Colorways are stored in brand profiles (embroidery/brand.py: validate_colorways, resolve_thread_ref, set/drop/get_colorway, install_colorway_palette) as one thread per slot; a slot is a distinct stitched colour in the engine's sewing order (lib/elements/utils/nodes.py node_to_elements: fill before stroke, reversed by stroke_first; lib/elements/clone.py: a clone sews its source's colour). `colorway export` recolors a copy per colorway, installs the colorway's own palette and names it in thread-palette metadata, runs the engine's zip extension once per colorway, and writes `<design>_<colorway>.<fmt>` plus an optional threadlist. `brand show` lists colorways.
- How it was verified: tests/test_colorways.py (14): slot order (clone first, stroke_first, gradients and hidden skipped), recolor of every target, fit errors, thread references, validation (same thread twice allowed, two threads of one colour refused), palette read back by the engine-rule parser, add/list/remove, apply + undo. Engine differential: two colorways of one design give identical DST bytes and PES stitch records, different PES colours, and threadlists naming each colorway's threads in the engine's block order. Mutation controls: dropping the stroke_first reversal or the clone handling fails that test. Evidence docs/evidence/P6-5: SUMMIT in three colorways, 5846 stitches each, rendered whole and looked at.
- Lessons / gotchas for future agents: never key lxml elements by id(): lxml makes a fresh proxy for an element no Python object holds, so ids get reused and the first slot listing silently lost two colours (the threadlist showed an un-recolored block). The engine writes PES v1, which holds only Brother PEC colours, not thread names; the P6-3 SKILL line saying PES carries brand names was corrected. The threadlist's "Thread Order" header is followed by a rule and a blank line.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P6-6 — resize with recalculation of density, underlay and compensation
- Date / agent: 2026-12-11 / Claude Code (cloud session, P6-6 thread)
- Branch / PR: `claude/project-thread-mc1skg` / PR #25; small-text warning follow-up on `claude/p6-6-small-text-warning` / PR #26
- Status: done
- What changed: new `document resize` (commands/document.py), svg/units.py `scale_design` and embroidery/resize.py; embroidery/spacing.py gains `sewn_length_mm`. The design and canvas scale uniformly about the user-unit origin; the document scale is unchanged, so mm params keep meaning mm and density stays (the engine re-lays the same spacing; tools/svg_scale.py made the same point for the .rde converter). Baked paths get their stroke width times the transform's scale (engine `stroke_width` = declared x `stroke_scale`; a zigzag stroke sews it as its width), and command `<use>` markers move their target point (lib/commands.py parse_command reads x/y through the transform) but keep their icon size. Then per element, only where the current value matches the rule at the old size: satin underlay / split / fabric spacing from the text-to-satin fabric ladder (`--fabric auto` picks the ladder that explains the design), satin spacing from `params auto-spacing`'s rule on the stitch length the column sews, satin pull compensation +0.1 mm from 5 mm wide (skill §6; its narrow band is not applied because the cap lessons want comp on narrow text), fill underlay on over 5 mm (skill §5), ripple `line_count` scaled with its parity kept (lib/stitches/ripple_stitch.py _line_count_adjust). Hand-set values are kept and reported; underlay and comp that were never set are not invented. Payload adds type advice (satin → running / split / fill, or now over 12 mm unsplit), hoop fit, small fills and lettering groups that keep their Lettering scale.
- How it was verified: tests/test_resize.py (25): geometry (canvas, inherited stroke width under a group transform, marker point and icon size), every rule, dry run, one undo step, --no-recalc; engine differentials each with a known-answer control: tatami rows stay 0.25 mm after 0.5x while scaled stitches halve; a zigzag stroke's width doubles at 2x; the start marker moves with the design; a 6 mm column shrunk to 1.2 mm sews a centre walk only when recalculated; a 10 mm column split at 7 sews 5 mm stitches. docs/evidence/P6-6: the five reference designs at 0.5x and 2x, recalculated vs geometry only, exported by the engine, density peaks and sheets at one scale.
- Lessons / gotchas for future agents: judge a split satin's spacing by the stitch it sews (equal parts for the default split), not by its split length: the first version closed the 2x round_patch border to 0.36 mm and put a density error on its seam. Look at sizes at one px/mm, not fitted to the image: a fitted render makes every size look the same. Auto-digitizer notes are in skills/embroidery-digitization/SKILL.md §16 "Resizing a digitized design".
- Follow-up tasks added to ROADMAP: P6-6a (`params auto-spacing` should use `sewn_length_mm` for split satins)
- Needs Ruky to test on a machine?: optional: sew one design at 0.5x and 2x to confirm the recalculated underlay

### P6-7 — own letter files as a font: baseline and spacing alignment
- Date / agent: 2026-12-11 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/project-thread-jadfuk` / PR #24
- Status: done
- What changed: new font_format/align.py and `font align` (commands/font.py); `font import --align` runs it after importing. Each letter is placed by its shape against the font's single baseline guide (lib/lettering/glyph.py _process_baseline): flat feet on the line, flat tops on the cap/x line, round letters centred on their band, g/p/q/y hung from the x-height, j level with i, accented letters level with their base; band heights are medians of the font's own flat letters. Spacing: left side bearing = half the gap, advance = width + gap, word space, and "a b" kerning pairs that take back a share of the extra room two facing profiles leave (profiles widened by half the gap vertically, so diagonals keep clearance); engine model from lib/lettering/font.py _render_glyph. Defaults are medians over 92 non-script shipped fonts (docs/evidence/P6-7/mine_shipped_spacing.py): gap 0.09725 × cap, space 0.41695 × cap, kerning closure 0.45875 (56 fonts with kerning). Other guides (caps, xheight, ascender, descender) move to the measured lines. `font compose` now follows the engine's layout for fonts with explicit advances (min_x is the side bearing) and reads "a b" kerning keys before legacy "ab".
- How it was verified: tests/test_font_align.py (12): synthetic letter DSTs at arbitrary offsets (control: plain import puts p's top 3 mm above x's), shape placement to 0.05 mm, idempotent, unknown glyph kept, dry run, even gap and A|V kerning with none on H|H, closure scaling, script fonts left alone, compose vs engine model; engine differential (Batch Lettering, split at trims): plain p sits on the line (control), aligned p hangs from x, x-H gap equals the planned gap, and A V A is narrower with kerning than with --kern-closure 0. docs/evidence/P6-7: DejaVu Serif and Venezia rendered letter by letter into DSTs, re-imported, and laid out by the engine beside the shipped fonts: baseline error median 0.1 mm (max 0.5 mm / 1.2 mm) vs plain import max 4.8 / 5.0 mm; letter clearance spread sd 1.09 / 1.03 mm vs shipped 1.23 / 1.33 and plain 1.77 / 1.52. Pictures looked at whole.
- Lessons / gotchas for future agents: the plain import's default "bbox-bottom" treats any height over the median as hanging below, so it sinks every ascender (b d f h k l, 0.7-1.4 mm on 16 mm letters) as well as missing descenders. Shipped embroidery fonts barely overshoot (median 0.02 % of cap height). Venezia's hanging numerals (3, 6, 9) can't be told from lining figures in separate files and stay up to 1.2 mm off; `font set-baseline` fixes them. The shipped spacing spread is wide (gap quartiles 0.049-0.143 × cap), and a few fonts appear twice (venezia/venezia_small etc.) in the medians.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: worth a sew-out of a word from Ruky's own letter files after `font import --align`

### P6-6a — auto-spacing judges split satins by the stitch they sew
- Date / agent: 2026-12-11 / Claude Code (cloud session, P6-6 thread)
- Branch / PR: `claude/p6-6a-split-spacing` / PR #27
- Status: done
- What changed: `params auto-spacing` used min(width, split) for a split satin's band; it now uses `embroidery/spacing.py sewn_length_mm`, the longest stitch the engine sews: equal parts for the default split (satin_column.py `_get_split_points_default` -> running_stitch.py `split_segment_even_dist`), the split length for staggered/simple splits or a random phase. Payload adds `sewn_mm`. `document resize` already used this (P6-6).
- How it was verified: tests/test_auto_spacing.py `TestSplitSewnLength` (10 mm split at 7: default -> standard 0.4, staggered -> wide 0.36); the existing split test still holds; engine plans for both split kinds in tests/test_resize.py `TestEngineSplit` (default: 5 mm stitches; staggered: stitches over 6 mm). On the 2x round_patch, auto-spacing now leaves the 8 mm split border at 0.4 mm (sewn 4 mm) instead of 0.36, the setting that gave the seam's density error in P6-6.
- Lessons / gotchas for future agents: a split length is a maximum, not the stitch length; which one the engine sews depends on split_method.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P6-8 — Phase 6 gate: five personalized cap files from a name list
- Date / agent: 2026-12-11 / Claude Code (cloud session, Phase 6 gate thread)
- Branch / PR: `claude/project-thread-j1whnw` / PR #28
- Status: done (gate passed)
- What changed: `font batch --template <px-unit svg> [--gap-mm]` sews each name into a design. The engine's Batch Lettering renders into the document it is given and lays the name along the path labeled "batch lettering" (lib/extensions/batch_lettering.py generate_stitch_plan, lettering_along_path.py TextAlongPath). embroidery/batch.py `place_on_template` adds that line centred under the art, sized to the box + 20 mm, placed before the art so the name sews first. Names are still fitted on the blank page, then rendered once more into the template. A name wider than the line is an error: get_start_position goes negative, and shapely's interpolate then counts from the far end. Engine SVG output is baked with `scale_design(tree, 1.0)` (`bake_svg`). `resolve_font` accepts font.json display names (the engine's get_font_by_name does the same). lint `lettering_heights` also reads engine lettering groups (`inkstitch:lettering`, glyph groups from lib/lettering/font.py).
- How it was verified: tests/test_batch_template.py (8). Placement geometry, the design's own path kept, non-px refused, the wrap guard with a fake engine, display names, and lettering_heights with a control (the same group without the attribute is skipped). Engine differential: the name alone against the name in a 40 x 20 mm fill logo (same scale and size; the design is logo + gap + name tall; it has 500+ more stitches; the first colour block is the name, at the bottom); the baked SVG re-exported gives the same plan as the engine's DST within 1 DST unit. docs/evidence/P6-8/run_gate.py runs the whole Phase 6 chain on the SUMMIT logo, for 5 names in 2 colorways. I looked at sheet.png whole, and at the stitches of the R that lint flags.
- Lessons / gotchas for future agents: the first try wrapped "McKenzie" (M on top of the logo, the rest from the far end) without any engine error. Engine SVG output has transforms, and lint read raw `d` as 20 mm satin stitches against a 3.1 mm longest decoded stitch. A suggested font that fits the box can still fail on a cap: Bluenesia Satin's script hairlines sew 0.01-0.32 mm at 36 %. Design lessons are in skills/embroidery-digitization/SKILL.md §16, "Personalized cap sets".
- Follow-up tasks added to ROADMAP: P6-8a (lint width false positive on wrapped-rail glyphs), P6-8b (fit names by cap height so a set shares a letter height); both done in the same branch, see below
- Needs Ruky to test on a machine?: yes, worth it: sew one name (e.g. 003-McKenzie_original.dst) on a structured cap, to see the name-first order and the center-walk name columns

### P6-8a / P6-8b — engine-paired satin width in lint; one letter height for a name set
- Date / agent: 2026-12-11 / Claude Code (cloud session, Phase 6 gate thread)
- Branch / PR: `claude/project-thread-j1whnw` / PR #28 (with P6-8)
- Status: done
- What changed: P6-8a: artifact/gate.py `sectioned_widths` cuts both rails at the rungs and pairs each section at equal fractions, as lib/elements/satin_column.py plot_points_on_rails does over flattened_sections. check_satin uses it for the narrowest width of open satins that have rungs. No rungs, rungs in a different order on each rail, or closed rings fall back to nearest-point. The widest width keeps the nearest-point reading, because paired distance is never below nearest-point and could only add errors there. P6-8b: `font batch --height-by cap` holds the capital height of an "H" (sewn in the same engine call) to `--max-height-mm`, and rows gain `cap_height_mm`. The gate runs with it, and the logo is now 35 mm so Jo Ann's descender still fits the cap.
- How it was verified: tests/test_gate_sectioned_width.py (6). The spike satin reads 0.35 mm paired against 0.30 nearest-point, and the engine sews 0.45 (so both are lower bounds, paired the closer). There is a fallback test, a real pinch still fails, and the engine-rendered TT Directors R passes with a nearest-point control under 0.5 mm. Lint on the 5 reference designs and the SUMMIT logo, before and after: no error changed; on small_lettering some width_narrow warnings moved by sampling. tests/test_batch_template.py gains a fake-engine and an engine test for --height-by: the extent-mode control gives Jo Ann a smaller scale, and cap mode gives one scale. The gate was rerun: all 5 lint with no errors, and the sheet was checked whole.
- Lessons / gotchas for future agents: a width metric that ignores the engine's rail pairing can't tell "the other rail" from "another part of the same letter". Read the engine's pairing before tuning a threshold.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P7-1 / P7-1a — Auto Fabric; seamed split satins stay out of the wide band
- Date / agent: 2026-12-11 / Claude Code (cloud session, Phase 7 thread)
- Branch / PR: `claude/project-thread-tahoma` / PR #31
- Status: done (P7-1b open, needs a sew-out)
- What changed: `document set-fabric FABRIC` (commands/document.py, embroidery/fabric.py) stores the fabric in `session.context["fabric"]` (the engine never reads it, so not SVG metadata) and applies it to every element: satins through resize.recalc_satin at their own width (new `old_fabric` and `adopt_unset` arguments) plus the ladder's short-stitch keys; tatami fills from `FILL_FABRICS` (skill §13 recipes and §6 low-end pull comp; cap = presets/cap-structured-fill.json), other fill methods only underlay settings, cross-stitch/legacy skipped. Readers cited in fabric.py (FillStitch.row_spacing, fill_underlay_angle absolute degrees, fill_underlay_row_spacing, pull_compensation_px; satin_column.py ladder params). Widths are measured on a baked copy (CLAUDE.md rule 5) and written to the original by id. `document resize --fabric auto` and `tools shapes-to-satin` default to the project fabric. New `towel` fabric (fleece's ladder, pull comp 0.5). P7-1a: `spacing.has_seam` / `spacing_for(seam=True)`, used by auto-spacing, resize and set-fabric.
- How it was verified: tests/test_fabric.py (16): rules, hand-set kept, round trip, dry run, two-step undo, resize follows the project fabric; engine: fleece rows 0.35 vs control 0.25, knit sews 45/-45 underlay where the control sews 90 (direction histogram with a control: 25 diagonal stitches in the control from travel/locks, so the test bounds it rather than asserting zero), fleece satin 0.2 mm wider than standard (0.1 more comp per side); seam: 0.36 → 36/mm², 0.4 → 28 on wide_shape. docs/evidence/P7-1: all 5 reference designs × 5 fabrics exported, round trip reversible on all 5, sheets looked at whole.
- Lessons / gotchas for future agents: the first round-trip check compared against the as-is file and failed everywhere; Auto Fabric adopts unset values (width-rule spacing), so the baseline is the detected fabric applied. A 3.0 mm-wide test column sat exactly on fleece's zigzag threshold and flipped on float rounding after a resize; test widths away from band edges. The "diagonal stitches = 0" check on the control failed: travel and locks lay a few; measure with a control before asserting.
- Follow-up tasks added to ROADMAP: P7-1b (stretch presets push stacked cells to 36-40/mm²)
- Needs Ruky to test on a machine?: yes, P7-1b: sew cap_logo with `set-fabric fleece` on fleece and look at the border/fill edge

### P7-5 — laydown (knockdown) stitch
- Date / agent: 2026-12-11 / Claude Code (cloud session, Phase 7 thread)
- Branch / PR: `claude/project-thread-tahoma` / PR #31
- Status: done
- What changed: `tools laydown` (commands/tools.py end, embroidery/laydown.py): one filled path `laydown`, the art footprint (coverage.art_area + running lines widened 0.5 mm) grown by a margin and smoothed by `bridge_mm`, inserted as a root child before the first art branch so it sews first (nodes.py iterate_nodes: document order) with no transform; tatami at open row spacing, `grid` turns the fill underlay into the crossing direction (fill_underlay_angle = angle + 90, same row spacing). Defaults per project fabric. Params go through the schema validator.
- How it was verified: tests/test_laydown.py (8): placement first, first-thread colour, bridged footprint bounds, replace/remove/dry run, fabric presets, running-line footprint, dense-fill refusal; engine: stitches 1.5 mm past the art and in the gap between shapes (control: none), under 400 extra stitches, open sews one direction and grid two (measured by stitch midpoint; filtering points first paired non-consecutive stitches and found nothing). docs/evidence/P7-5: towel lettering and logo with grid/open laydowns, looked at whole.
- Lessons / gotchas for future agents: engine angle 45 shows at 135 in SVG's y-down frame. A 3 mm bridge joined two lines of text with a blob and left the sides bare; the margin already joins close letters, so the bridge defaults to 1 mm.
- Follow-up tasks added to ROADMAP: none (density under a grid laydown is part of P7-1b)
- Needs Ruky to test on a machine?: worth it: a towel monogram with and without `tools laydown`

### P7-2 / P7-3 — automatic overlaps and knockouts
- Date / agent: 2026-12-11 / Claude Code (cloud session, parallel Phase 7 thread; folded in by the Phase 7 thread)
- Branch / PR: `claude/project-thread-bg657o` / PR #35
- Status: done
- What changed: embroidery/overlap.py; `tools auto-overlap` and `tools auto-knockout` (`--dry-run`, `--id`, `--fabric`, `--margin-mm`; one undo step each). Overlap: each fill grows under every later element of another colour it touches (gap ≤ 0.2 mm counts), A ∪ (A ⊕ m ∩ B), never outside B. Knockout: each fill is cut to what shows under later covering elements plus the margin band, A ∩ (visible ⊕ m); covering = row fills and satins at spacing ≤ 0.6 mm; `--verify` keeps a cut only if the engine plans fewer stitches. Margin = max(fabric joint_overlap_mm, 2 × pull comp): 0.4 standard/twill, 0.6 knit/fleece, 0.8 cap; fabric from session.context (P7-1). Readers: nodes.py iterate_nodes (order), fill_stitch.py original_shape (largest subpath = shell, so a split result is written as `<id>`, `<id>_part1`...).
- How it was verified: tests/test_overlap.py (18) incl. engine differentials (red's needle reaches < 25.1 mm before, > 25.3 after; hidden bg points > 100 → 0; a 6 mm interior hole rejected by the engine check, 20 mm kept). Landscape reach past the art edge 0.021 → 0.40-0.41 mm. SUMMIT: sun 764 → 688 stitches, snow-cap holes rejected (would add stitches). round_patch fill 7443 → 7203 stitches, hidden points 916 → 0, showing colour unchanged (control: border dropped 20.6 %). docs/evidence/P7-2, P7-3.
- Lessons / gotchas for future agents: a knockout hole inside a fill usually costs stitches (rows break and travel round it): 8 × 8 mm in 40 × 30 added 24, 20 × 20 saved 233, so the engine decides per element. Plan colours drift by one in a channel; match blocks by nearest colour. A flat needle render can't show a pull gap: draw lower layers alone with the art edges and measure needle reach against a control.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: worth it on a landscape or SUMMIT sew-out (does 0.4 mm close the pull gap?)

### P7-4 — branching: hidden travel instead of trims
- Date / agent: 2026-12-11 / Claude Code (cloud session, parallel Phase 7 thread; folded in by the Phase 7 thread)
- Branch / PR: `claude/project-thread-d7agkg` / PR #32
- Status: done
- What changed: embroidery/branching.py; `tools sequence --branch` (`--keep-order`, `--same-color-only`, `--inset-mm`, `--max-travel-mm`); `--cap --branch` keeps the cap order and adds travel. sequence.plan refactored into sequence.runs() (no behaviour change); runs holding a branch travel are left alone by `--cap` alone. Readers: iterate_nodes (order), stroke.py stroke_method (running stitch default, first_stitch = first coordinate), fill_stitch.py get_ending_point/get_starting_point and satin_column.py end/start_at_nearest_point (the engine follows the travel's ends), stitch_plan.py (no locks under collapse_len), commands.py target_point.
- How it was verified: tests/test_branching.py (13, 2 engine). Flower --keep-order: trims 6 → 1, 15.6 mm travel buried under the centre, 0 mm on open fabric (control: a straight travel across bare fabric measured 15.6 mm exposed). Disc-first sun: 9 → 1 trims, reordered rays first. mm-unit doc in a translate+scale group: same lengths. Reference designs and SUMMIT: unchanged, each pair's trim kept with a `not_branched` reason. docs/evidence/P7-4.
- Lessons / gotchas for future agents: never mark generated travel `autorun-underpath` (`tools auto-run` deletes those and would leave an untrimmed jump); use an own marker and record the trim replaced. Overlapping units need the travel to step 1.5 mm into the next unit, not a zero-length join.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P7-6 — production worksheet (PDF)
- Date / agent: 2026-12-11 / Claude Code (cloud session, parallel Phase 7 thread; folded in by the Phase 7 thread)
- Branch / PR: `claude/project-thread-ksqey3` / PR #33
- Status: done
- What changed: embroidery/worksheet.py, `export worksheet --project --out [--format] [--title] [--spm]`: one A4 page: the design to scale in its hoop or cap sewing field, size, stitches, colours, colour changes, trims, run time, format, fabric, backing, a thread-order table (swatch, name, number, brand, hex, stitches, needle box), notes and sign-off. Readers: lib/extensions/thread_list.py ThreadList (names/numbers via ThreadCatalog.match_and_apply_palette; parsed by line shape because labels are translated); counts from the machine file via pyembroidery; hoop/cap/fabric/backing from the project.
- How it was verified: tests/test_worksheet.py (18, 5 engine). Differentials: palette metadata turns empty names into Madeira names with identical counts; recolouring changes the hex column. Controls: total = `export file` count = decoded count; per-thread counts sum to the total; size within 0.5 mm of the decoded box. Both sample pages looked at whole (docs/evidence/P7-6).
- Lessons / gotchas for future agents: Thread List prints `None #None - None` for an unmatched colour; treat literal None as empty. The plan count (4885) and the DST count (4874) differ: print the file's. Per-thread trims aren't reliable from a machine file (DST put all 3 cap_logo trims in the last block): total only. Near-white thread gets a grey edge on the picture.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no (worth a look at whether the operator fields match the shop's)

### P7-7 — realistic preview and cap-front mockup
- Date / agent: 2026-12-11 / Claude Code (cloud session, parallel Phase 7 thread; folded in by the Phase 7 thread)
- Branch / PR: `claude/project-thread-zm8z6h` / PR #36
- Status: done
- What changed: embroidery/mockup.py; `preview realistic` (the engine's png_realistic on a fabric colour set as namedview pagecolor: png_simple.py generate_png, svg_data.py get_pagecolor) and `preview cap-mockup` (renders on black and on white give alpha by difference matting; wrapped onto a drawn structured/unstructured/trucker/beanie cap by arc length, sewable box from cap.py limits(), size checks from cap.py findings()).
- How it was verified: tests/test_preview_mockup.py (20). Controls: matting a synthetic composite returns alpha < 1 % and colour ≤ 3/255 off; a 60 × 20 mm block measures 58.9 mm (2R sin(30/R), R 92) × 20; a 10 mm bill gap moves it 10 mm. Engine: fabric colour changes only background pixels; `--id` drops the other element; an empty design fails. cap_logo render 50.2 mm vs DST 50.0 mm. docs/evidence/P7-7.
- Lessons / gotchas for future agents: the engine has no transparent background (`#RRGGBB00` and `none` both come out white): render twice. Inkscape must be on PATH or the engine exits 0 with no PNG; check the PNG magic bytes.
- Follow-up ideas (not on the roadmap): a flat-garment (left chest) mockup reusing the matte; tune CAP_MODELS to a photo of a cap Ruky sells.
- Needs Ruky to test on a machine?: no

### P7-8 — multi-hoop splitting with alignment marks
- Date / agent: 2026-12-11 / Claude Code (cloud session, parallel Phase 7 thread; folded in by the Phase 7 thread)
- Branch / PR: `claude/project-thread-fbbuid` / PR #34
- Status: done
- What changed: `multihoop split` (commands/multihoop.py, embroidery/multihoop.py): fewest hoopings covering the design with ≥ `--overlap-mm` (20) between neighbours, sewn row by row; one seam per overlap where it crosses fewest objects; objects that fit one hooping whole are never cut; the rest cut on lines 0.5 mm past the seam each way (1 mm overlap; fills/runs svg/knife.py, satins the engine's cut_satin, a ring crossed twice handed over per crossing); a global origin command at each frame centre (lib/output.py get_origin); two 6 mm alignment crosses per overlap in their own colour (earlier hooping last, later first), on bare fabric when there is any; each exported file decoded and checked inside its field. Writes hoop_<n>.svg, machine files and hoops.json; the project is unchanged.
- How it was verified: tests/test_multihoop.py (15). Engine: the marks hooping 1 sews last land within DST resolution of hooping 2's after `move_mm`; without the origin command (control) they miss by > 5 mm; a doubly crossed satin ring is cut and its halves meet. cap_logo at 170 mm: 2 hoopings of 130x180 (seam between A and P, marks clear) and 2 × 2 of 100x100 (all marks on stitching, warned). docs/evidence/P7-8.
- Lessons / gotchas for future agents: pieces reaching 0.5 mm past the seam were "crossing" it and recut forever (hang); flatten_path took SVG arcs to their endpoint (normalise to M/L/C/Z first); cut_satin's refit beziers overshoot ~0.2 mm, so fits allow 0.5 mm; a design exactly the field's width asked for two hoopings (tolerance 1e-6).
- Follow-up ideas (not on the roadmap): smarter fallback mark spots; join ring pieces (one fewer tie-off); staggered layouts to keep tall lettering out of a horizontal seam.
- Needs Ruky to test on a machine?: yes, a two-hooping sew-out (like P3-7)

### P7-9 — Phase 7 gate
- Date / agent: 2026-12-11 / Claude Code (cloud session, Phase 7 thread)
- Branch / PR: `claude/project-thread-tahoma` / PR #37
- Status: done (P7-1b and P7-9a wait on sew-outs)
- What changed: docs/evidence/P7-9/run_gate.py chains every Phase 7 tool on the five reference designs as a shop would (context, set-fabric, laydown on towel/knit/fleece, auto-overlap, auto-knockout, sequence --branch (--cap on the cap), lint, density, DST, worksheet, realistic preview / cap mockup) and splits a 150 mm round_patch for a 100 × 100 hoop. Fixes from the gate: embroidery/sequence.py `is_laydown` (runs() never moves laydown pieces, so cap order and branching leave them first); embroidery/laydown.py `pieces()`, `is_laydown_id` and `trim_after` (one trimmed path per separate part: element.py trim_after); `tools laydown` colour defaults to the context garment colour and warns when a first-thread margin would show; embroidery/overlap.py collect() marks the laydown non-editable; embroidery/fabric.py keeps one underlay layer on fills under 5 mm (SMALL_FILL_MM, skill §12), measured on the filled shape, not the path bbox.
- How it was verified: tests/test_laydown.py TestGateFindings (sequence --branch and --cap keep the laydown first, pieces trimmed, knockout leaves it alone, garment colour from context) and TestGateFindingsEngine (longest thread > 20 mm on a one-path control, < 10 mm fixed); tests/test_fabric.py small-fill tests (4.9 × 6 mm gets no cross-hatch, 5.0 does, shrinking removes it, an arc-drawn disc is not small). Gate: no lint or density errors on any design; sheet, worksheet page, cap mockup and multi-hoop reassembly looked at whole. P7-1 and P7-5 evidence re-run (only small_lettering's numbers moved).
- Lessons / gotchas for future agents: every Phase 7 item passed its own evidence and still broke when chained; a gate that runs the tools in the order a shop would is where the interactions show. A path bbox takes an SVG arc to its endpoint: measure shapes through shapely after transform_d, never with path_bbox, when arcs are possible. preview realistic needs `inkscape` on PATH (`apt-get install inkscape` in a fresh container).
- Follow-up tasks added to ROADMAP: P7-9a (towel pull comp on narrow lettering)
- Needs Ruky to test on a machine?: yes: P7-1b (fleece cap_logo), P7-9a (towel lettering), and the P7-5 towel laydown

### P7-9a / P7-9b / P7-9e — Ruky's review of the gate
- Date / agent: 2026-12-11 / Claude Code (cloud session, Phase 7 thread)
- Branch / PR: `claude/project-thread-tahoma` / PR #38
- Status: P7-9b and P7-9e done; P7-9a rule in place, sew-out open. P7-9c (multi-hoop seams) and P7-9d (wide satin seams) run in parallel threads.
- What changed: Ruky scored the gate 6.5/10 with four priorities (lettering trims, laydown outline and small pile text, multi-hoop seams, wide-shape seams). embroidery/trims.py `plan_letter_connectors` / `apply_letter_connectors` and `tools optimize-trims --lettering [--max-connector-mm 3]`: the next same-colour letter starts at its nearest point (satin_column.py start_point, start_at_nearest_point default True) and the trim goes when that is ≤ 3 mm from a known exit (fixed satin end or ending_point command). embroidery/laydown.py `silhouette` (hull/smooth/follow) and `edge_d`; `tools laydown --shape hull --edge` writes `<piece>_edge` running lines that carry the trims (the fill ends nearest the edge start: fill_stitch.py get_ending_point). embroidery/resize.py `pull_comp_for(width, pc, fabric)`: towel/fleece satins under 2 mm get ≤ 0.25 mm a side (also in shapes-to-satin's ladder). `tools letter-spacing --add-mm` translates each letter group of a text line about the line's centre (engine applies ancestor transforms: lib/svg/path.py get_node_transform). Gate recipe: small_lettering +0.4 mm spacing, every design `optimize-trims --lettering`.
- How it was verified: tests/test_lettering_production.py (10): connector plan known answers (2.5 mm routed, 5.5 mm kept), colour change keeps its trim, threshold warning; engine: trims 2 → 1 with no stitch over 3 mm; letter spacing moves the end letters ±0.5 and the engine sews the line 2.0 mm wider for +1 mm; pile comp rule, set-fabric round trip, engine sews a 1.2 mm towel column 0.5 mm narrower than at the old 0.5 a side. tests/test_laydown.py TestShape (hull convex and covering follow, edge inside the piece) and TestShapeEngine (edge adds a line of needle points 0.3 mm inside the outline against a --no-edge control). Gate re-run, sheet looked at whole: small_lettering trims 19 → 12, peak 32 → 28, counters of EST 2026 open in the render; no lint or density errors on any design.
- Lessons / gotchas for future agents: the laydown's jagged look was mostly the open rows' staircase at 45°, not the footprint; an edge run fixes that, a hull fixes the outline. Engine satins already start at their nearest point by default; our one-pass setting turned it off after each trim, so dropping a trim must turn it back on. An untrimmed connector between letters is thread on the fabric, visible on a contrasting garment even at 1-2 mm: say so rather than call it hidden. Test fixtures that the CLI opens are rewritten in place: copy the original again for a control, or the "before" is already the "after".
- Follow-up tasks added to ROADMAP: P7-9c, P7-9d (parallel threads); P7-9a stays open for the towel sew-out
- Needs Ruky to test on a machine?: yes, small_lettering on a towel: the 0.25 mm comp, +0.4 mm spacing, the untrimmed connectors and the hull laydown with its edge

### P7-9a / P7-9e — Ruky's second review
- Date / agent: 2026-12-11 / Claude Code (cloud session, Phase 7 thread)
- Branch / PR: `claude/project-thread-tahoma` / PR #38
- Status: done (P7-9a numbers still wait on a towel sew-out; the blue wide_shape bar is P7-9d's)
- What changed: `tools laydown --shape` default `contour` (the hull's lattice in the negative space shows unless the thread matches the garment); embroidery/worksheet.py `laydown_thread` + `build(laydown=)`: thread 1 labelled "Knockdown (match fabric)" with an operator note, or "+ knockdown" when it shares the first art thread; resize.PILE_NARROW_COMP_MM 0.25 → 0.15 and new PILE_NARROW_SPACING_MM 0.5 (spacing rule and shapes-to-satin ladder); gate spreads EST 2026 by 0.6 mm.
- How it was verified: tests/test_laydown.py test_default_is_the_contour; tests/test_worksheet.py TestKnockdownLabel (own block, shared thread, from the document) and an engine end-to-end on small_lettering; tests/test_lettering_production.py updated (0.15 comp, 0.5 spacing, reversible; engine: the 1.2 mm towel column sews 0.7 mm narrower than at 0.5 a side). Gate re-run, sheet and worksheet page looked at whole.
- Lessons / gotchas for future agents: the two reviews pulled the laydown outline opposite ways (smooth band, then contour); what made the first look jagged was the rows' staircase, which the edge run fixes either way. Say which effect a change targets before changing the shape.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: yes, the P7-9a towel sew-out

### P7-9c — multi-hoop seams in fills
- Date / agent: 2026-12-11 / Claude Code (cloud session, parallel Phase 7 thread; folded in by the Phase 7 thread)
- Branch / PR: `claude/project-thread-mx7q9m` / PR #40
- Status: done (sew-out open: P7-9h)
- What changed: `multihoop split` cuts each tatami fill that crosses a seam on a staggered line (`staggered_seam`, golden-ratio band offsets within ±1.5 mm; 2 mm bands joined by steps along the rows where the rows cross the seam at 30° or more, 10 mm bands with steps straight across where they run along it) and overlaps fill pieces 2 mm (`--fill-seam-overlap-mm`; satins and runs keep 1 mm). New flags `--seam-stagger-mm`, `--stagger-band-mm`, `--parallel-band-mm`; payload `fill_seams`. Readers: row direction (cos a, -sin a) for inkstitch:angle (fill_stitch.py FillStitch.angle, fill.py intersect_region_with_grating) in document space (svg/path.py apply_transforms); only the default fill method staggers (schema/probe.py fill_method_aliases).
- How it was verified: tests/test_multihoop.py (34) incl. two engine differentials (row ends span < 0.3 mm straight vs > 2 mm staggered, every row overlaps, no travel on top; a column with rows along its seam: edge span < 0.5 vs > 2 mm, equal jumps and trims). round_patch 150 mm, 2 × 2 in 100x100: 1 mm straight leaves a gap on every row at a 1.5 mm miss, staggered 2 mm none (3 % at 2.0 mm on the horizontal seam); +3.2 % stitches; 24 jumps + trims in every variant; fill travel on top 0 mm (0.6 mm at the 4-way corner, sewn over later). Measurement `tests/multihoop_measure.py exposed_travel` checked against controls (travel before rows, after rows, slanted row turns). docs/evidence/P7-9c.
- Lessons / gotchas for future agents: the review's long diagonals were underpath travel the render draws at full weight; measure whether travel is on top before "fixing" it. A staggered piece's farthest vertex can sit across the straight seam line: side pieces by an interior point against the actual cut polyline. Include the stagger in the "crosses the seam" reach or the 2 × 2 grid recuts forever (P7-8's hang again). The first travel measure counted 0.26 mm row turns on the cut edge as 14-30 mm of exposed travel: a 1 mm floor and a control fixed it.
- Follow-up tasks added to ROADMAP: P7-9h (satins and non-tatami fills cut straight, 4-way corner stack, sew-out)
- Needs Ruky to test on a machine?: yes: offset the second hooping ~1.5 mm, old vs staggered

### P7-9d — wide satins without a straight seam
- Date / agent: 2026-12-11 / Claude Code (cloud session, parallel Phase 7 thread; folded in by the Phase 7 thread)
- Branch / PR: `claude/project-thread-uk3ay8` / PR #39
- Status: done
- What changed: `tools wide-satins` (end of commands/tools.py; embroidery/wide_shapes.py plan_wide_satin, split_parts, split_settings, satin_outline, centre_line): a satin sewing stitches over 7 mm, or whose split cuts line up or can reach a rail (staggered, simple, random phase), becomes an equal split with each cut moved by up to 40 % of a part every row (n = fewest parts with width/n × 1.4 ≤ 7 mm, length = width/(n − 0.5)), zigzag underlay split too; a column whose width at least doubles (or `--to fill`) becomes a guided fill between its rails along its own centre line (`_attach_flow_guide`, shared with `tools guide-fill`). `spacing.has_seam` counts `split_method=simple` as a seam and not the default split with ≥ 20 % jitter; `sewn_length_mm` knows jittered parts; `params auto-split --method staggered` writes `split_staggers=1.618`. Merged with PR #38's pile spacing rule (resize takes both).
- How it was verified: tests/test_wide_satins.py (18), engine-backed measures checked first against controls (no cuts, equal split, engine 4 staggers, golden staggers with short edge pieces). wide_shape 14 mm band: nearest cut 0.17 mm (equal) → 0.39 mm (jitter 40 %), shortest edge piece 2.10 mm; golden staggers spread cuts best (1.08) but left 91 of 752 edge pieces under 1.5 mm (0.11 mm shortest). tests/test_auto_spacing.py split cap allows 7.1 mm (7.057 measured with golden staggers, not traced to one engine line). docs/evidence/P7-9d.
- Lessons / gotchas for future agents: the horizontal lines in the review's renders sat at 0.83, 0.74 and 0.63 of the height at 300, 400 and 500 dpi: png_realistic aliasing, not stitches; check a render "line" at two dpi. Staggered and random-phase splits place cuts by distance from a rail, so the edge piece sweeps to 0 (the engine drops none): check the shortest edge piece, not only the seam. Faint bands near the ends are rung spacing steps on the inner rail (3-10 % per rung), too small to change without a sew-out.
- Follow-up tasks added to ROADMAP: P7-9f (guided fill penetrations line up, outer-edge notches), P7-9g (more rungs on curved satins, low)
- Needs Ruky to test on a machine?: yes, wide_shape after `tools wide-satins` + `params auto-spacing`: no seam, no edge chewing, no rung bands

### P8-1 — 3D puff
- Date / agent: 2026-12-11 / Claude Code (cloud session, Phase 8 thread)
- Branch / PR: `claude/project-thread-d125u1` / PR #44
- Status: done (sew-out open: P8-1a)
- What changed: `tools puff` (commands/puff.py, embroidery/puff.py) and `skills/3d-puff/SKILL.md`. Puff settings per column, feathered end caps (`<id>_puff_cap_start|end`, outer rail 0.5 mm past the end, inner rail 1.5 mm in, tapered 20 %, `random_width_decrease_percent="0 40"`), joined ends detected geometrically, puff moved after every flat element (transforms recomputed) and `stop_after` on the last flat element. Design context `puff`.
- How it was verified: tests/test_puff.py (25; engine: rail gap 0.40 → 0.18, no insets on a straight column vs 60+ in the control, one 4 mm centre run, caps reach 0.5 mm past each end with a scattered inner edge, DST colour changes + stops +1 with the stop). Whole plan of puff_demo looked at (docs/evidence/P8-1/sheet.png).
- Lessons / gotchas for future agents: Ink/Stitch's zigzag spacing is peak to peak = the same-rail penetration gap (measured), so Wilcom/Hatch puff spacings map by their ratio to their own default. Dense satins trip short-stitch insets on straight edges. A fresh container's schema is the bootstrap one until `schema extract`, and tests always use it: validate only names the loaded schema knows.
- Follow-up tasks added to ROADMAP: P8-1a
- Needs Ruky to test on a machine?: yes (P8-1a)

### P8-4 — raised satin lettering
- Date / agent: 2026-12-11 / Claude Code (cloud session, Phase 8 thread)
- Branch / PR: `claude/project-thread-d125u1` / PR #44
- Status: done (sew-out open: P8-4a)
- What changed: `tools raise-lettering` (commands/raised.py, embroidery/raised.py): padded (pads `<id>_raise_pad<k>` before each column, clipped across the column at junctions) or puff (run_puff, non-strict). `tools puff` keeps auto_satin travel (`path_type="satin-underpath"`) with the puff.
- How it was verified: tests/test_raised.py (16; engine: three penetration widths 33.0/33.4/33.8, 2.5× stitches; junction peak density lower with clipping than without). DejaVu Sans Bold PUFF 25 mm: peak 28 → 36 unclipped (44 at 4 layers) → 28 clipped. Whole-line renders looked at.
- Lessons / gotchas for future agents: cutting each rail on its own skewed the stem's padding into diagonal stitches where the F's bar overlapped one rail by 0.2 mm; only the whole-letter render showed it. Cut across the column. A router's travel runs belong with the columns they join.
- Follow-up tasks added to ROADMAP: P8-4a
- Needs Ruky to test on a machine?: yes (P8-4a)

### P8-5 — texture effects
- Date / agent: 2026-12-11 / Claude Code (cloud session, Phase 8 thread)
- Branch / PR: `claude/project-thread-d125u1` / PR #44
- Status: done
- What changed: `tools carve` (engine pattern markers: lines `<id>_carve` with pattern_interval/offset, `--emboss` shapes as fill patterns, target wrapped in `<id>_texture`) and `tools hand-stitch` (commands/texture.py, embroidery/texture.py).
- How it was verified: tests/test_texture.py (13; engine: 150+ penetrations on carving lines vs under 10, emboss leaves < 10 points inside vs 50+, a 16 mm float; hand run step sd > 0.3 vs < 0.05, 0.1-0.4 mm off the line; satin width varies). Sheet looked at (docs/evidence/P8-5).
- Lessons / gotchas for future agents: the engine's selection_to_pattern is a GUI dialog; the marker is just a style plus two attrs, read by lib/marker.py. A pattern hits its whole group.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: optional (texture look)

### P8-2 — appliqué conversion
- Date / agent: 2026-12-11 / Claude Code (cloud session, parallel Phase 8 thread; folded in by the Phase 8 thread)
- Branch / PR: `claude/project-thread-37fi8u` / PR #43
- Status: done (sew-out open: P8-2a)
- What changed: `applique convert/remove` (commands/applique.py, embroidery/applique.py): per outline (holes too) a placement run, a zigzag (or `--tackdown run`) tack-down and a cover satin centred on the outline; `stop_after` on the last placement and tack-down, `trim_after` on the others; shapes kept `display:none`; `--cut-file` (mm SVG, `--mirror-cut`); `tools sequence` treats an appliqué group as a route. Defaults from the engine's emilio_20_applique font (tack-down 1.48 mm at 1.0, cover 3.39 mm at 0.3, pull comp 0.3, placement 2.5 mm).
- How it was verified: tests/test_applique.py (15; engine: stops present vs absent in the control, placement on the outline, tack-down ±0.75 mm, cover on both sides of the edge). Whole design plotted per stop (docs/evidence/P8-2/phases.png); DST writes stops as colour changes, PES keeps STOP.
- Lessons / gotchas for future agents: mitre joins on the shrunk rail grew a 6 mm spike at a heart's cleft (use round joins); put a rung on each corner's bisector or stitches cut across star tips; probe each rail on its own side; start a ring satin where the column is plain width.
- Follow-up tasks added to ROADMAP: P8-2a
- Needs Ruky to test on a machine?: yes (P8-2a)

### P8-3 — gradient fill blends
- Date / agent: 2026-12-11 / Claude Code (cloud session, parallel Phase 8 thread; folded in by the Phase 8 thread)
- Branch / PR: `claude/project-thread-0s5n5a` / PR #42
- Status: done
- What changed: `gradient set/info/clear/blocks` (commands/gradient.py, embroidery/gradient.py): userSpaceOnUse `<linearGradient>` spanning the flattened outline, `fill_method=linear_gradient_fill`, underlay warning / `--no-underlay`; `blocks` wraps the engine's gradient_blocks and drops the copied gradient method.
- How it was verified: tests/test_gradient.py (19, 7 engine differentials: direction flip swaps colour centroids, objectBoundingBox vs user space, rotated group, underlay colour, tatami sews only the first stop, blocks ramp). Centroid measure controlled on a flat fill. docs/evidence/P8-3.
- Lessons / gotchas for future agents: objectBoundingBox gradients are silently wrong (read as a 1 px line); gradient_blocks copies `fill_method` and kills the ramp; box endpoints miss on curved shapes; an SVG with inkstitch attrs but no `inkstitch_svg_version` makes the binary open an update dialog (exit 1 without X, hangs under Xvfb).
- Follow-up tasks added to ROADMAP: P8-3a (param table refuses underlay params on linear_gradient_fill)
- Needs Ruky to test on a machine?: optional (blend smoothness)

### P8-6 — motif runs and fills
- Date / agent: 2026-12-11 / Claude Code (cloud session, parallel Phase 8 thread; folded in by the Phase 8 thread)
- Branch / PR: `claude/project-thread-shrrew` / PR #47
- Status: done
- What changed: `motif list/run/fill` (commands/motif.py, embroidery/motif.py): manual-stitch paths with `force_lock_stitches` (lib/elements/stroke.py), motifs bent point by point along the line with a smoothed normal, two-pass motifs, fills on phase-locked rows clipped segment by segment, travel only along the edge, trim past `--max-travel-mm` 30; built-ins plus `--motif-from`.
- How it was verified: tests/test_motif.py (19 for P8-6; engine: motif node steps appear contiguously in the plan only with manual_stitch, ties only with force_lock_stitches, fill paths sew node for node with chains-1 trims). Whole demo render (docs/evidence/P8-6/whole_demo.png) caught a straight travel across the fill that every count passed.
- Lessons / gotchas for future agents: the engine's guided ripple turns each copy by the chord to the previous one (lags a repeat of curvature); keep motif corners when clipping; an open fill shows its travel, so keep it on the edge.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: optional

### P8-7 — fishbone satin
- Date / agent: 2026-12-11 / Claude Code (cloud session, parallel Phase 8 thread; folded in by the Phase 8 thread)
- Branch / PR: `claude/project-thread-shrrew` / PR #47
- Status: done
- What changed: `fishbone apply` (commands/motif.py, embroidery/fishbone.py): satin columns become fishbone manual-stitch paths; hidden return on the next stitch, tan(angle) = spacing / (2 × overlap); tilt ramps to square at square ends; rails/rungs paired like `SatinColumn.rail_indices`; edge-walk underlay; warns over 7 mm.
- How it was verified: tests/test_motif.py (fishbone part; engine: the plan follows the fishbone's node steps, longest stitch equals the reported one and is under 0.85 of the satin's). docs/evidence/P8-7 (12 mm leaf: 12 mm satin stitches → 8.1 mm).
- Lessons / gotchas for future agents: the engine has no fishbone (satin methods are satin, e_stitch, s_stitch, zigzag); satin-guided ripples scale the pattern with the width, so density changes.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: optional

### P8-8 — photo stitch
- Date / agent: 2026-12-12 / Claude Code (cloud session, parallel Phase 8 thread; folded in by the Phase 8 thread)
- Branch / PR: `claude/project-thread-yi4zwr` / PR #46
- Status: done (sew-out open: P8-8a)
- What changed: `photo stitch` (commands/photo.py, trace/photo_stitch.py): pixels matched in Lab to fabric + (thread, coverage level) mixes, regions merged by similarity, one tatami fill per region at its level's row spacing, underlay off, underpath off where sparse, lightest thread first, Jump to Trim; `--check` measures the engine's plan.
- How it was verified: tests/test_photo_stitch.py (14, 5 engine; coverage per level within 0.03 of the model). camera/chelsea/astronaut: render vs prediction ΔE 4.7-6.8, longest loose thread 3.1 mm. docs/evidence/P8-8.
- Lessons / gotchas for future agents: coverage is measured, not w/s (dense rows saturate); space levels by lightness; average renders in linear light (sRGB averaging biased ΔE 9.2 vs 3.5); trim same-colour jumps.
- Follow-up tasks added to ROADMAP: P8-8a
- Needs Ruky to test on a machine?: yes (P8-8a)

### P8-9 — thread painting
- Date / agent: 2026-12-12 / Claude Code (cloud session, parallel Phase 8 thread; folded in by the Phase 8 thread)
- Branch / PR: `claude/project-thread-yi4zwr` / PR #46
- Status: done (sew-out open: P8-8a)
- What changed: `photo paint` (trace/photo_stitch.py layered=True): two sparse layers of different threads stacked at crossing row angles (180/N apart), rows optionally following the photo's strokes; stacking penalised (ΔE 4).
- How it was verified: tests/test_photo_stitch.py (stacked layers match the model only when crossing: ΔE 3.4 at 0/90 vs 23.3 at 45/45; rows follow the photo only when asked). Four-thread chelsea ΔE 4.7 → 4.1. docs/evidence/P8-9.
- Lessons / gotchas for future agents: stacking needs crossing rows; merge on the joint map before per thread.
- Follow-up tasks added to ROADMAP: P8-8a
- Needs Ruky to test on a machine?: yes (P8-8a)

### P8-10 — import DST/PES as editable elements
- Date / agent: 2026-12-12 / Claude Code (cloud session, parallel Phase 8 thread; folded in by the Phase 8 thread)
- Branch / PR: `claude/project-thread-2tpjm3` / PR #45
- Status: done
- What changed: `document import-machine` (commands/machine_import.py, embroidery/machine_import.py): the engine's `input` extension reads the file; runs are cut into strokes and rebuilt as satin columns (rails through row ends, spacing measured like `_stitch_distance`), tatami fills (angle, spacing, stitch length measured; sections unioned) or running stitch; underlay, travel and ties absorbed; one origin command; file colours kept; `check` payload; `--exact`.
- How it was verified: tests/test_machine_import.py (20; controls: self 0 mm, 1.5 mm shift reads 1.5, removed stripe reads as holes; differentials: fill angle, doubled spacing halves thread, origin moves the export). Eight reference files: outline p95 0.14-0.32 mm, thread ratio 1.01-1.13. docs/evidence/P8-10.
- Lessons / gotchas for future agents: read stitches as rows (turn stitch = fill, shared ends = satin); ends lie (travel/tie rows pinch rails); fills come in short sections; pyembroidery and the engine disagree about where a PES sits; use the engine's reading.
- Follow-up tasks added to ROADMAP: P8-10a
- Needs Ruky to test on a machine?: no

### P8-1b, P8-1c, P8-5a, P8-5b — Ruky's review of PR #44
- Date / agent: 2026-12-13 / Claude Code (cloud session, Phase 8 thread)
- Branch / PR: `claude/project-thread-d125u1` / PR #48
- Status: done
- What changed: (1) puff end caps in the column's own frame: inner rail on the centre-line normal at the cap depth, full width; only the outer rail, 0.5 mm past the open end, feathered (`0 25`). (2) `tools puff` rebuilds rungs every 1 mm square to the centre line (rails kept as drawn; `--keep-rungs`). (3a) `tools carve --emboss` measures the longest float on the engine's plan, warns over 8.0 mm in Ruky's words, notes under 3.0 mm, `--split-floats` adds split lines until ≤ 7.5 mm. (3b) export and previews knock out fills under later covering fills with a 0.5-0.8 mm underlap on a copy (`export_knockout.py`, `overlap.export_knockouts`), `--knockout false` / `--overlay` / `data-cli-overlay`.
- How it was verified: tests/test_puff.py (arch: worst stitch-to-stitch turn < 3°, a third of a control with a skewed crown rung; caps cut past the end and feathered only outside; curved rails kept), tests/test_texture.py (float control 4.0 mm without emboss; 16 mm measured, 7 mm after split, split adds 20+ penetrations inside), tests/test_export_knockout.py (rule tests; engine: the under fill's block spans 30 → 20.5 mm, design file byte-identical, off == overlay). Whole-plan renders of puff_demo and PUFF lettering looked at: no pinch at the U's legs, no crown seam.
- Lessons / gotchas for future agents: rebuilding a satin's rungs from a flattened copy of its rails (12 points a curve) put corners in the rails, and the stitches kinked into wedges at each corner; keep the rails' own curves and replace only the rungs. An emboss float is longer than the zone: the engine keeps the nearest penetrations outside it, so float = step × (⌊chord/step⌋ + 2) (16 mm through a 10 mm dot). A pattern-split line inside an emboss reads as a groove: split only what is over 7.5 mm.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: yes, with P8-1a (caps) and an emboss with and without --split-floats

### P8-1d — Ruky's 2nd review of the puff sheet
- Date / agent: 2026-12-13 / Claude Code (cloud session, Phase 8 thread)
- Branch / PR: `claude/project-thread-d125u1` / PR #48
- Status: done
- What changed: `tools puff`: joins extend the joining column 0.8 mm (`extend_end`, rail curves kept) and order it before the column it runs into (`sew_order`, `_bars_before_stems`); `continues` (end edge + same direction within 35°) separates the satin router's cuts of one stroke from real junctions; caps 0.28 mm, no feather, inserted before their column; columns over 10 mm get the jittered split (`split_settings`), hard limit 20 mm.
- How it was verified: tests/test_puff.py engine: a T's stem reaches y 13.2 (0.8 into the bar) and the bar's stitches come last; cap outer ends on one line (x < 4.55) at a 0.28 mm median gap, cap before column; a 14 mm column has 100+ interior cut points over 12+ half-mm bands, longest stitch < 7.5 mm. PUFF whole line and P junction zoom looked at; trims 12 before and after.
- Lessons / gotchas for future agents: the satin router cuts one stem into pieces that meet end to end; treating those as junctions stacks overlaps along the stem. Tell them apart by direction, not by contact alone. The fan-like clusters in a 14 px/mm overview of a U bowl are moiré; zoom before chasing them.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: yes, with P8-1a

### P9-1 — MCP server mode
- Date / agent: 2026-12-13 / Claude Code (cloud session, Phase 9 thread)
- Branch / PR: `claude/project-thread-u9rvhz` / PR #51
- Status: done
- What changed: `mcp serve` / `mcp tools` (mcp_server.py, commands/mcp_group.py; extra `[mcp]`, `mcp>=2.3`). Tools mined from the Click tree, one per leaf command (162); schema keys are the options as typed; `project` covers the global and a command's own `--project`; `params_set` takes `extra_options`; unknown keys refused with the accepted list. A call is `python -m cli_anything_inkstitch --json …` in a child with stdin closed; isError with stderr on non-zero exit; image files named in a payload attached; skills as `skill://` resources (shipped in the wheel). SPEC §2.20, README.
- How it was verified: tests/test_mcp_server.py (181): every command a tool, every option in its schema; argv round trip through each command's own Click parser for all 162 tools; real MCP client in-process and over stdio (open, list, params set, undo); engine differential: typed CLI and MCP export identical DST stitches, MCP row spacing 0.6 → 0.3 gives > 1.5× the stitches. docs/evidence/P9-1 (demo_session.py over stdio; stitch_sim_via_mcp.png is the image the server returned, looked at).
- Lessons / gotchas for future agents: several commands declare their own `--project` as required, which the global `--project` does not satisfy (found only by the stdio test, not by the argv round trip). Key tools by the option name, not Click's dest (`--width` is `img_width` inside). A flag like `--no-engine-check` stores False into `engine_check_on`: key it by the flag so `true` means "pass it". Under stdio the server's stdin is the protocol; every child must get DEVNULL. The `mcp` package 2.x API differs from 1.x (lowlevel `Server(on_list_tools=…)`, `mcp_types`, `Client(server)` in-process).
- Follow-up tasks added to ROADMAP: P9-1a (tool annotations), P9-1b (batch tool), P9-1c (HTTP transport)
- Needs Ruky to test on a machine?: optional: add it to Claude Desktop (`{"command": "cli-anything-inkstitch", "args": ["mcp", "serve"]}`) and ask for a preview

### P9-2a — English engine messages (from the P9-2 review)
- Date / agent: 2026-12-13 / Claude Code (cloud session, Phase 9 thread; found by the P9-2 thread, PR #49)
- Branch / PR: `claude/project-thread-u9rvhz` / PR #51
- Status: done
- What changed: `binary.engine_env()` pins `LANGUAGE=en_US` for engine children (`lib/i18n.py get_languages` reads LANGUAGE first); `warm_worker.py` sets it too; engine children (binary, Inkscape) get `stdin=DEVNULL` (P9-2b, part).
- How it was verified: tests/test_engine_language.py: control, the raw binary under `LANGUAGE=de_DE:de` names a 2 px fill in German; through `run_extension_full` with the same user locale it is "Small Fill", an `AUTO_FIX_NAMES` entry.
- Lessons / gotchas for future agents: the engine translates the strings we match on; any English text we read from it (troubleshoot names, stderr) depends on the user's locale unless pinned.
- Follow-up tasks added to ROADMAP: P9-2b health_check part stays open
- Needs Ruky to test on a machine?: no

### P9-3 — polish and test the skills
- Date / agent: 2026-12-13 / Claude Code (cloud session, parallel Phase 9 thread; folded in by the Phase 9 thread)
- Branch / PR: `claude/project-thread-f5gyj7` / PR #50
- Status: done
- What changed: skills/ only. Wrong flags and claims fixed (font render-test/set-advance/adjust-advances flags, `--refresh` resync, `fill_start` → `starting_point`, satin width ladder, fill underlay default, per-side `_percent` params, …); missing command rows added; cli skill split into an index body plus `references/commands.md` and `recipes.md`; the auto-digitizer lessons moved to `embroidery-digitization/references/auto-digitizer-lessons.md`; descriptions say when to use each skill; skill-creator evals in `skills/*/evals/`.
- How it was verified: `docs/evidence/P9-3/audit_skill_commands.py` resolves every command and flag in the skills against the Click tree and the mined param schema (control: planted bad command/flag/param all reported); workflows run on the reference fixtures; 6 eval runs (new vs old skills, all pass). docs/evidence/P9-3/NOTES.md, benchmark.md.
- Lessons / gotchas for future agents: an audit that does not join `\` continuation lines reports zero problems; check it on a planted error first. Run `tools sequence` before `tools puff`, never after. Evals where both versions pass measure nothing; write cases on the paths the fixes touch.
- Follow-up tasks added to ROADMAP: P9-3a..e (code bugs found)
- Needs Ruky to test on a machine?: no

### P9-1r, P9-3e — Ruky's review of the MCP demo; one version
- Date / agent: 2026-12-13 / Claude Code (cloud session, Phase 9 thread)
- Branch / PR: `claude/project-thread-u9rvhz` / PR #52
- Status: done
- What changed: `embroidery/fabric.py FILL_FABRICS`: standard gets `fill_underlay_row_spacing_mm=1`, `pull_compensation_mm=0.2`, every fabric `running_stitch_length_mm=2` (tatami only). `params set --ids` exits 1 when every element is refused. MCP instructions and the demo run `document_set_fabric`. Version: `__init__` 0.1.3, pyproject reads it.
- How it was verified: docs/evidence/P9-1-review/measure.py through `mcp serve` (controls: defaults read 0.75 mm underlay rows, 30.0 mm); tests/test_fill_review_defaults.py (engine), test_fabric.py, test_params_bulk.py, test_version.py. Whole-design stitch-sims before/after/underpath-off looked at.
- Lessons / gotchas for future agents: the demo first "applied" Ruky's settings and nothing changed: the bootstrap schema refused `running_stitch_length_mm` on both elements and bulk `params set` still exited 0. Check the setting landed before measuring its effect. The diagonal line through a fill is the underlay-to-top move under the top fill, not travel the travel settings control; it stays with underpath off.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: optional, a 30 × 20 mm fill on standard fabric with the new settings

### P9-3a, P9-3b, P9-3c, P9-3d — code bugs found by the skills review
- Date / agent: 2026-12-13 / Claude Code (cloud session, Phase 9 thread)
- Branch / PR: `claude/project-thread-u9rvhz` / PR #52
- Status: done
- What changed: (a) `path_bbox` samples arcs. (b) `sequence.runs` ends a run at an element with `stop_after` or a `stop` command (`stops_after`); `--cap --dry-run` `would_change` counts moves. (c) `tools puff` trims after the first of a column's two caps; `engine_gate.stream_stats` treats TRIM/COLOR_CHANGE/STOP anywhere since the last stitch as a cut; `cap.text_findings` skips `_puff_cap_` ids. (d) font render-test/preview/adjust-advances: engine advance order, null default kept, `_path_polylines` (flatten_path, relative movetos).
- How it was verified: tests in test_describe.py, test_tools_sequence.py, test_puff.py (engine DST: the cap-to-cap jump trimmed, control untrimmed), test_engine_gate.py (TRIM, STOP, JUMP rows from the engine's own CSV), test_cap_text.py, test_font.py. Looked at: cap_logo describe (44.6 × 44.6, contains), small_font render-test "Hi there" before (scribbles) and after (readable).
- Lessons / gotchas for future agents: the engine writes a stop as TRIM then STOP then JUMP; any "row before the jump" test misses the trim. Two puff caps sit at opposite ends of their column, so the move between them is the column's length. A relative `m` after the first subpath is relative to the previous subpath's end (its start after `z`); splitting `d` at M loses that.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P9-2b — `doctor` health check
- Date / agent: 2026-12-13 / Claude Code (cloud session, Phase 9 thread; idea from InkStitchMCP via the P9-2 review)
- Branch / PR: `claude/project-thread-u9rvhz` / PR #52
- Status: done
- What changed: `doctor [--smoke]` (commands/doctor.py, root command; MCP tool `doctor`). SPEC §2.21, skill index and commands reference, MCP instructions start with it.
- How it was verified: tests/test_doctor.py: a DEBUG.ini beside a fake engine is an error and exit 1 (control: none there is ok), DEBUG.toml one level up is a warning; every non-ok check carries a fix; smoke on the real engine (412 stitches, 20.0 mm on this container); control: an engine that exits 0 and writes nothing fails the smoke.
- Lessons / gotchas for future agents: under the global `--json`, Click runs with standalone_mode=False, so `ctx.exit(1)` returns 1 instead of exiting and the process exits 0; use `sys.exit` or raise a CLIError for a non-zero exit.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: optional: `cli-anything-inkstitch doctor --smoke` on your own computer

### P9-4 — publishing dropped (private use)
- Date / agent: 2026-12-13 / Claude Code (cloud session, follow-ups thread)
- Branch / PR: `claude/project-thread-ldrybx` / PR #57
- Status: not needed
- What changed: ROADMAP marks P9-4 done as not needed. Ruky, 2026-12-13: "this is private use only". No PyPI package, no skill marketplace listing, no public release. Phase 9 is complete with PRs 49-52.
- How it was verified: n/a (decision, no code)
- Lessons / gotchas for future agents: don't plan public release, packaging-for-distribution or publishing work for this repo.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### Sew-outs moved to another project
- Date / agent: 2026-12-13 / Claude Code (cloud session, follow-ups thread)
- Branch / PR: `claude/project-thread-ldrybx` / PR #57
- Status: decision recorded
- What changed: ROADMAP notes under the status key and on each item that the sew-out tasks P3-7, P7-1b, P7-9a, P7-9h, P8-1a, P8-2a, P8-4a and P8-8a are done in another project. Ruky, 2026-12-13: "that will be done in another project", "document it of course".
- How it was verified: n/a (decision, no code)
- Lessons / gotchas for future agents: don't plan or wait on sew-outs in this repo's threads; the software side of each is already done.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: in the other project

### P9-1a, P9-1b, P9-1c — MCP tool hints, batch tool, HTTP transport
- Date / agent: 2026-12-13 / Claude Code (cloud session, follow-ups thread)
- Branch / PR: `claude/project-thread-ldrybx` / PR #57
- Status: done
- What changed: (a) `mcp_effects.py` derives `readOnlyHint`/`destructiveHint` from a static walk of each command's call graph; `mcp tools` shows `annotations` and the `effect` that decided it. (b) `batch` tool in `mcp_server.py`: pre-checked calls, byte-for-byte rollback of project JSON + SVG on failure, history folded to one multi entry (`history.fold_new_entries`); `session undo/redo` walk multis with metadata parts; the artifact editor's undo refuses them like a top-level metadata entry. (c) `mcp serve --transport http` (Streamable HTTP, uvicorn), bearer token required on any non-loopback host.
- How it was verified: tests/test_mcp_effects.py (15 read-only commands change no file, 6 writers change the project, synthetic commands with known answers incl. a positional `mutate`), tests/test_mcp_batch.py (one-by-one control needs 2 undos, the batch 1; failing third call leaves both files identical; refused tools), tests/test_mcp_http.py (real client over HTTP; 401 without/with wrong token, 200 with it; tokenless control 200; 0.0.0.0 without token refuses to start).
- Lessons / gotchas for future agents: "records history" alone is the wrong test for read-only: `session undo` records none and writes, font/brand/style commands write files outside the project, and `open_project` contains `proj.save()` under `if mutate:`, so a naive walk calls every command a writer. Scratch files in a function's own tempfile dir and the schema cache fill are not effects.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P8-3a — bootstrap schema refused underlay params on gradient fills
- Date / agent: 2026-12-13 / Claude Code (cloud session, follow-ups thread)
- Branch / PR: `claude/project-thread-ldrybx` / PR #57
- Status: done
- What changed: `schema/extract.py param_table` mines every param of each bootstrap stitch type, not only the hand-listed ones; `bootstrap._with_engine_params` adds the missing ones with their mined contract; `engine_params.json` regenerated (`schema extract --write-clamp-table`). The bootstrap `schema_warning` and doctor/skill text no longer say it refuses most params.
- How it was verified: tests/test_engine_param_table.py (bootstrap params ⊇ extracted, per type), tests/test_gradient.py (bootstrap accepts `fill_underlay` on linear_gradient_fill, fails on the old table; engine differential: underlay true vs false via `params set`).
- Lessons / gotchas for future agents: only installs without the engine source hit this; on the dev container the extracted schema hides bootstrap gaps, so test bootstrap behaviour by patching `load_schema` to `bootstrap_schema()`.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P9-2g, P9-2h — explain each trim, map each stitch to its element
- Date / agent: 2026-12-13 / Claude Code (parallel thread "Explain trims and stitch origins"; folded in by the follow-ups thread)
- Branch / PR: `claude/project-thread-7i0wtm` / PR #54
- Status: done
- What changed: new `engine_trace.py`, `embroidery/plan_trace.py` (`explain_trims`), `preview trims`, `export stitch-map`, warm-worker `element_map` + `trace` mode, headless wx stand-in, `scripts/setup_engine_source.sh`, doctor `trace_engine`.
- How it was verified: tests/test_engine_trace.py (each trim reason driven two ways; traced DST/PES/EXP byte-identical to the binary's export). Evidence docs/evidence/P9-2g, P9-2h.
- Lessons / gotchas for future agents: both commands need Ink/Stitch run from source: `scripts/setup_engine_source.sh`, then set `INKSTITCH_SRC_PYTHON` (or a warm engine). The binary's StitchGroup carries no element reference.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P9-2i, P9-2k, P9-2l — machine profiles, layer-name tokens, simplify report
- Date / agent: 2026-12-13 / Claude Code (parallel thread "Add machine profiles and layer tokens"; folded in by the follow-ups thread)
- Branch / PR: `claude/project-thread-kk885t` / PR #53
- Status: done
- What changed: `document set-machine` / `list-machines` (zigzag profiles, Apache-2.0, THIRD_PARTY_NOTICES.md) and lint `machine_hoop` / `machine_stitch_record`; `document apply-name-tokens`; `tools simplify` with merge-travel warnings. Fixed on the way: undo restores collapse_len / min_stitch_len in the SVG metadata; `optimize-trims` read jumps 3.78x short in mm-unit documents.
- How it was verified: tests/test_machines.py, test_name_tokens.py (token route byte-identical to `params set`), test_simplify.py (after-row equals `export file` of the result; merge travel checked against the engine plan, 1.5 mm vs 10 mm control). Evidence docs/evidence/P9-2i, P9-2k, P9-2l.
- Lessons / gotchas for future agents: the machine profile data is not an engine fact: 86 of 91 entries come from product pages. Merging two threads can turn a colour change into sewn-through travel that no jump count shows; look at the plan.
- Follow-up tasks added to ROADMAP: P9-2n (version stamp, done in the follow-ups thread)
- Needs Ruky to test on a machine?: no

### P9-2n — importers' stale version stamp changed designs after engine tools
- Date / agent: 2026-12-13 / Claude Code (cloud session, follow-ups thread; found by the P9-2l thread)
- Branch / PR: `claude/project-thread-ldrybx` / PR #57
- Status: done
- What changed: `svg/document.py stamp_current_version` (namespaced, current version) replaces the hand-written plain "3" in trace/image_import.py, lineart.py, photo_stitch.py; `save_svg` normalises to one stamp (the engine's) like `load_svg`; photo_stitch writes `max_stitch_length_mm=3` explicitly.
- How it was verified: tests/test_svg_version.py: import → export → `tools cleanup` → export sews the same (3459 / 3459; before the fix 3459 / 4273), one stamp left; control: the double-stamped file handed to the engine directly sews > 10 % more. Photo stitch tests unchanged (its longest-thread check caught the 3 mm dependency).
- Lessons / gotchas for future agents: a plain-namespace stamp is invisible to the engine's "is this an Ink/Stitch document" test, so a fresh import sewed right and only broke once an engine tool added its own namespaced stamp next to it. The engine reads the FIRST stamp. Any builder of a new document must use `stamp_current_version`.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P1-26c, P9-2j — join split strokes everywhere; letter census
- Date / agent: 2026-12-13 / Claude Code (parallel thread "Improve satin lettering joins"; folded in by the follow-ups thread)
- Branch / PR: `claude/project-thread-x7zeaf` / PR #55
- Status: done
- What changed: the P1-26b join runs on every letter, kept only when `trace/satin_sim.py` (the engine's satin zigzag re-done from the plan) shows no new self-crossings; `regress census` with the ratchet file `regress/census_baseline.json` and contact sheets.
- How it was verified: satin_sim vs the engine on all 36 join plans and 175 of 181 random open-column letters; survey 0 newly failing; census measures judged blind by eye. tests/test_census.py. Evidence docs/evidence/P1-26c, P9-2j.
- Lessons / gotchas for future agents: plan-geometry measures (quad convexity, rail turn, fan ratio, hub rule) all misjudged some letters; only following the engine's own satin steps worked. After the merge, CI's census result for Lora differed from the dev container's ('W' 15 mm folds 5 → 9), so the ratchet is environment-sensitive; handed back to the lettering thread.
- Follow-up tasks added to ROADMAP: none (follow-up ideas listed on P9-2j)
- Needs Ruky to test on a machine?: no

### P9-2c, P9-2d, P9-2e, P9-2f — shop limits, new lint checks, travel in sight, fixes
- Date / agent: 2026-12-13 / Claude Code (parallel thread "Strengthen lint checks"; folded in by the follow-ups thread)
- Branch / PR: `claude/project-thread-cf7tva` / PR #56
- Status: done
- What changed: `validate lint --limits` / `document set-limits` read zigzag's stitch-limits v1 file (limits.py; without a file lint is unchanged). New checks fill_small, fill_narrow, gap_narrow, covered, jump_untrimmed, piece_short, travel_in_sight. Every lint and gate finding has fix / by_hand / fix_note (fixes.py).
- How it was verified: each check has a known-answer control (tests/test_lint_p92.py); the fix test parses every suggested command through the Click tree (it caught a bad `doctor --project` suggestion). Evidence docs/evidence/P9-2-lint.
- Lessons / gotchas for future agents: travel in sight needs to know where each element's stitches end, which no engine output says; a second render with trim_after on every element and ties off gives it (the premise, same stitches with only locks missing, is tested). small_lettering has a real 39.8 mm untrimmed jump between its two lines (confirmed by engine_gate on the same CSV).
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P7-9f, P8-10a — guided-fill stagger; imported satin halves and insets
- Date / agent: 2026-12-13 / Claude Code (parallel thread "Fix satin halves and fill rows"; folded in by the follow-ups thread)
- Branch / PR: `claude/project-thread-tsc1jj` / PR #58
- Status: done
- What changed: `tools guide-fill --stitch-position` (default flexible_stagger) and `tools wide-satins` write `stitch_position_method=flexible_stagger`; `document import-machine` joins satin halves and drops the engine's short-stitch insets from the rails.
- How it was verified: nearest penetration on wide_shape's band 0.38 → 0.75 mm (tatami controls: staggers 4 → 1.0 mm, staggers 1 → 0.25 mm); tight_curves 2 satins → 1, thread ratio 1.04 → 0.99; ALEXANDER 50 → 47 satins. tests/test_guided_stagger.py and import tests. Evidence docs/evidence/P7-9f, P8-10a.
- Lessons / gotchas for future agents: the engine's default "flexible" stitch positions stretch each row's stitches to fit, which lines the penetrations up. Map a re-sew's excess thread before blaming one cause: ALEXANDER's was underlay.
- Follow-up tasks added to ROADMAP: P8-10b (underlay recognition on import)
- Needs Ruky to test on a machine?: no

### P8-10b — underlay recognition on machine-file import
- Date / agent: 2026-12-13 / Claude Code (thread for P8-10b; folded in by the follow-ups thread)
- Branch / PR: `claude/project-thread-fdan4f` / PR #61
- Status: done
- What changed: an engine-shape underlay fit (contour at a measured inset, center walk) for running pieces before a satin; non-fitting runs and covered junction zigzags stay running elements where the file sewed them; columns sewn end to end get start/end_at_nearest_point False. The regression now reports thread added and thread missing.
- How it was verified: rebuilt ALEXANDER's source from the shipped font (byte-identical DST) and labelled every stitch by element: thread 1.118 → 1.036, outline p95 0.33 → 0.14 mm, satins 47 → 31 (source 35); small_lettering 1.096 → 0.999. Evidence docs/evidence/P8-10b.
- Lessons / gotchas for future agents: the excess thread was mostly the font's junction zigzags read as satin columns and the engine's nearest-point cuts on columns the file sewed whole, more than underlay. P8-10a's one-way "unmatched" measure rewarded missing underlay.
- Follow-up tasks added to ROADMAP: P8-10c
- Needs Ruky to test on a machine?: no

### P8-10c — import edge cases (connector hooks, reversing travel, end rows)
- Date / agent: 2026-12-13 / Claude Code (thread for P8-10c; folded in by the follow-ups thread)
- Branch / PR: `claude/project-thread-lhces2` / PR #63
- Status: done
- What changed: the engine's underlay-to-top connector (`connect_and_add`) is dropped from a satin's first row when the run before is a fitted underlay; a reversing travel stitch cuts a satin in two (two stitches each moving their side by > 3x the local spacing); end rows ≤ 1.35x the row two on.
- How it was verified: a 19-design labelled corpus from shipped fonts and reference sources (plus underlay-off copies), every row of every imported satin labelled. 21 files: thread ratio error 1.29 → 0.99, excess + missing 97.3 → 95.4 m, holes 72 → 47 mm²; first-row hooks 263 → 84, merged satins 83 → 60. Evidence docs/evidence/P8-10c.
- Lessons / gotchas for future agents: a turn-back split looked clean on a filtered sample and was wrong 295 of 416 times on the full one; dropped.
- Follow-up tasks added to ROADMAP: P8-10d
- Needs Ruky to test on a machine?: no

### P9-2j CI fix, P1-26a — census noise envelope; pinch clusters and clamp
- Date / agent: 2026-12-13 / Claude Code (parallel thread "Improve satin lettering joins"; folded in by the follow-ups thread)
- Branch / PR: `claude/project-thread-x7zeaf` / PR #65
- Status: done (P1-26a partly: P1-26d left)
- What changed: the census ratchet holds each letter's worst value over nine outline nudges (1e-12..1e-8) and fails only past it; new faults `joined_folds`, `micro`, `pinch_clusters` (crossing groups deeper than 0.8 mm, provisional) and a `fill_reason` per filled letter; `glyph_columns.clamp_letter_pinches` stops a wrap-around column's counter-side rail at a joint overlap where it spiked into the column's own other part. CI installs fonts-urw-base35.
- How it was verified: ε = 1e-12 reproduces CI's Lora values exactly, ε = 0 the container's; main CI green after the merge. Pinch depth control (bands overlapping 0.3 and 1.5 mm measure 0.3 and 1.5). Engine: C059 Bold 15 mm "6" 83 → 46 crossings, "9" 57 → 37, stitches and bbox unchanged; census 18 letters better, none worse, pinch clusters 7 → 3. Evidence docs/evidence/P1-26a, P9-2j.
- Lessons / gotchas for future agents: one plan per letter is not reproducible across CPUs (467 of 1,612 letters move on a ≤ 1e-8 nudge). Blind thumbnail calls of pinches under-called; at full size four disagreements were all real spikes. The 0.8 mm threshold is not yet calibrated on zoomed crops.
- Follow-up tasks added to ROADMAP: P1-26d (pinches the clamp doesn't reach, micro serif columns), P1-27a (float-tie planner decisions)
- Needs Ruky to test on a machine?: no

### P8-10d — sewn-back columns split at turn stitches; satin halves join off
- Date / agent: 2026-12-13 / Claude Code (thread for P8-10d; folded in by the follow-ups thread)
- Branch / PR: `claude/project-thread-tjn1cv` / PR #66
- Status: done
- What changed: `machine_import._split_at_turns` cuts a satin-like zigzag at every row joined to the one before through a separate turn stitch; `MERGE_SATIN_HALVES = False` (Ruky's decision; code and its tests kept).
- How it was verified: P8-10c's labelled corpus rebuilt: satins 472 → 521 (source 544), merged 72 → 26, foreign rows 1106 → 205; ALEXANDER 31 → 35 (source 35). 21 files: excess + missing 95.4 → 93.7 m, thread ratio error 0.99 → 0.86, holes 47 → 46 mm². Engine differentials in tests/test_machine_import.py. Evidence docs/evidence/P8-10d.
- Lessons / gotchas for future agents: an engine satin never has a separate turn stitch between rows, so one is a boundary every time. The P8-10a halves join passed its one-file test and was wrong 43 of 45 times on the labelled corpus; no file signal separates real halves from two columns.
- Follow-up tasks added to ROADMAP: P8-10e
- Needs Ruky to test on a machine?: no

### P8-10e — corner split, first-row split counts, underlay fit past the hook; re-sew measure alignment
- Date / agent: 2026-12-13 / Claude Code (thread "Finish machine-import leftovers")
- Branch / PR: `claude/project-thread-8u9hlc` / PR #68
- Status: done
- What changed: `machine_import._split_at_corners` (a near-square row between two reversing runs), `_trim_extra_pieces` (first row sewn in more stitches than the engine splits a row, satins with no fitted underlay), `_fit_past_connector` (underlay fit retried without the connector row, kept only if that row is then dropped); flags `SPLIT_CORNERS`, `TRIM_PIECES`, `FIT_PAST_HOOK`. New re-sew measure docs/evidence/P8-10e/regress.py: best of nine one-step shifts instead of the bounding-box corner.
- How it was verified: P8-10c's labelled corpus rebuilt (P8-10d state reproduced exactly). Labels: foreign rows 205 → 151, first-row hooks 146 → 123, satins 521 → 525; underlay-off copies merged 84 → 72. 21 files (new measure): 36.3 → 36.0 m, thread ratio error 0.858 → 0.795, holes 46 → 35; each rule off alone in the evidence. Engine differentials (DejaVu ALEXANDER, McKenzie, Christopher) and measure controls in tests/test_machine_import.py. Whole-design rail figures. Evidence docs/evidence/P8-10e.
- Lessons / gotchas for future agents: the old measure aligned by bounding-box corner; one dropped stitch moved it 0.1 mm and a design read 1.4 m worse; most of the old 93.7 m total was misalignment. The connector drop never ran where the connector itself broke the underlay fit.
- Follow-up tasks added to ROADMAP: none (remaining leftovers have no signal in the file; listed in the P8-10e line)
- Needs Ruky to test on a machine?: no

### P1-27a, P1-26d — planner float ties removed; last census pinches fixed
- Date / agent: 2026-12-13 / Claude Code (thread "Fix remaining lettering pinches and ties")
- Branch / PR: `claude/project-thread-7alm5v` / PR #69
- Status: done (P1-26a closed with it; leftovers in P1-26e)
- What changed: P1-27a: `autostrokes.medial_axis` numbers Voronoi vertices by position on a 0.1 µm grid (coincident ones merged, far ones dropped) and the graph walks are sorted; `_edge_dir_at` breaks a corner tie across the stroke; `columns._simplify` breaks near-equal errors by place. P1-26d: `glyph_columns.recut_pinched_end` (third try in `clamp_letter_pinches`); `_tuck_butting_ends` names the end -1 (stale index when both ends were tucked); `joins._outline` builds the glyph like `glyph_polygon`; the join gate refuses a joined column that folds. Census baseline rebuilt. Two tests moved letters (join test: DejaVu Serif "f" 15 mm; stacked test: "Q").
- How it was verified: every census letter planned under all eight nudges and compared whole (rails to 1e-6): 0 move (was 467). Tie controls in tests/test_float_ties.py fail on main. Engine (raw plan): Lato Black "Q" 8 mm 82 → 15 crossings, 15 mm 199 → 66, deepest cluster 1.16 → 0.19 and 1.30 → 0.71 mm, satin_sim matched all four; engine differential in tests/test_pinch_recut.py. Census against main's own plan: folds 1998 → 1846, filled 93 → 92, pinch clusters 3 → 0; 0 letters worse than the new ratchet. Full suite passed; CI 4/4 green.
- Lessons / gotchas for future agents: a graph walked in the order a geometry library numbered it inherits that library's float noise. Trace return values with a tolerance to find a tie; line tracing stops at harmless reorderings. Rank candidate fixes by bare fabric before crossings (a gap crosses nothing). Caladea "X" was a satin_sim miss: the engine never sewed that pinch. Check a gate's outline has area: Lato Black lists the Q's counter first and every bare gate on it passed.
- Follow-up tasks added to ROADMAP: P1-26e (0.8 mm calibration, `micro`, satin_sim vs engine on a malformed column)
- Needs Ruky to test on a machine?: no

### P1-26e — pinch threshold calibrated; satin_sim rung test; micro columns left out
- Date / agent: 2026-12-13 / Claude Code (thread "Calibrate lettering pinch threshold")
- Branch / PR: `claude/project-thread-l9oqh5` / PR #71
- Status: done (follow-up P1-26f)
- What changed: `satin_sim.PINCH_DEPTH_MM` 0.8 → 0.65 mm; `column_pinches` reads it when called (it was bound at import, so the clamp's own gate ignored a change); `satin_sim._distinct` counts rung/rail crossings within the writer's 0.001 px rounding as one; `glyph_columns.drop_micro_columns` (in plan_text, `drop_micro=False` turns it off) leaves out open columns shorter than `MICRO_MM` 0.5 (moved there from the census) where bare fabric grows ≤ joins.BARE_TOL_MM2. Census baseline rebuilt.
- How it was verified: depth controls (butt overlap d reads d + 0.18 mm; designed joint 0.58, +0.2 mm spike 0.79); all census clusters 0.38-1.0 mm judged at full size, whole letters looked at. Engine (raw plan): Lora "g" 8 mm 26 → 3, Lato Black "Q" 15 mm 66 → 29, satin_sim exact; the old Caladea "X" column now 18 stitches / 0 crossings as the engine (also engine-backed on the written path); 160 random letters, 420 open columns: crossings 420/420 exact. Liberation Serif "m" 8 mm and Lora "m" 8 mm: three 15-stitch knots gone, every other element sews the same. Census: 24 better, 17 worse in bare % only (named in the evidence), micro 29 → 0, folds 1846 → 1786. tests/test_p1_26e.py. Full suite passed apart from `test_machine_import.py::TestP810cEngine::test_travel_split_reaches_the_engine`, which fails identically on main in this container (855 vs 859 + 40 mm; untouched code). Evidence docs/evidence/P1-26e.
- Lessons / gotchas for future agents: without `fonts-urw-base35` the census silently skips C059 and Nimbus. A threshold at a round number hid two real pinches; measure the designed geometry first. A rung through a rail node is a float tie in shapely. Check what a default argument bound at import.
- Follow-up tasks added to ROADMAP: P1-26f (foot pieces just over 0.5 mm still sew as 17-stitch knots)
- Needs Ruky to test on a machine?: no

### P1-26f — foot-serif "knots" were a measurement artifact; art_bbox bounds curves, not handles
- Date / agent: 2026-12-14 / Claude Code (thread "Fix foot-serif knots in lettering")
- Branch / PR: `claude/project-thread-6a76qm` / PR #73
- Status: done, no planner change (follow-up P1-26g)
- What changed: `svg/units.art_bbox` bounds a path by its flattened curve (`artifact/gate.flatten_path`) instead of `path_bbox`'s control points (arcs still sampled by `path_bbox`). Lesson 38 corrected. No lettering change.
- How it was verified: the P1-26e count (17 drops per Lora "m" 8 mm foot piece) re-measured three ways, each against a stem as control: alone with ties off 9 (6 zigzag + centre walk), whole letter minus the piece 6-9; alone with ties is P1-26e's 17. The engine locks only a section's first and last element (`lib/stitch_plan/stitch_plan.py`). Census survey (111 letters with pieces under 1 mm, whole-letter engine plans): 97 of 223 pieces carry the letter's own lock, ~9.5 drops within 0.5 mm vs 6 for a lock elsewhere. Route-end pinning measured over 82 routed letters (1653 -> 1540 drops near locks, 30 better / 20 worse, max unchanged) and dropped. Drift sweep, all 1,612 census letters through text-to-satin with the engine, main vs branch: of 723 routed letters main refused 36 (text-to-satin failed), the branch 5, none newly refused. Tests: `tests/test_glyph_columns.py TestScaleGuardIgnoresRungs` (3 new, all fail on main). Full suite (`pytest -n auto`): all passed except `test_machine_import.py::TestP810cEngine::test_travel_split_reaches_the_engine` (855 vs 859 + 40 mm), the known failure that also fails on main in this container. Evidence docs/evidence/P1-26f.
- Lessons / gotchas for future agents: `preview generate --id` sews an element as its own section, with ties; never quote its stitch count as the element's cost in the design. A bezier's handles are not its extent.
- Follow-up tasks added to ROADMAP: P1-26g (auto_satin shortens or extends a few letters; the drift check rightly refuses them)
- Needs Ruky to test on a machine?: no (whether a lock in a 1 mm serif shows is a sew-out question, if it ever matters)

### P1-26g — auto_satin's cut drops a column's tip or sews a rung as a rail; repaired
- Date / agent: 2026-12-14 / Claude Code (thread "Fix shape-changing letter routing")
- Branch / PR: `claude/project-thread-unrq0v` / PR #74
- Status: done (follow-up P1-26h)
- What changed: new `svg/route_repair.py repair_routed_satins`, called by `tools.run_tool_core` on every auto_satin output before the drift check: output satins matched to their source column; a piece the engine's rail rule misreads is rebuilt from the source (same cut, source rungs lengthened 0.1 mm, crossing rungs thinned, own rungs for 0/2-rung pieces), a source rail no piece covers is added to the neighbouring piece; payload `route_repair`. `svg/units.satin_rail_indices` split out of `satin_rails_d`; `_polylines_intersect` counts touches (shapely's rule). `glyph_columns._rails_read_first` (in `satin_d_curves`): rung ends within 0.05 mm of a rail lengthened, crossing rungs thinned only if the column would be misread, else `satin_d`.
- How it was verified: engine auto_satin run from source per operation (`trace_route.py`): "Y"/"v" pieces come back None (rail under zigzag_spacing), "A"/"f"/"t" pieces read a 3x rung as a rail. Census through text-to-satin (`repair_sweep.py`): 723 routed, 21 letters repaired, 0 unrepaired, 0 refused, 0 errors; every repaired letter judged with the engine's own `SatinColumn.rails` (`engine_check.py`): before 14 letters with a misread piece and 21 with 0.5-9.3 mm of rail unsewn, after 0 and 0. Planned columns (`rung_check.py`, engine from source): 7 misread / 105 rungs missing a rail -> 0 / 11; 100 of the 1,013 rewritten letters planned both ways with the binary: same counts, 97 identical to 0.003 mm, max 0.02 mm. Whole letters looked at (images/five_letters.png, misread_columns.png). tests/test_route_repair.py (unit + engine differentials: Lora "Y" tip, C059 "f" hook, crossing-rung X). Full suite (`pytest -n auto`): all passed except the known `TestP810cEngine::test_travel_split_reaches_the_engine` (855 vs 859 + 40 mm, fails on main in this container too). Evidence docs/evidence/P1-26g.
- Lessons / gotchas for future agents: run an engine extension from source (`scripts/setup_engine_source.sh`) to see what each step returns; the binary only shows the result. A tolerance check (5 % extent) shows the worst cases of a fault; sweep for the fault itself (5 seen, 21 real). The engine reads rails by shapely crossings on its own flattening: give rungs margin.
- Follow-up tasks added to ROADMAP: P1-26h (C059 "J" ball planned as a fan onto a one-node rail)
- Needs Ruky to test on a machine?: no

### P1-26h — C059 "J" ball terminal sewn as a satin dot, not a fan
- Date / agent: 2026-12-14 / Claude Code (thread "Fix C059 J ball end")
- Branch / PR: `claude/project-thread-9oara1` / PR #76
- Status: done
- What changed: `trace/glyph_columns.py dot_ball_columns` (+ `ball_dot`, `_ball_area`), run last in `plan_text` (`ball_dots=True`) and in `plan_shapes` after the end ease: a column whose fans cover ≥ 0.5 of its long rail is rebuilt as a satin dot over its area grown by the bare glyph pieces touching it; rails are the area's two halves split along the axis square to its narrowest direction. Refused unless round (hull ≥ 0.85, narrowest/widest ≥ 0.5), fan-free, no more satin_sim crossings, no more bare (`joins.BARE_TOL_MM2`). Census ratchet updated (the two "J"s). Lesson 50.
- How it was verified: whole-letter engine plans before/after (`docs/evidence/P1-26h/images/engine_whole.png`); densest 0.5 mm needle-drop disc checked against the known pivot first (16 drops at the 15 mm throat, 12 at 8 mm), gone after. Plans by eye at both sizes. Census, all 1,612 letters: only C059 "J" 8/15 move, both better, 0 worse; ball survey: no other passing letter qualifies, the DejaVu "s" 15 mm spine (76 % fan) is refused by roundness. tests/test_ball_dots.py incl. an engine differential. Fast suite and full suite (see PR).
- Lessons / gotchas for future agents: a fan detector's "how much" matters more than "whether": the 19 fanned letters were 18 short pivots and one ball. Rebuild a bad column from the area it must cover (grown to the outline), not from its rails, and the bare gap next to it goes too.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### M-1 — test suite speed: parallel runs, `--fast`, parallel census, font cache
- Date / agent: 2026-12-13 / Claude Code (thread "Speed up the test suite")
- Branch / PR: `claude/project-thread-kuexpf` / PR #72
- Status: done
- What changed: profiled first (per-test time and engine runs, plugin in /tmp): of 35.8 min, 29 went to 1,351 Ink/Stitch runs at ~0.85 s startup each, one test at a time; the census test was the slowest single test (197 s). Ruky picked options 1-4. pytest-xdist in the dev extras, CI runs `pytest -v -n auto`; `--fast` (tests/conftest.py) makes `binary.discover()` find no installed engine, so engine tests skip through their own `discover() is None` marks, plus `@pytest.mark.slow` on the 4 tests over 10 s without the engine; `regress.census.run_census(jobs=)` plans a few letters of one font and size per worker process (`regress census --jobs`); `planner/columns.glyph_outline` keeps one parsed font per file version and caches glyphs in font units; `glyph_columns.with_cap_height` remembers its answer per file.
- How it was verified: census of all 11 installed census fonts (1,364 letters, plans included) compared whole against main's code: identical, 553 → 158 s. Lora in rebuild mode (all nine nudges): identical, 1,341 → 411 s. Full suite on 4 workers: 13.3 min, only the known `TestP810cEngine::test_travel_split_reaches_the_engine` failure (fails on main too). `pytest -n auto --fast`: 59 s, all pass; run serially under the profiling plugin it started no real engine (one fake "broken engine" in test_doctor). New tests: tests/test_font_cache.py (cached outline bit-identical to a fresh read, edited file re-read, callers get their own arrays) and a jobs=1 vs jobs=2 census parity test.
- Lessons / gotchas for future agents: a test that hands the CLI a fake binary (explicit path, project `inkstitch_binary`, or INKSTITCH_BINARY set by the test) must still find it under `--fast`, so only the installed engine is hidden. Census rows differ ~4x in cost (Lora is slow), so split rows into letter chunks or the last worker runs alone. This container lacked fonts-urw-base35, so C059/Nimbus were not in the census comparison.
- Follow-up tasks added to ROADMAP: none (fewer census nudges and a warm test engine were offered and not picked)
- Needs Ruky to test on a machine?: no

### P9-2m — engraving-style photo stitch (`photo engrave`)
- Date / agent: 2026-12-14 / Claude Code (thread "Finish low-priority item P9-2m")
- Branch / PR: `claude/project-thread-wj9ktg` / PR #75
- Status: done (follow-up P9-2m-a)
- What changed: new `trace/engrave.py` and `photo engrave`: one thread, parallel rows at `--pitch-mm`/`--angle`; along each row the stitch follows the photo (satin swing for coverage, below 0.5 mm an open zigzag with longer steps, then a running stitch), rows joined along the frame, written as one `manual_stitch` path with `force_lock_stitches` (readers `lib/elements/stroke.py Stroke.to_stitch_groups`, `element.py force_lock_stitches`). Coverage per (swing, step) is exact shapely geometry inverted by table; the photo's 1-99 % luminance maps linearly in light onto running stitch .. solid. Pull compensation 0.15 mm on satins (Wilcom's narrowest figure; sew-out decides). Also: `photo_stitch.plan_blocks(threads=)` maps the engine's display colour back to the sewn thread; `render_plan` and `coverage.coverage_grid` draw needle points at the line width (PIL ellipse bounds are inclusive); `fidelity(view_blur_mm=)`.
- How it was verified: calibrate.py, flat patches on the engine's plan, exact geometry vs model at 1.0/1.6/2.4 mm pitch: within 0.001 (controls: tatami 0.30 → 1.000, 1.20 → 0.301; parallel lines t/s ±0.01 at any angle). The P8-8 tatami table re-measured after the disc fix: unchanged to 0.001. Whole-design sheets for camera, astronaut (30°, and white on navy), chelsea at 1 mm pitch: render vs prediction 0.4-0.8 Delta-E at pull 0 (navy was 11.4 before the colour fix); DST 0 trims, jumps only the move to the start, longest stitch 2.06 mm. Differential tests: dropping `stroke_method` changes the plan (3 mm runs split at 2.5), locks appear only when forced.
- Lessons / gotchas for future agents: lessons 45-47 (engine display colour, rasteriser disc width, manual stitch proof). The closed-form zigzag model overstated a 1 mm pitch by up to 0.07 (strokes overlap at the turns) and a satin at swing p - t leaves gaps at its edges (0.9, not 1): compute coverage from the geometry.
- Follow-up tasks added to ROADMAP: P9-2m-a (bare background; hide the edge-link border)
- Needs Ruky to test on a machine?: optional (pull compensation of narrow engraving satins is a sew-out question; sew-outs live in the other project)

### M-2 — the known machine-import test failure; engine tests in CI
- Date / agent: 2026-12-14 / Claude Code (thread "Fix failing machine-import test")
- Branch / PR: `claude/project-thread-5ex524` / PR #78
- Status: done
- What changed: `tests/test_machine_import.py TestP810cEngine::test_travel_split_reaches_the_engine` also turns `SPLIT_CORNERS` off, so it judges the travel rule alone again. New CI job `pytest (engine, py3.12)` installs Ink/Stitch 3.3.0 (same tarball as P0-1) and runs `pytest -n auto` with the engine. No import code changed.
- How it was verified: why CI passed: the CI jobs install no Ink/Stitch, so every `discover() is None` test skipped (main run 49203268623: 2150 passed, 389 skipped). Bisected the test's measure over merges #63-#74 on ALEXANDER (turn split off, as the test does): 840 vs 920 mm through #67, 859 vs 855 from #68 (P8-10e). Each P8-10e flag off in turn: only `SPLIT_CORNERS` brings the signal back (846 vs 921), so the corner split cuts where the travel rule used to (rule fires 20 → 12 times). Is the rule still worth keeping? Corpus rebuilt (`docs/evidence/P8-10c/make_corpus.sh`), P8-10e `regress.py` with `BREAK_STEP_SPACINGS` at 3 vs 1e9: excess + missing 36.0 vs 36.4 m, 15 of 21 files better, thread ratio error 0.795 vs 0.829, holes 35 vs 34 mm², DejaVu satins 62/57/61 vs 53/49/55. Kept. Full suite (`pytest -n auto`) with the engine in this container: all passed, none failed.
- Lessons / gotchas for future agents: a differential test that switches one rule off is only a proof while no later rule makes the same decision; when a later rule overlaps, switch it off in the older test too and say so. A failure every thread calls "known" means CI is not running that test: check the CI log's skip count before assuming the container is the odd one.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P9-2m-a — engraving: bare background, rows without the edge border
- Date / agent: 2026-12-14 / Claude Code (thread "Finish low-priority item P9-2m")
- Branch / PR: `claude/project-thread-wj9ktg` / PR #77
- Status: done
- What changed: `trace/engrave.py sew_pieces` (pieces of rows; `sew` kept as the one-line case), `subject_mask` (alpha, else plain surround with a 70 % border-agreement check), `photo engrave --remove-background/--background-tolerance/--join frame|trim`; pieces are separate manual-stitch paths, trimmed apart by the engine's Jump to Trim. Row tone near the outline blurred from the subject alone.
- How it was verified: whole designs (docs/evidence/P9-2m-a): horse 5 pieces / 4 trims, logo 2 / 1, cameraman refused with a warning (control: scenery is not a surround), astronaut `--join trim` 59 rows / 58 trims, no border; DST longest loose thread ≤ 2.06 mm in all; render vs prediction 0.4-0.8 Delta-E. Tests: masks for alpha / surround / scenery control / light hole inside, every stitch of a piece over the subject, the engine trims every piece (control: default 0 trims).
- Lessons / gotchas for future agents: lessons 48-49. Main CI after #75: green.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: optional (Ruky's sew-out notes on pull compensation are in recipes.md)

### M-3 — refinement review bug fixes
- Date / agent: 2026-12-14 / Claude Code (thread "Review code quality and architecture")
- Branch / PR: `claude/project-thread-tp7odm` / PR #81
- Status: done (architecture follow-ups are M-4)
- What changed: see ROADMAP M-3. New shared pieces: `svg/path.py` (subpath splitter), `svg/attrs.engine_bool`, `svg/document.collapse_len_mm`, `history.ENGINE_METADATA_KEYS`, `engine_output.read_machine_file`, `export_knockout.apply_knockouts`, `schema/engine_commands.json` (written by `schema extract --write-clamp-table`). Warm-worker frame now carries stderr + exit code (old clients still read it).
- How it was verified: `tests/test_review_fixes.py`, `tests/test_svg_path.py`, `tests/test_warm_protocol.py` plus additions in test_tools_guard, test_validate_fix, test_artifact_server, test_export_knockout; each new test was run against main's code and failed there. Full suite with the engine in the container.
- Lessons / gotchas for future agents: one engine fact copied into N readers drifts silently; when fixing one copy, grep for the idiom (`(?=[Mm])`, `.lower() == "true"`, `pe.read(`, `width="…mm"`) and fix them all, then pin with a test that greps. Check a review's claim about the engine against the engine source before "fixing" it (A3).
- Follow-up tasks added to ROADMAP: M-4
- Needs Ruky to test on a machine?: no

### M-4a — B1 shared foundation (svg kernel, scale authority, stitch_stream)
- Date / agent: 2026-12-14 / Claude Code (thread "Review code quality and architecture")
- Branch / PR: `claude/project-thread-tp7odm` / PR #82
- Status: done
- What changed: see ROADMAP M-4a. Pure moves plus re-exports; `font_fit._user_unit_px` now applies the engine's preserveAspectRatio rule through `document_scale` (same answer for every shipped font).
- How it was verified: golden flatten test (old gate output, two resolutions), known-answer stream controls (leading NEEDLE_SET, doubled colour change, TRIM+STOP+JUMP, split DST stitch, JEF trims), letter census against the ratchet (worse: none), full suite with the engine.
- Lessons / gotchas for future agents: a module-level constant that other modules read as `mod.PX_PER_MM` must stay importable after the move (keep the re-export with `noqa: F401`); grep for `mod.NAME` before deleting one.
- Follow-up tasks added to ROADMAP: none (engine_plan folded into B3)
- Needs Ruky to test on a machine?: no

### M-4b — B2 + B4 layering, one project open, one history step
- Date / agent: 2026-12-14 / Claude Code (thread "Review code quality and architecture")
- Branch / PR: `claude/project-thread-tp7odm` / PR #83
- Status: done
- What changed: see ROADMAP M-4b. Every moved name is re-exported from its old module.
- How it was verified: `tests/test_svg_foundation.py` boundary test (commands/ layer), `tests/test_engine_settings.py` editor-undo-of-collapse-len and no-SVG-refusal tests (both fail on the old code), full suite with the engine.
- Lessons / gotchas for future agents: `mcp_effects` derives MCP read-only hints statically from `if mutate:` guards, so a wrapper that forwards `mutate=mutate` makes every caller look like a writer; spell it as two calls. Check a module path is free before creating one (`embroidery/fabric.py` already existed and was nearly overwritten).
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### M-4c — B3 engine-tool pipeline + plan reader, B6 bootstrap from mined tables, B7/B9 cleanups
- Date / agent: 2026-12-14 / Claude Code (thread "Review code quality and architecture")
- Branch / PR: `claude/project-thread-tp7odm` / PR #84
- Status: done (M-4d lists what is left)
- What changed: see ROADMAP M-4c.
- How it was verified: `tests/test_engine_plan.py` (connector paths are not stitches; the editor half fails on the old code), `TestEngineConvertSharesTheToolPipeline` (fails on the old code), bootstrap output diffed byte-for-byte against the old build, `tests/test_engine_param_table.py` updated (no hand fallback to test any more), full suite with the engine.
- Lessons / gotchas for future agents: a "fallback" of hand-written engine facts is still a hand-written list (rule 2); building it from the shipped mined table made it identical and two-thirds shorter.
- Follow-up tasks added to ROADMAP: M-4d
- Needs Ruky to test on a machine?: no

### M-4e — B7 split of commands/tools.py behind a re-export facade
- Date / agent: 2026-12-14 / Claude Code (thread "Review code quality and architecture")
- Branch / PR: `claude/project-thread-tp7odm` / PR #85
- Status: done (M-4d lists the other large files)
- What changed: see ROADMAP M-4e.
- How it was verified: `tests/test_svg_foundation.py::TestToolsFacade` (every command still registered, moved names still importable from `commands.tools`), fast suite, full suite with the engine.
- Lessons / gotchas for future agents: a name a test monkeypatches on a module (`tools_mod.require`) must stay in that module, and so must every function that calls it, or the patch silently stops reaching the code. The split modules import staying names from `tools` at module level, so `tools` must import them at its very end.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### M-4f — B7 split of commands/font.py behind a re-export facade
- Date / agent: 2026-12-14 / Claude Code (thread "Review code quality and architecture")
- Branch / PR: `claude/project-thread-tp7odm` / PR #86
- Status: done (M-4d lists the other large files)
- What changed: see ROADMAP M-4f.
- How it was verified: `tests/test_svg_foundation.py::TestFontFacade`, fast suite, full suite with the engine.
- Lessons / gotchas for future agents: don't name a split module after a function the facade re-exports (`font_import` the command vs a `font_import.py` module: the module import would shadow it). `ruff --select RUF100 --fix` on its own treats every `noqa: F401` as unused and deletes it, after which an F401 fix strips the deliberate re-exports; it broke the M-4e branch once.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### M-4g — B7 split of artifact/design_model.py behind a re-export facade
- Date / agent: 2026-12-14 / Claude Code (thread "Review code quality and architecture")
- Branch / PR: `claude/project-thread-tp7odm` / PR #87
- Status: done (M-4d lists the other large files)
- What changed: see ROADMAP M-4g.
- How it was verified: `tests/test_svg_foundation.py::TestDesignModelFacade`, fast suite, full suite with the engine.
- Lessons / gotchas for future agents: none new; the patched names (`stitch_sequence`, `extract_stitch_blocks`, `engine_snapshot`, `_render_plan`, `_cut_moves`) and everything that calls them stay in design_model.py.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### M-4h — B7 split of trace/glyph_columns.py and embroidery/machine_import.py
- Date / agent: 2026-12-14 / Claude Code (thread "Review code quality and architecture")
- Branch / PR: `claude/project-thread-tp7odm` / PR #88
- Status: done; planner/columns.py left until Ruky decides on its stitchpilot-only code (M-4d)
- What changed: see ROADMAP M-4h.
- How it was verified: `tests/test_svg_foundation.py::TestGlyphAndImportFacades`, fast suite, full suite with the engine.
- Lessons / gotchas for future agents: a split module is only safe to load at the end of its source when nothing left in the source calls it; the planning steps in glyph_columns.py are all called by `plan_text`/`plan_shapes`, so they stay. When two split modules are loaded, load the one the other imports from first.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### M-4d — review leftovers: B5 thresholds, planner stitchpilot code, regress/ (decisions)
- Date / agent: 2026-12-14 / Claude Code (thread "Review code quality and architecture")
- Branch / PR: `claude/project-thread-tp7odm` / PR #89
- Status: done. Ruky said "Continue"; each item took the recommended option, recorded in ROADMAP M-4d.
- What changed: B5 thresholds and names kept, reason written at both definitions; planner stitchpilot-only names kept and listed in the smoke test; regress `_invoke` now raises on non-JSON output from a `--json` command instead of returning `{}`.
- How it was verified: `tests/test_regress.py::TestInvoke` (the non-JSON test fails on the old code), fast suite, full suite with the engine.
- Lessons / gotchas for future agents: a helper that turns bad output into an empty result makes a broken harness look like a clean one; fail loudly in test tooling.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### M-4i — B7 split of planner/columns.py behind a re-export facade
- Date / agent: 2026-12-14 / Claude Code (thread "Review code quality and architecture")
- Branch / PR: `claude/project-thread-tp7odm` / PR #90
- Status: done (closes the B7/B8 file splits)
- What changed: see ROADMAP M-4i.
- How it was verified: `tests/planner/test_planner_smoke.py` (public names, self-containment), `tests/test_svg_foundation.py::TestPlannerFacade` (caught a module named after the public `builtin_strokes` function shadowing it), fast suite, full suite with the engine.
- Lessons / gotchas for future agents: inside planner/ the facade and split modules must import relatively; the smoke test rejects any `cli_anything_inkstitch` import there. Never name a split module after a name its source exports: `from . import x` rebinds `x` in the source.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### M-5 — review of main after PR #91: one reader for satin rails
- Date / agent: 2026-12-22 / Claude Code (thread "/thermo-nuclear-code-quality-review")
- Branch / PR: `claude/project-thread-xy0qcd` / PR #92
- Status: done; M-5a (undo on big designs) and M-5b left open
- What changed: see ROADMAP M-5.
- How it was verified: `tests/test_satin_rails.py` (the reader tests fail on main; the engine sews both subpath orders identically), fast suite, full suite with the engine.
- Lessons / gotchas for future agents: never index a satin's subpaths by position; use `svg/units.py satin_parts`. A speed-up that keeps the old code as a fallback leaves the slow path live for whoever lacks the dependency.
- Follow-up tasks added to ROADMAP: M-5a, M-5b
- Needs Ruky to test on a machine?: no

### M-6 — fixes carried over from the My Digitize Studio website
- Date / agent: 2026-12-22 / Claude Code (thread "/thermo-nuclear-code-quality-review")
- Branch / PR: `claude/project-thread-xy0qcd` / PR #92
- Status: done; M-6a (multi-file fonts) left open
- What changed: see ROADMAP M-6. The site's own workarounds were left in place.
- How it was verified: `tests/test_short_rails.py`, `tests/test_machine_import.py` (underlay passes, carried jumps, with controls), `tests/test_lettering.py`, `tests/test_simplify.py`; the site's sample files (wolf.dst thread ratio 1.53 -> 1.01 on two colours, badge.pes 1.20 -> 1.00) and its resize smoke test, 7 of 7 as expected; full suite with the engine.
- Lessons / gotchas for future agents: read rails back only from a finished path; the lettering writer passes `rails_first=True`, because before its rungs are fitted a rung can read as a rail (C059 "J" 15 mm). `tests/test_ball_dots.py` skips without fonts-urw-base35, so install that font before trusting a local full run. One near-zero rail with a contour underlay stops the export of the whole design, so check the shortest rail, not the median width. In a machine file, a jump whose last record equals the next stitch is a jump; if the stitch lands further on, it is one long stitch split by the format. When elements are merged away, hand their trims and stops to the element before.
- Follow-up tasks added to ROADMAP: M-6a
- Needs Ruky to test on a machine?: no

### K-1 — Digitizing rulebook checked on the engine
- Date / agent: 2026-12-24 / Claude Code (thread "Learn Ink/Stitch for better results")
- Branch / PR: `claude/project-thread-fz5z6a` / PR #93
- Status: done; K-1a (fill row spacing) needs a sew-out
- What changed: see ROADMAP K-1.
- How it was verified: `tests/test_fill_underlay_and_layers.py` (engine, two ways each), `tests/test_fabric.py`, the five reference designs under two fabrics (same trims, jumps and longest thread), fast suite.
- Lessons / gotchas for future agents: an exported file is centred on the design's extents, so anything that sticks out moves every coordinate; pin the origin with a frame in another colour before comparing plans. Layers at one angle and spacing share their rows. An underlay inset can cut a shape in two at a thin neck.
- Follow-up tasks added to ROADMAP: K-1a
- Needs Ruky to test on a machine?: no

### AU-1 — built-in fonts sew as Ink/Stitch sews them; audit findings recorded
- Date / agent: 2026-12-27 / Claude Code (thread "Find ways to improve the CLI")
- Branch / PR: `claude/project-thread-jhs7of` / PR #94
- Status: done; AU-1a and AU-2 to AU-10, V-1, V-1a to V-1f, V-2, T-1 and U-1 recorded only
- What changed: `font compose` renders a shipped font with the engine's Batch Lettering (`--file-formats=svg`) and places the result (`embroidery/lettering_engine.py`). Font folders and custom fonts keep our layout (`lettering.py`), which now reads group paint, the page's viewBox, folder variants, letter case and the engine's advance rule. `--tracking-em` now defaults to 0: the old 0.1 em was our own addition.
- How it was verified: all 140 shipped fonts exported and compared with the engine's own machine file (size, colours, stitch count), 30 looked at side by side. `tests/test_lettering_engine.py` compares exported stitches with the engine's for the fonts that failed. Full suite with the engine and fonts-urw-base35: no failures.
- Lessons / gotchas for future agents: a clip in the engine's SVG output carries a leftover transform (`lib/svg/clip.py _clip_paths` writes the node's transform onto it); drop it. Four shipped fonts mark no baseline, and the engine then sets the letters a page too low. The engine sews a box for a letter the font lacks and says nothing. roman_ags_bicolor holds its capitals in two files, one and two coloured, and the engine keeps whichever file the disk lists last, so they can differ between computers (a CI run failed on it once).
- Follow-up tasks added to ROADMAP: AU-1a, AU-2 to AU-10, V-1, V-1a to V-1f, V-2, T-1, U-1
- Needs Ruky to test on a machine?: no

### AU-2 to AU-5 — missing warnings, group colours, turned photos, editor security
- Date / agent: 2026-12-27 / Claude Code
- Branch / PR: `claude/project-thread-jhs7of` / PR #94
- Status: done; AU-4a (slow import of large pictures) split off and open
- What changed: `svg/cascade.py` is the one paint reader (`_inherited_style`, `css_fills` and six private copies are gone); `trace/raster.py open_image`; `engine_output.long_stitches` in `export file` / `export zip`; lint checks `not_sewn`, `clone_color`, `sewn_twice`; `cli.py` wraps unforeseen exceptions as `InternalError` under `--json`; the editor server refuses foreign `Origin`, `Host` and cross-site API reads; `text-to-satin` checks the project and the font before planning.
- How it was verified: `tests/test_cascade.py` compares our colour with the thread the engine sews for ten documents; `test_drawn_not_sewn.py`, `test_export_long_stitches.py`, `test_raster.py` and `test_artifact_server.py` cover the rest, each with a control. The editor was opened in Chromium and still loads and saves. Full suite with the engine.
- Lessons / gotchas: a stylesheet rule beats a `fill="…"` attribute, and `!important` beats the style attribute; the engine follows both. For a `<use>`, the engine reads only its `style` attribute (`lib/elements/clone.py resolve_clone`), not `fill="…"`. The engine skips `<defs>`, `<mask>` and `<clipPath>` but walks into `<symbol>`.
- Follow-up tasks added to ROADMAP: AU-4a
- Needs Ruky to test on a machine?: no

### AU-6 — text-to-satin about four times faster, same stitches
- Date / agent: 2026-12-27 / Claude Code
- Branch / PR: `claude/lettering-speed`, on top of PR #94 / PR #96
- Status: done
- What changed: `glyph_columns.plan_text` plans each character once (`_plan_glyphs`) and runs the junction search in worker processes (`_in_processes`, which plans in turn where a host has none); `_search_junctions` skips cuts that come to strokes it has already planned; `autostrokes._axis_graph` remembers the medial axis; `engine_tools.route_groups` runs auto_satin for several letters at once and takes each routed group from its own run.
- How it was verified: 372 letters (A-Z, a-z, 0-9 in C059 Bold, DejaVu Serif Bold and P052 Roman at 6 and 15 mm) planned by the old and the new code: equal to the last digit. "Hammer and Eel Book Kept Mill" at 12 mm exports the same CSV byte for byte, 60 s before and 16 s after. `tests/test_lettering_speed.py`. Full suite with the engine.
- Lessons / gotchas: a planner error becomes "no column plan" and the letter falls back to a fill, so a broken planner looks like a very fast one. Compare plans, not times.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### M-5a — Undo on big designs
- Date / agent: 2026-12-27 / Claude Code (project thread "Review main branch code quality")
- Branch / PR: `claude/project-thread-xy0qcd` / PR #95 (merged)
- Status: done
- What changed: undo works on a design of any size, and one command is one undo. XML over 16 KB is kept in `.undo/<project file>/` next to the project (`history_files.py`) instead of being dropped above 256 KB; steps saved during one command are joined (`history.one_command`, `join_patches`).
- How it was verified: `tests/test_undo_any_size.py`
- Lessons / gotchas for future agents: move `.undo/` along with the project file, or the big steps can't be undone.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### V-1 to V-1e — Stitches compared with the artwork
- Date / agent: 2026-12-27 / Claude Code (project thread "Check stitching against the artwork")
- Branch / PR: `claude/project-thread-wz943l` / PR #97 (merged)
- Status: done, except the nightly run (V-1c), which waits on Ruky
- What changed: `artwork check | fix | batch`, `validate pull-risk`, `learn mistakes | propose | approve | list | rollback`; optional extra `[artwork]`.
- How it was verified: six good designs score 9.6 or more, the same with a planted fault 7.2 or less (`docs/evidence/A-1`).
- Lessons / gotchas for future agents: re-run `docs/evidence/A-1/calibrate.py` after any change to the score. The pass/fail labels were set by Claude, not by a digitizer.
- Follow-up tasks added to ROADMAP: V-1h
- Needs Ruky to test on a machine?: no

### V-1f — Stricter 3D puff checks
- Date / agent: 2026-12-27 / Claude Code (project thread "Perfect 3D puff with stricter checks")
- Branch / PR: `claude/project-thread-maky9v` / PR #98 (merged)
- Status: done
- What changed: `tools puff-check` (`embroidery/puff_check.py`) and eight fixes in `tools puff`.
- How it was verified: A-Z, 0-9 and & in three bold fonts at 25 mm, old and new judged by the same check: 56 letters without an error before, 83 after (`docs/evidence/puff-check/NOTES.md`).
- Lessons / gotchas for future agents: judge a column by its body, not its narrowest sample, or a slanted tip leaves the whole stroke flat. With two rails and exactly two rungs the engine takes the two longest lines as rails (`lib/elements/satin_column.py rail_indices`), so a short piece can sew sideways.
- Follow-up tasks added to ROADMAP: V-1g
- Needs Ruky to test on a machine?: no

### T-1 — Thread weight and needle size for each design
- Date / agent: 2026-12-27 / Claude Code (project thread "Recommend thread weight for each design")
- Branch / PR: `claude/project-thread-5adk60` / PR #99
- Status: done
- What changed: `document set-thread-weight [auto|30|40|60]` (`embroidery/thread_weight.py`); the worksheet has a thread weight and needle size box and a weight per thread. Its blank "Needle" column is now "Position". Nothing else changes a stitch: existing commands and their `--thread-weight` option work as before.
- How it was verified: `tests/test_thread_weight.py`, with engine tests that the rows close up at 60 and return at 40; the reference designs and the A-1 river logo looked at. Full suite with the engine.
- Lessons / gotchas for future agents: `params auto-spacing --thread-weight` opens narrow columns, so for small lettering in 60 weight it gives 0.41 mm, wider than the 0.35 mm Madeira and Amann ask for; `set-thread-weight` scales the spacing the design already has instead. The 5 mm height and the count of 3 that spot unmarked small text are our numbers, not a source's.
- Follow-up tasks added to ROADMAP: T-1a
- Needs Ruky to test on a machine?: no

### SL-1 — Small lettering traced from a picture
- Date / agent: 2026-12-27 / Claude Code (project thread "Fix badly sewn small lettering")
- Branch / PR: `claude/project-thread-jwkslo` / PR #100
- Status: done
- What changed: see SL-1 in ROADMAP. The planner's new rules are behind `art=True`, used by `art_columns.plan_shape` only; a shape that fails with them is planned the old way, so none that passed before fails now.
- How it was verified: "Rowing Club" from the A-1 picture through the engine, `artwork check` 2.9 before, 10.0 after; three fonts of traced 6 mm text, the SUMMIT logo and three bold fonts at 12-20 mm looked at before and after (`docs/evidence/SL-1`). tests/test_small_lettering_art.py.
- Lessons / gotchas for future agents: lesson 52.
- Follow-up tasks added to ROADMAP: SL-1a
- Needs Ruky to test on a machine?: no

### M-7 — A refused MCP request is read before it is answered
- Date / agent: 2026-12-28 / Claude Code (project thread "Fix badly sewn small lettering")
- Branch / PR: `claude/project-thread-jwkslo` / PR #101
- Status: done
- What changed: `mcp_server._bearer_guard` reads the request (up to 1 MB) before it sends the 401.
- How it was verified: a new test that no answer comes before the body is in; it fails on the old code. The reset itself only shows on Windows, so it was not reproduced here.
- Lessons / gotchas for future agents: a server that closes with unread input resets the connection; Linux usually still delivers the answer, Windows may not.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### AU-1a, AU-4a, AU-7 to AU-11 — The rest of the 2026-12-24 audit
- Date / agent: 2026-12-28 / Claude Code (project thread "Finish the remaining audit fixes")
- Branch / PR: `claude/project-thread-ufvo66` / PR #102
- Status: done
- What changed: see the items in ROADMAP. JSON only gained fields (`harmless`, `renamed_ids`), except that `export formats` no longer lists formats that cannot be written.
- How it was verified: tests/test_audit_leftovers.py, tests/test_raster.py, tests/test_lettering_engine.py; the import compared byte for byte before and after; full suite with the engine.
- Lessons / gotchas for future agents: the engine drops a glyph it cannot read (a guide without `orientation`, a path without `d`) without a word, so check that every letter came back. "The pairs do not cross" is not enough to call a rung-less satin harmless: pairs can lean without crossing, so their slant is checked too. Run ruff with the repository's config; without one its default rules rewrite hundreds of lines.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### V-1i — Stronger 3D puff on letters and shapes
- Date / agent: 2026-12-28 / Claude Code (project thread "Strengthen 3D puff on letters and shapes", which supplied this text)
- Branch / PR: PR #103
- Status: done
- What changed: see V-1i in ROADMAP.
- How it was verified: simulated only; `docs/evidence/puff-strength/NOTES.md`.
- Lessons / gotchas for future agents: lesson 54.
- Needs Ruky to test on a machine?: sew-outs are done in another project

### U-1 — Updater for projects that use the CLI
- Date / agent: 2026-12-28 / Claude Code (project thread "Update other projects automatically", which supplied this text)
- Branch / PR: PRs #105 and #106
- Status: done; first full run on GitHub passed 2026-12-28 (Model Studio, CLI 2c43003). The live API then returned the same puff stitch file as a local run.
- What changed: scripts/cli_update.py, .github/workflows/update-cli.yml, docs/auto-update/.
- How it was verified: tests/test_cli_update.py (32 tests, fake GitHub, real git). The workflow's shell steps were also run on a throwaway project with GitHub simulated on the project side.
- Lessons / gotchas for future agents: only src/ and pyproject.toml count as a change; skills/ is left out because the lessons file moves with nearly every merge.
- Needs Ruky to test on a machine?: no

### SL-1a — Small light serif letters set from a font keep their feet
- Date / agent: 2026-12-28 / Claude Code (project thread "Fix small light serif lettering")
- Branch / PR: `claude/project-thread-t04cti` / PR #107
- Status: done
- What changed: `trace/thin_parts.py`, called at the end of `plan_text`: a letter with a lost thin piece is planned again by the SL-1 artwork rules with columns that end at 0.2 mm, then feet get a bar of their own and pieces still lost are planned as small shapes. Each step is kept only if more of the letter is sewn with no more crossings or fans. The printed worksheet no longer names a CLI command when no palette is set; the JSON note is unchanged.
- How it was verified: docs/evidence/SL-1a (plans of 1,260 letters before and after, four lines of text through the engine, looked at whole); the letter census: only light serif fonts changed, plus one bold letter that got better. tests/test_thin_parts.py.
- Lessons / gotchas for future agents: lesson 55. The census ratchet was re-based for the four serif fonts: sewing the feet adds columns, so `piled` and `travel_mm` rise where `bare_pct` falls.
- Follow-up tasks added to ROADMAP: SL-1b
- Needs Ruky to test on a machine?: no

### T-1a — Digitize Studio uses the thread weight
- Date / agent: 2026-12-28 / Claude Code (project thread "Use thread weight on Digitize Studio", which supplied this text)
- Branch / PR: My-Digitize-Studio PR #54, no CLI code change
- Status: done. On a 100 x 65 mm sample, `set-thread-weight 40` after `auto` gave back the original DST stitch for stitch.

### ED-1a — The engine stitches designs from the browser editor
- Date / agent: 2026-12-28 / Claude Code (project thread "Merge both embroidery editors into one")
- Branch / PR: `claude/project-thread-b7b2k3` / PR #109
- Status: done
- What changed: `document import-design` (embroidery/design_import.py, commands/design_import.py).
- How it was verified: tests/test_design_import.py sews designs and measures angle, spacing, width, thread length, colours and trims; docs/evidence/ED-1a has one design with every supported kind, looked at whole.
- Lessons / gotchas for future agents: the editor's pull compensation is for both sides together, the engine's is per side. `shapes-to-satin` keeps some bold letters (R, B) as fills, so those get satin-like rows across. A PES file holds only the nearest chart colours: check colours in VP3.
- Follow-up tasks added to ROADMAP: ED-1b to ED-1f
- Needs Ruky to test on a machine?: no

### ED-1b — The browser editor lives here
- Date / agent: 2026-12-28 / Claude Code (project thread "Merge both embroidery editors into one")
- Branch / PR: `claude/project-thread-b7b2k3` / PR #109
- Status: done
- What changed: `editor/` is a copy of My-Digitize-Studio's `studio/` at c8e624a (first commit unchanged). Then: site names and wording moved into a per-site file (`src/brand.ts`), `editor install`, the design sent on save (`src/export/engineDesign.ts`), a CI job.
- How it was verified: its 515 unit tests passed on the unchanged copy, and its 98 browser tests after the site settings were split out. The 14 templates were sewn through `document import-design` and looked at.
- Lessons / gotchas for future agents: the built copy has `/__EDITOR_BASE__/` where a site's address goes; `editor install` fills it in, so never serve `editor_app/` directly.
- Needs Ruky to test on a machine?: no

### ED-1c — Two faults in the editor's stitch engine
- Date / agent: 2026-12-28 / Claude Code (project thread "Merge both embroidery editors into one")
- Branch / PR: `claude/project-thread-b7b2k3` / PR #109
- Status: done
- What changed: `editor/scripts/site-check.mjs` (a site's check of an installed editor, also run in CI); `editor/src/engine/fill.ts` (`sideBranch`, `wayUnder`), `plan.ts` (hops between parts), `render/stitchRender.ts` (`layDents`).
- How it was verified: `visibleTravel.test.ts` measures travel that shows, with a line sewn on top as its control; the old engine fails 6 of its cases. Swoosh, E and seven letters looked at, plus carved and textured fills in three thread colours. All unit tests and 98 browser tests pass.
- Lessons / gotchas for future agents: refusing visible travel alone doubled the thread cuts on some templates. The order of the rows is the real fix: side parts first, then the body over the travel.
- Needs Ruky to test on a machine?: no

---

### ED-1e — Model Studio's features in the shared editor
- Status: done (PR #109)
- Files changed: editor/src/engine/{patterns,runStyles,satin,objects}.ts, editor/src/model/{arrange,fit,types}.ts, editor/src/render/stitchRender.ts, editor/src/host.ts, editor/src/site.ts, editor/src/screens/editor/PlaceButton.tsx, editor/scripts/site-check.mjs, editor_install.py, tests/fixtures/editor/patch-stitches.tatami.json
- What was done: honeycomb fill, 2 and 3 strand rope lines, merrow patch edge and thread finishes, written for this editor (Model Studio's versions drew every honeycomb cell and rope strand as its own thread, with a trim between). The engine has no equal for these three stitches, so `document import-design` sews the editor's own. Pages can hold the editor and place a design on their product.
- How it was verified: editor/src/engine/patchStitches.test.ts, editor/src/host.test.ts and tests/e2e/host.spec.ts in a real browser; the CLI sews tests/fixtures/editor/patch-stitches.tatami.json to the size drawn; the whole design looked at in docs/evidence/ED-1e.
- Decisions and deviations from the plan: the first merrow edge put 9 needle holes in one spot inside sharp corners (the editor's own needle-break check caught it), so bites there stop at different depths and are not bound. Finish only changes the picture, not the stitches.
- Follow-up tasks added to ROADMAP: none

### ED-1f — Shared editor fixes for Model Studio
- Status: done on the CLI's side (PR #110); Model Studio's switch is a pull request in its own repository
- Files changed: editor/src/{host,App}.ts*, editor/src/model/project.ts, editor/src/importers/{lettering,fontCatalog}.ts, editor/src/screens/editor/AutoDigitizeDialog.tsx, editor/src/components/tour/
- What was done: a page can ask for a machine file of a design it holds, give a design its own id, and send lettering as text only. A traced SVG gets one thread for all shades of a colour. A picture opens in the tracer at the width the page asks for.
- Faults found by trying it on Model Studio, all of them on Digitize Studio too unless noted: Oswald and Plus Jakarta Sans from Google Fonts did not open (opentype.js throws on their ligature rules); Alfa Slab One did not open (its newest Fontsource package has no WOFF; every package has TTF); opening a project file lost its hidden-stitches, basting, trim and turned-hoop settings; inside a page (Model Studio only) the editor stopped listening for a moment at every screen change.
- How it was verified: editor/src/host.test.ts, lettering.test.ts, tests/e2e/host.spec.ts in a real browser; logos, a name and an old draft put on Model Studio's cap page and looked at.
- Follow-up tasks added to ROADMAP: none

### G-1 to G-7 — Studio stitch features, CLI half
- Date / agent: 2026-12-28 / Claude Code
- Branch / PR: `claude/project-thread-tpi0w3` / PR #108
- Status: done (CLI half; the editor half is G-8)
- What changed: `preview realistic --raised`, `cap-mockup` shades puff; `tools trapunto`, `ripple-fill`, `cutwork`; `knots run|fill|place`; `multihoop positions`; `photo sfumato`. `multihoop` no longer warns that every PES is outside the field (PES drops the origin; now `origin_kept: false` and judged by size).
- How it was verified: `tests/test_studio_gaps.py`, `tests/test_sfumato.py` (differential, on the engine), pictures in `docs/evidence/G`.
- Lessons / gotchas for future agents:
  - The engine's Cutwork segmentation sews (cuts) straight across any gap under 3 mm between two lines of one needle, so bridges vanish: `collapse_len`. `engine_tools._finish_cut_lines` sets `min_jump_stitch_length_mm` and the ids the engine leaves out.
  - Ripple stitch honours a `clip-path`, holes included, and travels along its edge. A second subpath does not make a hole: the ripple is spun between the two.
  - Digitize Studio shades puff on its own copy of `preview realistic`, so `--raised` must stay opt-in there.
  - Lines that avoid each other cover more than random ones: `1 - exp(-L t)` alone overshot sfumato's tone by 0.06-0.11.
- Follow-up tasks added to ROADMAP: G-8
- Needs Ruky to test on a machine?: sew-outs are handled in another project

### G-8 — Studio stitch features, editor half
- Date / agent: 2026-12-28 / Claude Code
- Branch / PR: `claude/project-thread-tpi0w3` / PR #111
- Status: done
- What changed: `editor/src/engine/{knots,ripple,cutwork,rawLines}.ts`, `editor/src/model/{cutwork,positions}.ts`, `editor/src/render/puffLook.ts`, `editor/src/importers/sfumato.ts` and their controls; `document import-design` maps trapunto (`underpath` and `fill_underlay` off) and keeps the bridges of cut lines; `tools cutwork` no longer leaves `cutwork_needle` on its lines.
- How it was verified: unit tests next to each file, `editor/tests/e2e/openStitches.spec.ts` in a real browser, engine-backed tests in `tests/test_design_import.py` and `tests/test_studio_gaps.py`, pictures `docs/evidence/G/editor_*.png`.
- Lessons / gotchas for future agents:
  - `cutwork_needle` makes `Stroke.color` a ThreadColor, and `EmbroideryElement._save_cached_stitch_groups` turns every colour that is not an inkex Color black. Two needles then merge into one block with no stop. It comes and goes with the stitch cache, so a test needs a shape the cache has never seen.
  - `underpath` off together with pull compensation makes the engine take 30 s for a 30 mm square (2 s without, also at 100 mm): `adjust_shape_for_pull_compensation` gives the edge thousands of points and all go into the travel graph. Trapunto from the editor leaves it out; `tools trapunto` says so in a `note`.
  - Sfumato must not leave out the background by default: in a portrait the skin is often the colour of the wall and the face goes with it.
  - The sfumato port is pinned to `trace/sfumato.py thread_shares` by numbers; change both together.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: sew-outs are handled in another project

### R-1 — AI redraw clean-up shared by both sites
- Date / agent: 2026-12-28 / Claude Code
- Branch / PR: `claude/project-thread-jsvvus` / PR #113
- Status: done (CLI half; the sites are R-1a)
- What changed: `trace/redraw.py` + `artwork redraw`, `embroidery/overlap.py thicken` + `tools thicken`, `tools auto-knockout --min-width-mm`.
- How it was verified: Digitize Studio's own tests for the code moved with it and pass here, with its fonts too; a badge with curved and level lettering run through its whole pipeline before and after; `tests/test_redraw.py` sews small lettering with and without `thicken` on the engine.
- Lessons / gotchas for future agents:
  - A refused redraw exits 0 with `accepted: false`: read that, not the exit code.
  - The comparison is drawn with resvg, not Inkscape; both pictures are shrunk to 160 px and softened first, so the renderer makes no difference to it.
  - White parts of a picture with a clear background vanish on a white page. Put such a picture on a page of another colour before the model sees it (Model Studio's `app/redraw.py on_page`).
- Follow-up tasks added to ROADMAP: R-1a, R-1b
- Needs Ruky to test on a machine?: no

### V-1g — Cleaner heavy letters, for puff and flat
- Date / agent: 2026-12-28 / Claude Code
- Branch / PR: `claude/project-thread-k568iw`
- Status: done
- What changed: `planner/autostrokes.py _bend_kind`, `trace/glyph_columns.py _heavy_plan / unstack_heavy / close_heavy_wedges`, a guard in `ease_letter_ends`, `embroidery/puff.py width_profile`.
- How it was verified: 185 letters through puff-check before and after, 120 flat letters compared with main, `tests/test_heavy_letters.py`, pictures of whole alphabets.
- Lessons / gotchas for future agents:
  - Changing a planner rule for every letter fixed eight and broke five. Plan the old way first and take the new plan only where it measures better.
  - The outline check runs before `ease_letter_ends`: a round foot cut to a point passed every check. Look at the whole alphabet.
  - `_plan_glyph` spacing comes from the letter height (`plan_text`), not the stitch spacing; a probe with another value plans other letters.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: sew-outs are handled in another project

### SL-1b, M-5b and stale entries — small serif lettering finished, shapes-to-satin split
- Date / agent: 2026-12-28 / Claude Code
- Branch / PR: `claude/project-thread-yn2u14` / PR #114
- Status: done
- What changed: `trace/thin_parts.py` (upright bars, `close_foot_gaps`, `unhook`, `drop_doubled`, `add_ends`), `embroidery/shapes_plan.py` and `shapes_write.py` out of `commands/tools_lettering.py`, `engine_output.engine_message` names the exception of an engine crash. ROADMAP: M-4 and P1-26 closed, P1-19 updated.
- How it was verified: 1,260 letter plans before and after, looked at; four lines through the engine (docs/evidence/SL-1b); the letter census (bold and plain fonts unchanged); shapes-to-satin compared byte for byte with main over 31 runs; tests/test_thin_parts.py, tests/test_shapes_plan.py, tests/test_empty_plan.py.
- Lessons / gotchas for future agents:
  - The micro-column rule drops the dot of a 4 mm "j" (0.44 mm). SL-1a's re-plan happened to bring it back, so any shortcut around the re-plan loses the dot: compare `bare_pct`, not only `lost_mm` (a dot is not a thin part).
  - A column's end pairs point the wrong way when the end is slanted. To run a stem on, take its direction from further back (`_run_on` with a cut).
  - Rails read off the outline (`_bar`) beat planning a small round end as a shape of its own, which overshoots the outline by up to 0.4 mm.
- Follow-up tasks added to ROADMAP: SL-1c
- Needs Ruky to test on a machine?: sew-outs are handled in another project

### ED-1g — Ink/Stitch's own stitches on Model Studio's cap
- Date / agent: 2026-12-29 / Claude Code
- Branch / PR: `claude/project-thread-5oq0yk` / PR #115, with a Model-studio pull request that needs it
- Status: done, waits for Ruky's OK to merge
- What changed: `embroidery/design_import.py` `widened` (a fill's pull compensation as geometry); `editor/src/host.ts` message `sew` (answers `sewing` per step, then `sewn` or `sew-failed`), `editor/src/site.ts` `sewOnSite`; `editor_app/` built again. Stitches covered by later ones are left out of what a page draws.
- How it was verified: the Diamondbacks logo from the bug report, cold engine cache: import and export 139 s + 80 s before, 4.8 s + 7.0 s after, both plans rendered whole and looked at side by side; an engine test that the widened shape reaches as far as the engine's own setting; the whole flow in a browser with the changed Model Studio.
- Lessons / gotchas for future agents:
  - The engine's `pull_compensation_mm` on a fill with a jagged outline is very slow. A time limit on the caller turns that into a silent fallback, so check `X-Sewn-By`, not only that a file came back.
  - The engine keeps finished stitch plans in `~/.config/inkstitch/cache`; clear it before timing anything.
  - VP3 loses jumps when read back; use CSV to draw stitches.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no
