# P8-8 Photo stitch (grayscale, then colour)

**Done:** `photo stitch` (`commands/photo.py`, logic `trace/photo_stitch.py`).
PR: _pending_ (branch `claude/project-thread-yi4zwr`). Tests:
`tests/test_photo_stitch.py` (14, 5 engine-backed).

## What it does

A photo has no flat regions, so tone is carried by **thread coverage**: a
tatami fill with rows `s` mm apart hides about 0.37/s of the fabric (0.37 mm
is the engine's own render thread). Each pixel (0.25 mm, after a 0.5 mm
blur) takes the nearest of fabric + every (thread, coverage level) mix, in
Lab (L* only for `--gray`). Regions too small to sew join their most similar
neighbour; each region becomes one tatami fill at the row spacing for its
level, underlay off, underpath off where sparse; one group per thread,
lightest first, regions routed nearest-neighbour; then the engine's Jump to
Trim. `--check` renders the engine's plan and measures it.

Engine readers (CLAUDE.md rule 1): `fill_method`, `row_spacing_mm`, `angle`,
`fill_underlay`, `underpath` -> `lib/elements/fill_stitch.py FillStitch`;
trims -> `lib/extensions/jump_to_trim.py JumpToTrim`; dropped slivers ->
`FillStitch.validation_warnings` (Small Fill, < 20 px^2).

## Measurements (whole designs, `run_evidence.py`, sheets in this folder)

| design | regions | stitches | trims | longest loose thread | dE render/prediction | dE prediction/source |
|---|---|---|---|---|---|---|
| camera, `--gray` | 43 | 8475 | 12 | 3.1 mm | 4.7 | 5.5 |
| chelsea, 6 threads | 92 | 11685 | 36 | 3.1 mm | 5.6 | 4.0 |
| astronaut, 8 threads | 208 | 17186 | 63 | 3.1 mm | 6.8 | 5.4 |

dE = median CIE76 after a 1 mm blur in linear light (viewing distance).
Coverage per level measured on the engine's plan matches the model within
0.03 (test `test_measured_coverage_matches_each_level`).

## Lessons for a future auto-digitizer

1. **Coverage is a measurement, not w/s.** `calibrate.py` measured it on the
   engine's plan. Dense rows saturate early (0.367 mm measured 0.981 where
   interpolating 0.30/0.40 said 0.936: the test caught it), and underpath ON
   adds interior travel to sparse fills (2.4 mm: 0.173 on, 0.149 off).
2. **Space tone levels by how they look, not by coverage.** Even coverage
   steps put every mid-to-dark tone on one level (lightness is a cube root of
   light): the cameraman's shadows were one flat black.
3. **Sparse fills show their travel.** With underpath on, the travel cut long
   dark arcs across the sky. Off, it follows the outline, where the next tone
   meets it.
4. **Photo specks join the nearest colour, not the border majority.** The
   P5-3 logo rule (majority of border) cascaded on a photo: the astronaut's
   pink face, many small light regions, became hair-brown.
5. **Average renders in linear light.** An sRGB downsample of black thread on
   white reads a tone darker (dE 9.2 vs 3.5 on the same plan): that bias
   would have "proved" the tone model wrong.
6. **Trim the jumps.** Same-colour jumps between regions are left untrimmed
   by the engine unless they are long (here ~15 mm and up get one from the
   machine file); the cameraman had 28.6 mm of loose thread across the face
   of the design until Jump to Trim ran (now 3.1 mm everywhere).
7. **The limit is the threads.** Auto-picked threads follow the photo's main
   colours (k-means, sqrt-weighted so rare colours count), pushed out to
   full coverage. A small important colour (skin, eyes) can be missed: pass
   `--threads`. When `prediction_vs_source` is high, change threads, not levels.
8. Not done / open: nothing sewn yet (needs Ruky's machine); the engine's
   realistic PNG needs Inkscape, absent in this container, so renders are
   our own drawing of the plan at the engine's thread width.
