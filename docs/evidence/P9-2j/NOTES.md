# P9-2j — letter census with a per-letter ratchet

## Result

`regress census` (`src/cli_anything_inkstitch/regress/census.py`) plans every
letter and digit (A–Z, a–z, 0–9) of a fixed list of 13 fonts as satin at 8 and
15 mm (1,612 letters), records eight faults per letter, and checks them against
a ratchet file, `regress/census_baseline.json`, one letter per line. A letter
that gets worse fails the run and is named; `--update` takes letters that got
better (or are new) and keeps the old entry for a worse one unless
`--accept-worse`. `--sheets DIR` draws a contact sheet per font and size
(outline grey, columns in colour, fill fallbacks shaded, worse letters framed
red): `images/census_Lato-Regular_8mm.png`,
`images/census_C059-Bold_15mm.png`.

The census is plan-level (no engine run): the full list takes ~4 minutes on one
core, the three fixture fonts ~1 minute. The fonts are the repo's own fixtures
(Lato Regular, Lato Black, Lora; always present, so CI runs a census) and ten
common Linux packages (DejaVu, Liberation, FreeSans, Caladea, Inter, C059,
Nimbus Sans; skipped and listed where not installed).

`tests/test_census.py::TestCensusOfOwnFonts` is zigzag's
`letters_in_faces_of_your_own`: every fixture-font letter at both sizes is no
worse than the committed ratchet. The baseline was recorded on this branch,
after P1-26c.

Census at baseline: 1,612 letters, 93 fall back to fill (C059 Bold 15 mm the
most, 22), 156 sew at least one fold.

## Faults and how each was checked (rule 4a)

| fault | what | checked against |
|---|---|---|
| `filled` | the letter falls back to fill | plan_text's own verdict |
| `folds` | stitches of one **open** column that cross | the engine: `trace/satin_sim.py` matched it on 175 of 181 random open-column letters and 36 of 36 join plans (docs/evidence/P1-26c). Rings are left out: their seam overlaps by design and satin_sim matched only 4 of 8 |
| `bare_pct` | % of the glyph no column covers | blind, by eye: **16 / 16** |
| `piled` | widest overlap of two columns, in squares of their widths | blind, by eye: **16 / 16** |
| `fans` | stitches radiating from one point | blind, by eye: **13 / 16** (3 high letters looked like ordinary tight turns to me) |
| `off_pct` | % of the columns' area outside the glyph | blind, by eye: **10 / 16**. No census letter spills visibly: the highest values (≤ 5.4 %) are slivers at serif tips, under the 0.2 mm pull compensation. Kept as a change detector only |
| `seams` | hard seams, one stroke sewn as two columns | blind, by eye: **9 / 16**. It counts a serif cut from its stem where the bracket is a curve, not a drawn corner (Lora H 15 mm: 4), which reads as normal serif digitizing. Kept as a change detector only |
| `travel_mm` | straight travel between columns on bare cloth | `exposed_travel_mm`, what text-to-satin already uses to decide routing; not re-checked here |

The blind check (`blind.py`, `judged.json`, `images/blind_*.png`): for each
fault, the 8 letters with the highest value and 8 drawn from at or below the
median, shuffled and numbered, drawn as planned columns over the outline. I
answered one yes/no question per tile before reading the key. Judged by
Claude, not by Ruky; a hand-judged set from Ruky would replace it.

Slack before a letter counts as worse: counts are strict; `bare_pct`,
`off_pct` and `travel_mm` +0.5, `piled` +0.05 (the planner is not
translation-invariant, P1-27, so areas carry float noise).

Two things the census showed that are logged here, not fixed:

* Passing letters pile up to 8.9 squares (Liberation Serif y 15 mm, Lora F/E
  ~7.5): stem and top bar overlapping. `plan_quality`'s 0.49 gate applies only
  to re-cut letters.
* C059 Bold "6" and "9" at 15 mm sew 83 and 57 folds: the bowl closes back onto
  the column's own start (the P1-26 README "6" case).

## Text for the roadmap thread

ROADMAP P9-2j line:

> — done 2026-12-13 (PR pending), branch claude/project-thread-x7zeaf:
> `regress census` plans A–Z a–z 0–9 of 13 fonts at 8 and 15 mm (1,612
> letters, plan-level, ~4 min), eight faults per letter, ratchet file
> `regress/census_baseline.json` (worse letters fail by name, `--update` takes
> improvements), contact sheets. Folds checked against the engine; bare, piled,
> fans, off-letter, seams judged blind by eye (16, 16, 13, 10, 9 of 16).
> tests/test_census.py runs the fixture fonts in CI. Evidence
> docs/evidence/P9-2j/.

