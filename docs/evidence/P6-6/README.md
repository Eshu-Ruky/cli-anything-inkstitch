# P6-6 — resize with recalculation

`python docs/evidence/P6-6/run_resize.py` resizes every reference design to
0.5x and 2x twice: `document resize` (recalculated) and `document resize
--no-recalc` (geometry only). The engine exports each to DST; `summary.json`
holds stitch counts, the density peak and the resize payloads. `sheets/`
draws the 0.5x, 1x and 2x recalculated files at one scale (6 px/mm), so the
three sizes can be compared directly: the stitch density looks the same at
every size, only the shapes grow.

| design | scale | stitches (recalc / geometry only) | density peak /mm² (recalc / geometry only) | what was recalculated |
|---|---|---|---|---|
| cap_logo | 0.5 | 1757 / 1786 | 28 / 28 | 7 letter columns: edge walk → centre walk, spacing 0.4 → 0.45 |
| cap_logo | 2 | 15725 / 15140 | 28 / 28 | border + 4 letter columns gain zigzag underlay |
| round_patch | 0.5 | 2748 / 2908 | **24** / 32 (warning) | border loses its zigzag underlay |
| round_patch | 2 | 34488 / 31501 | 32 / 32 | border split at 7 mm (and its zigzag underlay) |
| small_lettering | 0.5 | 847 / 910 | 32 / 32 (1 vs 3 warnings) | 31 columns open to 0.45; the fill "B" (now under 5 mm) loses its underlay; 8 strokes now under 0.5 mm → `type_advice` running stitch |
| small_lettering | 2 | 2877 / 2813 | 24 / 20 | 31 columns: centre walk → edge walk |
| tight_curves | 0.5 | 775 / 775 | 32 / 32 | nothing (no rule crossed) |
| tight_curves | 2 | 4501 / 4067 | 28 / 28 | snake satin gains zigzag underlay |
| wide_shape | 0.5 | 936 / 946 | 28 / 28 | split removed from the now 7 mm column; both columns (7 mm) close to 0.36 |
| wide_shape | 2 | 8679 / 8415 | 36 / 36 (error in both) | both columns close to 0.36 (the split one sews 7 mm pieces); `wide_satin` is the unsplit too-wide demo column: its missing split is kept and reported (`kept_hand_set`) |

The run found one defect in the first version of the rules: the 2x
round_patch border, split at 7 mm, was judged by its split length and closed
to the wide band's 0.36 mm, which put a density **error** (36/mm², limit 35)
on the ring's seam. The engine's default split sews equal parts
(`lib/stitches/running_stitch.py split_segment_even_dist`), so the 10 mm
column sews two 5 mm stitches, a standard-band column at 0.4 mm. The rule now
uses `embroidery/spacing.py sewn_length_mm`, the engine fact is pinned by
`tests/test_resize.py::TestEngineSplit`, and the 2x peak is back to 32 (the
seam, the same as geometry only). `params auto-spacing` still uses the old
judgment: P6-6a.

Engine differentials (tests/test_resize.py `TestEngine`, `TestEngineSplit`),
each with a known-answer control for its measure:
* density: tatami rows stay 0.25 mm after a 0.5x resize; scaling the stitches
  instead halves them;
* a zigzag stroke's width doubles at 2x (the stroke width follows the geometry);
* the starting point command moves with the design;
* a 6 mm column shrunk to 1.2 mm sews a centre walk when recalculated and
  none when not;
* a 10 mm column split at 7 sews 5 mm stitches.
