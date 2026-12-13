# Ruky's review of the P9-1 demo (rectangle + circle fill)

Ruky, 2026-12-13, on the stitch-sim image the MCP server returned:
1. 90° fill underlay on both shapes, rows ~1.0-1.5 mm apart, so the top
   tatami sits on rails instead of sinking.
2. Running-stitch tolerance ~0.1-0.2 mm and travel stitches ~1.5-2.0 mm, so
   underpaths hug the perimeter inside the shape instead of cutting across the
   centre or poking out of the circle.
3. 0.2-0.4 mm pull compensation so the rectangle doesn't narrow and the circle
   stays round.

## What the engine was doing (engine defaults, measured)

`measure.py` drives the demo through `mcp serve` and reads the DST (needle
path broken at every jump/trim). Controls first: the defaults read 0.75 mm
underlay rows (= the engine's documented 3 × 0.25 mm row spacing) and a
30.0 mm rectangle (drawn 30 mm), so the measures read known answers.

| | engine defaults | Ruky's settings / `set-fabric standard` |
|---|---|---|
| underlay | already on at 90° (`fill_underlay` default True, angle = fill + 90), rows 0.75 mm | rows **1.0 mm** |
| longest travel stitch | rect 4.0 mm, circle 2.4 mm | **2.0 mm** both |
| width along the rows | rect 30.0, circle 10.0 mm | rect 30.6, circle 10.6 mm |
| needle points outside the circle | 0.05 mm | 0.36 mm, along the rows only (the compensation) |
| running-stitch tolerance | 0.1 mm (engine default) | unchanged, inside Ruky's 0.1-0.2 |

Pull comp 0.2 mm widened each shape by 0.6 mm along the rows, i.e. 0.3 mm a
side: the 0.2 set plus the engine's own ~0.1 (fabric.py already notes the
engine's rebuild adds ~0.13 mm).

## What changed

* `document set-fabric standard` now gives tatami fills
  `fill_underlay_row_spacing_mm=1`, `pull_compensation_mm=0.2` and
  `running_stitch_length_mm=2`; every other fabric gets the 2 mm travel too
  (their own underlay and compensation values stay). Readers:
  `lib/elements/fill_stitch.py` `fill_underlay_row_spacing`,
  `pull_compensation_px`, `running_stitch_length` → `do_underlay` /
  `do_tatami_fill` → `stitches/fill.py tatami_fill`.
* MCP server instructions put `document_set_fabric` in the typical flow; the
  demo session runs it. `after_standard_fabric.png` is the server's image.
* Found on the way, fixed: a bulk `params set --ids` where **every** element
  was refused exited 0 (refusals only in `errors`), so the MCP call looked
  successful and the design sewed the engine defaults. It now exits 1. Cause
  in this container: the param schema was the built-in bootstrap (no
  `schema extract`), which does not know `running_stitch_length_mm`.

## The lines across the middle

Both before and after, and also with `underpath` off
(`underpath_off_for_comparison.png`), a travel line crosses the rectangle and
the circle. It is the move from where the 90° underlay ends to where the top
rows start, sewn before the top fill and covered by it; it is inside the
shape (0.05 mm outside the circle at most, before compensation). Shorter
travel stitches make it follow curves more closely but do not reroute it. To
shorten it, put the top fill's `starting_point` near the underlay's end
(`commands attach`), rather than changing the travel settings.

Tests: `tests/test_fill_review_defaults.py` (engine: control 0.75 mm rows and
30 mm, standard fabric 1.0 mm rows, travel ≤ 2.1 mm, wider by > 0.3 mm),
`tests/test_fabric.py::test_standard_fill_follows_rukys_review`,
`tests/test_params_bulk.py::test_every_element_refused_exits_nonzero`.
