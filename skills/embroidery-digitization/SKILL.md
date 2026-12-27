---
name: "embroidery-digitization"
description: >-
  Decision wisdom for machine embroidery digitization. Use whenever assigning stitch types or parameters to SVG elements via cli-anything-inkstitch, choosing settings for a fabric (t-shirt, fleece, towel, twill, cap), or reasoning about why an embroidery preview or sew-out looks wrong (gaps, puckering, ropy satins, thread between letters, too dense). Covers the per-element decision tree (stitch type → fill direction → spacing → underlay → compensation), fabric-specific starting points for push/pull comp and density, satin width thresholds, underlay strategies, color/needle ordering, and visual failure modes seen in stitch-plan previews. Numbers given are *starting points* — embroidery is empirical and every fabric/thread/stabilizer combination behaves differently. Always sample-stitch before committing to a final design.
---

# Embroidery Digitization Wisdom

This skill encodes the practical knowledge a digitizer applies when turning a vector design into stitch parameters. Read it when working with `cli-anything-inkstitch` and you're about to:

- Choose a stitch type for an element (`params set --stitch-type ...`)
- Set parameters like row spacing, pull compensation, underlay (`params set --row-spacing-mm ...`)
- Diagnose why a stitch-plan preview looks wrong
- Decide whether to convert satins to fills, or vice versa

**Important framing:** Embroidery is empirical. The "right" parameter for a given element depends on the fabric, thread, stabilizer, hoop tension, machine, and design intent — none of which are visible from the SVG alone. The numbers in this skill are **starting points based on industry conventions and Ink/Stitch's defaults**; expect to refine via test sew-outs. Run `document set-context` to capture material/thread/stabilizer/intent first so your decisions are grounded.

---

## 1. The per-element decision flow

When `element describe` returns an element you need to assign params to, think in this order:

```
  ┌─────────────────────────┐
  │ 1. What stitch type?    │  ← geometry + size + position decide this
  └────────────┬────────────┘
               │
  ┌────────────▼────────────┐
  │ 2. Direction / angle    │  ← visual flow + adjacent elements
  └────────────┬────────────┘
               │
  ┌────────────▼────────────┐
  │ 3. Spacing / density    │  ← thread weight + coverage intent
  └────────────┬────────────┘
               │
  ┌────────────▼────────────┐
  │ 4. Underlay strategy    │  ← fabric stretch + element size
  └────────────┬────────────┘
               │
  ┌────────────▼────────────┐
  │ 5. Push/pull comp       │  ← fabric stretch + satin width
  └────────────┬────────────┘
               │
  ┌────────────▼────────────┐
  │ 6. Trim / start / end   │  ← does travel cross open fabric? (see §8)
  └─────────────────────────┘
```

Don't skip steps. The order matters because earlier decisions constrain later ones (you can't pick a sensible underlay until you know the stitch type, can't pick comp until you know the width, etc.).

---

## 2. Choosing a stitch type

### Decision rules

| If the element is...                                              | Use                                  |
| ---                                                               | ---                                  |
| A filled shape, area > ~5 mm² (any direction longer than ~3 mm)   | `auto_fill`                          |
| A long/narrow shape — ratio width:length > 1:3, width 1–7 mm     | `satin_column` (wider: split it, see below) |
| A line/outline — single stroke, 0.3–1 mm wide                     | `running_stitch`                     |
| A fine outline meant to *look* heavier than running stitch        | `bean_stitch` (3-pass) or `zigzag_stitch` |
| Text, capitals ≥ 5 mm tall (≥ 6.35 mm on a cap)                    | `satin_column` per stroke (`tools text-to-satin`, or `font compose` with a shipped font) |
| Text, capitals 4–5 mm                                              | a font digitized for small sizes, or narrow satins with centre-walk only (§12) |
| Text, capitals under 4 mm                                          | running stitch, or scale up (lint `text_small`) |

### Width thresholds for satin columns

This is the most common digitization decision and where beginners go wrong most.

