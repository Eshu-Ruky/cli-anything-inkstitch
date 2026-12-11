# P7-2 / P7-3 notes (for the main thread to fold into ROADMAP, AGENT_LOG and skill §16)

Evidence: `python docs/evidence/P7-2/make_evidence.py` (needs the Ink/Stitch
binary). Writes `summary.json` and the PNGs here (P7-2) and in `../P7-3/`.

## AGENT_LOG entry — P7-2 automatic overlaps, P7-3 automatic knockouts

- What changed: new `embroidery/overlap.py` and two commands at the end of
  `commands/tools.py`: `tools auto-overlap` and `tools auto-knockout` (both
  `--dry-run`, `--id`, `--fabric`, `--margin-mm`; one undo step each).
  - Overlap: each fill grows under every LATER element of another colour it
    touches (gap ≤ `--touch-mm` 0.2 counts), `A ∪ (A ⊕ m ∩ B)`, never outside B.
  - Knockout: each fill is cut back to what shows under later covering
    elements plus the margin band beside it, `A ∩ (visible ⊕ m)`. Nothing in
    view → removed. Covering = row fills and satins at spacing ≤ 0.6 mm;
    meander/tartan/cross-stitch/e-stitch hide nothing. `--verify` (default)
    keeps a cut only if the engine plans fewer stitches for that element;
    the rest are reported as `not_worth_it`.
  - Margin = max(fabric `joint_overlap_mm`, 2 × pull compensation), the
    element's own pull comp or the preset's, whichever is larger: 0.4 mm
    standard/twill, 0.6 knit/fleece, 0.8 cap. `--fabric` defaults to
    `session.context.fabric` (P7-1's key), else standard.
  - Engine readers cited: stitch order `lib/elements/utils/nodes.py
    iterate_nodes`; fill shape `lib/elements/fill_stitch.py original_shape`
    (largest subpath = shell, rest = holes, so a result in pieces is written
    as several paths `<id>`, `<id>_part1`…); `pull_compensation_mm`,
    `row_spacing_mm`, `zigzag_spacing_mm` via the mined schema.
- How it was verified:
  - tests/test_overlap.py (18): known answers on squares (grow only into the
    later neighbour, never outside it; same colour and far shapes untouched;
    hairline gap closed; margin from pull comp and fabric; satin neighbour
    counts, satin itself reported; transformed group written back in its own
    space; shared outer edge band dropped; fully hidden removed; split into
    parts; open stitching hides nothing; overlap-then-knockout keeps the seam;
    CLI dry run/apply/undo; fabric from context). Engine differentials: red's
    needle reaches < 25.1 mm before and > 25.3 mm after auto-overlap; bg's
    needle points inside the covered square go from > 100 to 0 after the
    knockout; a 6 mm interior hole is rejected by the engine check, a 20 mm
    one kept with fewer stitches.
  - Landscape (sky/hill/lake drawn edge to edge on curved seams): needle
    reach past each colour's own art edge into later shapes is ≤ 0.021 mm
    before (control) and 0.40–0.41 mm after (p90 0.400 / 0.403). Whole-design
    renders: `landscape_before_after.png`, `landscape_lower_layers.png`
    (sky + hill alone with art edges drawn: hill now runs under the lake).
  - SUMMIT art (sun behind mountain, snow caps on it): sun cut 380 → 336 mm²,
    764 → 688 stitches; the mountain's two snow-cap holes were rejected by
    the engine check (1935 → 1992 stitches). Hidden sun points 117 → 3 (the
    3 sit in the mitred margin at a concave corner). Showing-colour change
    per 0.5 mm cell 0.13 % (controls: same plan 0, last block dropped 12.7 %).
  - Round patch (fill ~1 mm under its satin border): 3738 → 3609 mm², 7443 →
    7203 stitches for the fill, hidden points 916 → 0, showing colour change
    0 % (control with the border dropped: 20.6 %).
  - Full suite: see the PR.
- Lessons / gotchas for future agents:
  - A knockout hole INSIDE a fill usually costs stitches: the engine breaks
    rows and travels round the hole. An 8 × 8 mm hole in a 40 × 30 mm square
    added 24 stitches; 20 × 20 mm saved 233. Cuts from a shape's edge pay.
    So the engine decides per element, not an area threshold.
  - The engine's plan colours drift by one in a channel (#3f8f3a → #3F8F39);
    match plan blocks to art colours by nearest colour, not string equality.
  - A flat-colour needle render cannot show a pull gap (no fabric pull is
    simulated); show the lower layers alone with the art edges drawn over
    them, and measure needle reach past the art edge against an untouched
    control.

## Auto-digitizer lessons (skill §16 candidates)

1. Flat vector art arrives with colours edge to edge. Grow the colour sewn
   first under the one sewn after it by max(fabric joint overlap, 2 × pull
   comp): `tools auto-overlap`. Never grow it outside the later shape.
2. Knock out fill hidden under later dense fill or satin, keeping the same
   margin band, but only where the engine then sews fewer stitches
   (`tools auto-knockout`, verify on). Edge cuts pay; interior holes mostly
   don't.
3. Run both once stitch types, params and the sew order are final: they read
   pull compensation, spacing and document order.
