# Auto-digitizer lessons (embroidery-digitization §16)

Decisions an automatic pass got wrong on real designs, each fixed after a
review, written as rules a future one-click auto-digitizer should follow.
Grouped by the roadmap item that taught them. `SKILL.md` §16 says when to
read which part.

Contents: Raster logo → cap file (P5-4, items 1-25) · Resizing (P6-6) ·
Personalized cap sets (P6-8) · Fabric settings and laydowns (P7-1, P7-5) ·
Overlaps, knockouts, branching (P7-2..4) · Production hand-off (P7-6..8) ·
Chaining the Phase 7 tools (P7-9) · Seams in fills and wide satins (P7-9c/d) ·
Specialty techniques (Phase 8)

## Raster logo → cap file: what an auto-digitizer must decide

Learned on the P5-4 gate (`docs/evidence/P5-4/run_gate.py`, a three-colour
SUMMIT cap logo, PNG to DST) over two review rounds from Ruky. Each item is
a decision the first automatic pass got wrong; a future one-click
auto-digitizer should make it by itself. The gate script is the current
reference pipeline.

**Tracing**
1. Trace smooth, not faithful. Pixel staircases on ~45° edges became 1–2 px
   notches, and the 45° cap underlay hammered on them (0.18 mm stitches,
   lint `stitch_short`). Blur each colour region and take the 0.5 iso-line
   (marching squares), then refit to curves no tighter than 0.75 source px.
2. Wind holes opposite to their shell, or nonzero-rule renderers fill them.
3. Merge specks below the engine's Small Fill area (1.4 mm²) or under
   0.5 mm wide into their surroundings before tracing, but not a small piece
   right beside a bigger one of its color: at 6 mm an "i"'s dot is 0.6 mm² and
   the eye of a bold "e" is under 1.4 mm² (SL-1, lesson 52).
4. Import width applies to the whole canvas, margins included. Crop to the
   art, then size it to the frame (structured cap: 114.3 × 53.3 mm; the
   85 mm import came out 80 × 49 mm).

**Stitch type per shape**
5. Lettering and thin bars → satin, not tatami (`tools shapes-to-satin
   --fabric cap`). Tatami lettering reads as auto-digitized.
6. A shape with a column over 7 mm whose width at least doubles along it
   (a disc, a wedge) stays a fill (`--wide-as-fill`, on by default). Without
   it the sun became one 17 mm satin column.
7. A bar that stays even and under 7 mm is a satin; over 7 mm split it
   (`params auto-split`).
8. Keep corners sharp when tracing. The blur that removes the staircase
   rounds every corner, and the satin planner cuts letters at their
   corners: rounded Ms got diagonals fanning into their stems, bulky joins,
   and one M fell back to tatami while the other was satin. The import puts
   corners back (`sharpen_corners`). Still check that repeated letters got
   the same stitch type.

**Layering and order**
9. A raster can't say which shape is in front. Ask or infer it, then sew
   the shapes behind first (`import-image --sew-first`). Largest-first put
   the sun on top of the mountain, and its row ends beaded over the slope.
10. Each colour runs 0.3 mm under the colour sewn after it (import
   `--overlap-mm`), so pull can't open a gap at the seam.
11. Sequence for caps: bottom-centre out (`tools sequence --cap`), then
   `tools optimize-trims`.

