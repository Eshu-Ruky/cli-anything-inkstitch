# P8-9 Thread painting / layered blending

**Done:** `photo paint` (same module as P8-8, `trace/photo_stitch.py`
`layered=True`, `follow_direction=True`). PR: _pending_ (same branch as
P8-8). Evidence script: `../P8-8/run_evidence.py`.

## What it does

Like `photo stitch`, but a pixel may be **two sparse layers of different
threads stacked**, which mix optically to colours neither thread has. Model:
thread j sewn before k, top covers bottom: fabric (1-a)(1-b), bottom a(1-b),
top b. Each thread is traced as its own layer at its own row angle (180/N
apart). With `--follow-direction` (default) each region's rows run along
the photo's strokes (structure tensor), `--angle` where it has none.

## Measurements

* Stacking model holds only when rows **cross**: two 0.6 mm layers at 0/90
  render within dE 3.4 of it; the same at 45/45 are dE 23.3 off (parallel
  rows fall between each other). Hence one angle per thread, also in
  follow-direction mode (test `test_stacked_layers_render_as_the_model_only_when_crossing`).
* Follow-direction is honoured by the engine: stripes at 30 deg give rows at
  30 deg, fixed mode 45 (test `test_rows_follow_the_photo_only_when_asked`).

| design | regions | stitches | trims | dE render/prediction | dE prediction/source |
|---|---|---|---|---|---|
| astronaut, paint 6 threads | 244 | 18800 | 71 | 6.5 | 5.3 |
| astronaut, paint 6, fixed angle | 244 | 18695 | 71 | 6.7 | 5.3 |
| chelsea, paint 4 threads | 149 | 13266 | 44 | 3.6 | 4.1 |
| chelsea, `photo stitch` 4 threads (no layering, for comparison) | 91 | 11462 | | 4.8 | 4.7 |

Same four-thread budget: layering brought the cat from dE 4.7 to 4.1 against
the source (the six-thread single-layer run reaches 4.0), and the engine
sews it closer to the model (3.6). On the astronaut layering bought nothing
over eight threads (5.3 vs 5.4): its missing colour is skin, which no mix of
the picked threads makes.

## Lessons for a future auto-digitizer

1. **Stacking needs crossing rows** (above). Thread painting traditionally
   lays layers in one direction; with fills you cannot, or the blend is
   unpredictable.
2. **Charge for stacking.** Unpenalised, every mottled background became a
   patchwork of three-thread sparse stacks, each ringed by its own edge
   travel. A stacked pair must beat one thread by dE 4 (`LAYER_PENALTY_DE`):
   astronaut 371 -> 215 regions, render/prediction 7.5 -> 6.1.
3. **Merge on the joint map, then per thread.** A thread's level map is cut
   wherever its partner changes; merging the joint (candidate) map first
   keeps every per-thread region a union of sewable ones.
4. Open: real sew-out on Ruky's machine (stacked sparse layers on stretchy
   fabric may need a light underlay after all); skin tones need `--threads`.
