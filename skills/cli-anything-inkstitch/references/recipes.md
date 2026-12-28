# cli-anything-inkstitch: recipes

Worked command sequences for specific jobs. The everyday workflow is in
`SKILL.md`; the flags are in `references/commands.md`.

## Prep an Illustrator-exported SVG

Illustrator emits SVGs without element IDs and with fills/strokes defined via `<style>` CSS classes (`.cls-1 { fill: #abc }`). The CLI cannot address or classify those elements until they're prepped:

```bash
cli-anything-inkstitch document open --project $PROJ --svg /tmp/illustrator-export.svg
cli-anything-inkstitch --json document prep --project $PROJ
# → {"assigned_ids": 47, "inlined_styles": 47,
#    "illustrator_rings_found": 4, "illustrator_rings_action": "detect", ...}
```

`prep` also detects **Illustrator stroke-to-outline rings**: when you stroke a shape in Illustrator and export to SVG, the stroke is converted into a separate filled-ring `<path>` with no fill attribute and 2+ subpaths. SVG defaults that to black, and inkstitch will silently auto-fill the ring as solid black — usually not what you want.

`--illustrator-rings={detect|skip|fill-black|satin}` controls handling:

- `detect` (default): report only, don't modify. Good for inspecting first.
- `skip`: set `display="none"` so inkstitch ignores them entirely.
- `fill-black`: set explicit `fill="#000000"` so the auto-fill behavior is visible in `element list` (matches what inkstitch does silently anyway).
- `satin`: set `inkstitch:satin_column="True"` — the two subpaths become the satin rails. Best fit for designs where the rings represent intended outline embroidery. The path's `d` attribute is also rewritten to replace each `Z` close-path with an explicit lineto-back-to-start, preserving ring geometry while eliminating the literal `Z` that triggers inkstitch's `ClosedPathWarning`.

```bash
# typical Illustrator import workflow:
cli-anything-inkstitch document open --project $PROJ --svg /tmp/illustrator-export.svg
cli-anything-inkstitch --json document prep --project $PROJ --illustrator-rings satin
```

`prep` is self-contained (no Inkscape dependency). Idempotent — safe to re-run.


## Before/after evidence for a change

```bash
python tools/evidence_compare.py --task P2-5 --before old.svg --after new.svg [--format dst]
# SVGs are exported through the engine; machine files are read as they are.
# Writes docs/evidence/<TASK>/compare.png (both whole designs side by side, one
# scale, drawn along the thread like stitch-sim) and compare.json (validate
# decode of each side and the difference).
```

## Import an embroidery font

**Happy path — with a BX file (most accurate baselines):**

```bash
cli-anything-inkstitch font import \
    --name "My Script" \
    --source-dir /path/to/dst-files/ \
    --output-dir /path/to/fonts/my-script/ \
    --bx-file /path/to/MyScript.bx \
    --script \
    --advance-padding 8
```

The BX file is a metadata-only Embrilliance installer package. The parser extracts per-glyph `y_min` values (baseline/connection-point Y in 0.1 mm units) for exact placement without any vendor-specific handling.

**Without a BX file — using a reference letter for baseline alignment:**

```bash
cli-anything-inkstitch font import \
    --name "My Block" \
    --source-dir /path/to/dst-files/ \
    --output-dir /path/to/fonts/my-block/ \
    --baseline-method reference-letter \
    --reference-letter H \
    --advance-padding 6
```

**Per-glyph correction after import:**

If a specific glyph sits too high or low after import, adjust it in place without re-importing:

```bash
cli-anything-inkstitch font set-baseline --font-dir /path/to/fonts/my-block/ --char g --shift-mm -0.8
# Shifts 'g' descender down by 0.8 mm. Cumulative; safe to call multiple times.
```

**Visual advance-width inspection:**

