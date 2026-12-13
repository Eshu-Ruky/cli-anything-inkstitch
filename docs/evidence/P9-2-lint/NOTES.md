# P9-2c, P9-2d, P9-2e, P9-2f: shop limits, new lint checks, travel in sight, fixes

Branch `claude/project-thread-cf7tva`, from main 3cfd115, 2026-12-13.
Specs: docs/evidence/P9-2/NOTES.md. No code copied from zigzag; the limits
file format (key names, usual values, ranges, reader rules) is read from its
`docs/stitch-limits.md` (commit 89012b5, Apache-2.0), see "Text for shared
docs" below for the notice.

## What changed

| Item | Code | Tests |
|---|---|---|
| P9-2c limits file | `limits.py` (reader), `validate lint --limits FILE`, `document set-limits --file/--clear` (undoable), `gate.check_satin` thresholds are now keyword args | `tests/test_lint_p92.py` limits tests |
| P9-2d checks | `lint.py` `_fill_findings` (fill_small, fill_narrow, gap_narrow), `_covered_findings` (covered), `_stream_findings` (jump_untrimmed, piece_short); `plan_audit.py` stream pieces / moves | same file |
| P9-2e travel in sight | `plan_audit.py` (segmented render, connectors, section → element, exposure), `lint._travel_findings` | same file |
| P9-2f fixes | `fixes.py`; `lint()` and `gate.run_gate()` call `attach_fixes` | `tests/test_fixes.py` |

`validate lint` now runs the engine three times on one snapshot: the plan
SVG (as before), the CSV command stream, and the segmented plan. On the five
reference designs a full lint takes 5-10 s each.

## P9-2c: limits

* Same JSON as zigzag (`"format": "stitch-limits"`, v1). Wrong `format` or
  `units` is refused; out-of-range values are clamped to the range and listed
  in `limits_clamped`; unknown keys are ignored and listed in
  `limits_ignored`.
* With no limits file, lint behaves exactly as before: our constants are the
  usual values (narrowest_satin 1.0, widest_satin 8.0, smallest_letters 4.0,
  machine.longest_stitch 12.0, hoop_room 0). New checks take zigzag's usual
  values (smallest_fill 1.5, narrowest_fill 2.5, narrowest_gap 1,
  longest_jump 12.1, shortest_piece 2). The table is in the `limits.py`
  docstring.
* `--strict` with a limits file also fails on warnings (zigzag `check`
  exits 1 on any error or warning); without one, only on errors, as before.
* `thickest_thread`, `machine.shortest_stitch` and `machine.format` are read
  but not checked; lint lists them in `limits_not_checked` so a shop does not
  assume they were enforced.
* `machine.hoops`: `hoop_machine` error when the design (plus hoop_room) fits
  none; a project-hoop error names the smallest machine hoop that fits.
* Control: a 6 mm satin passes `--strict` with widest_satin 9 and fails with
  5; stored with `set-limits`, then `session undo` restores the default.

## P9-2d: new checks and their controls

| Check | Measure | Control (known answer) |
|---|---|---|
| fill_small | twice the largest inscribed circle of the fill's widest part < smallest_fill | 1 mm square flagged at width 1.0; 2×3 stub, 10×20 block not |
| fill_narrow | width < narrowest_fill and area / width ≥ 3 × width | 2×20 strip flagged at width 2.0; 2×3 stub not (not elongated) |
| gap_narrow | closing (grow then shrink by gap/2) fills pieces ≥ 0.5 gap² | 0.6 mm slot and 0.6 mm hole flagged; 3 mm hole and a concave L corner not |
| covered | nothing visible (shrunk 0.1 mm) after later covering elements, overlap.py rules | wholly covered fill flagged; partly covered and a `laydown` not |
| jump_untrimmed | uncut needle-up moves (CSV) > longest_jump, tied to the element before | two runs 22 mm apart: 22.0 mm after `left`; fix (`trim_after` on `left`) clears it; a 25 mm limit clears it |
| piece_short | span (convex hull diameter) of the stitches between two cuts < shortest_piece | 1 mm run between trims: span 1.0 flagged; 10 mm not; pure test: half-stitch locks either end do not grow the span |

Deliberate under-layers are not "covered": laydown ids (P7-5) and raised
padding (`_raise_pad`, P8-4).

Why span and not thread length for piece_short: the lock stitches go out and
back, so a 1 mm dot carries 2-3 mm of thread without being any bigger.

Jump attribution: CSV needle-up moves and the plan's gaps are walked in step
(as `design_model._mark_cut` does) and must agree in length within 0.1 mm,
else the moves are reported without an element (from the design centre)
rather than guessed. The gap's start is matched to the nearest end of a
segmented section within 2 mm (end locks).

