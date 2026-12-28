---
name: "cli-anything-inkstitch"
description: >-
  Drive cli-anything-inkstitch, the command-line tool that digitizes machine embroidery with the Ink/Stitch engine: open an SVG (or a PNG logo, photo, machine file or Chroma .rde), assign stitch types and parameters, validate, preview, and export DST/PES/JEF/EXP/VP3. Use it whenever a task touches embroidery files or digitizing, such as turning artwork into stitches, changing stitch settings, checking or decoding a machine file, lettering and fonts, caps, puff, appliqué, multi-hoop or colorways, even if the user never names the CLI. Holds the workflow, the rules agents trip on, and an index of every command (full flags in references/commands.md).
---

# cli-anything-inkstitch

A stateful CLI for machine-embroidery digitization. Ink/Stitch has no command
line for the digitizing step, so this tool writes the `inkstitch:*` attributes
onto SVG elements itself (lxml) and hands the SVG to the Ink/Stitch binary for
everything that needs stitch math: the stitch plan, previews, geometry tools
and machine-file export.

Companion skills (read the one that fits before choosing numbers):

| Skill | Read it when |
|---|---|
| `embroidery-digitization` | choosing a stitch type or any param value, or a preview looks wrong |
| `cap-digitizing` | the design goes on a cap or beanie |
| `3d-puff` | the design (usually cap lettering) is raised with foam |
| `chroma-rde-import` | the input is a Melco/Chroma `.rde` file |

Files in this skill: `references/commands.md` has every command's flags,
defaults and payload fields; `references/recipes.md` has worked sequences
(Illustrator prep, font import, overlaps and knockouts, wide satins, puff,
photo stitch and engraving, before/after evidence).

## Setup

```bash
# From the repository (the PyPI release, 0.1.3 of May 2026, predates most of
# the commands below):
pip install -e '.[dev]'                 # or: pip install 'cli-anything-inkstitch[trace,satin]'
cli-anything-inkstitch --help
```

- Python 3.10+. Extras: `trace` (vtracer, numpy, scipy) for `document
  import-image`, `tools digitize-lineart` and `photo`; `satin` (shapely,
  fonttools, svgelements) for `tools text-to-satin` / `shapes-to-satin`;
  `mcp` for `mcp serve`.
- The Ink/Stitch binary (built against 3.3.0) is found, in order, from
  `--inkstitch-binary`, `INKSTITCH_BINARY`, the project's
  `session.inkstitch_binary` (`document set-binary`), `inkstitch` on PATH,
  then the usual install path (Linux:
  `~/.config/inkscape/extensions/inkstitch/bin/inkstitch`). Commands that
  need it exit 3 when it is missing; `validate decode` and `preview
  stitch-sim` never need it.
- Realistic renders (`preview realistic`, `cap-mockup`, `generate --raster`,
  `export zip --png-realistic`) also need Inkscape on PATH.
- If payloads carry a `schema_warning` about the "built-in bootstrap schema",
  run `cli-anything-inkstitch schema extract` once: it mines all stitch types
  and params from the engine source (`./inkstitch` in the repository, or
  `INKSTITCH_SOURCE`). The bootstrap carries the params mined
  when the package was built (all params of its 16 core stitch types), but no
  extension schemas, and it can lag a newer engine.

## How it works

- **The SVG is the source of truth.** The project file
  (`*.inkstitch-cli.json`) holds session settings (hoop, machine target,
  palette, context), a 50-entry undo ring and the SVG's SHA-256. If the SVG
  changes outside the CLI, every later command refuses with exit 2 until you
  re-open it: `document open --project P --svg S --force`.
- **Geometry decides the stitch type as much as attributes do.** A filled
  path becomes a fill, a stroke a running stitch, `satin_column` needs a
  stroke made of two rails (plus optional rungs). `params set --stitch-type
  satin_column` on a bare fill fails; use `tools shapes-to-satin`,
  `fill-to-satin` or `convert-to-satin` to make the geometry.