```bash
cli-anything-inkstitch font render-test \
    --font-dir /path/to/fonts/my-block/ \
    --phrase "Hamming distance" \
    --output /tmp/render-test.png          # --guides draws each advance
# Open the PNG and look for gaps or collisions between letters.
# One glyph:   cli-anything-inkstitch font set-advance --font-dir <dir> --char <c> --value <px>
# Every glyph: cli-anything-inkstitch font adjust-advances --font-dir <dir> --padding 4 --dry-run
#              (--scale multiplies first, --chars limits it; drop --dry-run to write)
```


## Overlaps and knockouts where colours meet

```bash
cli-anything-inkstitch tools auto-overlap  --project p.json --dry-run   # then without --dry-run
cli-anything-inkstitch tools auto-knockout --project p.json --dry-run
```

Run them once stitch types, params and the sew order are final: they read
`pull_compensation_mm`, `row_spacing_mm` and document order (later = on top).

* **auto-overlap**: flat vector art has colours drawn edge to edge, and fabric
  pull opens a line of bare fabric at each seam. Each fill grows into every
  later element of another colour it touches, by the margin, never outside it.
  Margin = max(fabric joint overlap, 2 × pull compensation): 0.4 mm standard,
  0.6 knit/fleece, 0.8 cap. `--margin-mm` overrides. Satins don't grow (give
  them pull compensation); they are listed under `skipped`.
* **auto-knockout**: fill under a later dense fill or satin is cut back to what
  shows plus the margin band. A fill with nothing in view is removed. Each cut
  is checked with the engine and kept only if that element's stitch count goes
  down: a hole inside a fill makes the engine travel round it (an 8 × 8 mm hole
  in a 40 × 30 mm square still added stitches; 20 × 20 mm saved 233).
  `not_worth_it` lists the cuts it dropped. Cuts
  from a shape's edge (a sun behind a mountain, a fill under its satin border)
  pay. `--no-verify` skips the engine check.
* Both are one undo step each. Fills that are clipped or already several
  pieces in one path are reported, not changed.


## Wide satins without a seam

```bash
cli-anything-inkstitch tools wide-satins --project p.json --dry-run   # then without --dry-run
cli-anything-inkstitch params auto-spacing --project p.json
```

