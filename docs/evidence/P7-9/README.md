# P7-9 — Phase 7 gate: every fabric and production tool, chained

`python docs/evidence/P7-9/run_gate.py [out_dir]` (about 6 minutes; needs
Inkscape on PATH for the realistic renders) takes each reference design
through Phase 7 the way a shop would:

1. `document context` — the garment (material, stabilizer, garment colour, cap).
2. `document set-fabric` (P7-1) — cap, twill, towel, knit, fleece.
3. `tools laydown` (P7-5) — on the towel, knit and fleece designs.
4. `tools auto-overlap`, `tools auto-knockout` (P7-2, P7-3).
5. `tools sequence --branch` (P7-4; `--cap --branch` on the cap), then
   `tools optimize-trims --lettering` (P7-9b; `tools letter-spacing` before
   the laydown on small towel text, P7-9a).
6. `validate lint`, `preview density`, `export file` (DST, decoded).
7. `export worksheet` (P7-6) and `preview realistic` / `preview cap-mockup` (P7-7).
8. round_patch grown to 150 mm and `multihoop split` for a 100 × 100 hoop (P7-8).

"before" is the reference design as it is. Every payload is in
`out/summary.json`; `out/sheet.png` shows each design before and after,
whole, on its garment colour.

## Results (first run, PR #37)

| design | garment / fabric | stitches | trims | colour changes | density peak /mm² | longest thread mm |
|---|---|---|---|---|---|---|
| cap_logo | structured cap / cap | 4874 → 5806 | 3 → 3 | 2 → 2 | 28 → 32 | 3.31 → 3.91 |
| round_patch | canvas twill / twill | 9104 → 8579 | 0 → 0 | 1 → 1 | 28 → 24 | 4.13 → 4.53 |
| small_lettering | white towel / towel + laydown | 1527 → 2055 | 17 → 19 | 0 → 1 | 24 → 32 | 3.01 → 3.11 |
| tight_curves | grey jersey / knit + laydown | 1668 → 2388 | 0 → 2 | 1 → 2 | 28 → 32 | 3.61 → 4.21 |
| wide_shape | navy fleece / fleece + laydown | 2627 → 4002 | 0 → 3 | 2 → 3 | 32 → 20 | 14.09 → 14.89 |

No lint errors and no density errors (35/mm²) before or after, on any design.

- **Fabric**: 2-32 elements changed per design, all reversible (P7-1 round
  trip re-run: true on all five).
- **Laydown**: grid on towel and fleece, open on knit, in the garment colour.
  The extra colour change is the laydown's (it sews in the garment colour,
  not the first thread); the extra trims are one per laydown piece.
- **Overlap / knockout**: cap_logo's fill grows 0.8 mm under its border; its
  knockout was rejected (4016 → 4388 stitches, the engine check). round_patch
  grows and keeps its knockout (fewer stitches: 9104 → 8579 with the twill
  settings).
- **Branching**: nothing branched. small_lettering keeps its 16 trims between
  letters, each with a reason (the exit is 1.3-18.8 mm from anything sewn
  later); the other designs have no trims to replace. Correct per P7-4.
- **wide_shape's 14.9 mm "longest thread"** is the reference's own unsplit
  demo satin (14 mm column), unchanged by the gate.
- **Worksheets**: five one-page PDFs; stitch counts equal the decoded DST.
  Thread names are blank because the reference designs carry no thread
  palette (P7-6 behaviour). `out/small_lettering_ws.png` is the towel sheet,
  looked at whole.
- **Cap mockup**: `out/cap_logo_cap_mockup.png`, no size findings.
- **Multi-hoop**: 150 mm round_patch → 4 hoopings of 100 × 100; the pieces
  reassemble with no gap or double layer (`out/multihoop.png`). All 8
  alignment marks land on stitching (the patch fills its overlaps) and the
  tool warns, as designed.

## Defects the gate found, fixed here

Each was invisible to exit codes and to the per-item evidence; all five came
from chaining the tools.

1. **`tools sequence --branch` moved the laydown after the text** (it is a
   fill in the first thread, so the cap/branch reorder treated it as art).
   sequence.runs() now flushes the run at a laydown piece and never moves it
   (embroidery/sequence.py `is_laydown`).
2. **A laydown in two parts dragged a 25 mm thread** between the two text
   lines: one path, the engine sews its parts in one go. Now one path per
   part, each with `trim_after` (element.py `trim_after`); longest thread on
   the control > 20 mm, fixed < 10 mm (engine test).
3. **`tools auto-knockout` could cut the laydown** under later fills. overlap.py
   collect() marks it non-editable.
