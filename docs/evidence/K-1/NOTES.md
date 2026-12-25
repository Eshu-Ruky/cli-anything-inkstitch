# K-1 — rulebook and unused engine settings, checked on stitch plans

Asked for by Ruky on 2026-12-24 ("Keep learning about ink/scape to better use it
and get better results"), with their Digitizing rulebook as input. Every param in
`schema/engine_params.json` was matched against our skills and code; the ones we
never mentioned, and the rulebook entries a stitch plan can settle, were run.

- Results: `skills/embroidery-digitization/references/rulebook-engine-check.md`.
- Proof kept as tests: `tests/test_fill_underlay_and_layers.py`.
- Picture: `underlay_and_layers.png` (`draw.py`).
- `reference_designs.py`: the five reference designs under `cap` and `knit`,
  inset off and on. Same trims, jumps and longest thread on all ten; 1 to 66
  fewer stitches.

Controls: a 20 mm square reads 20.0 mm; rows at 0.8 mm leave 48 % bare with
0.4 mm thread (50 % by geometry).

A wrong measurement caught on the way: the exported file is centred on the
design's extents, so underlay that sticks out moves the whole plan and made a
0.7 mm inset look as bad as 0.2. Pin the origin with a frame in another colour.

One case where an inset hurts: a 0.6 mm neck with a 0.4 mm inset cuts the
underlay in two and the engine carries a 16 mm thread across. `set-fabric`
narrows or drops the inset there (`fabric.underlay_inset_for`).