Possible follow-ups: (a) the piled gate for passing letters, (b) the "6"/"9"
self-closing bowl, (c) `seams` that tells a bracketed serif from a stroke cut
in two, (d) a hand-judged letter set from Ruky.

Lesson for the auto-digitizer file: *Judge a fault measure blind: mix the
highest-scoring letters with ordinary ones, hide the scores, decide by eye,
then read the key. Two of five measures that looked right failed that test.*

## CI: the census was red on main after PR #55 (fixed in the follow-up PR)

`TestCensusOfOwnFonts` failed on all four CI jobs: "Lora 15 mm W folds 5 → 9"
(plus X 9 → 1 and u 8 mm travel 6.0 → 2.6 better). The baseline was recorded
after P1-26c on the same commit, and the same packages pass here. Cause:
**the planner flips some letters on float noise.** `nudge.py` scales the glyph
outline by (1 + ε) before planning: ε = 1e-12 alone gives exactly CI's values
(W 9, X 1, u 2.6), and ε = 0 gives this machine's. CI's runners compute the
same plan with different last bits (other CPUs), so one plan per letter is not
reproducible across machines.

Fix, without loosening the ratchet's thresholds: the ratchet file now holds
each letter's **noise envelope**, the worst value of each fault over nine
nudges (ε = 0, ±1e-12, ±1e-10, ±1e-9, ±1e-8; `census.JITTERS`), plus
`unstable`: the faults that moved. A check run plans each letter once and is
worse only past the envelope. `--update` (and `--envelope`) plan all nine
(`rebase.py` builds it with 4 processes). Unstable letters are marked `~` on
the contact sheet; they are planner instability worth fixing in their own
right (P1-27's translation sensitivity, at a much smaller scale).

## Ruky's review (2026-12-13 08:12 UTC) — what was done

1. **"6" and "9" folds (C059 Bold 15 mm, 83 and 57):** dumped
   (`folds69.py`, `folds69.json`, `images/folds69.png`). Every crossing is
   between stitches 133–148 apart in sewing order, all in one patch: the stem
   (end of the column) is laid back over the bowl's own start. No
   micro-chords. A real overlap of one column on itself, the P1-26 README
   "6" case. Fix would be in the planner: cut a self-closing column at the
   closure into bowl + stem.
2. **Post-join fold gate in the harness:** the circled folds on Caladea c,
   Nimbus u and Inter m in `rejected_folds_engine.png` were the joins the
   P1-26c gate **rejected**; those letters ship split, with 0 folds
   (checked). The census now also fails any letter that was joined and folds
   (`joined_folds`), whatever the baseline says.
3. **Fallbacks tagged:** every filled letter carries `fill_reason` from
   plan_text's own checks (stacked, bare, outside, crossed, overlap, error);
   the report lists them per font and size, the sheet labels each. C059 Bold
   15 mm: bare C S Z g k m q s v x y z 1 3 8 (ball terminals and wedge
   serifs the columns don't reach), stacked B K M T l, outside f j. A newly
   filled letter still fails by name.
4. **Liberation Serif m 6 mm feet:** the "micro zig-zags" are three foot-serif
   columns 0.3 × 0.3 mm (and one 1.9 × 0.2 mm), present with and without the
   join. The engine sews each as ~15 stitches, mostly lock stitches, on one
   spot: a knot. New census fault `micro` (open columns shorter than 0.5 mm
   along their centre) counts them: 23 letters at 8 mm (Liberation Serif 15,
   Lora 7, C059 1). Planner fix proposed, not made.

### How unstable the planner is (from the envelope baseline)

Of 1,612 letters, **467 move on some nudge** of at most 1e-8 relative
(`unstable` in the baseline). Most move only in rounded areas, but 152 change
their **column count**, 118 their folds, 45 flip between satin and fill
(Lato Regular X 15 mm, Lora T and a 15 mm). A planner decision taken on a
float tie is the root cause (P1-27 found the same at translation scale); the
envelope keeps the ratchet honest across machines, and fixing the ties is
follow-up work (rounding the outline would not help: CI's input is identical,
its arithmetic differs).
