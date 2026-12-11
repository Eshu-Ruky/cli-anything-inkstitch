# P8-3 Gradient fill for colour blends

Agent-log entry and auto-digitizer lessons for the Phase 8 thread to fold into
`docs/AGENT_LOG.md`, `docs/ROADMAP.md` and `skills/embroidery-digitization/SKILL.md` §16
(parallel Phase 8 threads leave those shared files alone).

PR: pending (branch `claude/project-thread-0s5n5a`).

## What shipped

`gradient` (new group, `commands/gradient.py`; logic in `embroidery/gradient.py`;
one `add_command` line at the end of `cli.py`). Nothing in `tools.py` changed:
`gradient blocks` calls the existing `run_tool_core`.

* `gradient set --id X --colors '#c00,#fc0,#00c' [--offsets] [--angle | --from/--to]
  [--method blend|keep] [--no-underlay]` writes `<linearGradient id="X_blend"
  gradientUnits="userSpaceOnUse">` in `<defs>`, points the element's `fill` at it
  (and drops `fill` from `style`, which would win the cascade), and by default sets
  `inkstitch:fill_method=linear_gradient_fill` (value checked against the mined
  fill_method options). Re-running replaces the element's gradient; one undo step.
* `gradient info` reads any gradient back the way the engine will (follows
  `xlink:href` for stops, page angle, warnings for objectBoundingBox units, one
  stop, or a non-gradient fill method).
* `gradient clear` returns to a flat colour and drops the gradient fill method.
* `gradient blocks` wraps the engine's `gradient_blocks` extension
  (Convert to gradient blocks): solid blocks, two per stop pair, rows ramped with
  `end_row_spacing`.

Engine readers (cited in the module docstring): `lib/elements/element.py
_get_color` / `fill_color`, `lib/elements/fill_stitch.py FillStitch.gradient`,
`color`, `do_underlay`, `lib/stitches/linear_gradient_fill.py _get_gradient_info`,
`gradient_start_end`, `gradient_angle`, `lib/extensions/gradient_blocks.py`
(argparser `--end-row-spacing`, `gradient_shapes_and_attributes`).

Tests: `tests/test_gradient.py`, 19 tests, 7 binary-backed differential ones:
direction flip swaps the colour centroids; objectBoundingBox vs userSpaceOnUse;
rotated group follows the page; underlay is the first colour and `--no-underlay`
removes only that; tatami + gradient sews only the first stop; `blocks` ramps
only when the gradient method is dropped. Control (rule 4a): the centroid measure
on a flat fill lands on the shape centre.

Evidence: `blend_and_blocks.png` (rows: angle 0, angle 90, three stops at 45°,
angle 0 inside a 30° rotated group, `blocks`; first panel all colours, then one
per colour), `circle_three_stops.png`. `render_panels.py` draws them from a
.vp3 export (real RGB per block, needle drops only).

## Found along the way

1. **objectBoundingBox gradients are silently wrong.** SVG's default gradient
   units are not honoured: x1=0..x2=1 is read as a 1 px line. A 50 mm
   rectangle sewed entirely in the end colour, with no error. Gradients from
   Illustrator or hand-written SVG often use these units; `info` flags them.
2. **The gradient method copied onto blocks kills the ramp.** `gradient_blocks`
   copies every `inkstitch:*` attribute; with `fill_method=linear_gradient_fill`
   copied, each block is sewn evenly (blue block centroid at its middle,
   12.7 mm) instead of thinning toward the far stop (14.4 mm). `blocks` drops it.
3. **Bounding-box endpoints miss on curved shapes.** A circle blended at 60°
   off its box corners put the last stop outside the circle: its colour never
   went solid (363 sparse stitches). Endpoints now come from the flattened outline.
4. **Underlay is the first stop colour under the whole blend** (`do_underlay`).
   Under a light or contrasting end colour it can show through. `set` warns;
   `--no-underlay` turns it off.
5. **Schema gap (follow-up):** the param table lists only the bootstrap params
   per stitch type, so `params set` refuses `fill_underlay` (and the other
   underlay params) on `linear_gradient_fill`, although the engine reads them.
   Same likely for other mined-only fill methods. Worth a roadmap item.
6. **Unversioned SVGs hang the engine.** A design with `inkstitch:*` attributes
   but no `inkstitch_svg_version` metadata makes the binary open an "update
   document?" dialog: with no X display it exits 1 ("Unable to access the X
   Display"), under Xvfb it waits forever. `document open` stamps the version,
   so CLI projects are safe; hand-built test SVGs need it.

## Lessons for an auto-digitizer

* A blend is one element with `linear_gradient_fill` when it should stay
  editable and smooth; use `blocks` when each colour needs its own density or
  sewing order control. Rows always run perpendicular to the blend.
* Always write gradients in user space and span the shape's real outline, so
  the end colours go solid at the edges.
* Decide the underlay on purpose: off (or a light first colour) when the
  blend ends in a light or contrasting thread.
* Two stops at 0 and 1 split the rows about evenly between the colours
  (measured within 15 %); the transition band is the whole shape unless the
  offsets pull it in.
* Needs a sew-out on Ruky's machine to judge how smooth the interleave looks
  in thread, and whether the mid-blend density of `blocks` needs a lighter
  `--end-row-spacing-mm`.