- **Under 0.5 mm**: not a satin. Sew a running or bean stitch line (the gate's `width_min` error).
- **0.5–1 mm**: a satin only if pull compensation widens it to about 1 mm; small lettering lives here (§12, `cap-digitizing` §4).
- **1–3 mm**: classic narrow satin, very forgiving. Centre-walk underlay.
- **3–7 mm**: standard satin. Default zigzag spacing (0.4 mm) usually works; contour underlay, plus zigzag from ~6 mm.
- **Over 7 mm**: long satin stitches rope (snag, pull, look loose), so split them. `tools wide-satins` is the current answer (P7-9d): equal parts whose cuts move up to 40 % every row, so there is no straight seam and no tiny stitch at the edge. (`params auto-split` writes the engine's staggered split; it works, but its cuts can put two needle holes 0.1 mm apart at the edge.) Run `params auto-spacing` after either.
- **Width at least doubles along the column** (a wedge, a disc): a fill, not a split satin; `wide-satins` turns it into a guided fill along the centre line.
- **Over 12 mm unsplit**: the gate's `width_max` error. Machines cut stitches that long.
- **Tight curves**: on the inside of a curve the rail is shorter, so stitch ends crowd there and pile up. The engine shortens every other one (`short_stitch_inset`, default 15 % at 0.25 mm), which is enough down to about a 1.5 mm inner radius on a 3 mm column; tighter than that it is not. `params auto-short-stitch` plans each satin, finds ends under 0.2 mm apart on one rail and gives only those satins a second level ("15 30", or "25 50"). On cap_logo it clears the P and S bowls (26 crowded → 0); see docs/evidence/P4-5/.

### Satin, split satin or fill: the rule `element describe` applies (P4-3)

`element describe` puts this on every satin column as `width_advice` (embroidery/wide_shapes.py):

| Column (interior widths) | Choice | Next |
|---|---|---|
| widest under 0.5 mm | running or bean stitch line | the gate's `width_min` error |
| up to 7 mm (under 1 mm: widen with pull comp) | satin | `params auto-spacing` |
| over 7 mm, even width | split satin (or fill) | `params auto-split`, then `auto-spacing` |
| over 7 mm, widest at least twice the narrowest | fill | redraw as a filled shape; no engine satin-to-fill tool |
| already split at 7 mm or less, even width | split satin | `params auto-spacing` |

Over 12 mm an unsplit satin is the gate's `width_max` error: machines cut the stitch. The "twice the narrowest" cut is our reading of the line below, not a measurement.

### Filled shape vs satin column for elongated elements

Elongated regions (logos, monograms, organic shapes) sit in a gray zone. A heuristic:

- Width consistent along the length, up to 7 mm → satin column (looks better, smoother edges, no row direction); wider and even → split satin (`tools wide-satins`)
- Width at least doubles along it → fill stitch (more forgiving, but visible row pattern), or a guided fill if it bends (§3)

---

## 3. Direction (angle / fill orientation)

Auto-fill defaults to angle 0° (horizontal rows). This is rarely the best choice.

### Heuristics

1. **Visual flow** — fill direction should follow the natural flow of the shape. A leaf fills along its vein; a feather fills along its quill; a teardrop fills perpendicular to its axis (or along it for a shimmery effect).
2. **Perpendicular to the long axis** — when no visual flow, fill perpendicular to the shape's major dimension. The rows are then short and stable rather than long and floppy. It costs stitches on a narrow shape, because every row adds a turn at each edge: on a 40 mm bar, rows across instead of along sewed 467 vs 151 stitches at 3 mm wide (43 % vs 7 % of them under 0.5 mm), 548 vs 293 at 6 mm, 1118 vs 965 at 20 mm. Under about 7 mm use a satin; if it must be a fill, run the rows along it.
3. **Alternate adjacent fills** — if two fills touch and stitch in the same direction, the seam is invisible (good for blending) or invisible (bad for edge definition). Alternate by ~30° between adjacent fills to give edge contrast.
4. **Avoid 0°/90°/45°** — these "machine angles" look artificial. Pick something like 17°, 32°, 73°.
5. **Hide jumps in the angle** — if a fill is split into pieces by a stop or trim, picking an angle that aligns the joining edge with the row direction hides the seam.

### Inkstitch param

`--angle <degrees>` on a fill_stitch element. 0 = horizontal (rows go →), 90 = vertical, etc.

### Curved shapes: guided fill (P4-6)

One angle can't follow a bending band (a banner, an arc of text background, a swoosh): its rows end up along the band at one end and across it at the other. `tools guide-fill --ids <fill>` puts a guide line down the shape's centre line and switches the fill to the engine's guided fill, so every row follows the band. On a 140° arc band the rows went from 34° median (67° at the worst 10 %) off the band's line to 5° (22°). The default `--strategy copy` (the engine's) bunches rows a little at the ends of a strong bend; `parallel_offset` is more even there (2°, 19°) but on wide_shape it piled 36 stitches/mm² into an acute corner, so check `preview density` if you pick it. Use it for "visual flow" (heuristic 1) on shapes with one main direction; a shape with several arms only gets its longest one as the guide.

---

## 4. Spacing and density

### Two density numbers — don't mix them up

"Density" is quoted two ways, and they differ by ~10×:

- **Average** = penetrations ÷ stitched area (whole element). Depends mostly on stitch *type and width*, not on whether the design is too dense.
- **Peak** = penetrations in the busiest 0.5 mm cell (`tools density-map`'s `peak_per_mm2`). Row turns and satin edges concentrate penetrations, so it is always far above the average.

Measured on the reference designs at Ink/Stitch defaults plus their underlay (P1-4, `docs/evidence/P1-4/`). These designs are not over-stitched; they are what normal looks like:

| Element (reference design) | Average /mm² | Peak /mm² (0.5 mm cell) |
| --- | --- | --- |
| Tatami fill, 0.25 mm rows, no underlay (37 mm square) | 1.6 | 24 |
| Tatami fill + underlay (cap_logo disc, round_patch, 14 mm band) | 2.0–2.6 | 24–32 |
| Small tatami fill, tight curves (six-petal) | 3.4 | 24 |
| Satin 3–4 mm, 0.4 mm spacing + underlay (borders, snake) | 1.9–2.6 | 16–28 |
| Satin 14 mm, plain (no split) | 0.6 | 12 |
| Same band, engine split satin (7 mm) | 1.35 | 32 |
| Satin lettering 4–6 mm cap height (~1 mm columns) | ~7.6 | 24 |

How to read it:
- **A satin's average rises as it narrows**: it puts the same penetrations per mm of length at any width, so a 1 mm letter stroke averages ~4× a 4 mm border. High average lettering is normal; the average alone is not a reason to open up spacing (the width rule under "Zigzag spacing" is, and it opens narrow columns only modestly).
- **No `tools density-map` hotspot on any of these designs.** Its thresholds (warn 20, error 35 per mm², warnings only for regions ≥ 1 mm²) sit above single-layer peaks; a hotspot means real stacking (e.g. satin over satin over fill).
- An old rule of thumb here ("stitch count / area 0.6–1.5, > 2.0 over-stitched") was wrong for Ink/Stitch: every fill above is at Ink/Stitch's own default spacing and measures > 2.0. Don't use it. (These designs haven't been test-sewn yet — P3-7 does; the density-map thresholds come from a sew-out that peaked at 32/mm² and stitched clean.)

### Row spacing (auto_fill)

- **Default**: `row_spacing_mm = 0.25` (Ink/Stitch's default — dense, nearly opaque coverage with 40wt thread)
- **Light/show-through coverage** (water-color effect, light fabric peek): 0.4–0.6 mm
- **Standard coverage**: 0.25–0.35 mm
- **Heavy coverage** (dark thread on dark fabric, no show-through): 0.20–0.25 mm
- **Thread weight**: these numbers are for 40wt. Heavier thread (30wt) covers at wider spacing, finer thread (60wt) needs it tighter; `document set-thread-weight` picks the weight per colour (60 for lettering under 6 mm or fine detail) and respaces satins and fills. Needles (Madeira): 75/11 for 40wt, 65/9 for 60wt; 65/9 also takes 40wt, so a mixed design needs one needle.

### Stagger pattern (auto_fill)

Stitch stagger is the offset pattern across rows that prevents needle penetrations from forming visible "slots" in the fill.

- **Default**: `staggers = 4` (penetrations land on every 4th row before repeating)
- **Increase** (5–8) for denser fabrics or to spread penetration load
- **Decrease** (2–3) almost never useful — creates visible slot patterns

### Skip last stitch (`skip_last`)

Every row normally ends with a stitch right beside the next row's first one. `--skip-last true` leaves it out: 14 % fewer stitches on a 20 mm square and almost none under 0.5 mm. The price is at the edge, where bare fabric in the outer 0.6 mm goes from 4 % to 12 % at 0.25 mm rows and from 0 to 20 % at 0.35. Use it on a fill whose edge a satin border covers, or to calm a dense small fill; leave it off on an open edge.

### Layered blends: change the angle

The engine puts rows on multiples of the spacing measured from the page origin (`lib/stitches/fill.py intersect_region_with_grating`), so layers at the same angle don't fall between each other. Three layers at 0.75 mm and one angle sewed in the same rows: 44 % bare fabric against 45 % for one layer, 98 % of needle drops in a hole already used. The usual advice "each layer at a third of the density, all at the same angle" does not work here. Give each layer its own angle (0/30/60 left 9 % bare), or use `gradient set`, which places the rows of both colours itself. The same grid is why two touching fills at one angle and spacing join without a seam.

### Zigzag spacing (satin_column)

- **Default**: `zigzag_spacing_mm = 0.4` (Ink/Stitch default; standard "satin density")
- **Heavier satin**: 0.3 mm
- **Lighter / more thread-savings**: 0.5 mm
- Below 0.3 mm: thread builds up at edges; can damage fabric or break needles
- Above 0.6 mm: visible gaps; doesn't read as satin
- **By width** (`params auto-spacing`, P4-1): narrow columns open, wide ones close. Hatch: "where it is very narrow, stitches need to be less dense because too many needle penetrations can damage the fabric"; Wilcom: open narrow columns to ~110–115 %, close wide ones to ~85–90 %. Starting points: under 1.5 mm 0.45 mm, 1.5–7 mm 0.4 mm, 7 mm and over 0.36 mm; 30 wt +0.02, 60 wt −0.04. Ink/Stitch takes one spacing per satin, so a column that runs from narrow to wide gets its median's value (split it to give each part its own). Not yet sew-tested.

---

## 5. Underlay strategy

Underlay is the foundation pass before the visible top stitching. It anchors the shape to the stabilizer and gives top stitches a base to lock against. **Never skip underlay on anything > 5 mm in any dimension.**

### For auto_fill

Fill underlay is **on by default** in Ink/Stitch (`fill_stitch.py fill_underlay`, default True); `--fill-underlay false` turns it off. Its defaults, all overridable:

- `fill_underlay_row_spacing_mm` defaults to `row_spacing × 3` (so ~0.75 mm if you're at default fill density)
- `fill_underlay_max_stitch_length_mm` defaults to the same as the fill's max stitch length
- `fill_underlay_inset_mm` defaults to **0**: the underlay turns on the outline itself and shows past the top rows (about 4 mm² on a 20 mm square, worst along edges parallel to the rows). `document set-fabric` sets 0.4 mm, the engine's own default for a satin's contour underlay, or 0.2 where 0.4 would cut the shape in two at a thin neck (the engine then carries the underlay across as one long loose thread). Setting it by hand: 0.4, and check necks under 0.8 mm.
- `fill_underlay_angle` should be at ~+90° from the top fill (perpendicular). Two underlay angles separated by space (e.g. `"45 -45"`) gives a cross-hatch — best for stretchy fabrics.

When to use:
- Always for fills > 5 mm in any direction
- Cross-hatch for stretchy fabric or for anything the design will be washed often
- Single-direction (perpendicular to top) is enough for stable substrates

### For satin_column

Three options, often combined:

| Underlay              | Use when                                                    | Inkstitch param                |
| ---                   | ---                                                         | ---                            |
| **Center-walk**       | Thin satin (1–3 mm), or as base for elaborate underlay      | `center_walk_underlay = True`  |
| **Contour**           | Small/medium satin (2–8 mm); anchors rails to stabilizer    | `contour_underlay = True`      |
| **Zigzag**            | Wide satin (> 6 mm); fills in for top-stitch coverage       | `zigzag_underlay = True`       |
| **German underlay**   | Wide satin OR stretchy fabric — combine zigzag + contour    | both `zigzag_underlay = True` and `contour_underlay = True` |

Default underlay stitch length: `3 mm` (longer than the top stitches — underlay is structural, not visible).

---

## 6. Push/pull compensation

When stitches enter and exit the fabric, they pull it together along the stitch line and push it outward perpendicular. Designs come out narrower (in satin) and shorter (in fill) than the SVG describes. Compensation expands the source path to counteract this.

### Starting points by fabric (set as `--pull-compensation-mm` on satins and tatami fills)

| Fabric                                | Starting pull comp (mm) | Notes                                   |
| ---                                   | ---                     | ---                                     |
| Stable woven (canvas, denim, twill)   | 0.1–0.2                 | Minimal stretch; lower numbers          |
| Light woven (poplin, cotton sheeting) | 0.15–0.25               |                                         |
| Knit (T-shirt cotton)                 | 0.3–0.4                 | Moderate stretch                        |
| Performance knit (poly blends)        | 0.35–0.45               | Stretchy + slick; higher                |
| Fleece                                | 0.4–0.6                 | Bulky and stretchy; thread sinks        |
| Towel / pile fabric                   | 0.5+, plus a topping    | Extreme; needs water-soluble topping    |
| Leather / vinyl                       | 0                       | No stretch; needles perforate, holes ⇒ tearing if comp added |

### Width-aware satin comp

Even on stable fabric, wider satins need *more* comp because they have more pulling stitches:

- Satin 1–2 mm wide: minimum comp (0.05–0.1 mm)
- Satin 2–5 mm wide: standard (per fabric table above)
- Satin 5–10 mm wide: add 0.1–0.2 mm extra

### Satin ends: push compensation

A satin grows at its open ends while it narrows. Campbell measured 0.13–0.2 mm longer per end on stable fabric, and Belova shortens letters over 15 mm tall by one or two stitches at each open end. The engine has a setting for it: `--push-compensation-mm "start end"` (or one number for both) cuts the column and its underlay back at each end; `0.2 0.6` turned a 20 mm column into 19.2 mm. A negative value extends the end. Start at 0.15 on free ends only. Leave 0 where the end runs under or into another column (letter junctions, corners), or a gap opens. On a column too short to cut (what's left would be under ~0.13 mm) the engine ignores it without a word.

### Gaps inside a fill

A fill split by a hole or a concave edge is sewn in sections, and fabric movement can open a line where they meet. `--gap-fill-rows 2` (or 4) sews extra rows over those joins only: a ring went from 481 to 499 stitches, a plain disc didn't change. Try it before raising the density.

### Fill stitch and comp

A fill is pulled in **along its rows** (the shape comes out shorter in the stitch direction) and pushed out **across them**, by ~0.1–0.3 mm depending on density and fabric. Ink/Stitch 3.x has two separate tools for this — pick by direction:

| Param (fill) | What it moves (measured on a 30 mm square, Ink/Stitch 3.3) | Use it for |
| --- | --- | --- |
| `pull_compensation_mm` | Lengthens **each row at both ends**, along the stitch angle only. Rows at angle 0 → wider, angle 90 → taller; the other direction doesn't grow. `"a b"` sets each end separately. | The pull-in along the rows — same idea as satin pull comp |
| `pull_compensation_percent` | Same, as a % of each row's length (long rows get more). Adds to `_mm`. | Large fills where pull grows with row length |
| `expand_mm` | Grows (or, negative, shrinks) the **whole outline on every side** before stitching. | Closing gaps where shapes meet (positive); pulling a fill in from an outline or against push-out (negative) |

Engine facts to know (`lib/elements/fill_stitch.py`, `lib/stitches/tatami_fill.py`):
- **Tatami fill only** (the default `auto_fill` / `tatami_fill`). Contour, guided, meander and other fills ignore it, and `params set` refuses it on them.
- **Negative values are clamped to 0** — negative pull comp does nothing. Shrinking is `expand_mm`'s job.
- Any non-zero value also rebuilds the shape from its rows, which pushes each row end out by about half a row spacing extra (~0.13 mm at 0.25 mm spacing). So `0.2` ends up as ~0.33 mm per end. Allow for it when picking numbers.

Starting point (tune on a sew-out, it is not a rule): use the fabric table above at its **low end** for tatami fills, e.g. 0.1–0.15 mm on twill/cap fronts, since the rebuild already adds ~0.13 mm. Check the sew-out: if fill rows stop short of an outline or neighbour along the stitch direction, raise it; if they overrun across the rows, use a small negative `expand_mm` instead.

---

## 7. Color and needle ordering

DST and most modern embroidery formats split the design into "color blocks" — each color stops the machine, the operator changes thread, then resumes. Bad ordering wastes time and creates visible thread cuts.

### Rules

1. **Minimize color changes** — group all elements of the same color contiguously in stitch order. Even if visual layering says otherwise, machine efficiency wins for production work.
2. **Underlay first** — if a design has an "underlay color" (skeletal foundation traced under the visible color blocks), stitch it first.
3. **Light to dark when adjacent** — when light and dark colors butt up against each other, stitch the dark one second so its outline covers any light-thread bleed.
4. **Background fills before foreground details** — a face has skin (background) then hair, eyes, mouth (foreground). Always fill skin first; small details on top.
5. **Avoid stitching over satin borders** — once a satin border is down, fills should not cross it. Order fills *before* their border satins.
6. **Trim between elements that have open fabric between them** — see §8 for the full decision rubric. The short version: if the travel stitch from the exit of one element to the entry of the next crosses uncovered fabric, set `trim_after=True` on the departing element (or `commands attach --command trim`).

### Inkstitch ordering

Element stitch order follows the SVG's z-order (top to bottom in the document). Use `element list --refresh` to see current order; reorder with `tools sequence` (`--cap`, `--branch`) or by editing the SVG. `--stop-after true` on an element makes the machine stop after it (a pause, e.g. for puff foam or appliqué fabric); there is no stop-before.

---

## 8. Trim and jump stitch decisions

This is step 6 of the per-element flow and must be evaluated **for every element** before export, not as an afterthought.

### Primary rule: does the travel path cross open fabric?

Between any two consecutive elements, Inkstitch routes a travel stitch from the exit of the first to the entry of the second. If `underpath=True` (default), that travel runs under the fill. Ask:

> **Would the travel stitch — at any point along its path — pass over fabric with no fill stitching on top?**

If yes → set `trim_after=True` on the departing element.

This is a geometric question about the SVG, not a fabric question. Check it with `element describe` (look at `bbox_mm` positions) or by inspecting the stitch plan with `preview generate`.

### Decision checklist

Run through this for each element pair in sequence order:

| Condition | Decision |
| --- | --- |
| Elements are disconnected shapes with a visible gap between them | `trim_after=True` on the first |
| Elements touch or overlap (no open gap) | trim optional; underpath handles it |
| Jump would cross a different color region | `trim_after=True` |
| Color change between elements | Always `trim_after=True` on the departing element |
| Same shape, split into subpaths by the fill router | Usually fine; no trim needed |

### Jump length threshold

Inkstitch collapses jumps shorter than `collapse_len_mm` (default 3 mm) automatically. Anything longer than that which crosses open fabric needs an explicit trim. Check the threshold with `document info --project $PROJ` (`session.collapse_len_mm`); set it with `document set-collapse-len`, which also writes the SVG metadata the engine actually reads.

### Fabric as amplifier, not the primary trigger

Pile, knit, and fleece fabrics make unseen travel stitches *worse* — underpath routing that looks clean on woven fabric will punch visible needle tracks through pile even when fully hidden on a flat substrate. But the trim decision should already be made on geometric grounds before you even consider fabric. If the geometry says trim, trim regardless of fabric. If the geometry says no trim needed, fabric might still push you to trim anyway on pile/fleece.

### How to apply

```bash
# Via params (preferred — persists in project JSON)
cli-anything-inkstitch params set --project $PROJ --id <id> --trim_after true

# Via visual command (alternative)
cli-anything-inkstitch commands attach --project $PROJ --id <id> --command trim
```

A simple start: set `trim_after=True` on every element **except the last one stitched** (it has no travel after it), then let `tools optimize-trims --dry-run` show which trims are needless (short, or covered by later stitching) and strip them.

On a design converted from Chroma, the converter has already set `trim_after`
everywhere the gap to the next object exceeds the 3 mm threshold above — the
geometric half of this rubric. What it cannot judge is the "crosses open
fabric" half, so run `tools optimize-trims --dry-run` to strip the ones later
stitching covers. See the **chroma-rde-import** skill.

### The trap: a gap shorter than collapse_len is not a jump at all

Everything above concerns jumps. A move **shorter** than `collapse_len` never
becomes one — the needle stays down and the machine stitches from one shape
into the next, laying thread across the garment. It appears in no jump count,
no trim count, and not in a stitch-plan preview, because the plan only splits
at needle-up moves and there is no gap there to draw. If someone reports
"strings between the letters" and your trim audit says the file is clean, this
is why. Check `collapse_len` before you check anything else, and remember the
engine reads it from the SVG metadata rather than any project setting.

### Trims, threads and density are one trade

You cannot have all three. Measured on a 55 mm crest:

| collapse | trims | stitched-through links | density (`density-map` peak) |
| --- | --- | --- | --- |
| 3.0 mm (default) | 13 | 46 | 32/mm², no hotspots |
| 0.6 mm + trims | 40 | 19 (letters that genuinely touch) | 44/mm², 7 cells |

Eliminating thread on the front costs trims; every trim adds a tie-off and a
tie-in, and those penetrations land on top of stitching that is already there.
Decide which the customer is judging — the front of the garment or the back —
and say so out loud, because the two requirements are in direct conflict.

### Lock stitches are visible unless they double back

`lock_start` / `lock_end` default to `half_stitch`, which ties by retracing
existing stitching and leaves nothing on the surface. The alternatives
(`simple`, `zigzag`, `arrow`, `triangle`, `cross`, …) are little SVG paths
scaled by `lock_start_scale_mm` (0.7 mm default) that stick **out** of the
shape — fine at two tie points, obvious at forty. Judge them on a full-design
render, never on density: `zigzag` gave the best density figure of every style
tested and the worst appearance.

### Verifying trims in the stitch plan

Count trims in the machine file, not in the preview: the stitch-plan SVG
draws one path per colour block (measured: a two-colour patch with 0 trims
and 4 jumps gave 2 paths), so its path count says nothing about trims.

```bash
cli-anything-inkstitch export file --project $PROJ --format dst --out /abs/d.dst
cli-anything-inkstitch --json validate decode /abs/d.dst     # trims, jumps, longest_thread_mm
cli-anything-inkstitch preview stitch-sim --dst /abs/d.dst --out /abs/d-sim.png
```

In the sim, dark grey dashes are thread left lying on the fabric (an untrimmed
move); light grey dashes are moves with the thread cut. And remember the
trap above: a gap under `collapse_len` shows up as neither.

---

## 9. Push/pull, compensation, and the fabric-stretch axis

Stretchy fabrics (knits, performance wear, fleece) deserve special care. Symptoms of under-compensated stretchy designs:

- **Fabric "smiles"** — the design pulls the substrate inward, causing rippled/wrinkled fabric around the stitch area
- **Outlines visibly recede** — designed-as-flush borders end up *inside* the colored fill they were supposed to outline
- **Letters look squashed** vertically (tall fabric pull)

Fixes (in order of strength):

1. Add fill cross-hatch underlay (two underlays at ±45° from top stitch)
2. Increase pull compensation per the fabric table above
3. Choose a stronger stabilizer (medium cut-away, not tear-away)
4. Reduce overall fill density (e.g., row spacing from 0.3 → 0.4)
5. Reduce satin density (zigzag spacing from 0.4 → 0.5)
6. Convert wide satins to fills (less aggressive pulling per area)

---

## 10. Stabilizer & substrate notes

Stabilizer is the "second layer" hooped behind (sometimes in front of) the fabric to provide a stable surface to stitch onto. The CLI doesn't control stabilizer — it's a physical step at hooping time — but `document set-context --stabilizer ...` records the choice so subsequent decisions can account for it.

| Substrate                    | Recommended stabilizer                              |
| ---                          | ---                                                 |
| T-shirt / knit cotton        | Medium cut-away (1.5 oz) behind                     |
| Denim / canvas / heavy woven | Light cut-away or tear-away behind                  |
| Towel / pile / fleece        | Cut-away behind + water-soluble topping             |
| Performance / athletic wear  | Heavy cut-away or no-show mesh behind               |
| Vinyl / leather              | Tear-away or paper backing                          |
| Caps                         | Specialty cap backing (stiffer)                     |

---

## 11. Reading stitch-plan previews — visual failure modes

When `preview generate` produces a stitch-plan SVG (or `preview stats` shows red flags), here's what the symptoms mean:

| Symptom in preview                       | Likely cause                                        | Fix                                          |
| ---                                      | ---                                                 | ---                                          |
| Radial fan stitches from a center point  | Degenerate satin column (rails collapsed to a point or two-subpath ring being treated as satin) | Check element classification with `element identify`; reassign `--stitch-type` |
| Visible "stripes" in fill at sharp angle | Stagger pattern aligned with row direction          | Increase `staggers` (default 4 → try 5 or 6) |
| Long jumps across the design             | Color blocks not grouped; needs trims               | Reorder elements; add `commands attach --command trim` |
| Stitch count > 30,000 on a 50×50mm patch | Fill density too high                               | Increase `row_spacing_mm` toward 0.35–0.4    |
| Border satin crosses inside its own fill | Fill stitched after border, or border too narrow    | Reorder; check satin width                   |
| Outline doesn't match SVG geometry       | Pull comp not set on stretchy fabric                | Add `--pull-compensation-mm` per fabric table |
| Tiny "dots" or lines in the middle of fills | Travel between sections of a fill split by holes or concave edges | Keep `underpath` on (the default) so travel runs under the rows; or use `contour_fill`; or split the shape |
| Empty regions inside fills               | Fill contains tiny holes from path imprecision      | Run `tools cleanup` or `validate fix --auto` |

---

## 12. Small-detail survival guide

Anything below 5 mm in any dimension is a "small detail" — text, dots, fine outlines, eyes in a face. These need different treatment from regular elements.

### Sub-3mm features

- **Text under 5 mm tall** (capitals): plain satin crushes the letterforms. Prefer a shipped font digitized for small sizes (§14), or narrow satins with centre-walk underlay only; under 4 mm (lint `text_small`) use running stitch or scale up. On a cap the floor is 6.35 mm (`cap-digitizing` §4).
- **Dots < 1mm radius**: a single satin tack stitch beats trying to fill it.
- **Fine outlines (0.3–0.8mm wide)**: `running_stitch` or `bean_stitch` (3-pass = thicker visual). Satin needs > 1mm width.

### Fill density adjustment for small fills

Small auto-fills (< 5×5mm) over-stitch quickly:
- Reduce density: `row_spacing_mm` from 0.25 → 0.3 or 0.35
- Single underlay row, not cross-hatch
- Stagger 3–4 (default fine)

---

## 13. Recommended starting recipes

When in doubt, start here. Always sample-stitch first.

The quick path is `document set-fabric FABRIC` (standard, twill, knit,
fleece, towel, cap; `--list` shows each one's numbers): it applies these
starting points to every typed element, satins at their own width, and keeps
values you set by hand. Run it after the stitch types are assigned. The
recipes below show the same kind of numbers set by hand.

### Logo on T-shirt (knit cotton, 40wt poly thread, medium cut-away backing)

```bash
# Set context first
cli-anything-inkstitch document set-context --project $PROJ \
    --material "knit cotton" --stretch high \
    --thread "40wt polyester" --stabilizer "medium cut-away" \
    --hoop-tension medium --intent "wash-durable t-shirt logo"

# For each fill element
cli-anything-inkstitch params set --project $PROJ --id <id> \
    --stitch-type auto_fill \
    --row-spacing-mm 0.3 \
    --fill-underlay true \
    --fill-underlay-angle "45 -45" \
    --staggers 4

# Trim after each element except the last (see §8)
# cli-anything-inkstitch params set --project $PROJ --id <all-but-last> --trim_after true

# For each satin border
cli-anything-inkstitch params set --project $PROJ --id <id> \
    --stitch-type satin_column \
    --zigzag-spacing-mm 0.4 \
    --pull-compensation-mm 0.35 \
    --contour-underlay true \
    --zigzag-underlay true
```

### Patch (canvas/twill, sew-on or iron-on backing)

```bash
cli-anything-inkstitch document set-context --project $PROJ \
    --material "canvas twill" --stretch none \
    --thread "40wt polyester" --stabilizer "tear-away" \
    --intent "patch with merrow border"

# Fills can be denser — substrate is stable
cli-anything-inkstitch params set --project $PROJ --id <id> \
    --stitch-type auto_fill \
    --row-spacing-mm 0.25 \
    --fill-underlay true \
    --staggers 4

# Satins with low pull comp
cli-anything-inkstitch params set --project $PROJ --id <id> \
    --stitch-type satin_column \
    --zigzag-spacing-mm 0.4 \
    --pull-compensation-mm 0.15 \
    --contour-underlay true
```

### Fleece / sweatshirt (high-stretch, bulky)

```bash
cli-anything-inkstitch document set-context --project $PROJ \
    --material "fleece" --stretch high \
    --thread "40wt polyester" --stabilizer "heavy cut-away" \
    --intent "embroidered logo on sweatshirt; topping needed for fleece pile"

# Looser fill, cross-hatch underlay essential
cli-anything-inkstitch params set --project $PROJ --id <id> \
    --stitch-type auto_fill \
    --row-spacing-mm 0.35 \
    --fill-underlay true \
    --fill-underlay-angle "45 -45" \
    --fill-underlay-row-spacing-mm 1.0

# Aggressive pull comp for satins
cli-anything-inkstitch params set --project $PROJ --id <id> \
    --stitch-type satin_column \
    --zigzag-spacing-mm 0.4 \
    --pull-compensation-mm 0.5 \
    --contour-underlay true \
    --zigzag-underlay true
```

---

## 14. Common questions

**Q: Should I always use `--fill-underlay`?**
A: For any fill > 5 mm in any direction, yes. Skip only for tiny details where underlay would over-stitch.

**Q: My satin looks "ropy" — what's wrong?**
A: Either (a) too wide for satin (> 7 mm: split it, §2), (b) zigzag spacing too tight, (c) no contour underlay anchoring the rails, (d) thread tension too high on the machine. Try contour underlay first, then widen zigzag spacing to 0.5 mm.

**Q: What's the difference between `--pull-compensation-mm` and `--pull-compensation-percent`?**
A: Both are **per side** (the engine's unit is "mm (each side)" / "% (each side)"). `_mm` is a fixed amount on every stitch regardless of width; `_percent` scales with width (10 % on a 5 mm satin = 0.5 mm each side, so 1 mm wider in all). They add up. For mixed-width satin work, percent gives more uniform results.

**Q: Should I convert text to paths?**
A: Yes, almost always. Inkstitch handles `<text>` poorly (it's a TextTypeWarning in `validate run`). Convert text to paths in Inkscape (Path > Object to Path) before opening with this CLI. Or use Ink/Stitch's lettering extension first.

**Q: Small lettering (a cap front, ~4-7 mm cap height): `font compose` or `tools text-to-satin`?**
A: Start with an Ink/Stitch font (`font fonts`, then `font compose`). Those fonts were digitized by hand for embroidery, and each carries the scale range it sews well at. 17 of the 140 shipped fonts go down to 6.5 mm or smaller, among them `small_font` (from 3.6 mm), `glacial_tiny` (2.8 mm) and `caffeine_tiny` (4.0 mm). The same text in `small_font` planned 32 of 33 columns cleanly, where DejaVu Sans Bold through `text-to-satin` twisted its "B" (P1-10). Use `text-to-satin` when the customer's font has to be matched. Read its `failed_plans`: a letter listed there could not be planned as clean satin and was sewn as a tatami fill (or as the flawed satin with `--fallback satin`). Bowls and junctions ("B", "Q", "G", "R") and serif fonts fail most at cap sizes. Look at the result before sewing.

**Q: How do I know if my design is "too dense"?**
A: Don't judge it by one "stitches per mm²" average — see §4 "Two density numbers". Check the spacing params themselves (fills `row_spacing_mm`, satins `zigzag_spacing_mm`, §4), then run `tools density-map` and look at its `hotspots`: a flagged **region** means layers are stacking where they shouldn't. Its `peak_per_mm2` alone is not a problem below ~35 — a single default fill already peaks at 24–32.

**Q: Why are my colors all wrong in the DST preview?**
A: DST format doesn't store RGB — only color-stop indices. Whatever previewer you're using is assigning arbitrary palette colors. There's nothing to fix in the DST itself; three options:
1. Export PES, JEF, or VP3 instead — those formats carry RGB.
2. `document set-palette --palette "Madeira Polyneon"` (or another catalog name) so inkstitch resolves fills to named threads when generating threadlists / writing PES/JEF.
3. `document list-thread-colors` produces a "load these N threads in this order" list for operator handoff. Pair with `export zip --threadlist` for a sidecar text file with the DST.

Note: there's no per-element `inkstitch:thread_color` attribute. Inkstitch reads thread color directly from each element's SVG `fill`. To change a thread color, change the fill.

---

## 15. Vector-art → satin patch: the workflow that survived a real deadline

Proven on a 5-inch logo patch (spirals, two text sizes, ring border) that
stitched out clean on the first physical run. Every automated satinization
attempt before it failed review; this sequence did not.

1. **Rungs are design decisions — get them from a human, or imitate one.**
   The breakthrough input was the artist's own rung lines drawn on the
   source SVG (red strokes): ONE rung across any straight stretch, dense
   clusters through tight turns. The engine's `fill_to_satin` driven by
   those rungs beat every skeleton-derived rail set we generated. If
   generating rungs automatically, reproduce that placement logic
   (curvature-adaptive spacing, perpendicular to the local axis) and show
   them for review BEFORE converting.
2. **One engine run per shape.** Batch `fill_to_satin` runs invite two
   silent failures: a rung that touches two shapes starves a section in
   one of them (`keep=none` DELETES unrunged sections), and any fill with
   no rung pops a GUI dialog on the user's screen. Isolate each fill with
   only its own intersecting rungs in a temp doc, convert, transplant.
3. **Column ends and stitch order are explicit, not emergent.** The engine
   defaults `start_at_nearest_point`/`end_at_nearest_point` to true, so
   satins enter wherever the previous element finished — visibly
   mid-column. Attach `starting_point`/`ending_point` commands at the rail
   ends of every open column (closed rings keep their seam), and order
   elements left-to-right within each color block. Both changes together
   also cut stitch count (~1%) by shrinking travel.
4. **Below ~1.0mm stroke width, satin is the wrong answer.** Measure the
   art first (this patch's small text was 0.56–0.69mm): run it as
   bean-stitch centerlines instead — ideally hand-traced over a reference
   overlay, then routed with `auto_run` (underpaths hide travel inside
   letterforms) and beaned at ~0.9mm stitch length. Skeleton-extracted
   centerlines shred at serif junctions; tracing took the user minutes and
   read perfectly.
5. **Node economy: never pre-flatten the source.** Flattening beziers to
   polylines before conversion (this build used 16 segments/curve)
   multiplies every downstream node count — the engine samples its rails
   from whatever you feed it, and editing dense rails is miserable. Keep
   source curves intact through coordinate transforms (`transform_d`), and
   curve-fit engine-emitted rails back to beziers before storing them
   (`svg/curvefit.py`; `transform_d` now keeps s/q/t/a curves too).
6. **Verify with the DST, not the render.** Two shipped-then-caught bugs
   were invisible in every preview but obvious in the decoded machine
   file: a duplicated element block (4 color changes instead of 2) and
   ordering that jumped across the design. Decode stitches, count color
   changes, check run-start progression.

---

## 16. Auto-digitizer lessons (in `references/auto-digitizer-lessons.md`)

Rules learned the hard way on real designs, each one a decision an automatic
pass got wrong until a review caught it. Read the part that matches the job:

| Job | Section of the reference |
|---|---|
| A raster logo (PNG) to a cap file: tracing, stitch type per shape, layering, fill angles, styles, colorways, lettering from letter files | "Raster logo → cap file" (items 1-25) |
| Making a finished design bigger or smaller | "Resizing a digitized design" |
| Names on a set of caps | "Personalized cap sets" |
| Choosing the fabric; towel, fleece or knit laydowns | "Fabric settings and laydowns" |
| Colours that meet edge to edge, hidden fill, travel instead of trims | "Overlaps, knockouts, branching" |
| Worksheet, cap mockup, designs bigger than the hoop | "Production hand-off" |
| Running several of those tools on one design | "Chaining the Phase 7 tools" |
| Hoop seams through fills; satins over 7 mm | "Seams in fills and wide satins" |
| Puff, appliqué, gradients, carving, motifs, fishbone, photo stitch, reading a machine file back | "Specialty techniques" |

Three of them apply to almost every design:

- **Give adjacent colours fill angles at least 45° apart**, avoiding ±45°
  under a crossed underlay and 90° on a cap (parallel to the centre seam).
- **Scale the elements, never the stitches** (`document resize`), and
  re-check small lettering after a shrink.
- **Run overlap and knockout last**, once stitch types, params and order are
  final; they read pull comp, spacing and document order.

---

## 17. When this skill doesn't have the answer

Test sew-out. Embroidery is empirical. Take a 5×5cm scrap of the actual fabric you'll use, hoop with the actual stabilizer, run the design at the actual machine speed, then look at it under good light. If it looks wrong, the symptom usually maps to one of the entries in §11 above. Iterate.

Trusted reference sources for deeper reading:
- Inkstitch official docs: https://inkstitch.org/docs/
- Inkstitch tutorials: https://inkstitch.org/tutorials/
- "EmbroideryMag" blog by Erich Campbell (industry veteran, heavy on technique)
- Wilcom's "Embroidery Adventures" educational series
- `references/rulebook-engine-check.md`: entries of Ruky's Digitizing rulebook run on the engine, with what held and what didn't
- Lindee Goodall's tutorials (especially for lettering and small text)
