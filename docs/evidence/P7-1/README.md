# P7-1 — Auto Fabric (`document set-fabric`)

`python docs/evidence/P7-1/run_fabric.py` takes every reference design as it
is, then applies each fabric with `document set-fabric`, and has the engine
export each to DST. `summary.json` holds stitch counts, the density peak
(0.5 mm cells), lint errors and what set-fabric changed or kept. `sheets/`
draws as-is | twill | knit | fleece for each design at one scale (8 px/mm,
whole design, thread width 0.38 mm).

Stitches / density peak (/mm²):

| design | as-is | twill | knit | fleece | cap | round trip |
|---|---|---|---|---|---|---|
| cap_logo | 4874 / 28 | 4884 / 28 | 5346 / 28 | 5001 / 36 **err** | 5546 / 32 | yes |
| round_patch | 9104 / 28 | 8819 / 28 | 9515 / 28 | 8656 / 28 | 10131 / 36 **err** | yes |
| small_lettering | 1527 / 24 | 1432 / 28 | 1406 / 28 | 1428 / 24 | 1436 / 24 | yes |
| tight_curves | 1668 / 28 | 1679 / 32 | 1971 / 36 **err** | 1932 / 32 | 2027 / 24 | yes |
| wide_shape | 2627 / 32 | 2829 / 28 | 2936 / 32 | 2802 / 32 | 3059 / 28 | yes |

Round trip: the detected fabric applied, then fleece, then the detected
fabric again gives the same settings as the engine reads them (an explicit
engine default such as `zigzag_underlay="false"` counts as unset). The as-is
file itself is not the baseline: Auto Fabric also adopts what was never set
(width-rule spacing on a satin left at the engine's 0.4, pull compensation).

No lint errors on any of the 25 files. `wide_satin` (the deliberately
unsplit 14 mm demo column) keeps its missing split and is reported
(`kept_hand_set`).

## What the run found

1. **P7-1a (fixed).** The first run put a density error (36/mm²) on
   `wide_shape` under twill and even under `standard`: the 14 mm column split
   at 7 sews two equal 7.0 mm pieces, the spacing rule judged 7.0 mm as the
   wide band and closed it to 0.36 mm, and every zigzag then puts a
   penetration from each piece on the one seam line. Measured with everything
   else equal: 0.36 → 36/mm², 0.4 → 28/mm². `spacing.spacing_for(seam=True)`
   keeps a column split in equal parts on one line (`spacing.has_seam`:
   default split, no random phase) out of the wide band; staggered splits
   keep it (no seam). Used by `params auto-spacing`, `document resize` and
   set-fabric. `tests/test_fabric.py::TestSeamEngine` pins both numbers.
2. **P7-1b (open).** Three of the 20 design × fabric files still flag one
   0.5 mm cell at 36/mm² (9 penetrations). Each is a spot where 6-8 separate
   passes cross: the stretch presets' second (cross-hatch) underlay layer
   adds one more. Re-binning with 16 grid offsets: the as-is designs peak at
   28-32 (wide_shape 36), cap_logo fleece 40 (7 of 16 offsets), the other two
   36 (2 and 4 of 16). A fill-underlay inset (0.3 / 0.5 mm) did not move the
   peaks consistently. The 35/mm² limit was calibrated on one stable-fabric
   sew-out; whether stretch fabric carries more, or the presets should give
   up a layer under borders, needs a sew-out.

Looked at whole: cap_logo, round_patch, small_lettering, tight_curves and
wide_shape sheets. The knit/fleece fills show their wider rows as regular
light lines at this scale (row spacing 0.3 / 0.35 mm against 0.38 mm thread);
nothing moved or lost coverage.

Re-run in the P7-9 gate (2026-12-11): fills under 5 mm in either direction
no longer get the stretch/cap cross-hatch (skill §12; the gate found
small_lettering's 4 mm fill under towel stacking to 40-44/mm²). Only
small_lettering's knit, fleece and cap counts moved (table above); every
other cell is unchanged.