**Fill settings**
12. Give adjacent colours different fill angles, at least 45° apart, so
   light catches them differently. Avoid ±45° (the cap preset's underlay
   angles) and 90° (parallel to the cap's centre seam). The gate uses
   mountain 15°, sun -60°, snow caps 60°.
13. Keep the engine's 0.25 mm row spacing. A needle-path sim draws every
   stitch as a 1 px line and makes any fill look open, so judge coverage
   on the engine's realistic render (`preview generate --render-mode
   realistic-300`; the image sits beside the page, see run_gate.py
   `save_plan_png`).

**Layout of the source art** (when the art is yours to adjust)
14. Satin sews bolder than the vector, so open up the letter spacing.
   Narrow cap satins get 0.4 mm pull compensation per side.
15. Align the bars and rules to the edges of the art above them, and
   centre the text under it.

**Proof**
16. Gate on lint with 0 warnings, `artifact gate --engine`, the export's
   engine check, and a look at the whole realistic render beside the
   source. Then do a test sew-out on the real cap.

**Reusing a finished look** (P6-4, `params save-style` / `apply-style`)
17. Save a style only from a design that passed the proof above, and
   carry over only what every shape of a stitch type shares (underlay,
   pull compensation, spacing). Fill angles are per shape (item 12), so a
   style that copied one angle onto every fill would undo that rule;
   `save-style` leaves out any param that differs between elements and
   lists it under `varies`.
18. Choose stitch types first (items 5–8), then apply the style. A style
   never changes an element's type, so a shape left as tatami keeps tatami
   and gets only the fill params.

**Colorways** (P6-5, `docs/evidence/P6-5`: the same logo in three schemes)
19. Give every colour role its own colour in the master design, even when
   two roles share a thread in the first colorway. Colorways map by slot
   (distinct colour in sewing order); two roles that share a hex are one
   slot and can never be split by a later colorway.
20. A colorway that puts one thread on two touching slots erases the edge
   between them (tone on tone: the sun ran into the mountain). It also
   saves colour changes (3 → 1 there). Check `merged_slots` and keep it
   only where the shapes don't touch, or on purpose.
21. Choose the colorway against the garment: navy mountains vanish on a
   navy cap, so that colorway turns them white. The art's lightest and
   darkest slots are the ones to swap.
22. DST carries no colours and the engine writes PES v1 (Brother's nearest
   PEC colour only). The threadlist is the only file that names the
   threads, so ship it with every colorway.

**Lettering from your own letter files** (P6-7, `font import --align`)
23. Letter files carry no shared baseline: place each letter by its shape,
   not its box. Flat feet on the baseline, flat tops on the cap / x line,
   round letters centred on their band, descenders (g p q y) hung from the
   x-height, j level with i's dot. Measure the band heights from the font's
   own flat letters (H E ... for caps, x z n ... for x-height); never assume a
   proportion. A box-bottom import put g/p/q/y 4-5 mm high and every
   ascender 0.7-1.4 mm low on 16 mm letters.
24. Space by an even gap between letter boxes, then kern back part of the
   room facing diagonals leave (A|V, T|o). The shipped Ink/Stitch fonts put
   a median 0.097 × cap height between two H's, a 0.42 × cap word space,
   and kern back 46 % of the room (docs/evidence/P6-7/summary.json). Their
   spread is wide (gap 0.05-0.14), so it is a house style, not a law.
25. Numerals that hang below the line (Venezia's 3, 6, 9) can't be told
   from lining figures in separate files: check them and fix with
   `font set-baseline`.

## Resizing a digitized design (P6-6, `document resize`)

What an auto-digitizer must redo when a design changes size, learned on the
reference designs at 0.5x and 2x (`docs/evidence/P6-6/`):

1. **Scale the elements, never the stitches.** Density is in mm, so the
   engine re-lays 0.25 mm rows over the new shape; scaling a stitch file
   halves or doubles the row spacing (measured in tests/test_resize.py).
2. **Every decision made from a width is stale.** At half size the cap
   logo's letters drop from edge walk to centre walk and open to 0.45 mm;
   at double size the round patch border needs a split and its zigzag
   underlay a limit too; at 0.5x some small-lettering strokes are under
   0.5 mm and should be running stitch (`type_advice`).
3. **Judge spacing by the stitch the column sews, not its width.** A split
   column sews equal parts: 10 mm split at 7 is two 5 mm stitches, a
   standard-band column. Closing it to the wide band (0.36 mm) put a
   density error on the 2x border's seam (P6-6a).
4. **Keep what a person chose.** Only values that match the rule at the
   old size are recalculated; never add underlay or compensation that the
   design didn't have.
5. **Things that scale with the art too:** stroke width (a zigzag
   stroke's width), command marker positions (not their icons), ripple
   line counts (a count, so density changes unless it is scaled), and the
   hoop fit.
6. **Small text is the first thing to break on a shrink.** At 0.5x the
   cap logo's lettering is 4.7 mm tall, under the 5 mm satin minimum
   (SKILL.md §12), and Ruky picked that size out as the least readable.
   Check lettering height after every shrink (`document resize` warns).

## Personalized cap sets (P6-8, `font batch --template`)

Learned making five named SUMMIT caps (`docs/evidence/P6-8/`):

1. **Budget the height before choosing sizes.** A structured front takes
   53.3 mm: the logo got 35, the gap 3, the name's capitals 12 and a J's
   descender 3 more. Shrink the logo only while its own lettering stays
   over 6.35 mm (SUMMIT's letters: about 6.8 mm at 35 mm tall).
2. **Sew the name first.** On a cap the bottom of the design sews first,
   and a name in the logo's text colour then joins that colour's first
   block. Sewn last, it cost one more colour change.
3. **Narrow name columns get center walk only.** The shipped fonts carry
   underlay for flat goods. At 12 mm capitals, up to 42 columns per name
   were under 2 mm (more at the font's minimum scale), and
   `cap-small-text-satin` fixes them (the lint warning lists the ids).
4. **Keep one font across a set.** When a name misses the box by a few mm
   and the cap has room, sew it at the font's minimum scale. A suggested
   font that fits the box can still fail the cap checks. Lint both before
   picking: the script font's hairlines sewed 0.01-0.32 mm at 36 %.
5. **Size a set by capital height.** A height box that counts the J made
   "Jo Ann" 51 % while its set-mates were 64 %. `--height-by cap` gives
   every name the same capitals, and you budget the descender (step 1).
6. **Recolor after lettering.** Fonts are black. `brand apply` snaps the
   name to the nearest brand thread (navy here, delta E 19.7). Check the
   snap, because black onto a light brand palette would land somewhere odd.

## Fabric settings and laydowns (P7-1, P7-5: `document set-fabric`, `tools laydown`)

Learned applying every fabric to the reference designs (`docs/evidence/P7-1/`,
`docs/evidence/P7-5/`):

1. **Pick the fabric once, apply it everywhere, keep it with the design.**
   Satins take the fabric ladder at their own width, fills the fabric's row
   spacing, underlay and comp. A resize, and every later satin conversion,
   should read the same choice (`document resize --fabric auto`,
   `shapes-to-satin` default), or the next tool quietly undoes it.
2. **A fabric switch must be reversible.** Replace only what the previous
   fabric gave or nobody set; a hand-set value survives a switch.
3. **A split satin cut in equal parts has a seam.** Every zigzag puts a
   penetration from each piece on the same line. Don't close its spacing to
   the wide band because each piece is 7 mm: on a 14 mm column split at 7,
   0.36 mm gave 36/mm² on the seam and 0.4 mm gave 28 (P7-1a). Staggered
   splits have no seam.
4. **Stretch presets add a layer.** A cross-hatch underlay is one more pass
   everywhere a border crosses a fill edge: single 0.5 mm cells went from
   28-32 to 36-40/mm² on three designs. Check density after a fabric change
   (P7-1b is open: is the limit different on stretch fabric?).
5. **A laydown follows the design, not a closed blob.** Grow the art by
   1-1.5 mm; that already joins letters closer than 2-3 mm. Closing wider
   gaps (3 mm) joined two text lines with an irregular patch and left the
   sides bare. Sew it first, in the first thread, about 300-1200 stitches
   (towel guides quote 800-1500), crossed rows on towel and fleece.

## Overlaps, knockouts, branching (P7-2, P7-3, P7-4)

1. **Flat art arrives with colours edge to edge.** Grow the colour sewn
   first under the one sewn after it by max(fabric joint overlap, 2 × pull
   comp), never outside the later shape (`tools auto-overlap`).
2. **Knock out only what pays.** Cut fill hidden under later dense fill or
   satin back to its margin band, but keep a cut only where the engine then
   sews fewer stitches: edge cuts pay, holes inside a fill mostly don't (an
   8 mm hole added 24 stitches, a 20 mm one saved 233). `tools auto-knockout`.
3. **Run overlap and knockout last**, once stitch types, params and order are
   final: they read pull comp, spacing and document order.
4. **Branching needs something sewn later on top.** Travel hidden under a
   later centre or disc replaced 5-8 trims on layered art; on lettering and
   badges nothing sews over the gaps, and every trim stays (correct).
5. **Order decides whether branching is possible**: a cover sewn first hides
   nothing, so put large covers last. Let fills and satins pick their own
   entry and exit (they end nearest the next stitch); the travel decides both.
6. **Never mark generated travel `autorun-underpath`**: `tools auto-run`
   deletes those, leaving an untrimmed jump. Different-colour covers can show
   a dark travel through a light fill: `--same-color-only` for light covers.

## Production hand-off (P7-6, P7-7, P7-8)

1. **Print the machine file's stitch count, not the plan's** (4874 vs 4885
   on cap_logo); the operator's machine shows the file's. Trims per thread
   aren't reliable from a machine file: report the total.
2. **An unmatched thread is not "None".** The engine's Thread List prints
   `None #None - None`; treat it as empty.
3. **Show a cap customer the curve.** Place the design on the cap by arc
   length; past ~60 mm it visibly compresses at the sides, above ~36 mm it
   rounds away. Render twice (black and white) for alpha: the engine has no
   transparent background.
4. **Split a big design only where it must be split.** Keep whole every
   object that fits one hooping, seam between letters, overlap cut pieces
   1 mm across the seam (rehooping is never exact), origin at each hoop
   centre (the engine's default origin differs per hooping and the pieces
   miss by > 5 mm).
5. **Alignment marks need bare fabric in the overlap.** A design that fills
   its overlaps leaves none: prefer fewer, longer hoopings or a wider
   overlap before accepting marks on stitching.

## Chaining the Phase 7 tools (P7-9 gate)

Each tool passed its own evidence; these broke only when run in sequence on
the reference designs (`docs/evidence/P7-9/`):

1. **The laydown is not art.** It sews first, before the cap order and any
   branching; nothing may move it, cut it or knock it out. Mark it so every
   later tool can skip it.
2. **One laydown path per separate part, each trimmed.** Two lines of text
   give two footprints; as one path the engine sews them in one go and drags
   a 25 mm thread across the gap.
3. **Sew the laydown in the garment colour.** In the first thread its margin
   shows as a ring round every letter of another colour (black on a white
   towel). One extra colour change is the price; with no garment colour known,
   warn.
4. **No cross-hatch under small fills.** A stretch or cap preset's second
   underlay direction on a fill under 5 mm in either direction stacked cells
   to 40-44/mm²; keep one layer there (SKILL.md §12).
5. **Measure shapes, not path bounding boxes.** An arc's bbox is taken at its
   endpoint, so every disc drawn with arcs read as "small". Measure the
   transformed, filled shape.
6. **Heavy pull comp on tiny lettering closes counters** (towel's 0.5 mm on
   1 mm columns). Look at the letters after a fabric change; P7-9a waits on a
   towel sew-out to say how much terry really pulls.
7. **Join letters, don't trim between them, when the gap is short.** A trim
   costs a tie-off, a tie-in and a tail on the back; neighbouring letters of
   one colour within ~3 mm need none (Wilcom's lettering advice, and the
   engine sews anything under collapse_len as one stitch). Start the next
   letter at its point nearest the last stitch and walk under its column to
   the drawn start. The connector is still thread on the fabric: on a
   contrasting garment lower the limit to ~1 mm.
8. **A laydown follows the design, with a clean edge.** Grow the art by
   1-1.5 mm and run a line just inside the outline: open rows at 45° otherwise
   end in a visible staircase. Don't bridge the negative space (a convex hull
   round a wave or a flower): unless the thread matches the garment exactly,
   that lattice shows. Label its thread "match fabric" for the operator.
