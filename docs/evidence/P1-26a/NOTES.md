# P1-26a: pinch clusters and the pinch clamp

Ruky (2026-12-13): fix the inner-counter pinch crossing clusters on wrap-around satin columns
(C059 Bold 15 mm "6" col0 83 crossings, "9" col1 57), and keep `pinch_clusters` next to raw
crossings in the census so P1-26a can gate on real knots instead of benign seam touches.

## What the crossings were

`images/rails69.png` (planner rails, rungs and satin_sim zigzag). Both letters are one column that
wraps round and comes back past its own end. Where it passes, the rail on the counter side follows
the outline into the counter's corner: in the "6", the stem's inner rail goes from x = -1.37 to
**-0.25** to -1.78 mm across rungs 19-21, a 1.2-1.6 mm spike into the bowl's start; in the "9",
the stem's left rail at rung 10 spikes 0.75-1.15 mm into the bowl's end. The rung there reaches
across the column's own earlier (6) or later (9) stitches, so one zigzag fans over the other in a
single patch. Not rung fanning at a tight curve and not micro-chords (all crossings are between
stitches 130-150 apart, `../P9-2j/folds69.json`).

## Fix: `glyph_columns.clamp_pinch` / `clamp_letter_pinches` (in `plan_text`)

A rung end is pulled back along its rung when it lies in the column's own "other part" (quads at
least max(3 mm, 3 median widths) away along the column), its other end does not, and it reaches
more than keep_mm into that part: it stops keep_mm inside, the joint overlap any two columns meeting
get (joins.KEEP_MM 0.4). Where that still leaves a pinch (a tip already short of 0.4 mm into the
other part still sews deeper once both sides' pull compensation is added: DejaVu Serif "9" 15 mm),
half of it is tried. Kept per column only if satin_sim's crossings drop, no new pinch appears
(the gate was added after Lora "g" 8 mm went 26 -> 15 crossings but grew a 1.34 mm pinch), and bare
fabric grows by at most joins.BARE_TOL_MM2. Rails stay on the outline elsewhere; rung count, column
count and stitch count are unchanged.

## Pinch measure: `satin_sim.crossing_clusters`, `column_pinches`, census `pinch_clusters`

Crossings grouped by place (within 1 mm); per group the depth is the narrow side of the overlap of
the two crossing stitch bands (convex hulls of the crossing stitches on each side). A group deeper
than PINCH_DEPTH_MM = 0.8 is a pinch. Control (tests/test_pinch_clamp.py::TestPinchDepth): two
zigzag bands overlapping 0.3 mm measure 0.3, overlapping 1.5 mm measure 1.5.

Calibration, honestly: on all 176 within-column clusters of the census letters (`depths.json`,
clamp off) depths run 0-1.62 mm with no clean gap. 31 clusters deeper than 0.4 mm were judged by eye
blind (`crops.py`, `images/crops_blind.png`, key `crops_key.json`, calls `judged.json`): at that
thumbnail scale my calls agreed poorly (at 0.8 mm: 4 judged pinches caught, 3 not judged pinches
flagged, 10 judged pinches missed). Looking again at full size (no longer blind) at four of the
disagreements (C059 "9", DejaVu Serif "9", "6", "b"), all four show the same spike past the other
part's edge as the C059 "6", so the thumbnail calls under-called. 0.8 mm = joint overlap 0.4 +
pull compensation 0.2 on each side, the most a butt joint should sew. Treat the threshold as
provisional: a seam touch at 0.6-0.8 mm and a mild pinch look alike.

## Results

Engine (`engine69.py`, `engine69.json`; raw plan, underlay and locks off), within-column crossings:

| letter | clamp off | clamp on | deepest cluster | stitches | bbox |
|---|---|---|---|---|---|
| C059 Bold "6" 15 mm | 83 | 46 | 1.62 -> 0.54 mm | 206 = 206 | same within 0.01 mm |
| C059 Bold "9" 15 mm | 57 | 37 | 1.16 -> 0.50 mm | 212 = 212 | same |

satin_sim predicted both counts exactly. With text-to-satin's defaults (curves, path ends,
one-pass, route) the engine gives 83 -> 44 and 55 -> 36. The 46 / 37 left are the joint overlap
(about 0.5 mm deep), the same tuck any two columns get at a butt.

All 1,612 census letters (13 fonts x 62 characters x 8 and 15 mm), `depths.py` -> `depths.json`:
18 letters changed, none worse in crossings, pinches or bare fabric (bare +0.13 mm2 at most,
C059 "Q" 8 mm), no letter changed ok/fill. Within-column crossings 2,331 -> 1,998; pinch clusters
7 -> 3. Left: Lato Black "Q" 8 and 15 mm (tail laid along the ring, clamp halves the crossings,
82 -> 51 and 199 -> 110, a 0.94-1.05 mm cluster remains) and Caladea "X" 8 mm (an arm end pivoting
over the crossing; no rung end spikes, so the clamp doesn't apply).

## Roadmap / agent log text (for the coordinating thread)

* P1-26a: pinch clamp + `pinch_clusters`. Wrap-around columns whose counter-side rail spiked into
  the corner over the column's own end are clamped to a joint overlap (C059 Bold 15 mm "6" 83 -> 46
  engine crossings, "9" 57 -> 37, pinch 1 -> 0, stitches and bbox unchanged). Census: new
  `pinch_clusters` fault (crossing groups deeper than 0.8 mm), ratcheted; 18 census letters
  improved, none worse. Gate P1-26a on `pinch_clusters`, not raw `folds`. Open: Lato Black "Q",
  Caladea "X" 8 mm.
* CI installs fonts-urw-base35 so the C059 regression tests run there.

## Lessons (auto-digitizer)

* A crossing count inside one column mixes two things: the joint overlap where a column comes back
  past its own end (benign, ~0.5 mm deep) and a rail spiking into a counter corner (a knot). Measure
  the overlap depth of each crossing group, not the count.
* A wrap-around column's counter-side rail must not follow the outline into the corner where the
  column meets itself: stop it at the other part's edge plus the joint overlap.

## Census baseline

Rebuilt with `../P9-2j/rebase.py` (each letter's worst over nine 1e-12..1e-8 outline nudges):
against the previous baseline 20 letters better, 0 worse, 0 new. With the nudges, 13 letters carry
a pinch cluster in the ratchet (`pinch_clusters` 1): Lato Black "Q" 8/15, Caladea "X"/"A" 8, and
"A"/"V"/"Y" apexes in several fonts that pinch only under some nudges (an arm end pivoting at the
apex; the clamp does not apply, no rung end spikes). Those are the next P1-26a targets.
