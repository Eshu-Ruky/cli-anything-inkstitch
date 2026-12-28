# cli-anything-inkstitch: full command reference

Every command group, every flag worth knowing, and the payload fields agents
read. `SKILL.md` has the workflow, the rules and a one-line index; come here
for the details of a command before you run it. `cli-anything-inkstitch
<group> <command> --help` is the last word on flags.

Contents: Document · Element · Params · Commands · Tools · Validate · Preview ·
Export · Schema · Session · Font · Brand · Colorway · Artifact · Multihoop ·
Applique · Gradient · Motif and fishbone · Photo · Regress

## Document

Document and project management.

| Command | Description |
|---------|-------------|
| `new` | Create a new project (no SVG attached yet) |
| `open` | Open an existing SVG and create/attach a project. An id with an apostrophe in it (`it's`, a layer name from a drawing program) stops Ink/Stitch, so it is renamed in the file with everything that points at it; `renamed_ids` in the payload says which |
| `import-image` | Color raster (PNG/JPG logo) → traced px-unit SVG of plain fills, one `<g id="color_N">` per color, largest area first, and attach it to the project. `--image`, one of `--width-mm`/`--height-mm`, `--colors N` (max, default 6; near-identical colors merge, so you can get fewer), `--background auto\|none\|#rrggbb` (auto = transparent pixels, else the dominant border color; it is not stitched. A clear edge of a pixel or two round a white page does not count: the page is the background), `--overlap-mm` (each color runs this far under the colors stitched after it; default 0.3), `--sew-first '#rrggbb,...'` (these colors sew first, in that order; a raster can't say which shape is in front, so list the ones behind: a sun behind a mountain, so the mountain sews last with a crisp edge), `--min-area-mm2` / `--min-width-mm` (regions smaller than the engine's Small Fill limit, 1.4 mm², or thinner everywhere than 0.5 mm merge into their surroundings: specks dropped, pinholes closed; by default a small piece beside a bigger shape of its color stays, such as an "i"'s dot or an "e"'s eye, and giving `--min-area-mm2` turns that off; 0 = off; payload `specks` lists them), `--simplify-mm` (outline refit tolerance, default 0.05, never below 0.75 source pixels so pixel stair-steps on slopes come back straight; payload `nodes {before, after}`), `--palette NAME` (snap each layer to its nearest thread, as `apply-palette`; layers then carry `source_color` and `thread`), `--preview PNG` (source \| color-reduced \| traced), `--svg-out`, `--force`. Anti-aliased and JPEG edge colors are folded into their neighbours instead of becoming hairline layers. Payload: `layers [{group, color, area_mm2, elements}]`, `background`, `fidelity {agreement, layer_iou}` (traced layers vs the color-reduced source, pixel by pixel). Look at the preview: fidelity says the trace matches the reduced image, not that the reduction kept what matters. Requires the `trace` extra. |
| `prep` | Assign IDs, inline CSS-class fills/strokes, and detect/handle Illustrator stroke-to-outline rings (`--illustrator-rings={detect\|skip\|fill-black\|satin}`) |
| `set-context` | Capture design-intent context (material, stretch, thread, stabilizer, hoop_tension, intent, plus arbitrary `--set KEY=VALUE`). Caps: `--cap-style structured\|unstructured\|trucker\|beanie` and `--cap-frame wide-angle\|standard\|flat` (~270° cap driver, ~180° cap frame, hooped flat); both are validated also when set through `--set`, and the cap checks and presets read them. Surfaced in `element list` / `describe`. |
| `get-context` | Print the design-intent context. |
| `set-reference` | Attach reference artwork (`--image` PNG/JPG/SVG) the artifact editor overlays under the design for tracing/alignment. `--opacity 0..1` (default 0.4), `--visible/--hidden`, `--x/--y` (document units), `--scale`, `--clear`. Stored in the project session, NEVER in the SVG — the engine, gate, and exports never see it. Default fit stretches the image to the document viewBox, so a doc built from the same source art aligns 1:1 with no tweaking. |
| `save` | Flush in-memory mutations to the SVG and project JSON |
| `info` | Show SVG dimensions, hoop, units, palette, element counts, stitch_type histogram |
| `set-hoop` | Set hoop size (`--name 100x100` or `--width-mm W --height-mm H`) |
| `set-machine` | `document set-machine NAME [--hoop WxH] [--keep-min-stitch]` sets hoop, export format and the engine's `min_stitch_len_mm` from a machine profile (zigzag's 91; 5 sewn-out, the rest maker specs, flagged) in one undo step; `set-machine LABEL --hoops WxH,WxH --format FMT [--min-stitch-mm MM]` for your own machine. `list-machines [--brand B] [--search S] [--fits WxH]`. With a machine set, `validate lint` adds `machine.smallest_hoop`, `machine_hoop` (error: fits no hoop) and `machine_stitch_record` (warning: a stitch longer than one record of the format, 12.1 mm in DST). |
| `apply-name-tokens` | Stitch settings from layer/object names (Illustrator handoff): `logo fill a=45 s=0.35`, `title satin w=3`, `outline stroke.run stroke.r=3`, `skip`. Group tokens apply to children; `_xHH_` escapes decoded. Every token is checked against the schema; any refused token writes nothing. One undo step; `--dry-run`. |
| `set-units` | Set display units (`mm` or `in`); XML always stores `_mm` |
| `set-machine-target` | Set the default export format (`dst`, `pes`, `jef`, `vp3`, `exp`) |
| `set-palette` | Set the thread palette name. Writes BOTH session JSON and the SVG's `<metadata>/<inkstitch:thread-palette>` element — the latter is what inkstitch's exports / threadlists / apply-palette extension actually read. |
| `apply-palette` | Snap every stitched color to its nearest thread in a palette (`--palette NAME`, `--ids`, `--dry-run`): the engine's Apply Palette extension, headless — same elements (fill and stroke; not clones, guide lines or hidden elements; gradients listed under `skipped`), same nearest-thread rule (CIE94 textiles, checked against the engine's colormath2), and the palette recorded in `<metadata>` for exports. One undo step. Payload: `colors [{from, to, thread, number, delta_e94}]`, `collisions` (several colors now on one thread, which then sew as one). |
| `list-palettes` | Names of the thread palettes the engine ships (for `--palette`). |
| `list-thread-colors` | Enumerate unique thread colors in the design (with element counts and closest CSS named color), plus the current palette. Useful for operator handoff: "load these N threads." |
| `set-collapse-len` | Set the collapse-jump distance in mm (default 3.0) |
| `set-min-stitch-len` | Set the minimum stitch length in mm (default 0.1) |
| `json` | Print raw project JSON |
| `set-binary` | Record the Ink/Stitch binary path in this project (`session.inkstitch_binary`), so `--inkstitch-binary` is not needed on every engine call. |
| `set-fabric` | Auto Fabric (P7-1): `set-fabric FABRIC` (standard, twill, knit, fleece, towel, cap; `--list` shows each one's settings) stores the fabric in the design context and applies its settings to every element. Satins: the fabric ladder at each column's own width (underlay, contour inset, split, spacing by sewn stitch length, pull compensation by width, short stitches). Tatami fills: row spacing, underlay angles (knit/fleece/towel/cap cross-hatch "45 -45") and rows, underlay inset (0.4 mm from the edge, 0.2 or none at a thin neck: K-1), pull compensation; a fill under 5 mm in either direction keeps a single underlay layer (no cross-hatch: skill §12, measured on the filled shape, payload `small_fill`); on towel and fleece a satin under 2 mm wide gets at most 0.15 mm pull compensation a side and spacing no closer than 0.5 mm (P7-9a: 0.5 mm comp closed the counters of 4 mm towel text); other fill methods only the underlay settings; cross-stitch and legacy fills are skipped. Running stitches: nothing. A value is replaced only when it is unset or equals what the previous fabric gave (`--from` names that fabric; default the project's, else the one that explains the satins); others are kept and reported (`kept_hand_set`), `--overwrite` replaces them. Switching back and forth is reversible. `document resize --fabric auto` and `tools shapes-to-satin` read the project fabric. Payload: `fabric`, `from`, `from_source`, `elements` (counts), `recalculated`, `kept_hand_set`, `unmanaged`, `warnings` (a cap context with a non-cap fabric). Two undo steps (document, then context). On towel, fleece and knit, `next` says to add `tools laydown`. Check `preview density` after: the stretch presets' second underlay layer can push a stacked spot past 35/mm² (P7-1b). |
| `set-thread-weight` | T-1: `set-thread-weight [auto\|30\|40\|60]` picks the thread weight for each colour and spaces the stitches for it. `auto` (default): 60 weight for a colour with lettering under 6 mm tall, or with at least 3 parts under 1 mm wide in shapes under 5 mm tall (a traced logo's small text); 40 for the rest. Satin spacing and fill rows scale with Madeira's densities (60: 0.35 mm where 40 has 0.4), so what a fabric or a hand set keeps its coverage; laydowns, gradient rows and satins at 0.3 mm or closer (puff) are left alone. `set-thread-weight 40` gives the old spacing back. Run it last, after the size and the fabric; run it again after `resize` or `set-fabric`. Payload `colors` (weight and reason each), `needle`, `changed`, `warnings` (lettering under 3 mm is too small even for 60). |
| `import-machine` | P8-10: `--file F` (any format the Ink/Stitch importer reads) back into editable elements: satin columns, tatami fills and running stitch with measured parameters and underlay, one layer per colour block, an origin command at the file's origin. `--svg-out S`, `--exact` (keep the engine's manual-stitch import: re-sews exactly, not editable), `--no-check`, `--force`. Payload `elements`, `absorbed` (underlay/travel/ties folded into objects), `carried_jumps_cut` (jumps of 2 mm or more that the file leaves uncut and the import trims, so they are not sewn as a line) and `check` (re-sew vs file: `outline_within_0_5mm`, `outline_p95_mm`, `thread_ratio`, `holes_mm2`, `excess_mm2`): read `check` before editing; use `--exact` for anything that must sew unchanged. |
| `import-design` | ED-1: `--design F` (the browser editor's design file, `tatami-project` version 1) as elements the engine stitches: row fills (angle, spacing, stitch length, underlay, pull compensation), contour fills, satin columns between two rails or along a line, single / triple / repeated lines, trims, stops, ties, start and end points, sewing order and thread colours. Satin on a filled shape and lettering goes through `tools shapes-to-satin` (a letter it keeps as a fill sews long rows across its short side), 3D puff through `tools puff`, and same-colour moves over the design's trim length get a trim. The fabric is stored, so `resize` and `set-thread-weight` work after it. A stitch the engine has no equal for (motif, texture, fade, curved fill, fur, chain, appliqué ...) sews from the editor's own stitches when the object carries them (`"sewn": {"data": [x, y, cmd, ...]}`, 0.1 mm, cmd 0 stitch 1 jump 2 trim 4 stop; add `"always": true` to prefer them); without them the command stops and names the object, or leaves it out with `--allow-missing` (payload `unsupported`). `--no-finish` writes the elements only. Payload `objects` (elements made from each object, and `as`: fill, satin, satin shape, run, editor stitches), `adjusted`, `satin_shapes`, `puff`. |
| `resize` | Resize the whole design (`--scale F`, `--width-mm`, `--height-mm` or `--fit WxH` in mm) and recalculate the settings that were chosen from its size (P6-6). Geometry and canvas scale together; stitch density does not change, because every engine length is in mm and the engine re-lays the same spacing over the new shape (never scale the stitch file instead: that scales the spacing). Stroke widths follow the geometry (a zigzag stroke's width is its stroke width), command markers move with the design and keep their icon size. Recalculated, per element, only where the current value follows the rule at the old size: satin underlay, split and fabric spacing (the text-to-satin fabric ladder; `--fabric auto` uses the project fabric from `set-fabric`, else picks the ladder that explains the design; payload `fabric_source`), satin spacing by sewn stitch length (`params auto-spacing`'s rule; a split column sews equal parts, so a 10 mm column split at 7 counts as 5 mm, and one split in equal parts on a seam never closes to the wide band, P7-1a), satin pull compensation (+0.1 mm from 5 mm wide, skill §6), fill underlay (on over 5 mm), ripple `line_count` (scaled, parity kept). Values set by hand are kept (`kept_hand_set`; `--overwrite` recalculates them); underlay or pull compensation that was never set is not invented (`unmanaged`). `--no-recalc` only scales. Payload: `size_mm {before, after}`, `fabric`, `recalculated {id: {param: value\|null}}`, `type_advice` (a satin that should now be a running line, a split satin or a fill, or is now over 12 mm unsplit), `warnings` (hoop fit, lettering now under 5 mm tall (the cap minimum in a cap context), fills under the small-fill area, lettering groups that keep their old Lettering scale). One undo step. Run `validate lint` and look at the plan after. |


## Element

Enumerate and inspect SVG elements; clear digitization state.

| Command | Description |
|---------|-------------|
| `list` | List elements with stitch_type, set params, warnings (`--refresh` rescans the SVG). Each element gains a `warnings: [...]` field if it would behave unexpectedly under inkstitch (e.g. `default_fill_black` for paths with no fill/stroke that will silently stitch as solid black). |
| `get` | Full attribute dump for one element by `--id` |
| `describe` | Rich derived context for AI reasoning: bbox in mm + as % of design, position (3x3 grid), aspect ratio, area %, closest named color, neighbors. `--id` for one element or omit for all. `--no-neighbors` to skip overlap analysis. Satin columns also get `width_advice` (P4-3): `choice` (`running_stitch` \| `satin` \| `split_satin` \| `fill`), `reason`, `next` (the command to run) and `width_mm` (median / narrowest / widest). |
| `identify` | Echo the element-class dispatch (FillStitch / SatinColumn / Stroke / …) |
| `delete` | Remove an SVG node entirely |
| `clear-params` | Strip all `inkstitch:*` attributes from an element (`--keep-commands` to preserve attached visual commands) |
| `clear-commands` | Remove all visual commands attached to an element |
| `ensure-id` | Assign an `@id` to an element matched by `--xpath` if missing; returns the id |


## Params

The core digitization group. Set stitch type and parameters on individual elements.

| Command | Description |
|---------|-------------|
| `set` | Set `--stitch-type` and any `--<param>` values on element(s). Validates against the schema before writing. Bulk mode: `--ids a,b,c` applies the same assignments to every element in ONE process and ONE history entry (undo reverts the whole batch; per-element failures land in the payload's `errors` without aborting the rest). Always prefer `--ids` over looping `--id` — a 100-invocation loop once flooded the 50-entry undo ring and evicted the snapshot needed to recover from a bad routing pass. |
| `unset` | Remove specific params from an element |
| `get` | Dump current params for an element (with defaults and types) |
| `copy` | Copy params from one element `--from` to one or more `--to` elements (with `--only`/`--except` allowlists) |
| `apply-preset` | Apply a saved or built-in preset of params. `--preset cap` picks the built-in cap preset for the project's cap style (`set-context --cap-style`; trucker uses structured) and the element (satin_column or tatami fill): `cap-structured-satin` (contour + zigzag underlay, pull comp 0.25 mm), `cap-structured-fill` (crossed 45/-45 underlay at 1.0 mm, pull comp 0.15 mm), `cap-unstructured-*` (lighter), `cap-beanie-*` (knit numbers). Starting points with their sources in the JSON (`why`, `sources`); a user preset of the same name wins. |
| `save-preset` | Save the current params on an element as a named preset |
| `list-presets` | List all available presets (user and built-in, `builtin: true`) |
| `save-style` | Named style (P6-4): one look for a whole design. `--name`, `--ids` (default all), `--skip p1,p2`, `--description`, `--brand` (links it to a brand profile), `--force`. Per stitch type, saves the params every element of that type sets to the same value; params that differ between elements (a fill angle) are shape-specific and come back under `varies`. Type-defining attributes are never saved. JSON in `$XDG_CONFIG_HOME/cli-anything-inkstitch/styles/`. |
| `apply-style` | `--style NAME` (or a .json path), `--ids`, `--dry-run`. Every element gets its own stitch type's params from the style and keeps its type; elements of types the style doesn't cover are listed under `untouched`. Params are checked against the mined schema, so a hand-edited style with a typo is refused. One undo step. Built-ins `cap-structured`, `cap-unstructured`, `cap-beanie` combine the cap satin and fill presets. |
| `list-styles` / `show-style` / `delete-style` | Styles (user and built-in; `--brand` filters); one style with its preset references expanded under `resolved`; delete a user style. |
| `auto-spacing` | Set each satin's `zigzag_spacing_mm` from its column width (P4-1): narrow (< 1.5 mm) 0.45, standard left at the engine's 0.4, wide (>= 7 mm) 0.36. A split satin is judged by the longest stitch it sews (P6-6a): the engine's default split cuts each stitch into equal parts (10 mm split at 7 sews 5 mm, standard band), staggered/simple or a random phase cut at the split length (`sewn_mm` in the payload). A column split in equal parts lines its split points up on one seam, so it is never closed to the wide band (P7-1a: 0.36 mm put 36/mm² on the seam, 0.4 mm 28). `--thread-weight 30|40|60|100`, `--percent` (Wilcom-style scale, over 100 opens), `--ids`, `--overwrite` (replace a spacing already set; kept by default), `--dry-run`. Payload per element: `width_mm`, `width_range_mm`, `band`, `old`, `new`, `changed`, `crosses_bands` when one column spans two bands. One history entry. |
| `auto-split` | Split the stitches of satins wider than `--max-mm` (default 7, Wilcom's "preserve the satin effect" length) with the engine's own settings (P4-2): `max_stitch_length_mm`, `split_method` (`--method staggered` default: splits never line up into a valley; `random`: random phase, `--jitter` %; `simple`: centred), `--staggers`, and the zigzag underlay's split when it has one. Keeps an existing split unless `--overwrite`; `--ids`, `--dry-run`; one history entry. Run `auto-spacing` after it. |
| `auto-short-stitch` | Give satins whose stitch ends crowd on the inside of a tight curve a second short-stitch inset level (P4-5). Plans each satin alone with the engine (underlay off), measures the spacing of its stitch ends along each rail, and where any are under 0.2 mm sets `short_stitch_inset` "15 30" (or "25 50" if that still leaves some). Satins the engine's default already handles are left alone; split satins are skipped. Keeps an existing inset unless `--overwrite`; `--ids`, `--dry-run`; payload `before`/`after` crowded counts per satin; one history entry. |

Param flags are kebab-cased versions of the inkstitch attribute names: `inkstitch:row_spacing_mm` ⇒ `--row-spacing-mm`. Booleans accept `true|false|yes|no|1|0`.


## Commands

Attach and detach Ink/Stitch visual commands (stops, trims, ignores, fill start/end markers).

| Command | Description |
|---------|-------------|
| `list` | Show all visual commands in the document, optionally filtered by `--id` |
| `attach` | Attach a visual command (`--command starting_point|ending_point|target_point|stop|trim|ignore_object|satin_cut_point|...` — engine names from `list-types`; legacy `fill_start`/`fill_end` map automatically). Writes the full engine structure: defs symbol + marker + connector. |
| `migrate` | Upgrade legacy bare-`<use>` markers (which the engine silently ignores) to the connector structure it honors |
| `detach` | Detach all matching visual commands from an element |
| `list-types` | List all visual command types this Ink/Stitch install supports |


## Tools

Binary-backed geometry rewrites — operations that require Ink/Stitch's stitch math.

| Command | Description |
|---------|-------------|
| `auto-satin` | Convert selected satin segments into one continuous auto-routed path (`--trim`, `--preserve-order`, `--keep-originals`) |
| `convert-to-satin` | Convert a stroke to a satin column |
| `guide-fill` | Make a fill's rows follow its shape (P4-6): the fill's longest medial-axis branch, run on to the shape's ends, becomes a guide line, the fill becomes the engine's `guided_fill` (`--strategy copy` default, as the engine's; `parallel_offset` keeps rows more even round a strong bend but piled stitches into wide_shape's acute corner; `buffer`), and the engine's own Selection to guide line tool marks the line. The engine applies a guide to every fill in its group, so a fill that shares its group (or sits at the top level) is wrapped in a group of its own (`<id>_flow`). Keeps an existing guide unless `--overwrite`; one history entry. `--ids` required. `--stitch-position flexible_stagger|flexible` (default flexible_stagger) sets the engine's `stitch_position_method`: flexible_stagger keeps each row's stagger; the engine's own default, flexible, stretches every row's stitches to fit and lines the penetrations up across the fill. |
| `suggest-rungs` | Append red rung GUIDE strokes across fill(s) for review — placement imitates a digitizer (perpendicular to the medial axis, sparse on straights, clusters at turns; `--spacing-mm` (default 7.9), `--turn-deg`; `--spacing` in document units is kept for old scripts). `--preview PNG` draws the fills with their proposed rungs for approval. Review/edit the guides in the artifact editor, then run `fill-to-satin`. Never converts by itself — the review step is the point (embroidery SKILL §15). |
| `fill-to-satin` | Engine fill_to_satin on fill(s) + their crossing rung strokes (`--pull-compensation-mm`). Uses keep=none: the engine DELETES fill sections no rung bounds and pops a GUI dialog for fills with zero rungs — convert one shape per run with only its own rungs. Output rails are refit as bezier curves automatically (≤0.05 mm from the engine's polyline; payload `simplified_rails`). `fill-to-stroke` / `satin-to-stroke` outputs get the same refit (payload `fitted_strokes`). |
| `text-to-satin` | Set one line of text from a TTF/OTF as per-stroke satin columns, no rung review: each letter is cut at its junctions into strokes and each stroke becomes a satin whose rails are paired by construction (the column planner in `planner/`; needs the `satin` extra: `pip install 'cli-anything-inkstitch[satin]'`). `--font`, `--text`, `--height-mm` (cap height, as ES's lettering Height), `--wght` (variable fonts), `--letter-spacing-pct` or `--width-mm` (fit), `--cx-mm/--cy-mm`, `--rotate-deg` (CCW), `--merge-joins` (script fonts: touching letters planned as one shape). Every letter is checked against its outline (bare %, outside %, overlap, twisted pairs) and for **stacked columns**: a column lying more than 35% on top of another (at least 0.5 mm² of overlap) makes the satin cross itself when sewn, the twisted "B" (P1-10; `stacked_share` per letter). A letter that fails is first re-planned with its junctions cut other ways (another pair of strokes running through, or a corner; P1-26), and the re-cut is kept only if it passes the same checks plus a quality gate measured on letters that already pass (`junction_choices` and `search_quality` in the letter's check). A letter that still fails becomes a tatami fill (`--fallback fill`, the default). A letter that lost a serif foot, thin join or tail to the 0.4 mm tip limit is planned again to sew it, down to about 0.2 mm before pull comp (`trace/thin_parts.py`, SL-1a, SL-1b). The payload lists a failed letter in `failed_plans`, with the reason in that letter's `error`; without `--json` a `warning:` line names it on stderr. **For small cap lettering, try a shipped Ink/Stitch font first** (`font compose`; see the embroidery-digitization skill, "Small lettering"). Underlay by column width (centre walk < 1.5 mm, edge walk, + zigzag ≥ 4 mm), pull comp 0.2 mm, split satin above 7 mm. Letters whose planned order would lay travel on bare fabric (an E's arms) are routed with the engine's auto_satin (`routed` per letter); a trim follows each letter. Every satin sews in one pass (`--no-one-pass` for the engine default, which splits a column's top layer to finish near the next element): `end_at_nearest_point` off; unrouted letters get shapes-to-satin's one-pass plan (each column finishes nearest the next, a trim where a handoff inside the letter is longer than 3 mm or crosses bare fabric, exact starts after a trim); routed letters keep auto_satin's order and direction. Undo steps: planned columns, then each routed letter, then the trims. Look at the result: script joins (Lobster) can still come out nicked. Slanted or pointed free ends (a V's top, a Y's arms) follow the end cut's slant: `--end-style path` (default, Ruky's choice) keeps the stitches at the cut's angle for 4 mm, then turns them square over ~15 mm; `ease` starts that turn at the tip; `engine` leaves the planner's rungs. Where holding the slant would fan the stitches (a narrow point), the end is eased instead or left; junction ends are left as planned. |
| `laydown` | Laydown / knockdown stitch for pile and stretch fabric (P7-5): one open tatami fill under the whole design, sewn first, that presses towel loops, fleece pile or knit ribbing flat so the design sits on top. Covers the design's footprint (fills, satins, running lines widened 0.5 mm) grown by `--margin-mm` and smoothed by `--bridge-mm` (default 1; larger values press the gaps between shapes too). `--style open` (one direction) or `grid` (crossed: the fill's underlay turned into the second direction), `--spacing-mm` (0.8 or more), `--angle`, `--color` (default the garment colour from the design context (`garment_color`, `fabric_color` or `cap_color`), else the design's first thread; a margin in the first thread shows around art of other colours, and the payload warns). Defaults follow the project fabric: towel grid 1.5 mm / 1.5 mm margin, fleece grid 2.0 / 1.5, knit open 2.0 / 1.0, others open 1.5 / 1.5. Separated parts of the footprint become separate paths (`laydown`, `laydown_part1`, ...), each trimmed after, so no thread is dragged between them. `tools sequence` (cap order, `--branch`) never moves them and `tools auto-knockout` never cuts them. `--shape contour` (default; `follow` is the old name) keeps the grown art, so the negative space stays bare; `hull` gives each piece one convex outline and `smooth` closes notches narrower than 8 mm (both put lattice between shapes that shows unless the thread matches the garment); `--edge` (default) runs a line round each piece 0.3 mm inside its edge (id `<piece>_edge`) so the rows' staircase ends are tacked into a clean outline, and that edge carries the piece's trim. Re-running replaces every piece; `--remove` takes it out; `--dry-run`. Payload `laydown {style, spacing_mm, margin_mm, area_mm2, approx_stitches, color}`, `pieces`, `color_source`, `warnings`. One undo step. Add a water-soluble topping on towels too. |
| `shapes-to-satin` | Filled artwork (a logo) → per-stroke satin columns with the same planner. Cleans the art first: CSS-class fills read, shapes hidden under an identical copy dropped, fills within ΔE 8 merged into one thread (`--merge-colors-de`, `--max-colors`), one block per thread where layering allows. `--fabric standard|twill|knit|fleece|towel|cap` sets spacing, pull comp and the underlay ladder (default: the project fabric from `document set-fabric`, else standard). A shape with a column over 7 mm whose width at least doubles along it (a disc, a wedge) stays a fill, as `element describe` width_advice says (`--no-wide-as-fill` to satin it anyway; payload `wide_as_fill` gives the reason). Unbranched strokes cut by the planner (an S) are re-joined into one column with outline rails (`--no-one-column` to keep the cuts); where columns meet, overlaps deeper than ~1 mm are trimmed back to 0.4 mm (an arm's end along its bar's edge, a V or mitred tip cut on its mitre), bare wedges at junctions and crotches over a straight outline are closed, and a wide strand's blunt cap whose rungs fan from one corner is re-paired with parallel rungs (`--no-tidy-joins` to skip; payload `joins_trimmed`, `wedges_closed`); travel over bare fabric is trimmed (`--travel trim|route|leave`). Every satin sews in one pass (`--no-one-pass` for the engine default, which splits a column's top layer to finish near the next element): `end_at_nearest_point` off, each column oriented to finish nearest the next, a trim where a handoff is longer than 3 mm or crosses bare fabric, and columns after a trim starting exactly at their start (`start_at_nearest_point` off); payload `one_pass` per shape. Free slanted ends follow the end cut's slant (`--end-style path|ease|engine`, default path, as text-to-satin). Tight turns get their rungs tilted so the inner ends spread along the inner curve instead of pinching at one point (`--no-spread-turns` to keep the planner's), and the twill/knit/fleece presets turn on short stitches (inset "30 50" at 0.25 mm: keep the distance below the satin spacing or every stitch is shortened and the column thins). `--overrides ov.json` fixes single shapes by id or `sha:<hash>`: `split` ("none" or points), `seam` (ring start), `rungs` (hand-placed rungs, `[[[x1, y1], [x2, y2]], ...]`, replacing the generated ones), `underlay`, `density_mm`, `pull_comp_mm`, `short_stitch_inset`, `short_stitch_distance_mm`, `angle` (fills), `stitch`, `reason`; each is logged to a cases file. Points are document mm, y down. Joint ends: a butting end is laid flat along the edge it meets and runs `--joint-overlap-mm` under it (fabric preset: 0.4 standard/twill/cap, 0.6 knit/fleece; 0 butts exactly on the edge; per shape: override key `joint_overlap_mm`), and the column it tucks under sews after it (payload `joint_ends_flattened`, `sew_order_changed`). |
| `review` | Read-only problem list for a digitized design, by shape id and document-mm position: fans, hard seams, ring seams, tight turns (listed to look at, not defects), density hot spots, long stitches, thread count and colour changes. `--out review.png` draws the stitches with each flag circled and numbered; `--zoom <shape>` crops to one shape. The loop: shapes-to-satin → review → write overrides for the flagged shapes → shapes-to-satin again. |
| `optimize-trims` | Strip `trim_after` where the jump is short (`--min-jump-mm`, default 2) or covered by later stitching; always keeps trims at color changes and across exposed fabric. `--dry-run` reports decisions with reasons. On the celtic patch: 37 trims → 30 kept (27 would cross the visible backing), 7 stripped. `--lettering` (P7-9b) also joins neighbouring letters of one colour: where the next letter's nearest point is within `--max-connector-mm` (default 3: Wilcom's lettering advice and the engine's `collapse_len`, so the connector is one stitch, not a hanging jump) of where the last one ends, the trim goes and the next letter starts at that nearest point (`start_at_nearest_point` back to the engine default; it walks hidden under its column to the drawn start). Only exits the tool can know are used: satins with a fixed end (`end_at_nearest_point` off, the shapes-to-satin one-pass setting) or an `ending_point` command. Payload `lettering {routed, kept, max_connector_mm}`; a threshold above `collapse_len` warns (those connectors are jumps the machine leaves hanging). The connector is sewn thread across the gap: on a contrasting garment it shows; `--max-connector-mm 1` keeps only the ones the letters' edges hide. small_lettering: 17 → 10 trims. |
| `letter-spacing` | Open up (`--add-mm` > 0) or close the spacing of sewn lettering (P7-9a): every text line (a group of letter groups, each labelled with its character: our lettering and the engine's alike) spreads about its own centre, the k-th letter moved by a `translate` on its group. `--id` limits it to some lines. Payload `lines [{id, letters, width_change_mm}]`. Small text on pile reads better with air between letters (0.4 mm on 6 mm, 0.6 mm on 4 mm towel text); run it before `tools laydown` and `optimize-trims --lettering`, which both follow the letters. One undo step. |
| `puff` | 3D puff (P8-1): `--ids` satin columns sew over foam. Each gets 0.18 mm spacing, no contour/zigzag underlay, one 4 mm centre run (tack-down), pull compensation 0, no split, stitch shortening only where curves bunch the penetrations; each open end gets a cap satin (`<id>_puff_cap_start|end`) built square to the column: full width from 1.5 mm inside the end out to 0.5 mm past it, 0.28 mm spacing, a clean edge, sewn just before its column (tucked under). A column that runs across another (a bar into a stem) is extended 0.8 mm into it and sews first (`joins`; the satin router's travel runs in a re-ordered letter are removed, `sew_order`); one that continues end to end into the next piece of the same stroke is left (`continues`). Over 10 mm a column is split with cuts moved 40 % every row (`split_mm`). Rungs are rebuilt every 1 mm square to the centre line so curves and arches turn smoothly (`--keep-rungs` keeps the drawn ones). Closed columns and points get no cap. Puff columns move to sew after every flat element; the last flat element gets `stop_after` to lay the foam (`--no-stop`, `--no-caps`, `--cap-depth-mm`, `--spacing-mm`, `--foam-mm`). Fills/runs skipped; < 2 or > 20 mm refused, < 3 or > 7 mm warned. A re-run rebuilds caps and changes nothing else. A thin tip on a slanted end doesn't make the column too narrow, and that end gets a cap along its slanted edge. A move to a puff column that doesn't touch is trimmed (`trims_after`). Payload `columns`, `skipped`, `findings`, `reordered`, `stop_after`, `warnings`. One undo step. Workflow: `skills/3d-puff`. An end lying far over another puff column is cut back to 0.8 mm inside it (`cut_mm`). `--fills` also takes filled shapes: each becomes a fill, a 3 mm satin border (`<id>_puff_border`) and satin rays (`<id>_puff_ray<n>`); payload `fills`. Sources disagree on fills over foam, so sew a test. |
| `puff-check` | Will the foam be cut cleanly and stay hidden? Reads only. Default: every puffed column; `--ids` limits it and accepts satins not puffed yet (shape checks only). Shapes (width, corners, gaps, holes, stacking, open ends), changed puff settings, the foam stop and order; then, on Ink/Stitch's own stitches (`--no-stitches` skips it): edges the needle doesn't cut, bare foam, holes through a column, crowded holes, thread over loose foam. Payload `applies` (false: no puff), `ok` (false on any error), `stitches_checked`, `columns` (`id`, `state` puffed/planned, widths, `uncut_mm`, `bare_mm2`, `inner_holes_per_mm2`, `most_crowded`), `findings` (`severity`, `object`, `check`, `message`, `at` [page mm], `value`, `limit`, `unit`, `fix` {`command` without program name and project, `auto`, `note`}). Python: `embroidery.puff_check.check_puff(project_file)`. Limits and sources: `skills/3d-puff`. |
| `raise-lettering` | Raised satin for lettering (P8-4). `--style padded` (default): every satin column of the lettering lines (`--id`, default all; `--ids` adds elements) sews over `--layers − 1` padding satins (default 3 layers: Wilcom raised satin, 3-4), each 10 % a side narrower than the one above, at 0.4 mm, the base with a centre walk; the top at 0.3 mm with no underlay. Padding stops 0.5 mm short of an earlier column of the same letter so junctions don't stack. Columns over 7 mm, split or under 1.5 mm stay flat (`flat`). `--style puff`: `tools puff` on the letters' columns (caps where strokes end, none at joins). Payload `raised`/`columns`, `flat`, `lines`. Check `tools density-map` after. Re-running replaces the pads. One undo step. |
| `carve` | Carving lines and emboss areas (P8-5), through the engine's pattern markers (Ink/Stitch's carving stamp). Carving: lines at `--angle` (screen, counter-clockwise), `--spacing-mm` apart (default 3) cross the target fill or satin, and the engine puts a needle penetration at every crossing (`--interval '2'` keeps every 2nd): a carved groove. `--emboss <ids>` (one target): those closed shapes stop being sewn and become emboss areas: inside them the target's splits are removed and its rows float. The longest float is measured on the engine's plan (`float` in the payload: `longest_mm`, `measured_by`); over 8.0 mm it warns "Embossed float exceeds 8.0 mm max safe satin length; risk of machine auto-split or snagging", 3.0-7.5 mm is ideal, under 3 it notes the emboss barely shows. `--split-floats` (fills) adds split lines square to the rows inside the areas (`<id>_emboss_split`, a stroke pattern) until the float is 7.5 mm or less; `--no-measure` estimates without the engine (an upper bound). The target is wrapped in its own group (`<id>_texture`) so nothing else takes the pattern. Re-run replaces the lines; `--remove` takes them away and un-marks the emboss shapes. One undo step. |
| `hand-stitch` | Hand-stitched look (P8-5, Wilcom's hand stitch effect). Running stitches: 4 mm stitches (`--length-mm`), ± 25 % (`--length-jitter`), and with `--angle` (default 6°) each point also wanders up to 0.4 mm off the line: written as a manual stitch with forced lock stitches, the original line kept and restored by `--angle 0`. Satins: random width (± jitter/2 a side) and spacing (`--spacing-jitter`, 30 %), split off. Row fills: the engine's random stitch length. `--seed` fixes the randomness. One undo step. |
| `trapunto` | Open fills with clean fabric between the rows (G-2): travel goes round the shape's edge instead of under its rows (the engine's Underpath off) and the underlay is off (`--keep-underlay` keeps it). `--row-spacing-mm` sets the rows too; under 1 mm nothing shows and it warns. `--off` undoes it. Row, guided and circular fills. |
| `ripple-fill` | Fill shapes with ripples (G-3): rings that follow the outline in to a point, one spiral of the engine's ripple stitch. `--center 30%,70%` (of the shape's box) or `X,Y` in design mm, `--spacing-mm` (average, default 2), `--stitch-length-mm`, `--bean`, `--keep-fill`. Holes and arms are kept clear with the engine's clipping. Makes a group `<id>_ripple`; give that id to move the centre or change the spacing. |
| `cutwork` | Cut lines for cutwork needles (G-6), by the engine's Cutwork segmentation: each part of an outline goes to the needle that cuts in that direction, one colour per needle. `--ids` lines or shapes, `--needle N:START-END[:#RRGGBB]` (repeatable; default the engine's four-needle set; setups per brand: https://inkstitch.org/docs/cutwork/), `--gaps N --gap-mm` leaves bridges that hold the cut-out, `--keep` keeps the shape. Payload `needles`: colour, lines and length for each. Don't turn the design afterwards; sew a border after the cut. |
| `density-map` | Needle penetrations per mm² from the ENGINE's stitch plan (what the machine sews, not what the vectors imply): heatmap PNG + hotspot regions with severity/area/position. Thresholds calibrated against the validated celtic sew-out (peaked 32/mm² and stitched clean): warn 20, error 35, both flags. The artifact editor has the same overlay live (heart toolbar button — works in any view mode). Requires the binary. |
| `convert-satin-to-stroke` | Convert a satin column back to a stroke |
| `flip-satin` | Swap rails on a satin column |
| `auto-run` | Auto-route running-stitch elements. Stale `autorun-underpath` travel from a previous routing pass is dropped automatically (the engine would re-route travel as art, doubling the design); the payload reports `removed_stale_underpaths`, `--keep-underpaths` opts out |
| `break-apart` | Split a compound path into individual subpaths |
| `sequence --cap` | Reorder for a cap (document order is stitch order): inside each run of siblings that sew one colour, rows go bottom-up (bill first) and each row centre-out (the unit nearest the centre line, then left outward, then right outward). Nothing passes an element of another colour, so colour changes and layering stay. Letter groups from `text-to-satin` and the engine's Auto-Route groups move whole. Every reordered unit but the run's last ends in `trim_after` (the old neighbour's keep/strip decision no longer holds); run `optimize-trims` afterwards to strip the needless ones. `--dry-run` lists the runs, before and after. One undo step. |
| `sequence --branch` | Branching (P7-4): join units of one colour with a running-stitch travel hidden under stitching sewn later (any later fill or satin, shrunk by `--inset-mm` 0.5) and drop the trim it replaces. Alone it also picks each run's order (so a sun's disc sews after its rays and hides every travel); `--cap --branch` keeps the cap order; `--keep-order` only adds travels. `--same-color-only` hides travel only under its own colour (a dark travel can show through a light fill). Routes over `--max-travel-mm` (60) keep their trim; `not_branched` says why each pair kept one. Re-running replaces the old travels and is identical. Travels carry `data-branch-travel`; `sequence --cap` alone leaves a branched run in its order. Verify with `preview` or `tools/evidence_compare.py`: trims should drop and nothing should cross open fabric. |
| `cleanup` | Remove empty `<path>` elements, fills below an area threshold, strokes/satins below a length threshold, and empty groups (the engine's Cleanup). `--fill-threshold-mm2` (5), `--stroke-threshold-mm`/`--satin-threshold-mm` (1.35), `--keep-fills/--keep-strokes/--keep-satins/--keep-empty-groups`. `--dry-run` lists `would_remove` ids and changes nothing; a real run lists `removed` and is one undo step |
| `auto-overlap` | Grow each fill under the later colours it touches (P7-2), so fabric pull can't open a line of bare fabric where colours meet. `--margin-mm` (default max(fabric joint overlap, 2 × pull compensation): 0.4 mm standard, 0.6 knit/fleece, 0.8 cap), `--fabric`, `--touch-mm`, `--id`, `--dry-run`. Satins are `skipped`. One undo step. See recipes.md "Overlaps and knockouts". |
| `auto-knockout` | Cut fill hidden under later dense fills and satins back to what shows plus the margin band (P7-3); each cut is kept only if the engine then sews fewer stitches (`not_worth_it` lists the rest; `--no-verify` skips the engine check). `--margin-mm`, `--min-area-mm2`, `--min-width-mm` (leave narrower shapes whole; 7 before `shapes-to-satin`, so rings stay satin), `--fabric`, `--id`, `--dry-run`. One undo step. |
| `thicken` | Grow thin filled shapes evenly before `shapes-to-satin`, which sews a stroke under 0.8 mm as one running line. `--ids a,b,c`: one line of lettering per call; the middle letter's stroke decides and all grow by the same amount. `--min-mm` (0.9), `--max-grow-mm` (0.2 a side), `--dry-run`. Payload `stroke_mm`, `grow_mm`, `changed`. One undo step. |
| `wide-satins` | Satins that sew stitches over `--max-mm` (7) or whose split lines its cuts up into a seam (P7-9d) become an equal split whose cuts move up to 40 % every row (no seam, no edge piece under 2 mm), or a guided fill along the centre line when the width at least doubles. `--to split\|fill\|auto`, `--ids`, `--dry-run`. Run `params auto-spacing` after. One undo step. A satin turned into a guided fill gets `stitch_position_method=flexible_stagger`. |
| `digitize-lineart` | Raster line art → verified stroke-only design in one command: threshold → vtracer trace → px-unit document → engine centerlines → ink-fraction spur sweep (red/green overlay PNG rendered before anything is deleted) → reverse-coverage recovery of thin marks the trace dropped → auto-run + bean styling → gate. `--image`, one of `--width-mm`/`--height-mm`, `--spur-ink-threshold`, `--stitch-length-mm`, `--bean-repeats`, `--no-route`. Requires the `trace` extra (`pip install 'cli-anything-inkstitch[trace]'`); vtracer 0.6.x and 1.x both work (P1-8: same trace within 0.1 mm). Inspect the overlay PNG after every run — it is the visual proof the sweep deleted spurs and not drawing. Drawn ink that still has no stitches is painted magenta there and listed in the payload as `uncovered_ink: [{bbox_mm, area_mm2}]` with `coverage_ok: false` (human mode also warns on stderr). `gate_ok` only judges what was made, so check `coverage_ok` too: small text touching a shape is the usual loss (P1-24). Corner nubs shorter than a line width are not reported |

### When a binary tool does nothing

Read the payload's `engine_message`: it is Ink/Stitch's own reason, for example `"Please select at least one satin column."` from `auto-satin` on a fill. `changed: false` with only the generic note means the engine gave no reason. `changed` compares the art outside `<metadata>`: if the engine only wrote metadata (its version, its settings' defaults) the payload says `changed: false` and lists them as `engine_metadata_written` (P1-30).

### Geometry safety around binary tools

Engine extensions write geometry in **px space** with a compensating
`transform` when the document's user unit isn't 1 px (engine readers
`lib/svg/path.py get_correction_transform`, `lib/svg/units.py
get_viewbox_transform`; measured ×3.78 raw-coordinate offsets on v3.3.0
mm-unit docs). The tool wrappers bake those transforms into the path data
after every run (`baked_transforms` in the payload) and **refuse output
whose art actually rescaled** — that error means a transform got dropped
somewhere and the output cannot be trusted. `document open`/`prep` emit
`unit_warning` for non-px-unit documents; prefer building SVGs with px
user units (viewBox = width/height converted at 96 px/inch) so raw path
data always equals effective geometry.



`tools simplify [--threads N] [--no-cleanup] [--no-trims] [--min-jump-mm 2] [--fill-threshold-mm2 5] [--stroke-threshold-mm 1.35] [--satin-threshold-mm 1.35] [--format F] [--spm 800] [--dry-run]`: merges the closest threads into the one that sews more, drops details too small to sew (the engine Cleanup's removals) and sews short gaps through; before/after table of threads, colour changes, trims, jumps, stitches and run time from the engine's machine file; one undo step. Merging threads can turn a colour change into travel the engine stitches through: `steps.threads.new_connections` lists them, and the sewn-through ones are warnings. Look at the plan.

## Validate

Static and binary-backed checks for digitization completeness and geometry health.

| Command | Description |
|---------|-------------|
| `run` | Invoke the Ink/Stitch troubleshoot extension; returns errors, warnings, type warnings as JSON. Each issue carries the `id` of the element it belongs to (`null` with `id_candidates` if it could not be settled), so you can go straight to `element describe --id`. `--strict` makes any error a non-zero exit. |
| `static` | Run harness-only checks (no binary): missing required params, unknown attrs, param values — `invalid_param_value` error when a value is past the engine's own clamp (it would silently stitch as the bound), `unusual_param_value` warning outside the usual range |
| `fix` | Categorize issues: auto-fixable ones (empty paths, tiny fills) are dispatched to `cleanup` (default `--auto`; pass `--no-auto` to skip). Manual issues come back with one-line suggestions. `--strict` exits non-zero if any errors remain. |
| `lint` | Physical limits from the vectors and the engine's plan: satin width (`width_min`/`width_narrow`/`width_wide`/`width_max`; a satin with `max_stitch_length_mm` is judged by its split length), `stitch_long` (> 8 mm warning, > 12 mm error), `stitch_short` (4+ stitches under 0.3 mm in a row), `not_sewn` (visible text or a picture: the engine sews neither), `clone_color` (a `<use>` copy whose colour is an attribute or a class, which the engine does not read), `sewn_twice` (shapes in a `<symbol>`, `<marker>` or `<pattern>` outside `<defs>`: sewn in place as well as in every copy), `tiny_object` (< 1 mm), `text_small` (lettering capitals < 4 mm), `hoop` (plan bigger than the project hoop, rotation allowed). When the context names a cap (`set-context --cap-style/--cap-frame`): `cap_height` (structured/trucker 53.3 mm, unstructured/beanie 50.8 mm), `cap_width` (standard frame 114.3 mm, wide-angle 139.7 mm front only), `cap_bill_gap` (design bottom under 9.5 mm above the bill seam; set the planned gap with `--set cap_bill_gap_mm=12`). All are warnings and tunable: `--set cap_max_height_mm=…`, `cap_max_width_mm`, `cap_min_bill_gap_mm`. The payload's `cap` shows the limits in force. Cap lettering (`text-to-satin` groups): `cap_text_small` (under 0.25 in = 6.35 mm, `cap_min_text_mm`), `cap_text_underlay` (columns under 2 mm without center-walk underlay, or with zigzag: apply `--preset cap-small-text-satin`), `cap_text_narrow` (sewn width under 1 mm, with `suggest_pull_compensation_mm` per column: the fabric's share, 0.2 mm or 0.35 on a beanie (`cap_fabric_pull_comp_mm`), plus half the missing width). `--strict` exits non-zero on errors. |
| `pull-risk` | Where the fabric is likely to pull or pucker, from known causes: no underlay, too little pull compensation, stitches too close for the fabric, long satins, a big fill whose underlay runs along its rows, layers that stack. `--fabric F` judges for another fabric, `--strict` fails on a high risk. Each finding has a `fix` command. Risks, not a prediction: only a sew-out shows what the cloth does. |
| `decode PATH` | What an exported machine file really holds — no project or binary needed: stitches, jumps, trims, color changes, stops, threads, longest stitch / jump / thread, bounding box (mm). JEF is read with the engine's trim settings. `longest_thread_mm` follows thread across untrimmed jumps, so a 14 mm stitch DST splits into jump + stitch reads 14 mm in every format. |


## Artwork

The stitches against the original artwork (extra: `pip install 'cli-anything-inkstitch[artwork]'`). Local image comparison: no AI, no Inkscape, no network.

| Command | Description |
|---------|-------------|
| `check` | Score the design 1 to 10 against `--art` (SVG, PNG, JPG; default the project's `set-reference` image). 8 passes. Spots: `missing` (nothing sewn there; `thin` when a bold shape is only a line), `extra` (thread where the artwork has nothing; `closed_hole`, `short_thread`), `color`. `--out PNG` draws artwork, stitches and differences side by side: look at it. `--file design.dst` compares a machine file, without project or binary (DST has no colours, so they are not compared). `--align page\|fit`, `--background`, `--tolerance-mm`, `--strict`. |
| `fix` | Score, fix, score again until `--target` (8) or `--tries` (4), then keep the best. Trims loose thread, corrects colours, closes rows that are too far apart, opens holes that sewed shut, sews artwork that was left out. `--fabric F` applies `set-fabric` first. `status` is `passed` or `needs_review` with `review` saying why (low score, high pull risk, a failed outside check). It never deletes a shape. One `session undo` takes the fixes back. `--dry-run` only reports. |
| `batch FOLDER --out DIR` | Digitize, fix, check and export every picture in a folder; `report.html` lists what needs a look first. `designs.csv` in the folder (`file,width_mm,fabric,colors`) sets those per design. About 20 s a design on 2 cores; `--jobs`, `--limit`, `--timeout`. |
| `redraw` | Make an AI model's SVG of a picture (Unlimited-SVG and the like; the model runs elsewhere) fit to sew, and check it is still the same picture. `--redraw model.svg --art picture.png --out design.svg`; `--fonts-dir DIR` (TTFs to rebuild lettering with), `--details lines.json`, `--render check.png`, `--strict`. `accepted: false` with a `reason` means trace the picture instead (`document import-image`). Lettering is set again in a similar font: tell the user to check it. Then: `document open`, `document resize`, `tools thicken --ids` for each entry of `lettering`, `tools auto-knockout --min-area-mm2 25 --min-width-mm 7`, `tools shapes-to-satin --keep-order`. Needs the `artwork` and `satin` extras. |

What the score does not see: density, stitch direction, how the cloth pulls. Run `validate lint` and `validate pull-risk` too.

## Learn

| Command | Description |
|---------|-------------|
| `mistakes` | What `artwork fix` caught so far, and how often each fix worked. |
| `propose` | Starting defaults the log speaks for: at least 3 designs, 80% worked, same fabric, kind and width. Changes nothing. |
| `approve N` | Make proposal N a default in `data/learned_defaults.json`; `set-fabric` uses it from then on. **Only when the user said yes to that proposal.** Commit it by itself, one change per pull request. |
| `list` / `rollback ID` | Every learned default with its reason and scores; switch one off (`--reason`). |

## Preview

Generate a stitch-plan preview SVG and extract stitch-plan statistics.

| Command | Description |
|---------|-------------|
| `generate` | Render the stitch plan to an SVG file (`--render-mode simple\|realistic-300\|realistic-600\|realistic-vector`, `--needle-points`, `--visual-commands`, `--render-jumps`). Add `--raster --dpi 150` to also write a PNG via Inkscape showing what the *design* will look like (filled areas, not individual stitches). |
| `stitch-sim` | **Primary QA tool.** Renders the actual needle path of any DST/PES file as a PNG — stitches as solid lines in each colour block's thread colour (a palette when the file stores none, e.g. DST), untrimmed travel as dashed dark grey, moves with the thread cut as dashed light grey. It follows the thread from needle drop to needle drop, so a long stitch DST stores as jump + stitch (> 12.1 mm on an axis) is drawn as the stitch it is; the JSON reports `split_stitches` and `untrimmed_travel`. No project file or Ink/Stitch binary required. Options: `--dst <file>`, `--out <png>`, `--thread-color <hex>`, `--width`, `--height`, `--show-jumps/--hide-jumps`. Run after every export to catch fill-direction problems, excessive jumps, and travel stitches before a physical test-sew. |
| `density` | Low / ok / high heat map from the engine's plan. Low = the art's thread coverage (each stitch drawn 0.37 mm wide) under 0.37/0.6, i.e. rows wider than ~0.6 mm where fabric shows; high = needle-penetration hotspots (`--warn` 20, `--error` 35 per mm²). `--cell-mm`, `--out` (PNG: blue low, green ok, red high). |
| `stats` | Return JSON with stitch count, color stops, and estimated runtime. Color stops name the design's own thread colours (the engine's plan draws light thread darker, white as #d8d8d8). A design with nothing stitchable is an `EngineOutputError` (exit 3), not a 0-stitch result. |
| `trims` | `preview trims [--format dst] [--id ...] [--min-jump-mm N]`: every trim, stop, colour change and jump in the plan, with `at_mm`, `gap_mm`, `before`/`after` element ids, `trimmed`, `reasons` (color_change, trim_after, trim_command, stop_after, stop_command, force_lock_stitches, min_jump_stitch_length, collapse_len, or unknown) and `avoid`. Ask it why a trim is there before removing one. Needs the engine from source (`scripts/setup_engine_source.sh`, then `INKSTITCH_SRC_PYTHON`; `doctor` shows `trace_engine`). |
| `rasterize` | Standalone SVG → PNG conversion via Inkscape (`--svg`, `--out`, `--dpi`). Useful for converting validation-layer SVGs or old previews into a visual. |

### Realistic preview and cap mockup (P7-7)

Both need the Ink/Stitch binary and Inkscape on PATH (the engine exports the PNG through Inkscape).

| Command | Description |
|---------|-------------|
| `realistic` | The engine's own realistic thread render (`png_realistic`, the same picture as `export zip --png-realistic`, thread palette applied), cropped to the design, on the fabric colour. `--out <abs.png>`, `--dpi` (default 300), `--fabric-color #RRGGBB` (default: context `garment_color`, else the document's page colour, white), `--id` (repeatable). Payload: `size_px`, `design_mm` (render size, within ~0.2 mm of the stitch extent). An empty design is an error, not a blank PNG. `--raised` shades the 3D puff parts (what `tools puff` recorded) so they look raised, with a margin (`margin_px`) for the shadow; `raised: false` plus `warning` when there is no puff (G-1). |
| `cap-mockup` | The design on a cap front, for showing a customer. Renders twice (on black and on white) to recover the thread's alpha, then wraps the render onto a drawn cap by arc length, as a cap frame sews it: a 60 mm wide design shows 58.9 mm across, and the part above the upright front rounds back over the crown. `--cap-style structured\|unstructured\|trucker\|beanie` (default: context `cap_style`), `--cap-color` (context `cap_color` / `garment_color`), `--bill-gap-mm` (context `cap_bill_gap_mm`, else 12.7), `--show-limits/--no-show-limits` (dashed red sewable box from the cap limits; on by default when the project has cap context), `--elevation` (view angle, default 12°), `--px-per-mm` (4), `--dpi` (254), `--id`. Payload `findings` are the cap size checks (`cap_height`, `cap_width`, `cap_bill_gap`) for the rendered size. The cap is a picture, not a measurement: use it to show placement and scale, and `preview stitch-sim` / `validate` to judge the stitching. ~15 s. 3D puff parts are shaded raised (payload `raised`); `--flat` turns it off. |


## Export

Produce machine-format embroidery files via the Ink/Stitch `output` and `zip` extensions.

**Automatic knockout (P8-5b).** `export file`, `zip`, `worksheet` and `preview generate`, `stats`, `realistic`, `cap-mockup` hand the engine a copy of the design in which every fill under a later covering fill is trimmed, leaving a 0.5-0.8 mm underlap (the fabric's overlap margin held to that range); the design itself keeps its shapes. Satins don't count as covers. A cut that would make a hole inside a fill is not made (listed under `knockout.left`; `tools auto-knockout --verify` decides those with the engine). The payload's `knockout` lists `changes` and `left`, or says `off`. Opt out with `--knockout false` or `--overlay`, or per fill with `data-cli-overlay="true"` on it.

| Command | Description |
|---------|-------------|
| `formats` | List the formats `export file` can write (from pyembroidery; read-only ones are in `schema list-machine-formats`: dst, pes, jef, vp3, exp, u01, pec, xxx, tbf, gcode, csv, json, svg, png, txt) |
| `file` | Export to a single file (`--format <fmt> --out <abs>`); `--id` (repeatable) exports only those elements — every id must exist, or it refuses (Ink/Stitch would export the whole design). Trims and color changes survive in DST, PES and JEF (P1-5: every planned one, at the same point; PES adds a trim before each color change; DST carries no thread colors). JEF stores a trim as three zero-length jumps — to decode a JEF yourself use `pyembroidery.read(path, {"trims": True, "trim_at": 3, "trim_distance": None})`, the default reader loses trims and invents one per long stitch. The output is decoded before it is written; the payload's `stitches` is the count read back from the file. `long_stitches` (`count`, `longest_mm`, `over_max`) says how many are over 8 mm and how many the machine cannot sew as one: run `validate lint` when `count` is not 0. If the engine produced nothing usable (e.g. no stitchable objects) it fails with `EngineOutputError` (exit 3) quoting Ink/Stitch's reason, and no file is written. The payload's `engine_check` holds Ink/Stitch's own warnings for what was exported (troubleshoot over the same selection) — **read it**: exit 0 and a plausible stitch count do not mean the design is right (a one-rail satin exports as a straight run, reported only as "Too narrow satin"). Issues with `harmless: true` need no action (`harmless` counts them): a lettering satin without rungs whose rails pair square, which sews the same with rungs drawn in. It never blocks; `--no-engine-check` skips it, `--require-gate` blocks on errors instead. |
| `stitch-map` | `export stitch-map --out <abs.json> [--format dst] [--file <abs.dst>] [--plan] [--id ...]`: which element every record of the machine file came from. `machine[i]` is record i as pyembroidery reads the file: `[x_mm, y_mm, command, element]`; `elements[]` has id, type, stitches, first/last record, bbox. `aligned: false` means not every record could be matched (the map says where). Needs the engine from source, like `preview trims`. |
| `zip` | Export multiple formats together (`--formats dst,pes,jef --out <abs.zip>`); add `--png-realistic` (the engine's realistic thread render, `*_realistic.png`; needs Inkscape on PATH), `--svg`, `--threadlist` for bonus contents. `--png-simple` adds the engine's simple line render (`*_simple.png`, also needs Inkscape; `--png-simple-line-width-mm`, default 0.3); `--dpi-realistic` / `--dpi-simple` set render resolution (default 300). `--x-repeats N --x-spacing-mm D` lays out N copies D mm apart, `--y-repeats` / `--y-spacing-mm` the rows (defaults 1 and 100, as the engine; y spacing does nothing with one row). The archive is checked to hold every requested format (`files` in the payload), else `EngineOutputError`. Also carries `engine_check` (whole design) and `long_stitches`, same as `file`. |
| `worksheet` | One-page operator PDF (P7-6): see "Production worksheet" below. `--out`, `--format`, `--title`, `--spm`. |


### Production worksheet (`export worksheet`, P7-6)

`export worksheet --project <p> --out <abs.pdf> [--format <fmt>] [--title <name>] [--spm 800]` writes a one-page A4 PDF for the machine operator: the design drawn to scale inside its hoop or cap frame, size (mm and in), stitches, colours and colour changes, trims, run time at `--spm`, the file format, fabric, backing, and a thread-order table (swatch, name, number, brand, hex, weight, stitches per thread, a blank box for the needle position), then ruled notes and a sign-off.

* **Thread weight and needle size** stand in a box at the top (T-1), e.g. "40 weight for threads 1 and 2, 60 weight for thread 3 / 65/9 for the whole design". They come from `document set-thread-weight`, else from a weight written in `set-context --thread` ("60wt polyester"), else they are picked from the design. Read `thread_use.warnings` in the payload: when the stitches are not spaced for the weight on the sheet, it says to run `set-thread-weight` and export again. The PDF does not print that warning.
* **Every count is the engine's.** Stitches, trims and colour changes are decoded from the machine file `output` writes in `--format` (default: the project's machine target, `document set-machine-target`), so they are what the machine shows; the payload also has `plan_stitches`, the engine's plan count before the format's locks and splits. Size, thread order and thread names come from the engine's Thread List extension.
* **Thread names need a palette.** Without `document set-palette` only hex colours print and `notes` says so; with one, names and numbers are the engine's own palette matches (the same the PES/JEF writers carry).
* **Frame:** a cap on a `standard` / `wide-angle` cap frame (`set-context --cap-frame`) shows the cap frame's sewing area (cap.py limits); anything else shows `session.hoop` (`document set-hoop`). A hoop fit is checked either way round; a design that does not fit is flagged on the sheet and in `notes`.
* **Fabric and backing** come from `session.context`: `fabric` (the fabric preset), `material`, `stretch`, `thread`, `hoop_tension`, `cap_style`, and `stabilizer` for the backing. What is not recorded prints as a blank line to write on and is listed in the payload's `missing`.
* **Knockdown thread:** when the design has a `tools laydown`, thread 1 prints as "Knockdown (match fabric)" with a note to sew it in a thread matching the garment, whatever colour is shown (`role: knockdown`); if it shares the first art thread, that row says "+ knockdown" (`role: knockdown+art`).
* Payload: `{out, bytes, title, date, format, width_mm, height_mm, stitches, plan_stitches, trims, color_changes, stops, jumps, spm, run_minutes, thread_palette, threads: [{index, name, number, manufacturer, hex, stitches, role?}], frame: {kind, name, width_mm, height_mm, cap_style, fits}, fabric, backing, intent, missing, notes}`. Per-thread `stitches` is left out (with a note) when the file's colour blocks do not line up with the thread list.


## Schema

Introspect the param schema (cached at install time from Ink/Stitch's element classes and INX templates).

| Command | Description |
|---------|-------------|
| `list-stitch-types` | List all assignable stitch types |
| `get-stitch-type` | Full param schema for one stitch type: name, type, default, min/max, enum, gui_text, description |
| `get-extension` | Full INX-style schema for any Ink/Stitch extension |
| `list-commands` | All available visual commands |
| `list-machine-formats` | All export formats with reader/writer flags |
| `extract` | Re-mine the param schema from the Ink/Stitch source by AST (`--source`; `INKSTITCH_SOURCE` env var). The schema is cached; run this after updating the engine source. |

Pass `--refresh-schema` on any command to rebuild the cache (also runs automatically when the resolved Ink/Stitch binary version or hash changes).


## Session

Undo / redo / history. Up to 50 levels, on a design of any size. One command is one
undo, whatever it did. Large undo content is kept in `.undo/` next to the project: move
that folder along with the project file.

| Command | Description |
|---------|-------------|
| `status` | Current SVG path, history cursor, dirty flag |
| `undo` | Undo the last command (`--steps N` for multiple) |
| `redo` | Redo the last undone operation |
| `history` | Show undo history (`--limit N`, `--json`) |
| `reset` | Drop history; current SVG state is retained |
| `checkpoint create` | Flag a durable state: `-m "why it matters"`, `--at <history-entry-id>` for an older state (default current). The state is materialized to a content-addressed SVG snapshot in `.checkpoints/` next to the project the moment it is flagged — after that it survives history-ring eviction, resets, everything short of deleting the folder |
| `checkpoint list` | All flagged states with annotations and hashes |
| `checkpoint restore` | Swap a flagged state back in (`--id`). Recorded as a NORMAL history entry — restore is itself undoable, so flagged states behave like branches to hop between, never rollbacks |
| `checkpoint annotate` | Update a checkpoint's annotation (`--id`, `-m`) |
| `checkpoint delete` | Remove a checkpoint (snapshot file is kept while other checkpoints share its content hash) |

Checkpoints exist because undo history is a 50-entry ring of diff patches —
old states become unreconstructable through eviction and structural drift.
Flag states **while they're current** (or still recent); `--at` on an evicted
entry fails with a clear error, by design. `tools auto-run`/`auto-satin`
take an automatic checkpoint before rewriting the document (pruned to the
newest 5 autos; user flags are never pruned). In the artifact editor,
right-click any History row → "Flag this state…"; flagged states appear as
annotated thumbnail cards — click to restore, right-click to annotate or
delete.


## Font

Create, import, calibrate, and validate Inkstitch-compatible embroidery font packages from per-letter embroidery files (DST, PES, EXP, etc.). Font commands operate on a font directory directly — no `--project` file required.

| Command | Description |
|---------|-------------|
| `fonts` | List the 140 fonts shipped with the installed Ink/Stitch binary (name, mm size, glyph count, scale range) |
| `compose` | Compose text from a pre-digitized Ink/Stitch font into the design as one labeled group of finished satin/stroke elements — layout, not digitization (Ink/Stitch's own lettering sets the text, a few seconds per call, for shipped fonts and font folders alike, so letter case, ligatures, right-to-left text, clips and commands come out as the engine sews them; only without an engine, or when it cannot read a font folder, is the text laid out here one character at a time, and then a warning says why). `--font <shipped-name or dir>`, `--text` (\\n = newline), `--color #rrggbb` (one thread colour for the group; default is the font's own), `--height-mm` (scales GEOMETRY only — satin params are physical mm, which is why fonts carry min/max scale limits; violations become warnings), `--at-mm x,y` baseline start, `--tracking-em` (extra space between letters; default 0, the font's own spacing), `--trim none\|glyph\|word\|line`. A character the font lacks is left as a space and named in `warnings`. A custom font flagged auto_satin wants `tools auto-satin` over the group afterward (the payload says so). |
| `batch` | One machine file per name, each fitted to a size box (P6-1). The lettering is Ink/Stitch's own Batch Lettering (`lib/extensions/batch_lettering.py`), which takes one scale for the whole batch, so every name is measured first and then rendered at the largest whole-percent scale whose decoded size fits, stepping down 1 % if pull compensation makes it a hair over. `--font` (shipped directory or name), `--names` (.txt one per line, or .csv with a header; `--column`), `--max-width-mm` / `--max-height-mm`, `--out-dir` (files `NNN-<name>.<fmt>`), `--formats dst,pes,svg,...`, `--align`, `--trim off|line|word|glyph`. A name that fits only below the font's min_scale is sewn at the minimum with `fits: false` and a warning (satin params are physical mm, so the font can't shrink past its range). Payload: per name `scale_pct`, `width_mm`, `height_mm`, `stitches`, `fits`, `files`; `all_fit`. A character the font lacks gets `missing_glyphs` and `fits: false` (the engine sews the font's default glyph in its place without an error). For every name that doesn't fit, `--suggest N` (default 3, 0 = off) lists `suggestions`: shipped fonts that reach the box inside their own range with every glyph, same style keywords first, then the tallest letters; the top one is rendered and measured by the engine (`suggestions[0].verified`). | **`--template design.svg`** (P6-8): every file is the design plus the name — the engine renders each name into the design along its path labeled `batch lettering`, or along a line it adds centred under the art, `--gap-mm` (default 4) below it and the box width + 20 mm long, placed before the art so the name sews first (cap order: bottom up). The template must be a px-unit document (viewBox = width/height at 96 px/in). Names are still fitted alone; rows gain `design_width_mm` / `design_height_mm` / `design_stitches` and the payload a `template` block. A name wider than the path is an error (the engine would silently wrap it from the far end). SVG output has the engine's glyph transforms baked, so lint and the editor read it right; recolor it with `brand apply` (fonts are black) and export with `colorway export`. **`--height-by cap`** holds the font's capital height (an `H`) to `--max-height-mm` instead of each name's full height, so descenders don't shrink one name of a set (rows add `cap_height_mm`; the descender sews below the box). Worked example: docs/evidence/P6-8/run_gate.py.
| `suggest` | Quick look (P6-2), no rendering: which shipped fonts sew `--text` inside `--max-width-mm` / `--max-height-mm` within their scale range. `--like <font>` checks that font first (`needed_scale`, `limited_by: box|font_min|font_max`, `missing`) and ranks by its style keywords; technique fonts (applique, cross stitch, multicolor, ...) are left out unless `--like` is one. `--count`. Width is estimated from font.json advances and kerning (the font SVG's glyph edges where font.json has none): median 1.7 % wider than the sewn file, -6 % to +14 % over 21 fonts (docs/evidence/P6-2), so suggestions keep a 7 % width margin; use `font batch` for the real size. |
| `align` | Baseline and spacing for letters digitized one file at a time (P6-7); `font import --align` runs it after importing. Each letter is placed by its shape against heights measured from the font's own letters: flat feet on the baseline, flat tops on the cap/x-height line, round letters centred on their band, g/p/q/y hung from the x-height, j level with i, accented letters level with their base letter; anything else is left in place and listed under `kept`. Then the same gap between every pair of letter boxes (`--gap-mm`, default 0.097 × cap height), word space 0.42 × cap height, and kerning pairs (`"a b"`) that take back `--kern-closure` (default 0.459) of the extra room two facing profiles leave. Defaults are medians over the shipped fonts (docs/evidence/P6-7). `--no-baseline`, `--no-spacing` (default for fonts with a `script` keyword), `--dry-run`. Replaces the font's kerning pairs. Hanging numerals can land up to ~1.2 mm off: check them and fix with `set-baseline`. |
| `init` | Create a blank font directory (SVG skeleton + `font.json`) |
| `import` | Import per-letter embroidery files into a complete font package. Key options: `--bx-file` for Embrilliance BX baseline extraction; `--baseline-method bbox-bottom\|last-stitch\|reference-letter`; `--script` for connecting script fonts; `--advance-padding` for extra spacing. |
| `set-baseline` | Per-glyph vertical shift correction (`--char`, `--shift-mm`). Positive = up. Cumulative; stored in `font.json["baseline_overrides"]`. |
| `add-glyph` | Add or replace a single glyph from an embroidery file |
| `remove-glyph` | Remove a glyph from an existing font |
| `set-advance` | Override one glyph's advance width (`--char`, `--value` in SVG px) |
| `set-field` | Set any `font.json` field (name, description, keywords, etc.) |
| `info` | Show font metadata, glyph inventory, and advance widths |
| `preview` | Regenerate `preview.png` for an existing font |
| `render-test` | Render a phrase to a large PNG for visual advance-width inspection (`--phrase`, `--output`, `--guides` draws each advance, `--baseline`, `--xheight`) |
| `validate` | Validate all glyphs: missing characters, advance widths, SVG structure |
| `adjust-advances` | Bulk-adjust advance widths: `--padding PX` adds to every advance, `--scale F` multiplies first, `--chars a,b,c` limits it, `--dry-run` shows the change. |
| `import-bx-pack` | Batch-import a whole Embrilliance BX pack + matching EXP/DST directories |
| `import-sheet` | One digitized alphabet sheet (a single machine file with every letter) to a font, stitch for stitch: split at its trims, letters grouped into rows, baselines from flat-bottomed letters. `--sheet`, `--chars` (in sewing order), `--name`, `--output-dir`, `--size-mm`, `--ttf` (space the letters like the source typeface), `--keep-split`. |

## Brand

Brand profiles (P6-3): a brand's threads, lettering fonts, default size box and project context, saved as JSON in `$XDG_CONFIG_HOME/cli-anything-inkstitch/brands/`.

| Command | Description |
|---|---|
| `create` | `--name`, `--thread "Name=#RRGGBB[@NUMBER]"` (repeatable; no number gets `B<n>`), `--catalog-thread "Madeira Polyneon:1743"` (a shipped palette's thread by number), `--font-primary` / `--font-secondary` (shipped directory or display name, e.g. `TT Directors`; checked against the shipped fonts when the binary is installed), `--max-width-mm` / `--max-height-mm` (the default box for `font batch --brand`), `--context KEY=VALUE` (keys of `document set-context`, e.g. `cap_style=structured`), `--force`. Two threads of one color are refused: the engine's palette keys threads by color and would keep only one. |
| `list` / `show NAME` | Saved profiles / one profile. |
| `apply` | `--project`, `--brand`, `--ids`, `--dry-run`. Writes the brand's threads as an Ink/Stitch palette (`InkStitch Brand <slug>.gpl` in Inkscape's palettes folder, which the engine reads before its own), snaps every stitched color to the nearest brand thread (same rule as `document apply-palette`), names the palette in `<metadata>` so exports (thread lists) carry the brand thread names and numbers, and merges the brand's context into the project. Undo: one step for colors, one for the context. |

`font batch --brand NAME` takes the brand's primary font and box unless `--font` / a box is given.

## Colorway

Colorways (P6-5): one design in several thread schemes, each exported. A colorway is stored in a brand profile as an ordered thread list, one thread per *slot*. A design's slots are its distinct stitched colors in the order the engine first sews them (document order; fill before stroke unless `stroke_first`; a clone sews its source's color at the clone's place), so a colorway written once fits every design of the brand with that many colors. Run `colorway slots` first to see which color is slot 1.

| Command | Description |
|---|---|
| `add` | `--brand`, `--name`, `--thread REF` (repeatable, slot order): a brand thread's name or number, `PALETTE:NUMBER` from a shipped palette, or `NAME=#RRGGBB[@NUMBER]`; `--force` replaces. The same thread in two slots is allowed (the slots merge); two different threads of one color are refused. |
| `list` / `remove` | `--brand` (and `--name` for remove). `brand show` lists colorways too. |
| `slots` | `--project`. Distinct stitched colors in sewing order, with element ids. Gradients are not slots. |
| `apply` | `--project`, `--brand`, `--colorway`, `--dry-run`. Recolors the design itself (one undo step) and names the colorway's palette in `<metadata>`. Refused when the colorway has fewer threads than the design has slots; extra threads are a warning. `merged_slots` lists slots sent to one thread. |
| `export` | `--project`, `--brand`, `--colorway` (repeatable; default all), `--formats dst,pes`, `--out-dir`, `--threadlist`. Writes `<design>_<colorway>.<fmt>` per colorway from a recolored copy (one engine zip run each); the project is not changed. Each file's decoded stitches and colour changes are in the payload. |

Each colorway's threads are installed as their own engine palette (`InkStitch Brand <brand> colorway <name>.gpl`, named `<Brand> / <Colorway>`), so the threadlist names exactly those threads. DST carries no colors at all, and the engine writes PES v1, which holds only Brother's nearest PEC color, not the thread name: send the threadlist with the files.

## Artifact

The digitizing-artifact correction loop (see `docs/digitizing-artifact-spec.md`): opens a browser editor on the project's design where a human corrects the digitization by direct manipulation (drag satin rail nodes, rungs, fill start/end handles) and chat, while the agent long-polls for feedback and edits the same design through the CLI. All editor manipulations write through the project layer, so history/undo and SHA coherence keep working.

| Command | Description |
|---------|-------------|
| `open` | Open (or resume) the editor session; spawns a detached local server and opens the browser. `--no-browser` to just print the URL; `--reopen` only if the user ended the session from the browser and asked for further review. |
| `poll` | Long-poll for the next human feedback batch (`{objects, manipulation, text}` items). `--agent-reply "msg"` sends a chat reply first. Re-run after each result; queued feedback is never lost. Run exactly ONE poll at a time — the server supersedes older polls when a new one starts (`{"status": "superseded"}`), so never run concurrent polls expecting both to receive feedback. |
| `reply` | Send a chat reply into the editor without polling |
| `ask` | Ask the user a question IN the artifact chat with clickable answer buttons (`--text`, repeatable `--option`). Clicking an option sends it back through the normal feedback queue — follow with `poll`. RULE: any question arising from artifact work MUST go through `ask` (optionally mirrored in the agent's own app) — a decision prompt that renders only agent-side while the artifact sits at "working" reads as a hang to the user, who cannot see that a question exists. |
| `status` | Send a transient progress line to the editor's working indicator ("recomputing the stitch plan…"). Send one before each substantial step while handling feedback — the human sees live narration instead of a static spinner. Not stored in chat. |
| `gate` | Stitchability audit: desynced satin rungs, width limits, self-crossing rails, twist risk (rung-less satin whose rails differ in node count), misplaced fill handles. Fix `errors` before handback; `warnings` are advisory. An editor path edit that leaves a rung-less satin's rails at different node counts gets square pairing rungs added automatically (every 2.5 mm, rails untouched; the edit result reports `rungs_added`), so that twist risk clears without hand-drawn rungs. |
| `end` | End the session (agent-initiated; a plain `open` can revive it) |
| `stop` | Shut down the background artifact server |
| `serve` | The server process itself (`open` spawns it); not for direct use. |

Loop shape: `open` → repeat (`poll` → `status --text "working on it…"` → apply requested edits via `element`/`params`/`commands` or the server edit API, sending `status` updates per step → `poll --agent-reply "what changed"`) → `gate` → `end`. The editor live-reloads whenever the design changes on disk, and its "Stitch plan" toggle overlays the binary's authoritative render (~1.5s after each edit).

### Engine capability warnings

The schema is mined from engine SOURCE, which can be newer than the
installed binary — an option the binary doesn't know is silently stitched
as plain auto fill. Support is MEASURED per binary version (a background
probe renders each fill method vs auto fill; cached). Heed the warnings:
`params set` returns `capability_warning` when a value provably has no
effect on the installed engine, the editor badges those options, and the
gate errors on elements using them (`ignored_fill_method`). If the engine cannot render an element for that comparison, the gate says so with a `fill_method_not_checked` **warning** (with the engine's `reason`) instead of passing it silently. With no binary installed it gives one such warning for the whole design (`object: "design"`, with the unmeasured `ids`).

**Value ranges.** `params set` refuses a value past the engine's own clamp —
the engine would silently stitch the bound instead (fill `row_spacing_mm`
below 0.1, negative fill `pull_compensation_mm`, `repeats` 0, `zigzag_angle`
past ±89…). The bounds are mined from the reading code and cited
(`schema get-stitch-type` shows `engine_min` / `engine_max` /
`engine_clamp_source`). These clamps ship with the package, so they apply
even without the engine source (bootstrap schema). The usual `min`/`max` follow the digitization skill's starting
numbers (e.g. fill `max_stitch_length_mm` 1.5–7, `row_spacing_mm` 0.2–0.6,
satin `zigzag_spacing_mm` 0.3–0.6). A value outside them is legal: it is
written and `range_warnings` says so — treat that as "double-check", not
"wrong".

### Polling discipline (message-loss hazard)

The poll's **stdout IS the human's message**. A poll launched fire-and-forget
(`artifact poll ... >/dev/null &`) that happens to win the feedback batch
**discards what the human typed** — they watch "agent is working…" forever
while nobody has their message. This happened in practice; treat it as the
loop's number-one operational hazard.

- **Always run `poll` as a tracked process you will read the output of** — an
  awaited foreground call, or your harness's tracked background task that
  returns stdout on completion. Never `&` + `/dev/null`.
- **To speak without listening, use `reply` or `status`** — never a throwaway
  poll just to carry `--agent-reply`.
- **Reply == acknowledgment.** Delivery is at-least-once: a delivered batch is
  held unacknowledged until the agent sends a reply (`reply` or the next
  `poll --agent-reply`). If a poll consumes feedback and dies without
  replying, the next poll receives the same items again flagged
  `"redelivered": true` — so always reply after handling a batch, and treat a
  `redelivered` item you've already acted on as a duplicate, not new intent.
- **One poll at a time** (see the `poll` row above): a newer poll supersedes
  the older one, which returns `{"status": "superseded"}` — exit that one
  quietly; the newer poll owns the queue.


## Multihoop

Multi-hoop splitting (P7-8): sew a design larger than the hoop in several hoopings. The project is not changed; everything goes to `--out-dir`.

| Command | Description |
|---|---|
| `split` | `--project`, `--out-dir`, `--hoop` (preset or `WxH` mm; default the project's hoop), `--margin-mm` (keep inside the field, default 0), `--overlap-mm` (least overlap between neighbouring hoopings, default 20; the marks sit in it), `--seam-overlap-mm` (how far the two pieces of a cut object overlap across the seam, default 1), `--fill-seam-overlap-mm` (the same for tatami fills, default 2: rows pull in at their ends; P7-9c), `--seam-stagger-mm` (where a tatami fill crosses a seam, cut it on a staggered line this wide so the row ends don't line up, default 3, 0 = straight), `--stagger-band-mm` (step length along the seam where the rows cross it, default 2), `--parallel-band-mm` (step length where the rows run along the seam, steps straight across, default 10, 0 = straight), `--mark-mm` (cross size, default 6), `--mark-color` (default `#ff00ff`), `--format` (repeatable: export each hooping), `--dry-run` (plan only). |

What it does:

* **Frames.** The fewest hoopings that cover the design with at least `--overlap-mm` between neighbours, spread evenly; sewn in rows top to bottom, each row left to right. `hoops[].move_mm` is how far the fabric moves from hooping 1 (x right, y down).
* **Seams.** One seam per overlap, placed where it crosses the fewest objects. An object that fits one hooping whole is never cut, even when it crosses a seam. Objects that fit no hooping are cut on the seam: fills and running stitch by the knife (curves kept), satins by the engine's own Cut Satin, a ring crossed twice included. `cut` lists every object's pieces; `needs_cut` (dry run) lists what would be cut. Tatami fills are cut on a staggered line instead (P7-9c): golden-ratio band offsets within ±`--seam-stagger-mm`/2, steps along the rows where they cross the seam (each row still meets it once) and straight across in long bands where they run along it, with `--fill-seam-overlap-mm` overlap; payload `fill_seams [{id, axis, seam, crossing_deg, staggered, stagger_band_mm, overlap_mm}]`. Fill travel stays under the rows (0 mm on top measured on round_patch at 150 mm); satins and non-tatami fills are still cut straight.
* **Origin.** Each `hoop_<n>.svg` carries one origin command at its frame centre, so every machine file's 0,0 is the hoop centre. Hoop the fabric for hooping n+1 by moving it `move_mm` relative to hooping 1.
* **Alignment marks.** Two crosses in each overlap, on bare fabric where the overlap has room (`clear_of_stitching`), in their own thread colour. Hooping n sews the marks it shares with later hoopings **last**; hooping n+1 sews the same marks **first**, then stops for the colour change: check its crosses land on the ones already sewn before carrying on, then pull the marks out. `marks[].in_hoop_mm` gives each mark's position in both files.
* **Check.** With `--format`, each file is exported by the engine and decoded; `files[].fits_field` is false (and `warnings` says so) when any stitch lies outside the sewing field around the hoop centre.

The engine reads its own settings (collapse length, min stitch length) from each SVG's `<metadata>`, which is copied into every hooping. A 2 × 2 split of a design that fills its overlaps may leave no bare fabric for the marks: `warnings` names this, and the marks then sit on the stitching.

### Hoops with fixed positions (G-5)

`multihoop positions --hoop-size 100x172 --field 100x100 --out-dir <abs> [--format pes]`: for a long hoop that clips on at two or three places. The fabric stays hooped, so there are no marks. The design sits in the middle of the hoop; the fewest positions that reach all of it are used and each gets its own file, `position_a.svg` (top or left), `b`, `c`. `--positions` (default 3) spreads them evenly end to end; `--offsets -36,0,36` gives them instead. Objects no single position can hold are cut in the overlap, like `split`. Payload: `positions_used`, `position_offsets_mm`, per position `move_mm` and `stitches_from_center_mm`. **Check on the real hoop first**: the offsets are worked out from the sizes, and a machine that centres every design it loads needs each file moved by `stitches_from_center_mm` (PES does not hold the origin).

## Applique

Appliqué (P8-2): a filled shape becomes a piece of fabric. Logic and engine readers: `embroidery/applique.py`.

| Command | Description |
|---|---|
| `convert` | `--ids` (filled paths). Writes a group before the first shape: a **placement line** (running stitch on the outline, then STOP: lay the fabric), a **tack-down** (`--tackdown zigzag`, default, 1.5 mm wide at 1.0 mm spacing, or `run`; then STOP: trim the fabric) and a **cover** satin centred on the outline (`--cover-width-mm`, default 3.4; `--cover-spacing-mm` 0.3; `--pull-comp-mm` 0.3; zigzag underlay). Defaults are the engine's own appliqué font (emilio_20_applique). Every outline of a shape gets the three steps, holes included. `--sequence together` (default: all placements, stop, all tack-downs, stop, all covers: two stops in all) or `each` (two stops per shape, in document order: for overlapping pieces). Placement and tack-down sew in one thread (`--tack-color`, default the first cover's), covers in each shape's fill (`--color` overrides), so no extra colour change. The shapes stay in the document hidden (`display:none`: not sewn); converting them again replaces the earlier conversion. `--cut-file PATH` writes the fabric pieces' outlines as an mm SVG for a cutting machine (`--mirror-cut` for fabric cut face down). A shape too narrow anywhere for the cover is refused; give a smaller `--cover-width-mm`. `tools sequence` never reorders inside the group. Payload: `group`, `fabric`, `outlines`, `stops`, `tack_color`, `elements [{id, step, stitch_type}]`, `fabric_area_mm2`, `cut_file`. One undo step. |
| `remove` | `--ids` (default all): removes the appliqué stitching and shows the shapes again. |

Machine files: DST has no stop code, so its stops are colour changes; PES and others keep a STOP. On a sharp point (a star's tips) a cover as wide as the point fans from one rung; use a narrower `--cover-width-mm` for small stars.

## Gradient

Colour blends in a fill (P8-3), sewn by the engine from an SVG `<linearGradient>` on the element's `fill`. Logic and engine citations in `embroidery/gradient.py`.

| Command | Description |
|---|---|
| `set` | `--project`, `--id`, `--colors` (stop colours in order, `#rgb`/`#rrggbb`, at least two; `none` = a band left unsewn), `--offsets` (0..1 per colour, default evenly spaced), `--angle` (page degrees: 0 = first colour at the left, 90 = at the top; default 0) or `--from X,Y --to X,Y` (document user units), `--method blend\|keep` (default blend: sets `fill_method=linear_gradient_fill`; keep leaves it, e.g. before `blocks`), `--no-underlay`. Re-running replaces the element's gradient (`<id>_blend`). |
| `info` | `--project`, `--id`: the gradient as the engine reads it (stops, units, page angle) with warnings. |
| `clear` | `--project`, `--id`, `--color` (default the first sewn stop): back to a flat fill; drops `fill_method=linear_gradient_fill`. |
| `blocks` | `--project`, `--id`, `--end-row-spacing-mm` (0 = twice the row spacing): the engine's Convert to gradient blocks: solid blocks, two per stop pair, whose rows thin out toward the far stop. Drops `fill_method=linear_gradient_fill` first. |

What to know:

* **Two ways to sew a blend.** `set` (blend) keeps one element; the engine interleaves the stop colours row by row, rows perpendicular to the blend (`inkstitch:angle` is ignored). `set --method keep` then `blocks` gives editable solid blocks with ramped density; the engine notes it may add density mid-blend.
* **The gradient line spans the shape's own outline** (curves flattened), so the first and last stops sit on its edges. Off the bounding box a circle's end colour never went solid.
* **userSpaceOnUse only.** The engine reads `x1..y2` as user-space coordinates (`linear_gradient_fill.py gradient_start_end`); a gradient in the SVG default objectBoundingBox units is read as a 1 px line and sews nearly all one colour. `info` warns about such gradients from other tools; `set` rewrites them.
* **Underlay is the first colour.** With underlay on, the engine sews it in the first stop colour across the whole shape (`fill_stitch.py do_underlay`); `set` warns, `--no-underlay` turns it off. `params set --fill_underlay=false` reaches it too (P8-3a).
* **A gradient on a tatami fill sews only the first stop colour** (`FillStitch.color`). `info` says so.
* **`blocks` must not keep the gradient method:** the engine copies every `inkstitch:*` attribute onto the blocks, and blocks sewn with `linear_gradient_fill` ignore `end_row_spacing` (measured: evenly spaced, no ramp).

## Motif and fishbone

Motif runs and fills (P8-6) and fishbone satins (P8-7). Ink/Stitch has neither, so the CLI places every needle point itself and writes the element as a **manual stitch** path (`stroke_method=manual_stitch`, `force_lock_stitches=true`): the engine sews each node as one needle drop. Each command keeps the geometry it replaced in a `data-cli-source` attribute, so running it again restyles from the original; `session undo` restores the element.

| Command | Description |
|---|---|
| `motif list` | The built-in motifs: `wave`, `zigzag`, `square`, `scallop` (one-sided), `diamond`, `lens` (two passes: out on one half, back on the other, ending where it started), `vine` (leaves alternating sides), `heart` (one-sided), `loop`. |
| `motif run` | `--ids` strokes, `--motif` (default `wave`) or `--motif-from ID` (a drawn path: its first-to-last chord is the repeat direction and length, its nodes the needle points; it is left in place, so delete or hide it), `--length-mm` (repeat, default 5, stretched so whole repeats fit), `--width-mm` (band across the line, default 3), `--flip` (other side), `--max-stitch-mm` (split longer motif strokes, default 3), `--bean N` (the engine's bean_stitch_repeats), `--dry-run`. The motif is bent along the line point by point; a `warning` says when the line bends tighter than half the band (the motif folds on the inside). |
| `motif fill` | `--ids` filled paths (or a `<id>_motif` group to redo), `--motif` (default `diamond`), `--motif-from`, `--length-mm` (5), `--width-mm` (4), `--row-spacing-mm` (default the width: rows touch), `--angle`, `--stagger` (fraction of a repeat every other row shifts, 0.5 = brick), `--edge/--no-edge` (default on: each ring of the outline is run round the first time the needle reaches it), `--max-travel-mm` (longest run along the edge between pieces, default 30; further apart they become separate paths with a trim), `--keep-fill` (keep the shape under the motifs), `--dry-run`. Writes a group `<id>_motif` of manual stitch paths in the shape's colour, `trim_after` on all but the last; nothing ever travels across the open fill. |
| `fishbone apply` | `--ids` satin columns, `--spacing-mm` (along the centre between consecutive stitches, which alternate sides; default 0.4), `--angle` (tilt from square across, default 40) or `--overlap-mm` (how far past the centre each stitch reaches), `--underlay/--no-underlay` (edge walk 0.4 mm inside each rail, default on), `--reverse` (tilt towards the rails' start), `--dry-run`. |

Fishbone geometry: each stitch runs from one edge to `overlap` past the centre, and the move back out to the other edge lies exactly on the next stitch, so it is hidden. That fixes `tan(angle) = spacing / (2 × overlap)`: give one of angle and overlap. Each side gets a stitch every 2 × spacing, laid twice from its edge to the centre, crossing the other side's in a narrow braid (the vein). No stitch is longer than a little over half the width (over 7 mm adds a `warning`): about half a satin's on the same leaf. Within two tilts of a square end the tilt ramps to square across, so nothing fans into the end; pointed ends need no ramp. Rails and rungs pair the engine's way (rung crossings, node pairs on a two-rail satin, reversed rail turned round).

## Knots

French knots (G-4): small raised rosettes, thread wound round a dimple in layers, each a manual stitch path sewn as given.

| Command | Description |
|---|---|
| `knots run` | Along each stroke in `--ids`, one at both ends, `--spacing-mm` apart (default 5). `--keep-line`. |
| `knots fill` | Scattered in each filled shape, at least `--spacing-mm` apart (default 4) and wholly inside; `--seed` for another scatter, `--keep-fill`. |
| `knots place` | Single knots: `--at X,Y` in design mm (repeatable), `--color`. |

All: `--size-mm` (2.5; 1.5-6), `--layers` (2; more stand higher), `--trims/--no-trims` between knots, `--dry-run`. `run` and `fill` make a group `<id>_knots`; give that id to redo it.

## Photo

Photo stitch (P8-8), thread painting (P8-9), engraving (P9-2m) and sfumato (G-7). Needs the `trace` extra. Recipes and how to read `--check`: recipes.md "Photo stitch and thread painting".

| Command | Description |
|---|---|
| `stitch` | Each pixel one thread at one coverage level; each region a tatami fill whose row spacing gives its coverage (measured on the engine's plan), underlay off, one group per thread, lightest first, then the engine's Jump to Trim. `--image`, `--width-mm`/`--height-mm`, `--gray` (one thread) or `--thread-count N` / `--threads "#..,#.."` / `--palette NAME`, `--fabric` (colour between sparse rows), `--levels`, `--angle`, `--blur-mm`, `--min-area-mm`, `--min-width-mm`, `--preview PNG` (the model's prediction), `--check PNG` (the engine's render, with `check.fidelity`), `--no-trims`, `--svg-out`, `--force`. |
| `engrave` | One thread in parallel rows, one unbroken line joined along the picture's edge (no jumps, no trims): each row is a satin where the photo is dark, narrowing, then a zigzag opening up, then a running stitch where it is light. Written as one manual-stitch path the engine sews node for node (forced tie-in/off). `--image`, `--width-mm`/`--height-mm`, `--thread` (default black on light fabric, white on dark), `--fabric`, `--pitch-mm` (1.6; 0.8-4: the lightest tone is 0.37/pitch covered), `--angle` (0 = rows across), `--gamma`, `--blur-mm`, `--min-swing-mm` (0.5), `--satin-step-mm` (0.2), `--run-mm` (2), `--pull-comp-mm` (0.15, whole swing), `--join frame|trim` (trim: each row its own piece and trim, no edge border), `--remove-background` (subject only: transparency, else a plain surround; pieces trimmed by the engine's Jump to Trim; a `warning` when no surround is found), `--background-tolerance` (Delta-E, 12), `--preview`, `--check` (render, plan stitches, `fidelity`; the render shows the needle's swing, so it reads darker by the pull), `--svg-out`, `--force`. Payload: `rows`, `pieces`, `join`, `background` (none/alpha/surround), `subject_share`, `trims_added`, `needle_points`, `longest_stitch_mm`, `row_share` (satin/zigzag/run share of row length), `coverage_range`. |
| `sfumato` | A photo drawn by wandering running lines (G-7): each thread one or more meandering lines, close where the photo needs that colour and open elsewhere; shades cross and blend, light first, dark on top, with no rows or edges to see. `--colors` (default 6, picked from the photo) or `--threads`, `--gray`, `--fabric`, `--density` (0.4-1.6), `--remove-background`, `--seed`, `--preview`, `--check` (engine plan and Delta-E against the prediction). From about 100 mm wide, faces 150 mm or more; dense in the darks (`needle_holes_per_mm2`), so a stable fabric and firm backing. |
| `paint` | Like `stitch`, but up to two threads stack per pixel, each thread at its own angle (180/N apart) so the layers cross and mix; `--follow-direction` runs each region's rows along the photo's strokes. |

## Regress

The planner regression suite (`regress run` writes a results JSON and contact sheets; `compare` exits 1 on a regression).

| Command | Description |
|---|---|
| `run` | Run the cases sequentially: `--results FILE`, `--quick` (about six cases), `--only a,b`, `--cases FILE` (private cases kept outside the repo), `--versus` (only the planner-versus-contender cases), `--list`, `--no-sheets`, `--keep-work`. |
| `compare` | `compare BASE NEW`: regressions are a multi-pass column increase, a new untrimmed move over 3 mm, a longest stitch over 8 mm (when worse), more trims. `--accepted`, `--out`, `--json`. |
| `versus` | Our planner next to the contender, per case, from a `run --versus` results file: stitches, trims, untrimmed moves over 3 mm, longest stitch, time. |
| `census` | Letter census: every letter and digit of a fixed font list planned as satin at 8 and 15 mm (plan-level, minutes), per-letter faults (`filled`, `folds`, `pinch_clusters` (fold groups deeper than a joint overlap: knots, not seam touches), `bare_pct`, `off_pct`, `piled`, `seams`, `fans`, `travel_mm`) checked against the ratchet file `regress/census_baseline.json`; exits 1 and names each letter that got worse. `--fonts`, `--sizes`, `--chars`, `--sheets DIR` (contact sheets, worse letters framed red), `--out`, `--update` (take improvements and new letters; plans every letter at nine tiny input nudges, a tripwire: since P1-27a the planner plans every letter the same under them, and the ratchet holds each letter's worst value over them), `--envelope` (the same without updating), `--accept-worse` (re-baseline), `--baseline`, `--jobs N` (worker processes, one font and size each; default one per CPU, `1` plans in turn; same result). Also fails any joined letter that folds, and lists each fill fallback with its reason. Faults include `micro` (columns under 0.5 mm long). |

## Editor

The browser embroidery editor both sites run (`editor/`, built copy in the package). Built on tatami.ninja by Anam Ahmed, used with permission; not under this repository's license (`editor/NOTICE.md`).

| Command | Description |
|---------|-------------|
| `install` | ED-1: write the built editor into a site's folder: `--out DIR`, `--base /studio/` (its address on the site), `--site F` (JSON: `name`, `product`, `url`, `title`, `description`, `logo`, `theme`, `notes`; see `editor/README.md`). Run it again after a CLI update: it replaces and removes only files it wrote. Refuses a folder with other files unless `--force`. Payload `files`, `changed`, `removed`. |


## MCP server

`mcp serve` runs every command as an MCP tool on stdio (`pip install -e '.[mcp]'`, `mcp>=2.3`). Claude Desktop / Claude Code config:

```json
{"mcpServers": {"inkstitch": {"command": "cli-anything-inkstitch", "args": ["mcp", "serve"]}}}
```

| Command | Description |
|---|---|
| `serve` | `--transport http` serves Streamable HTTP at `http://HOST:8765/mcp` (`--host`, `--port`, `--path`) for remote agents; any non-loopback `--host` needs `--token` (or `INKSTITCH_MCP_TOKEN`), sent as `Authorization: Bearer`. Paths in calls are paths on the serving machine. Global `--project` / `--inkstitch-binary` become every call's default. `--groups document,params,export` exposes a subset, `--exclude tools_puff` drops tools, `--timeout` (600 s) kills a hung call, `--no-images` stops attaching images, `--cwd` sets where relative paths resolve. |
| `tools` | The tools `serve` exposes with their input schemas (`--names-only`; same `--groups` / `--exclude`). |

Tool names are `<group>_<command>` with `-` as `_` (`tools auto-satin` → `tools_auto_satin`, `session checkpoint create` → `session_checkpoint_create`). Arguments are the flags without the dashes (`--width` → `width`, `--id` → `id`; repeatable flags take arrays); a flag that stores a value is keyed by the flag (`no_engine_check: true` passes `--no-engine-check`); positional arguments by name (`validate_decode {"path": ...}`). `project` is the project file for both the global and the command's own `--project`. `params_set` takes engine params as `extra_options: {"row_spacing_mm": 0.3}`. Unknown keys are refused with the accepted list.

A call runs the CLI with `--json` and returns its body (text and structured content). A failing command returns isError with the CLI's error body, stderr and exit code. Image files a successful payload names (`preview stitch-sim`, `--raster` PNGs) come back as images, up to four. Each call is one history entry, so `session_undo` reverts it. `artifact serve` and the `mcp` group are not tools. Resources: each skill as `skill://<name>` and its reference files as `skill://<name>/references/<file>`.

Each tool carries `readOnlyHint` / `destructiveHint`, worked out from what the command's code writes, not its name. Read-only tools (describe, info, get, list-*, stats, schema) change no file. Tools that change the design are destructive (undo still reverts them). Exports and previews with an output option are additive. `mcp tools` shows each tool's `annotations` and the write that decided it (`effect`).

`batch` runs several calls on one project all or nothing, as one undo step: `{"project": P, "calls": [{"tool": "params_set", "arguments": {...}}, ...]}`. A failing call restores the project and SVG exactly and names the call. Exports, font and library writes, `session_*` and `document_open` are refused in a batch.

## Doctor

| Command | Description |
|---|---|
| `doctor` | One check list, each `ok` / `warning` / `error` with a `fix`: engine binary and version; param schema (a "bootstrap" warning means no extension schemas and params from packaging time: run `schema extract`); `DEBUG.toml` / `DEBUG.ini` left beside the engine (the engine exits on a DEBUG.ini; a DEBUG.toml can stall a headless run); Inkscape (only realistic renders and `--raster` need it); the `mcp` package. `--smoke` exports a 20 × 10 mm fill and checks the DST really holds it. Exit 1 on any error. |