9. **Small text on pile: less comp, more air.** Pull compensation grows with
   column width (~0.15 mm at 2 mm wide); below 2 mm a pile fabric's full comp
   doubles the column and closes counters. Cap it (0.15 mm a side here), open
   the satin to 0.5 mm, and add 0.4-0.6 mm between letters (more on the
   smallest line) before the laydown is drawn.

## Seams in fills and wide satins (P7-9c, P7-9d)

1. **A hoop seam through a tatami fill must not be a line.** Stagger the cut
   about 3 mm wide in 2 mm bands with irregular offsets, joined along the
   rows, so each row meets the seam once and the row ends spread out. Where
   the rows run along the seam, stagger in long (10 mm) bands with steps
   straight across: short bands cut the rows into tabs the engine travels to.
2. **Overlap fill pieces 2 mm across a hoop seam, satins and runs 1 mm.**
   Rows pull in at their ends; a 1.5 mm rehooping miss opened a gap on every
   row at 1 mm and none at 2 mm.
3. **Measure travel before moving it.** The engine already sews tatami travel
   under the rows; a stitch-plan render draws it at full weight. Count jumps
   and trims separately from travel.
4. **Split a wide satin into equal parts with ~40 % jitter**, not staggered or
   random-phase splits: equal and simple splits make a straight seam, and
   splits placed from a rail put micro-stitches on the edge that chew the
   border. Check both the nearest cut and the shortest edge piece. Any satin
   over 7 mm needs this, unless its width doubles along it (then a guided fill
   along its centre line).