- **Document order is stitch order.** The first element in the SVG sews
  first. Reorder with `tools sequence` or by editing the SVG.
- **Engine settings live in the SVG's `<metadata>`**, not just the project:
  `document set-collapse-len` and `set-min-stitch-len` write both, because
  the engine reads only the metadata. `document info` shows the values.
- **Prefer px-unit documents** (viewBox = width/height at 96 px/inch). Engine
  tools write px-space geometry; the CLI bakes the correction transforms after
  every run and refuses output that rescaled, but raw `d` data in a mm-unit
  document read by your own code is off by 3.78x. `document open` and `prep`
  print `unit_warning` when this applies.
- **The engine fails silent.** An unknown param value, a command marker the
  engine never reads, or a gap shorter than `collapse_len` all give a valid
  file that quietly ignores your intent. Trust the decoded machine file and a
  render of the whole design over exit codes and stitch counts.

## The workflow

```bash
P=/abs/path/logo.inkstitch-cli.json

# 1. Open, prep, say what it is for
cli-anything-inkstitch document open --project $P --svg /abs/path/logo.svg
cli-anything-inkstitch --json document prep --project $P          # ids, CSS fills, Illustrator rings
cli-anything-inkstitch document set-hoop --project $P --name 100x100
cli-anything-inkstitch document set-context --project $P \
    --material "knit cotton t-shirt" --stretch high --thread "40wt polyester" \
    --stabilizer "medium cut-away" --intent "left-chest logo, washed weekly"

# 2. Look before deciding
cli-anything-inkstitch --json element describe --project $P        # size, position, neighbours, satin width_advice
cli-anything-inkstitch --json schema get-stitch-type --type satin_column

# 3. Assign types, then let the fabric set spacing, underlay and pull comp
#    (one history entry per call; prefer --ids over a loop of --id)
cli-anything-inkstitch params set --project $P --ids bg,leaf --stitch-type auto_fill
cli-anything-inkstitch params set --project $P --id leaf --angle 32       # angles are per shape
cli-anything-inkstitch params set --project $P --id border --stitch-type satin_column
cli-anything-inkstitch document set-fabric knit --project $P          # every typed element; hand-set values kept
cli-anything-inkstitch params auto-split --project $P --dry-run         # satins over 7 mm

# 4. Order and trims
cli-anything-inkstitch tools sequence --project $P --branch --dry-run
cli-anything-inkstitch tools optimize-trims --project $P --dry-run

# 5. Check
cli-anything-inkstitch --json validate lint --project $P            # widths, stitches, small text, hoop, narrow/small fills, gaps, hidden objects, untrimmed jumps, short pieces, travel in sight
cli-anything-inkstitch --json validate lint --project $P --limits shop.json --strict   # a shop's stitch-limits file (zigzag format); --strict fails on any finding
cli-anything-inkstitch document set-limits --project $P --file shop.json              # keep the shop's limits with the project (--clear to drop)
cli-anything-inkstitch --json validate run --project $P --strict    # the engine's troubleshoot
cli-anything-inkstitch --json artifact gate --project $P --engine   # satin pairing, self-crossing, ignored options
cli-anything-inkstitch --json preview density --project $P --out /abs/density.png

cli-anything-inkstitch --json artwork fix --project $P --art /abs/logo.png --out /abs/check.png   # compare with the artwork, fix, repeat until 8 of 10; look at the picture
cli-anything-inkstitch --json validate pull-risk --project $P       # likely pull and puckering on this fabric

# 6. Export and look at what the machine will do
cli-anything-inkstitch --json export file --project $P --format dst --out /abs/logo.dst
cli-anything-inkstitch --json validate decode /abs/logo.dst          # stitches, trims, colour changes, longest thread
cli-anything-inkstitch preview stitch-sim --dst /abs/logo.dst --out /abs/logo-sim.png
```