A satin wider than 7 mm (or split so its cuts line up) shows a straight seam
or sews stitches long enough to snag. `wide-satins` splits each such column into
equal parts whose cuts move at random every row (no seam, and no stitch under
2 mm at the column's edge), or turns a column whose width at least doubles into a guided
fill along its centre line. `--to split|fill` forces one. Satins that already
sew short stitches without a seam are left alone. One undo step.

## 3D puff

```bash
cli-anything-inkstitch tools puff --project p.json --ids letter_P,letter_U --dry-run   # then without
cli-anything-inkstitch tools puff --project p.json --ids sun --fills --dry-run   # a solid filled shape: fill + satin border over the foam
```

Sews the given satin columns over 3-4 mm puff foam: dense 0.18 mm satin, no
underlay but one 4 mm centre run to tack the foam, no pull compensation, no
split, and a feathered cap on every open end that cuts the foam 0.5 mm past
the end. The puff columns move to sew last and the element before them stops
the machine to lay the foam. Columns under 3 mm or over 7 mm are warned (under
2 / over 20 refused); fills are skipped unless `--fills`. Caps are built square to the column
at full width and feathered only past the end, and the rungs are rebuilt square
to the centre line every 1 mm, so a curved stem or an arch sews without a pinch
or a seam at the crown. See `skills/3d-puff/SKILL.md` for the
whole workflow. One undo step for the design, one for the context.

For lettering, `tools raise-lettering` raises a whole line: `--style padded`
(no foam: each column over two narrower satin pads, Wilcom's raised satin) or
`--style puff` (the same as `tools puff` on every column of the letters).

## Photo stitch and thread painting

```bash
# grayscale: one thread, tone from row spacing (black on white by default)
cli-anything-inkstitch photo stitch --project /abs/p.json --image photo.jpg \
    --width-mm 80 --gray --check /abs/render.png
# colour: N threads picked from the photo (or --threads "#..,#..", --palette NAME)
cli-anything-inkstitch photo stitch --project /abs/p.json --image photo.jpg \
    --width-mm 80 --thread-count 8 --preview /abs/pred.png --check /abs/render.png
# thread painting: two threads may stack per pixel, rows follow the photo
cli-anything-inkstitch photo paint --project /abs/p.json --image photo.jpg \
    --width-mm 80 --thread-count 6 --check /abs/render.png
```

Each pixel becomes the nearest mix of thread and fabric; each region a
tatami fill at the row spacing that gives its coverage (measured on the
engine's own plan: 0.3 mm solid ... 2.4 mm = 15 % thread), underlay off,
underpath off where sparse, one group per thread, lightest first. The
engine's Jump to Trim then trims every same-colour jump of 3 mm or more.

* Read `--check`'s render, the whole design, against the source. The
  payload's `check.fidelity.render_vs_prediction` (median Delta-E after a
  1 mm blur) says the engine sewed what the model assumed;
  `prediction_vs_source` says what the chosen threads can reach at all.
  When the second is high, choose threads (`--threads`), not levels.
* Auto-picked threads follow the photo's main colours: a small but
  important colour (skin, eyes) can be missed. Name it with `--threads`.
* `--fabric` matters: it shows between every sparse row. Dark fabric gets
  a white thread in `--gray`.
* `paint` gives each thread its own row angle: stacked layers only mix as
  modelled when their rows cross (parallel layers measured Delta-E 23 off).

### Engraving (one thread, one line)

```bash
cli-anything-inkstitch photo engrave --project /abs/p.json --image photo.jpg \
    --width-mm 80 --angle 30 --preview /abs/pred.png --check /abs/render.png
# hold the render to the tone model: no pull compensation
cli-anything-inkstitch photo engrave ... --pull-comp-mm 0 --check /abs/render.png
```

Every row of the picture is sewn; tone changes how the row is sewn along
its length (satin, narrowing; zigzag, opening; running stitch). All rows
are one line joined along the frame, so there is nothing to trim, and the
join shows as a running-stitch border along the picture's edge.

* The row pitch is the resolution: 1.6 mm loses a thin tripod leg at
  80 mm; 1.0 mm keeps more detail in about the same stitches (rows are
  zigzags more of the way). The lightest tone is a running stitch, which
  still covers 0.37/pitch of the fabric: a white sky never sews bare.
* Mid-grey photos sew mostly satin: thread and fabric mix in linear light,
  so sRGB mid-grey needs about 80 % coverage. `--gamma 0.7` lightens.
* `check.fidelity.render_vs_prediction` is 0.4-0.8 at `--pull-comp-mm 0`
  on the sample photos (docs/evidence/P9-2m). With pull on it reads
  5-8 darker; that is the fabric's share, not a model error.
* On a dark fabric the thread is the photo's light; the darkest the
  picture can be is the running stitch's share of white, so shadows sew
  as light grey lines (astronaut on navy: prediction 19 Delta-E from the
  source, all of it the fabric's limit).
* No border: `--join trim` sews each row on its own (a trim and a
  tie-in/off per row: 58 on the 70 mm astronaut).
* Subject only: `--remove-background` leaves a plain backdrop (or the
  picture's transparency) bare; rows stop at the outline and pieces of the
  subject are trimmed apart. A photo whose edges are scenery has no
  surround to take away: it is sewn whole, with a `warning`.
* Sew-out notes (not yet sewn here, take with a grain of salt): 0.15 mm
  pull is a start for stable woven cotton/twill with cutaway or tearaway.
  If mid-tones sew lighter than the prediction, add 0.05 mm pull (or a
  slight `--gamma` over 1) before changing the row pitch. With pieces,
  check the export for untrimmed moves over bare fabric (`export file`
  then the DST's `longest_thread_mm`, about the run length when every
  jump is trimmed).