5. **Check a render "line" at two resolutions** before believing it is in the
   stitches: png_realistic aliasing moves with dpi.

## Specialty techniques (Phase 8: puff, appliqué, gradients, texture, motifs, photo, import)

1. **Puff is a property of a column, not a stitch type.** Decide per column by
   width (3-7 mm), never puff a fill. Dense columns (0.18 mm) need the
   short-stitch distance moved with the spacing, or every other stitch insets
   on a straight edge. Puff sews last, after an explicit stop.
2. **Cap every open puff end in the column's own frame** (Ruky's review): full
   width up to the cap start, feather only past the end (0 to +0.5 mm), never
   inward; curved stems get the same rule as straight ones. Detect joins
   geometrically and leave them uncapped.
3. **Give curved columns evenly spaced rungs square to the centre line**, so
   the stitch angle turns smoothly through an arch's crown; split the angle
   hard only at a real corner. Never rebuild rungs from a flattened copy of
   the rails: polygon corners kink the stitches into wedges.
4. **Raised padding is cut across the column**, never rail by rail, where it
   runs onto an earlier column (junction density 36 → 28/mm²).
5. **An emboss float is longer than the emboss.** The penetrations nearest the
   zone stay: float = step × (⌊chord/step⌋ + 2). Measure it on the plan; over
   8.0 mm it snags or the machine auto-splits it, 3.0-7.5 mm is the useful
   range; split lines inside read as a groove, so split only what is too long.