Every lint and gate finding has `fix` (a command to run), or `fix: null` with `by_hand: true`, and a `fix_note`. Read the fix before running it: `element delete` and `document resize` change the design.

Read the stitch-sim PNG, the whole design and not a crop:

- fill rows run the intended way, with no stray islands at tips;
- dashes are short and local (dark grey: untrimmed thread lying on the
  fabric; light grey: a move with the thread cut);
- no travel curves inside a fill (a compound path with holes);
- scattered small elements are sewn in a sensible geographic order.

A long dash between scattered elements: reorder them (`tools sequence`) or
add `trim_after`. Disconnected sections at a tip: put a `starting_point`
command there (`commands attach --command starting_point --at-x X --at-y Y`).

Undo any step with `session undo --project $P` (`--steps N`); flag a state
worth keeping with `session checkpoint create -m "why"`, because the undo
ring forgets after 50 entries.

## Rules for agents

1. **Put `--json` before the command** (it is a root option) and read stdout.
   Errors go to stderr and, with `--json`, also to stdout as
   `{"error": {"type", "message"}}`. Exit codes: 0 ok, 1 usage or user error,
   2 project/SVG error, 3 Ink/Stitch binary or engine-output error, 4
   validation failure under `--strict`.
2. **Describe before you assign.** `element describe` gives each element's
   size, position, colour name, neighbours and, for satins, `width_advice`
   (running line, satin, split satin or fill, with the command to run).
   Param choices depend on what an element is, not on its fill hex.
3. **Record the context first** (`set-context`, `set-fabric`, cap style).
   Every `element list` / `describe` payload repeats it as
   `document_context`, the cap and fabric tools read it, and the worksheet
   prints it.
4. **Discover params from the schema** (`schema get-stitch-type --type T`),
   never from memory. Flags are the attribute names kebab-cased
   (`inkstitch:row_spacing_mm` is `--row-spacing-mm`); booleans take
   `true/false`. `params set` refuses a value past the engine's own clamp and
   reports `range_warnings` outside the usual range and `capability_warning`
   when the installed engine provably ignores the value.
5. **Batch with `--ids`.** Fifty single `--id` calls fill the 50-entry undo
   ring and evict the state you may need to return to.
6. **Command markers use the engine's names**: `starting_point`,
   `ending_point`, `target_point`, `stop`, `trim`, `ignore_object`,
   `satin_cut_point` (`commands list-types`). Legacy `fill_start`/`fill_end`
   are mapped on input, but don't write them yourself. If moving a marker
   doesn't change the stitch plan, it isn't reaching the engine
   (`commands migrate` upgrades old bare `<use>` markers).
7. **Gaps shorter than `collapse_len` (3 mm) are sewn through**, not jumped:
   the thread lies across the fabric and shows in no jump or trim count. If
   someone sees "strings between letters" in a clean file, this is why (see
   `embroidery-digitization` §8).
8. **Size before params.** An SVG with only a `viewBox` is read as px at 96
   dpi; check `document info` → `root_attrib` for a real `width`/`height`, or
   use `document resize` (which also recalculates width-dependent settings).
9. **Prep imported art.** No elements, or all `unassigned`, usually means an
   Illustrator export: run `document prep` (and `--illustrator-rings satin`
   for stroked outlines that came through as filled rings).
10. **Compound paths with holes** make the fill travel round every hole on
    every row. Use `contour_fill`, or split the holes out as shapes of another
    colour sewn on top.
11. **When a binary tool does nothing**, read `engine_message` in the payload:
    it is the engine's own reason ("Please select at least one satin
    column."). `changed: false` with `engine_metadata_written` means the
    engine only wrote metadata.
12. **Never feed `autorun-underpath` elements back into `auto_run`** (it
    treats them as art and doubles the design); `tools auto-run` strips them
    itself unless `--keep-underpaths`.
