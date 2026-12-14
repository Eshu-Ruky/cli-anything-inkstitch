# P9-2m: engraving-style photo stitch

`photo engrave` (trace/engrave.py). Sheets here: source | predicted thread
on fabric | engine render | engine render from arm's length (linear-light
blur, one row pitch). `_pull0` = `--pull-comp-mm 0`, which holds the render
to the tone model; the others are the default 0.15 mm (what is sewn; the
render shows the needle's swing, so it reads darker).

| case | rows | stitches | render vs prediction (pull 0 / 0.15) | DST trims |
|---|---|---|---|---|
| camera, 80 mm, rows 0° | 50 | 17.2k | 0.4 / 7.6 | 0 |
| astronaut, 70 mm, 30° | 59 | 14.6k | 0.7 / 8.0 | 0 |
| astronaut, white on navy, -30° | 59 | 10.3k | 0.5 / 2.2 | 0 |
| chelsea, 80 mm, 1.0 mm pitch, 15° | 72 | 17.6k | 0.8 / 5.1 | 0 |

Exact numbers: summary.json. Re-run: `run_evidence.py` (photos are
scikit-image sample data, not committed; its docstring says how to get them).

## Calibration (calibrate.py)

Flat patches on the engine's plan, coverage measured as exact geometry
(each stitch a 0.37 mm line, round joins) against the model: within 0.001
at 1.0, 1.6 and 2.4 mm pitch. Two measurement bugs found on the way:

* the engine's plan layer draws white thread #D8D8D8 (`visible_on_white`):
  white on navy read 11.4 Delta-E off; 0.5 after mapping blocks back to
  the design's threads (`plan_blocks(threads=)`, all `photo --check`);
* `render_plan` and `coverage_grid` drew each needle point as a disc one
  pixel wider than the line (PIL ellipse bounds are inclusive): satins read
  0.02-0.04 heavy. Fixed; the P8-8 tatami table re-measured unchanged to
  0.001.

The first closed-form model, `t * hypot(a, m) / (a * p)` for the open
zigzag and `(s + t) / p` for the satin, overstated a 1 mm pitch by up to
0.07 (strokes overlap at the turns) and a satin at swing `p - t` hides only
0.9; the model now inverts the geometry itself.