6. **Knock out fills under later fills at export, with a 0.5-0.8 mm
   underlap,** unless the design means an overlay; leave cuts that would make a
   hole inside a fill to an engine check (holes can add travel).
7. **Appliqué:** placement and tack-down are hidden, so they share one thread;
   round joins on the shrunk rail, a rung on every corner's bisector.
8. **Gradients:** write them in user space spanning the real outline;
   objectBoundingBox gradients are silently read as a 1 px line. Decide the
   underlay (it is the first stop's colour under the whole blend).
9. **Motifs bend with the curve** (rigid copies lag a repeat of curvature); an
   open motif fill shows its travel, so keep travel on the edge. A fishbone
   halves a satin's stitch length (8-14 mm leaves); tan(angle) =
   spacing / (2 × overlap) when the return hides under the next stitch.
10. **Photo stitch carries tone by measured coverage**, levels spaced by
    lightness, sparse fills without underpath; stacked thread-painting layers
    blend as the model predicts only when their rows cross. An engraving
    (P9-2m) varies the stitch along fixed rows instead (satin, zigzag,
    running stitch) and is one line with nothing to trim; its tone range
    starts at a running stitch's share of the row, never bare fabric.
11. **Reading a machine file back: rows, not points.** A turn stitch between
    reversing rows is a fill, shared row ends a satin; the first and last rows
    of a group are often travel or ties. Use the engine's reading of where the
    design sits.

## Agent integration (Phase 9: MCP server, engine locale)

1. **An agent over MCP runs the same code as a shell.** Each tool call is the
   CLI with `--json` in a child process; judge it by the payload and the
   returned preview image, exactly as on the command line (P9-1).
2. **Pin the engine's language before reading its words.** The engine
   translates troubleshoot names; under a German locale "Small Fill" became
   "Kleines Füllobjekt" and every auto-fix was skipped without an error. Any
   English text read from the engine needs `LANGUAGE=en_US` (P9-2a).
3. **A server on stdio must close stdin for every child.** Its stdin is the
   protocol stream; an engine child that inherits it can eat bytes or hang.
4. **Every tatami fill gets a stabilizing base and a short travel** (Ruky's
   review of the MCP demo): 90° underlay at 1.0-1.5 mm rows (the engine's
   default is 0.75 mm), 0.2-0.4 mm pull compensation along the rows (the
   engine adds ~0.1 mm a side on top), travel stitches 1.5-2.0 mm so travel
   follows curves. `document set-fabric standard` sets these. The line that
   crosses a fill's middle is the move from the underlay's end to the top's
   start, hidden under the top; shorten it with a starting point, not with
   travel settings.
5. **A setting that did not land is a failure.** Check that the params are
   in the SVG (or that the call failed) before judging a plan: an all-refused
   bulk `params set` used to exit 0, and the plan quietly used the defaults.
   Run `schema extract` before setting non-core params.
6. **Ask the engine why a trim is there before removing it** (`preview
   trims`, P9-2g): a trim whose gap is within collapse_len can go (the engine
   stitches through), a longer one becomes an untrimmed jump unless a
   stitched travel replaces it.
7. **Merging threads can make visible travel** (P9-2l): where two merged
   colours met, the colour change becomes a short travel the engine sews
   through. It shows in the plan, not in any jump count.
8. **A new document carries exactly one version stamp, the engine's**
   (P9-2n): a stale plain "3" next to the engine's own "4" made it upgrade an
   imported design on every run, 3459 → 4273 stitches, with no error.
9. **When a geometry rule can't tell good plans from bad ones, re-do the
   engine's own algorithm on the plan and measure its output** (P1-26c);
   calibrate it against the engine on letters with known answers first.
10. **Judge a fault measure blind** (P9-2j): mix the highest-scoring letters
    with ordinary ones, hide the scores, decide by eye, then read the key.
    Two of five measures that looked right failed that test.
11. **Stitched-through travel is invisible in jump/trim counts** (P9-2e).
    Render twice, the second time with trim_after on every element and ties
    off: each element's stitches are then alone between needle-up moves, and
    every boundary that is two consecutive needle drops in the real plan is
    travel laid on the fabric.
12. **To judge whether later stitching hides a thread, grow the covering
    shape by half a thread width** (P9-2e): a satin's first zigzag lands on
    its end line, so a connector along that line is covered. A 0.5 mm inset
    called it exposed on cap_logo.
13. **Measure a thread piece between trims by its span** (P9-2d), not its
    thread length: lock stitches go out and back and add 2-3 mm to a 1 mm dot.
14. **Guided fills need `stitch_position_method=flexible_stagger`** (P7-9f):
    the engine's default, "flexible", stretches each row's stitches to fit
    and lines the penetrations up. Judge stagger by the nearest-penetration
    distance, checked on tatami controls first (4 mm × 0.25 mm: staggers 4
    gives 1.0 mm, staggers 1 gives 0.25 mm).
15. **Two satin halves meeting end to end, the second sewn back towards the
    first, are one column** (P8-10a): the engine split it because its
    neighbour left it in the middle. Rails go through full-width needle
    points only; the engine adds the inner-curve short-stitch insets itself.
    *Superseded by 28:* the import no longer joins them (P8-10d), because
    nothing in the file tells real halves from two columns.
16. **Map a re-sew's excess thread before blaming one cause** (P8-10a): mark
    the re-sew stitches with no file needle drop near them and look where
    they are. ALEXANDER's excess was underlay, not the halves first named.
17. **Rebuild a design you can regenerate before guessing** (P8-10b): from
    a shipped font or our own batch output, rebuild it and label the file's
    stitches by element (one colour per element gives one colour block per
    element in the engine's output).
18. **A run inside a column is its underlay only if it has the engine's
    shape** (P8-10b): contour is one rail then the other at a steady inset,
    center walk is the centre line end to end. Hand runs and junction
    zigzags are the digitizer's own elements; keep them where they were.
    Measure the contour inset from the rails you write: with needle-point
    rails it includes the source's pull compensation (Barstitch 0.4 + 0.3 →
    0.7).
19. **A column sewn end to end must say so** (`start/end_at_nearest_point`
    False), or the engine cuts it near its neighbours and stitches a travel
    run inside it (P8-10b).
20. **Measure distance to the file both ways** (P8-10b): a measure that
    counts only added thread rewards leaving things out.
21. **Every stitch between two engine stitch groups is a connector the
    engine will make again** (`connect_and_add`, P8-10c). Reading a file
    back, take it out of the object it touches: left in, it becomes geometry
    (a rail starting at the underlay's inset) and flips which rail the
    engine starts from.
22. **A sample filtered to "clean" rows can hide where a rule fails**
    (P8-10c): the turn-back split never fired inside a clean column because
    the filter dropped column starts, where it fired 295 times.
23. **Judge a step by the rows around it, not the object's median** (P8-10c):
    zigzag underlay and the top it runs into share one zigzag at very
    different spacings.
24. **A 0.35 mm needle-drop match is phase-sensitive for running stitch**
    (P8-10c): the right underlay side order can score worse than the wrong
    one. Read it with the thread ratio and holes, and look at the stitches.
25. **Measure a crossing group's depth, not the crossing count** (P1-26a):
    inside one column the count mixes a benign joint overlap (~0.5 mm, where
    a column comes back past its own end) with a rail spiking into a counter
    corner (a knot). A wrap-around column's counter-side rail should stop at
    the other part's edge plus the joint overlap.
26. **One plan per letter is not reproducible across machines** (P9-2j CI):
    the planner decides on float ties, so a ratchet must hold each letter's
    worst value over tiny outline nudges, not one run's value.
27. **Look for a stitch the engine never makes** (P8-10d), not a shape that
    is merely unusual: no engine satin has a separate turn stitch between
    rows, so one is a column boundary every time. Column starts turn back
    too, which is why the P8-10c turn-back split failed.
28. **Check an old rule against labels when labels arrive; when nothing in
    the file tells two cases apart, let the owner choose** (P8-10d): the
    satin halves join passed its one-file test and was wrong 43 of 45 times
    on the labelled corpus. Ties, shared cut points and the run between all
    failed to separate them; Ruky turned the join off on the 43:2 count.
29. **Check the measure before believing a regression** (P8-10e): a 1.4 m
    loss from dropping one stitch was the measure moving its origin 0.1 mm.
    A measure that aligns by an extreme point (a bounding-box corner) moves
    with any change at the extreme; align by the best small shift instead.
30. **A rule can fail to fire because the defect hides its input** (P8-10e):
    the connector drop needed a fitted underlay, and the connector itself
    broke the fit. Retry the fit without the suspect, and keep the result
    only if the original rule then removes the suspect.
31. **The engine's split counts are a fingerprint** (P8-10e): a satin row is
    cut only by length and the way back reuses the count, so a row cut into
    more pieces than a longer one-stitch row beside it came from elsewhere.
32. **Number geometry by position before deciding on it** (P1-27a): the
    planner walked its medial axis in Qhull's vertex order, which a 1e-12
    nudge reshuffles, and junctions resolved in that order cut letters
    differently. Number on a grid well above float noise; give every
    "pick the nearest/worst" over equal-by-construction values (a corner,
    a straight edge) a geometric tie-break. With that, lesson 26's
    per-machine noise went away (467 letters → 0).
33. **A column end that comes back to its own start ends along the start's
    edge** (P1-26d): Lato Black "Q"'s last rung was cut 9 degrees off the
    start's edge and the bands crossed 1 mm deep. Re-cut it on that edge,
    plus the joint overlap.
34. **Rank fixes by bare fabric before crossings** (P1-26d): a gap crosses
    nothing, so "fewest crossings" picks the try that opens the widest wedge.
35. **Check the reference shape a gate measures against** (P1-26d): a glyph
    outline built as "first ring outer, the rest holes" had zero area when
    the font listed the counter first, and every bare-fabric gate passed.
36. **Calibrate a defect threshold on the planner's own designed geometry**
    (P1-26e): measured as a control, the designed 0.4 mm joint read 0.58 mm
    deep and a 0.2 mm rail spike 0.79, so the round-number 0.8 mm pinch line
    let real spikes through (Lora "g" 8 mm). Set the line above the designed
    case, in the gap the judged examples leave (0.61 benign, 0.70 spike).
37. **"How many times does a rung cut the rails" is a float tie at a node**
    (P1-26e): a synthesized rung ends on rail nodes, where two segments meet;
    shapely can return that one crossing twice. Count points closer than the
    file's own rounding as one, or a simulator drops a rung the engine keeps.
38. **A satin piece a few tenths of a millimetre long sews no differently in place** (P1-26e,
    corrected by P1-26f): P1-26e counted 15-17 stitches per foot-serif piece, but it sewed each piece
    alone, and the engine gives a section's first and last element a tie-in and tie-off. In the
    letter a 0.65 mm Lora "m" piece sews 9 drops at the stems' density. Pieces under 0.5 mm are still
    left out where the bare fabric they leave is negligible; the knot was in the measurement.
39. **Count an element's stitches in place, or with its ties off** (P1-26f): an element sewn alone
    is its own section and gets locks it never sews in the design. Check any per-element count
    against a part whose answer you know (a long stem: 2 drops per zigzag spacing).
40. **A letter's locks land where the router starts and ends** (P1-26f): auto_satin starts at the
    far-left node and ends at the far-right one, in a serif letter a serif, so the tie-in and tie-off
    add about three drops there. Pinning the ends elsewhere moved the pile to the next junction as
    often as it helped; leave it unless a sew-out shows it.
41. **A curve's handles are not its extent** (P1-26f): bounding bezier rails by their control points
    read text-to-satin's letters up to 15 % larger than the same rails as polylines, and a scale
    check comparing the two refused correct output. Flatten before measuring.
42. **The engine's router can cut a satin wrongly, silently** (P1-26g): auto_satin drops a piece
    whose rail is under the zigzag spacing (a slanted column tip goes unsewn) and adds scaled rungs
    that the engine then reads as rails (stitches 1 mm outside the letter). Judge a routed design
    against its source columns: every rail covered, every piece read with its own rails; repair the
    pieces, keep the route.
43. **Write rungs the engine can't mistake** (P1-26g): it picks rails by shapely crossings on its own
    flattening of the curve. A rung that only touches a curved rail can miss it there, and rungs that
    cross each other count as rails; either way a short wide piece sews a rung as its edge. Give rung
    ends margin past the rail and keep rungs apart.
44. **A tolerance check shows the worst cases, not the fault** (P1-26g): the 5 % drift check refused
    5 letters; sweeping for the fault itself found 21.
45. **The engine's plan render is not the thread colour** (P9-2m): the stitch-plan layer draws each
    thread `visible_on_white` (lightness capped at 0.85), so white thread reads #D8D8D8. A thread-on-
    fabric render built from it put white-on-navy 11 Delta-E off the model; map each block back to the
    design's thread before rendering.
46. **A rasteriser's round joins are part of the measurement** (P9-2m): PIL ellipse bounds are
    inclusive, so a disc drawn with radius w/2 is one pixel wider than the line. On tatami (few
    turns) it changed nothing (table within 0.001); on a satin (a turn every 0.2 mm) it read 0.02-0.04
    too much coverage. Check a coverage tool against exact geometry on the stitch type at hand.
47. **Manual stitch is the engine's way to sew computed needle points** (P9-2m):
    `stroke_method="manual_stitch"` sews every node of the path; locks are off unless
    `force_lock_stitches`. Prove the attribute is read by a stitch the default would change: a running
    stitch keeps a zigzag's corners, so the difference shows only on a run longer than its 2.5 mm.
48. **Under collapse_len there is no jump to trim** (P9-2m-a): rows sewn back and forth start a pitch
    (1.6 mm) from the last one's end, under the engine's 3 mm `collapse_len`, so the engine stitched
    them together and Jump to Trim found nothing (0 trims on a "trimmed" engraving). To get a trim,
    make the move a jump: sew every row the same way.
49. **A backdrop is only a backdrop if the border agrees** (P9-2m-a): the median border colour of a
    scene (sky above, grass below) is neither, and "remove background" took half the cameraman away.
    Require most of the border (70 %) to be alike before treating it as a surround; silhouettes read
    1.0, scenery 0.57 or less.
50. **A ball terminal is a satin dot, not a fan** (P1-26h): cut as a stroke, a ball becomes one
    column whose inner rail is a point in its throat, and every stitch radiates from there (16 drops
    in 0.5 mm). Sew it the way a digitizer does: rails are the ball's own two halves, stitches
    parallel across its narrowest direction. Build the dot over the area it must cover (out to the
    outline, and any gap the stroke left), and check it is round first: a mostly-fanned spine is a
    stroke, not a ball.
51. **Judge a puff column by its body, not its narrowest point** (V-1f): the thin tip of a slanted end
    (K, S, V, X, Y) left the whole stroke flat next to raised ones. Raise the column and treat the tip
    on its own. Find the centre line where the rungs cross, as the engine does, or a D's stem loses
    its end caps; and trim between puff columns that don't touch, or the thread lies on loose foam.
52. **Limits set on big letters cut pieces off small ones** (SL-1, "Rowing" 6 mm tall): each of these
    was right at 20 mm. A 0.4 mm tip limit removed whole 0.35 mm serif feet: compare a tip with its
    own column. "Thin and over 12 mm long is a hairline" caught a "w", so its middle line sewed
    across it: check that the line covers the shape. The 1.4 mm² speck limit dropped dots, commas and
    closed the eyes of "e" and "&". A plan too thin for a fill was kept although half the letter was
    bare: cut its junctions another way first. The checks per letter passed all but the last, so look
    at the whole word, in more than one font.
53. **A sliver of transparency is a crop, not a background** (AU-11): a logo on a white page, cut out
    a pixel or two too wide, had its page sewn white, because any see-through pixel counted as the
    background. Ask how deep the clear part reaches, and what colour lies next to it.
54. **Puff pieces fail at their ends and edges** (V-1i, PR #103; simulated, not sewn): a satin piece
    wider than it is long is a near tie for the engine's automatic rail direction, which can cross
    every stitch, so write `reverse_rails` there. The engine measures spacing square to the stitch, so
    on a slanted end the holes along the edge lie further apart than the setting. Over foam, an
    overlap that flat satin hides flattens the raise: cut a covered tail back to 0.8 mm. A fill's row
    ends must land beside the border's inner holes (0.5 mm under), not mid-border, or they perforate it.
55. **A coverage check that leaves out thin parts cannot see them go missing** (SL-1a): the letter plan
    was scored on the part of the glyph at least 0.4 mm wide, and it cut off exactly what is thinner,
    so light serif letters lost feet, joins and whole arms and still passed. Pull compensation makes
    a 0.25 mm bar sew about 0.65 mm wide, so sew it. Measure bare pieces by their length on the whole
    outline, and read a line of text as sewn: "quick" had come out as "quich".