4. **Cross-hatch on small fills**: towel's "45 -45" underlay on small_lettering's
   4 mm fill stacked single cells to 40-44/mm². Skill §12: no cross-hatch on a
   fill under 5 mm in either direction; set-fabric keeps one layer there (32).
5. **A disc drawn with arcs measured as "small"** while fixing 4: the path
   bbox takes an arc to its endpoint. The fill size is now measured on the
   filled shape (coverage._fill_area of the transformed path), test with an
   arc-drawn disc.
6. **The laydown margin showed in the first thread's colour** (black ring
   around the letters on a white towel). Default colour is now the garment
   colour from the context; with no context it stays the first thread and
   warns when that differs from the art around it.

## Open after the gate

- **P7-1b** (stretch presets' extra layer, single cells at 36-40/mm²) still
  needs a sew-out.
- **P7-9a** (new): towel's 0.5 mm pull compensation on ~1 mm lettering
  columns renders fat letters with closed counters in small_lettering
  (`out/sheet.png`). The render simulates no fabric pull, so whether the comp
  is right on terry needs a towel sew-out.

## After Ruky's review (2026-12-11)

Ruky scored the first run 6.5/10: too many trims in the lettering (19 on 17
characters), a jagged letter-hugging laydown, closed counters in "EST 2026"
on the towel, seams in the multi-hoop fills and in wide_shape. The first
three are fixed here; the seams are P7-9c and P7-9d (parallel work).
`out/` now holds the re-run:

| design | stitches | trims | colour changes | density peak /mm² | longest thread mm |
|---|---|---|---|---|---|
| cap_logo | 4874 → 5806 | 3 → 3 | 2 → 2 | 28 → 32 | 3.31 → 3.91 |
| round_patch | 9104 → 8579 | 0 → 0 | 1 → 1 | 28 → 24 | 4.13 → 4.53 |
| small_lettering | 1527 → 2142 | 17 → **12** (was 19) | 0 → 1 | 24 → **28** (was 32) | 3.01 → 3.11 |
| tight_curves | 1668 → 2482 | 0 → 2 | 1 → 2 | 28 → 32 | 3.61 → 4.21 |
| wide_shape | 2627 → 4232 | 0 → 3 | 2 → 3 | 32 → 20 | 14.09 → 14.90 |

Still no lint or density errors on any design.

- **Trims (P7-9b)**: 7 of the 16 same-colour trims between small_lettering's
  letters are now connectors of 1.2-2.6 mm (each next letter starts at its
  nearest point and walks under its column to its drawn start). The other 9
  stay: their next letter is 3.7-6.7 mm away (o→o, o→k, n→N, 2→0→2→6, ...),
  past the engine's collapse_len, where an untrimmed connector would be a
  hanging jump. 12 trims = 9 between letters, 1 at the colour change, 2 after
  the laydown pieces. The connectors are thread on the fabric and show on a
  contrasting garment (black on the white towel at k→l, E→S);
  `--max-connector-mm 1` keeps only the ones the letter edges hide.
- **Laydown (P7-9e)**: one convex outline per line of text (843 mm² against
  676 for the letter-hugging footprint) with a running edge 0.3 mm inside,
  so the open rows end on a clean line. tight_curves' snake gets one band
  under the whole wave, the flower a hexagon.
- **Small text on pile (P7-9a)**: towel satins under 2 mm now get 0.25 mm
  comp a side instead of 0.5, and the lines are spread by 0.4 mm per letter
  gap (`tools letter-spacing`): the counters of E, 0, 2, 6 are open in the
  render and the density peak fell to 28. The numbers are starting points
  for the towel sew-out, not measurements.

## After Ruky's second review (2026-12-11)

- **Laydown back to a contour**: the hull bridged the wave's troughs, made a
  hexagon round the flower and blocks round the text; unless the laydown
  thread matches the garment exactly, that lattice in the negative space
  shows. Default `--shape contour` (the art grown 1-1.5 mm), still with the
  running edge; `hull` and `smooth` stay as options. Laydown areas:
  small_lettering 843 → 719 mm², tight_curves 1333 → 939, wide_shape
  2478 → 2236.
- **Worksheet**: thread 1 reads "Knockdown (match fabric)" with a note to
  sew it in a thread matching the garment (`out/small_lettering_ws.png`).
- **Small text on pile**: comp 0.25 → 0.15 mm a side under 2 mm wide
  (Wilcom's figure for a 2 mm column), satin spacing no closer than 0.5 mm
  there, and "EST 2026" (4 mm) spread 0.6 mm per gap ("Brooklyn NY" 0.4).
  small_lettering 2036 stitches, 12 trims, peak 28/mm².
- wide_shape's blue split bar: P7-9d (its thread found the lines move with
  the render dpi, so they are render aliasing, not stitches; being checked).
