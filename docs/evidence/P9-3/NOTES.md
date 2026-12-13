# P9-3: polish and test the skills (skill-creator)

Branch `claude/project-thread-f5gyj7`, from main a008a5f. Only `skills/` and
this folder changed. ROADMAP, AGENT_LOG and the lessons file are left for the
Phase 9 gate thread to fold in.

## How the skills were tested

1. **Every command and flag against the real CLI.** `audit_skill_commands.py`
   (here) walks every `cli-anything-inkstitch ...` line and inline command in
   `skills/*/SKILL.md` and `skills/*/references/*.md`, resolves it in the Click
   tree, and checks each `--flag` against that command's options or, for
   `params set`, the mined param schema. Checked against a control first: a
   planted bad command, bad flag and bad param were all reported. Its first
   version reported zero problems because it did not join `\` continuation
   lines; the fixed one found six wrong flags (below). Now 257 invocations,
   0 problems.
2. **Prose claims against the engine and the CLI**, by running them: engine
   defaults read in `inkstitch/lib/elements`, each workflow run on
   `tests/fixtures/reference/round_patch.svg` and `cap_logo.svg`, a synthetic
   `.rde` through the converter, a puff word on a cap.
3. **skill-creator evals**: three cases saved under `skills/<skill>/evals/`
   (the layout `claude plugin eval` reads), each run by a fresh agent with
   the new skills and with a snapshot of the old ones (6 runs). Results:
   `benchmark.md` here; the reviewer page is in the project files
   (`P9-3/skill_eval_review.html`).

| Case | New | Old |
|---|---|---|
| structured-cap-logo (cap_logo.svg to a cap DST) | 6/6 | 6/6 |
| puff-word-on-cap ("HI" in puff over a flat bar) | 4/4 | 4/4 |
| convert-and-verify (synthetic two.rde) | 3/3 | 3/3 |

The cases don't discriminate: both versions do these jobs well, and the
fixed errors sit on paths these tasks don't take. Token use is the same
within noise even though the cli skill body shrank by 85 %. Description
trigger optimisation (`run_loop`, about 300 `claude -p` calls per skill) was
not run; descriptions were rewritten by hand instead.

## Wrong in the skills, fixed

| Where | Was | Now (checked how) |
|---|---|---|
| cli: font recipe | `font render-test --text --out --dpi` | `--phrase --output` (`--help`) |
| cli: font recipe/table | `font set-advance --advance` | `--value` |
| cli: font recipe/table | `font adjust-advances --add --subtract --min --max` | `--padding --scale --chars --dry-run` |
| cli: State Management | external SVG edit → `element list --refresh` resyncs | it exits 2; `document open --force` resyncs (ran both) |
| cli: rule 21 | place `fill_start` | `starting_point` (CLAUDE.md: the invented names were a shipped bug) |
| cli: Installation | `pip install cli-anything-inkstitch` | PyPI has 0.1.3 from 2026-05-05, before most commands; install from the repo |
| cli: command tables | no rows for `document set-binary`, `tools auto-overlap/auto-knockout/wide-satins`, `export worksheet`, `schema extract`, `font import-sheet`, `photo`, `regress` | rows added |
| emb §2 | satin "8-10 mm add contour or fill; > 10 mm never satin" next to "over 7 mm split" | one ladder: < 0.5 line, 0.5-1 widen, 1-7 satin, > 7 split (`tools wide-satins`), width doubles → fill, > 12 unsplit = error |
| emb §2 | text ≤ 5 mm "run stitch only" | 4-5 mm small fonts / centre walk, < 4 mm running (lint `text_small`), 6.35 mm on caps |
| emb §4 | "row spacing ≈ tex × 0.01 mm; 40wt ≈ 0.4" | dropped (40wt is ~27 tex, so the rule contradicts itself) |
| emb §5 | `--fill-underlay true` "enables" | it is on by default (`fill_stitch.py fill_underlay`, default True) |
| emb §7 | reorder with `params set --stop-before` | no such param; `tools sequence`; `stop_after` is a pause |
| emb §8 | collapse_len via `session status` | `session status` doesn't show it; `document info` does |
| emb §8 | count `<path>` under the stitch plan = trim groups | the plan has one path per colour block (2 paths, 0 trims, 4 jumps measured); count trims with `validate decode` |
| emb §11 | `--connector_method` | no such param; underpath / contour fill / split |
| emb §14 | `_percent` "10 % of 5 mm = 0.5 mm" | both params are per side (engine unit "mm (each side)") |
| emb §17 | "entries in §10" | §11 |
| cap §3 | unstructured fill "one default underlay layer" | at 1.5 mm rows (preset JSON) |
| cap "Not covered" | 3D puff | covered by `3d-puff`; pointer added |

## Added from testing

- **Sequence before puff, never after** (3d-puff, cap). After `tools puff`,
  `tools sequence --cap` moved a flat letter of the same colour after the
  foam stop and after the puff columns (reproduced on a clean file:
  `bar, flat "ok", STOP, puff HI` became `bar, ..., STOP, puff HI, o`).
- `document set-fabric cap` after the cap presets: it keeps the preset
  values (`kept_hand_set`) and adds short-stitch inset and spacing; skip the
  fill preset on fills under 5 mm so they keep one underlay layer.
- `schema extract` when a payload says "bootstrap schema": with only the
  bootstrap, `params set` refused `tatami_fill` outright.

## Restructured

- `cli-anything-inkstitch/SKILL.md`: 908 lines / 15.6k words → 301 / 2.3k.
  Body: companion skills, setup, how it works, a tested workflow, 15 agent
  rules, polling discipline, a one-line index of every command. The full
  tables moved verbatim (plus fixes and new rows) to `references/commands.md`;
  niche recipes to `references/recipes.md`.
- `embroidery-digitization/SKILL.md`: 950 → 652 lines. §16 and the
  P6-P8 lesson blocks moved to `references/auto-digitizer-lessons.md`; §16
  is now a table of which part to read for which job plus the three rules
  that apply to every design. Section numbers 1-17 are unchanged, because
  code cites them (§6, §8, §12, §15).
- Descriptions: cli-anything-inkstitch's had no "when to use"; it and the
  others now name the situations and words that should trigger them.

## Code bugs found (not fixed here; for the main thread)

1. **`element describe` measures arc paths by their endpoints**: the
   cap_logo and round_patch discs read 44.6 × 0 and 69 × 0 mm. The skills
   tell agents to decide from `describe`, so this misleads. Same class as
   the P7-9 lesson "measure shapes, not path bounding boxes".
2. **`tools sequence` ignores the puff stop** (above). Its `--dry-run`
   also printed `would_change: false` while listing two moved units, and the
   real run then changed the order.
3. **`tools puff` leaves 14-20 mm untrimmed moves** between end caps and
   their columns, which `artifact gate --engine` reports as an error; both
   puff eval runs added trims by hand. Both also saw the gate report a
   14.4 mm untrimmed move at the stop where the DST has a trim, and lint
   `cap_text_underlay` flag the puff caps (they have no underlay on purpose).
4. **`font render-test` and `font adjust-advances` crash** with a traceback
   (not a JSON error) on a font.json whose `horiz_adv_x_default` is null,
   e.g. the shipped `small_font`.
5. **`--version` prints 0.1.0**; pyproject says 0.1.3
   (`src/cli_anything_inkstitch/__init__.py`).
6. Converter, for the record only: on the synthetic `two.rde` both runs
   found the fill angle 7.2° (rows are horizontal) and row spacing
   0.57/0.67 mm (0.5 mm). The synthetic file has no underlay, which
   `FILL_THREAD_SHARE` assumes; the constants are corpus measurements and
   were not touched.