13. **`preview generate --raster` shows the design; `preview stitch-sim`
    shows the needle path.** Use the engine's realistic render (`preview
    realistic`, or `generate --render-mode realistic-300`) to judge coverage:
    a needle-path sim draws each stitch 1 px wide and makes any fill look open.
14. **Judge by looking, then by the machine file.** A plausible stitch count
    proved nothing when a satin's zigzag swept across the whole shape. Decode
    the DST (`validate decode`), not only the PES: PES readers turn long jumps
    into trims, DST shows them.
15. **Ask the human inside the artifact editor** when you are in an artifact
    session (`artifact ask`), and follow the polling rules below.

## Artifact editor: polling discipline

`artifact open` starts a browser editor where a person corrects the design by
hand and in chat; the agent long-polls for their feedback. **A poll's stdout
is the person's message.** A poll run as `artifact poll ... >/dev/null &`
that wins the feedback batch throws away what they typed, and they watch
"agent is working" forever.

- Run `poll` as a tracked process whose output you read, one at a time (a
  newer poll supersedes the older, which returns `{"status": "superseded"}`).
- To speak without listening use `reply` or `status`, never a throwaway poll.
- A reply acknowledges the batch. A batch nobody replied to comes back with
  `"redelivered": true`; don't act on it twice.
- Loop: `open` → (`poll` → `status --text "working on it"` → edit →
  `poll --agent-reply "what changed"`) → `gate` → `end`.

## Command index

One line each; flags, defaults and payloads are in `references/commands.md`
under the group's heading. Every command takes `--project` unless noted.

**document**: `new`, `open` (`--svg`, `--force` to resync), `prep`
(ids, inline CSS fills, Illustrator rings), `import-image` (PNG/JPG logo to
traced fills; `trace` extra), `import-machine` (DST/PES/... back to editable
satins, fills and runs, with a re-sew `check`), `import-design` (a design
drawn in the browser editor, stitched by the engine), `info`, `json`, `save`,
`set-context` / `get-context`, `set-fabric FABRIC` (standard, twill, knit,
fleece, towel, cap; reversible), `set-thread-weight` (picks 40 or 60 weight
per colour and spaces the stitches for it; run it last, before the worksheet),
`resize` (scale the elements and recalculate
width-based settings; never scale a stitch file), `set-hoop`, `set-units`,
`set-machine-target`, `set-palette` / `apply-palette` / `list-palettes` /
`list-thread-colors`, `set-collapse-len`, `set-min-stitch-len`, `set-binary`,
`set-reference` (tracing image for the editor only).

**element**: `list` (`--refresh`), `get`, `describe`, `identify`, `delete`,
`clear-params`, `clear-commands`, `ensure-id`.

**params**: `set` / `unset` / `get` / `copy`, `apply-preset` (`--preset cap`
picks the cap preset), `save-preset` / `list-presets`, `save-style` /
`apply-style` / `list-styles` / `show-style` / `delete-style` (one look for a
whole design), `auto-spacing` (satin spacing by width), `auto-split` (split
satins over 7 mm), `auto-short-stitch` (tight inside curves).

**commands** (visual markers): `attach`, `detach`, `list`, `list-types`,
`migrate`.

**tools** (most run the engine; most have `--dry-run`): `shapes-to-satin`
(filled logo to satin columns), `text-to-satin` (TTF/OTF line to satin
columns), `suggest-rungs` then `fill-to-satin` (human-reviewed rungs),
`convert-to-satin`, `convert-satin-to-stroke`, `flip-satin`, `auto-satin`,
`auto-run`, `guide-fill` (rows follow a bending shape), `wide-satins`
(seamless splits or guided fill for wide columns), `sequence` (`--cap`
bottom-up centre-out, `--branch` hidden travel instead of trims),
`optimize-trims` (`--lettering` joins close letters), `letter-spacing`,
`auto-overlap`, `auto-knockout`, `laydown` (knockdown for pile and stretch
fabric), `puff`, `puff-check`, `raise-lettering`, `carve`, `hand-stitch`,
`trapunto` (open fills, travel on the edge), `ripple-fill`, `cutwork`, `cleanup`,
`break-apart`, `review` (problem list with a numbered picture),
`density-map`, `digitize-lineart` (line-art raster to verified running
stitch). Every `auto-satin` run (text-to-satin's routing too) repairs the
pieces the engine's satin cut gets wrong, a dropped column tip or a rung sewn
as a rail, and lists them under `route_repair` in the payload.

**validate**: `lint` (physical limits; cap checks when a cap is set),
`run` (engine troubleshoot, `--strict`), `static` (no binary), `fix`
(auto-fix plus suggestions), `pull-risk` (likely causes of pull and
puckering on the project's fabric), `decode PATH` (what a machine file really holds;
no project or binary).

**artwork** (`artwork` extra): `check` (score 1-10 against the original
artwork, with what differs and where; `--file` for a DST/PES), `fix` (score,
fix, repeat until 8 or 4 tries; `needs_review` says why), `batch FOLDER`
(digitize and report on a folder), `redraw` (clean an AI model's SVG of a
picture for sewing, refused when it changed the picture).

**learn**: `mistakes`, `propose`, `approve N` (only after the user's yes),
`list`, `rollback ID`: defaults learned from what `artwork fix` caught.

**preview**: `stitch-sim` (needle path of a DST/PES as PNG; no project or
binary), `generate` (plan SVG, `--raster`), `realistic`
(`--raised` for 3D puff), `cap-mockup`, `density` (low/high coverage map), `stats`, `rasterize`.

**export**: `file` (`--format`, `--out`, `--id`), `zip` (`--formats`,
`--threadlist`, `--png-realistic`), `worksheet` (one-page operator PDF),
`formats`. Exports trim fills hidden under later fills on a copy handed to
the engine (`--knockout false` turns it off; the design is not changed).

**schema**: `list-stitch-types`, `get-stitch-type`, `get-extension`,
`list-commands`, `list-machine-formats`, `extract`.

**session**: `status`, `undo`, `redo`, `history`, `reset`, `checkpoint
create|list|restore|annotate|delete`.

**font** (works on a font directory, no project): `fonts` (the 140 shipped),
`suggest`, `compose` (shipped font into the design), `batch` (one file per
name, fitted to a box; `--template`, `--brand`), `init`, `import` /
`import-bx-pack` / `import-sheet`, `align`, `add-glyph`, `remove-glyph`,
`set-baseline`, `set-advance`, `adjust-advances`, `set-field`, `info`,
`preview`, `render-test`, `validate`.

**brand** / **colorway**: brand profiles (threads, fonts, size box,
context): `brand` `create`, `list`, `show`, `apply`; thread schemes per design:
`colorway` `add`, `list`, `remove`, `slots`, `apply`, `export`.

**artifact**: `open`, `poll`, `reply`, `ask`, `status`, `gate`, `end`,
`stop`.

**multihoop** `split|positions` · **applique** `convert|remove` · **gradient**
`set|info|clear|blocks` · **motif** `list|run|fill` · **knots** `run|fill|place` · **fishbone** `apply` ·
**photo** `stitch|paint|engrave|sfumato` · **regress** `run|compare|versus`.

**editor** `install`: put the shared browser editor on a site
(`--out`, `--base`, `--site` for its own name, logo and colours).
**doctor** (`--smoke`): engine, schema, engine debug files, Inkscape and
`mcp` checks with a fix for each; run it first on a new machine.

**mcp**: `serve` (every command above as an MCP tool, stdio; `[mcp]` extra),
`tools` (the tool list and schemas). See "MCP server" in
`references/commands.md`.

## More information

- `SPEC.md` (repository root): command surface, project JSON, error model.
- Ink/Stitch docs: https://inkstitch.org/docs/ ; namespace reference:
  https://inkstitch.org/namespace/
- pyembroidery (machine formats): https://github.com/EmbroidePy/pyembroidery