## P9-2e: travel in sight

The engine stitches straight from one element to the next when the gap is at
most `collapse_len` (no jump, no lock; `lib/stitch_plan/stitch_plan.py
stitch_groups_to_stitch_plan`), so that thread is in no jump or trim count
(CLAUDE.md 4a, first bullet). The plan does not say where one element ends.

Method: render the design a second time with every element set to
`trim_after` True and `ties` Neither (encoded through the mined schema: ties
is a dropdown read with `get_int_param`, stored as index 3). Both are read
only when the plan is assembled (`lib/elements/element.py embroider` /
`lock_stitches`), and an element's own stitches depend only on the previous
group's stitches and the next element (`lib/extensions/base.py
elements_to_stitch_groups`). So each element's stitches stand alone between
needle-up moves. A boundary there whose two ends are consecutive needle drops
in the real plan is a stitched-through connector. Sections are tied to
elements in stitch order by footprint.

Premise check (`test_segmented_render_has_the_real_stitches`, and by hand on
all five reference designs): the segmented sections, in order, are a
subsequence of the real plan; only lock stitches are missing (real 4874 vs
segmented 4826 on cap_logo, 1527 vs 1383 on small_lettering).

A connector is in sight when part of it lies on a fill or satin sewn before
it (shrunk 0.4 mm, so stepping off an edge does not count) and is not under a
covering element sewn after it (grown 0.2 mm, half a thread). Travel runs from
`tools sequence --branch` (`data-branch-travel`) and `tools auto-run`
(`*-underpath`) are judged the same way on their engine stitches.

Controls (three orders of the same four shapes: fills A, B 2.9 mm apart, a
2.6 mm satin S in the gap, a wider satin T over it):

| Order | Expected | Got |
|---|---|---|
| S, A, B | connector A→B over S, 2.6 − 2 × 0.4 = 1.8 mm exposed | 1.8 mm, over S, travel 2.9 mm |
| S, A, B, T | hidden by T | nothing |
| A, B, S | nothing sewn under it | nothing |

Branch-travel control: a run across a 3 mm satin sewn before it reports 2.2 mm
(3 − 0.8); the same with a satin sewn over it afterwards reports nothing.
The fix for a connector (`params set --id A --trim_after True`) makes the
engine jump there; lint then reports nothing.

Calibration found on cap_logo: with a 0.5 mm inset on the covering shape, the
P's stem-to-bowl connector (0.8 mm) read as in sight. Looked at it: it runs
exactly along the bowl column's end line, where the bowl's first zigzag lands.
So the cover is grown by half a thread, not shrunk. After that all five
reference designs report no travel in sight.

## P9-2f: fixes

Every lint and gate finding now carries `fix` (one CLI command line, with
`--project`, `&&` between several), `by_hand` (true exactly when `fix` is
null) and `fix_note`. `tests/test_fixes.py` reads every check name out of
`lint.py`, `artifact/gate.py`, `artifact/engine_gate.py` and `cap.py` and
fails on one with no entry, and parses every fix command through the real
Click tree. That test caught `doctor --project` (doctor takes no project).
The lint controls run four fixes for real (trim_after for travel and jumps,
`document set-hoop`, `tools shapes-to-satin`) and lint again.

Fix commands used: `params set` (trim_after, end_at_nearest_point,
pull_compensation_mm), `params auto-split`, `params apply-preset`,
`element delete`, `tools shapes-to-satin`, `document set-hoop`,
`document resize`, `commands migrate`, `doctor`. Geometry problems (rails,
rungs, gaps, handles) are by hand.

## Findings on the reference designs (looked at)

* small_lettering: `jump_untrimmed` 39.8 mm after `text0_l9_c1` (end of line
  1 to line 2, no trim). `engine_gate.stream_stats` on the same CSV gives the
  same 39.8 mm move, so it is a real defect of the fixture, not the measure.
* small_lettering: `fill_narrow` on `text0_l0_f0`, a letter that fell back to
  fill, 1.72 mm wide over 13 mm.
* cap_logo, round_patch, tight_curves, cap_logo_cap_ready: no new findings.
  wide_shape: only its known 14 mm satin.

## Not done / follow-ups

* `thickest_thread` (density) is not a lint check; `tools density-map` covers
  it separately.
* The gate does not read the limits file; only `validate lint` does.
* `tools review` findings do not carry fixes yet.
* Lint costs three engine runs now. If that is too slow in the editor loop,
  the CSV and segmented renders could be cached by SVG hash like
  `engine_gate.engine_analysis`.

## Text for shared docs (for the coordinating thread)

### docs/ROADMAP.md

```
  - [x] **P9-2c** Shop limits file for `validate lint`. *Needs: P9-2* — done 2026-12-13 (PR #N): `limits.py` reads zigzag's "stitch-limits" v1 JSON (refuse wrong format/units, clamp, ignore unknown keys); `validate lint --limits FILE`, `document set-limits`; our constants are the defaults, so lint is unchanged without a file. Control: a 6 mm satin passes widest_satin 9, fails 5.
  - [x] **P9-2d** Lint checks we lack. *Needs: P9-2* — done 2026-12-13 (PR #N): fill_small, fill_narrow, gap_narrow, covered, jump_untrimmed (tied to the element before), piece_short (span between cuts); each with a known-answer control (docs/evidence/P9-2-lint/NOTES.md).
  - [x] **P9-2e** "Travel in sight" check. *Needs: P9-2* — done 2026-12-13 (PR #N): a second "segmented" render (trim_after + ties Neither on every element) shows where each element's stitches end; stitched-through connectors and branch/auto-run travel lying on earlier stitching and not covered later are reported. Control: 1.8 mm exposed over a satin sewn earlier; hidden and nothing-under orders clean; references clean.
  - [x] **P9-2f** A fix suggestion on every finding. *Needs: P9-2* — done 2026-12-13 (PR #N): `fixes.py`; every lint and gate finding carries `fix` (CLI command) or `fix: null, by_hand: true`, plus `fix_note`. A test fails on any check without an entry and parses every fix through the Click tree.
```

### docs/AGENT_LOG.md

```
## 2026-12-13 — P9-2c/d/e/f: shop limits, new lint checks, travel in sight, fixes (PR #N)

- `validate lint --limits` / `document set-limits` read zigzag's stitch-limits v1 file (limits.py). Without a file lint is unchanged.
- New checks: fill_small, fill_narrow, gap_narrow, covered, jump_untrimmed, piece_short, travel_in_sight. Each has a control with a known answer (tests/test_lint_p92.py).
- Travel in sight needs to know where each element's stitches end, which no engine output says. A second render with trim_after on every element and ties off gives it; the premise (same stitches, only locks missing) is tested.
- Every lint and gate finding has fix / by_hand / fix_note (fixes.py). The fix test caught a bad `doctor --project` suggestion.
- small_lettering has a real 39.8 mm untrimmed jump between its two lines (confirmed by engine_gate on the same CSV).
```

### skills/embroidery-digitization/references/auto-digitizer-lessons.md

```
- Stitched-through travel is invisible in jump/trim counts. To find it, render twice: the second time with trim_after on every element and ties off. Each element's stitches are then alone between needle-up moves, and every boundary that is two consecutive needle drops in the real plan is travel laid on the fabric. (P9-2e)
- When judging whether later stitching hides a thread, grow the covering shape by half a thread width instead of shrinking it: a satin's first zigzag lands on its end line, and a connector along that line is covered. A 0.5 mm inset called it exposed on cap_logo. (P9-2e)
- Measure a thread piece between trims by its span, not its thread length: lock stitches go out and back and add 2-3 mm to a 1 mm dot. (P9-2d)
```

### skills/cli-anything-inkstitch/SKILL.md (section "5. Check")

```
cli-anything-inkstitch --json validate lint --project $P            # widths, stitches, small text, hoop, narrow/small fills, gaps, hidden objects, untrimmed jumps, short pieces, travel in sight
cli-anything-inkstitch --json validate lint --project $P --limits shop.json --strict   # a shop's stitch-limits file (zigzag format); --strict fails on any finding
cli-anything-inkstitch document set-limits --project $P --file shop.json              # keep the shop's limits with the project (--clear to drop)
```

Plus, after the block: "Every lint and gate finding has `fix` (a command to
run), or `fix: null` with `by_hand: true`, and a `fix_note`. Read the fix
before running it: `element delete` and `document resize` change the design."

### THIRD_PARTY_NOTICES.md

```
## zigzag stitch-limits format

`src/cli_anything_inkstitch/limits.py` reads the "stitch-limits" JSON format
(version 1) defined in zigzag's `docs/stitch-limits.md`
(https://github.com/simpsoka/zigzag, commit 89012b5): its key names, usual
values, ranges and reader rules. No zigzag code is used. zigzag is licensed
under the Apache License, Version 2.0; its NOTICE file reads in part:
"zigzag / Licensed under the Apache License, Version 2.0."
```
