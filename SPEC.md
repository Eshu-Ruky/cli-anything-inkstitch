# cli-anything-inkstitch — Technical Specification

**Status:** Implementation-ready. v1.0 surface.
**Target reader:** A developer who will build this tool from scratch with no further design input.
**Companion files:** [SKILL.md](skills/cli-anything-inkstitch/SKILL.md) (agent-facing usage doc).

---

## 0. Architecture & Trust Model

### 0.1 Pipeline position

```
cli-anything-inkscape   →   design.svg  (vector geometry, layers, shapes)
         ↓
cli-anything-inkstitch  →   design.svg  (same file, now annotated with inkstitch:* attrs)
         ↓
inkstitch binary        →   output.dst / .pes / .jef / preview.svg
```

The harness sits between vector preparation (Inkscape-side) and stitch generation (Ink/Stitch-side). It owns the **digitization** step that has no existing CLI surface.

### 0.2 What we write directly vs. what we delegate

The Ink/Stitch element classes (`FillStitch`, `SatinColumn`, `Stroke` in `lib/elements/`) read params via `Element.get_param(name, default)` which does `node.get(INKSTITCH_ATTRIBS[name], "")`. Setting these attributes with `lxml` is functionally identical to setting them through the GUI Params dialog — the GUI just writes the same XML.

**Write directly with lxml** (zero binary invocation):
- All `inkstitch:*` namespaced attributes on path/group elements
- Visual command `<use xlink:href="#inkstitch_*"/>` insertions
- Document-level metadata (`<metadata>` elements: `inkstitch:collapse_len_mm`, `inkstitch:min_stitch_len_mm`, `inkstitch:thread-palette`)
- Project JSON state (undo, history, session)

**Delegate to the inkstitch binary** (operations that require actual stitch math):
- `stitch_plan_preview` — needs to compute the stitch path
- All exports (`output`, `zip`) — needs pyembroidery + the stitch pipeline
- `auto_satin`, `auto_run`, `convert_to_satin`, `convert_satin_to_stroke` — geometry rewrites the harness shouldn't reimplement
- `troubleshoot` — runs the validation rules over computed geometry

### 0.3 SVG is the source of truth

The project JSON is an *index* with undo/redo and session metadata. The actual digitization state lives in the SVG file. Never mirror SVG state into the project JSON beyond a checksum + a per-element status snapshot for fast `element list` rendering.

---

## 1. Project JSON Schema

### 1.1 File location and naming

- Suffix: **`.inkstitch-cli.json`** (mirrors `.inkscape-cli.json` from the inkscape skill).
- Referenced by path (`--project foo.inkstitch-cli.json` or `/abs/path/foo.inkstitch-cli.json`); a relative path resolves against the working directory.
- A new project is created via `document open --svg <path> --project <path>` or `document new --project <path>`.

### 1.2 Top-level shape

```jsonc
{
  "schema_version": 1,
  "created_at": "2026-04-26T18:00:00Z",
  "updated_at": "2026-04-26T18:14:32Z",
  "svg_path": "/abs/path/design.svg",
  "svg_sha256": "9f86d081884c…",     // recomputed on every save; mismatch ⇒ external edit warning
  "session": {
    "hoop": { "width_mm": 100.0, "height_mm": 100.0, "name": "100x100" },
    "units": "mm",                     // "mm" | "in"  (display only; XML always stores _mm)
    "machine_target": "dst",           // default export format
    "thread_palette": "Madeira Polyneon",
    "collapse_len_mm": 3.0,
    "min_stitch_len_mm": 0.1,
    "inkstitch_binary": "/Applications/Ink Stitch.app/Contents/MacOS/inkstitch",
    "reference": {                     // `document set-reference` — tracing overlay.
      "path": "/abs/art.png",          // Session-only BY DESIGN: the engine reads the
      "opacity": 0.4,                  // SVG, so a reference must never become a
      "visible": true,                 // stitchable element, gate finding, or export
      "x": 0.0, "y": 0.0,              // artifact. The editor draws it as a local
      "scale": 1.0                     // <image> layer fitted to the document viewBox.
    }
  },
  "elements": {
    // keyed by SVG element @id — populated by `element list --refresh`
    "logo_outline": {
      "tag": "path",
      "stitch_type": "satin_column",   // null until set
      "set_params": ["satin_column", "pull_compensation_mm", "zigzag_spacing_mm"],
      "last_modified": "2026-04-26T18:12:01Z"
    }
  },
  "history": {
    "cursor": 7,                       // index into `entries`; entries[cursor] is current
    "entries": [ /* see 1.3 */ ]
  }
}
```

### 1.3 History entry format

Bounded ring buffer, **max 50 entries**. Older entries dropped FIFO. Each entry stores a *patch*, not a full SVG snapshot.

One CLI command is one entry, however many times it saves on the way (`history.one_command`); its steps are joined (`history.join_patches`), so one `session undo` takes back the whole command. XML over 16 KB is not kept in this JSON: it goes to a gzip file named by its content hash in `.undo/<project file name>/` next to the project, and the patch holds `{"file": "<name>"}` in its place (`history_files.py`). Files no entry names are deleted on the next save. So undo works on a design of any size; move the `.undo` folder with the project to keep its history.

```jsonc
{
  "id": "h_01HW8…",                          // ULID
  "ts": "2026-04-26T18:12:01Z",
  "command": "params set --id logo_outline --stitch-type satin_column --pull-compensation-mm 0.4",
  "scope": "svg",                             // "svg" | "project"
  "patch": {
    "type": "attr_diff",                      // see 1.3.1
    "target_xpath": "//*[@id='logo_outline']",
    "before": { "inkstitch:pull_compensation_mm": null },
    "after":  { "inkstitch:pull_compensation_mm": "0.4" }
  }
}
```

#### 1.3.1 Patch types

| `type` | Used by | `before`/`after` shape |
|---|---|---|
| `attr_diff` | `params set`, `params clear`, `tools flip-satin` | `{ "<qname>": "value" \| null }` per attr |
| `subtree_replace` | `tools auto-satin`, `tools route-fill` (binary rewrites geometry) | `{ "before_xml": "<g…>…</g>", "after_xml": "<g…>…</g>" }` |
| `node_insert` | Visual command insertions | `{ "after_xml": "<svg:use …/>", "parent_xpath": "…", "index": 3 }` |
| `node_delete` | `element delete`, `element clear-commands` | `{ "before_xml": "…", "parent_xpath": "…", "index": 3 }` |
| `document_replace` | commands that rewrite the whole SVG (engine tools, `document set-fabric`, `tools text-to-satin`, …) | `{ "before_xml": "<svg…>", "after_xml": "<svg…>" }` |
| `multi` | several patches in one entry, applied in order and undone in reverse | `{ "patches": [ … ] }` |
| `metadata_diff` | `document set-hoop`, `document set-collapse-len` | `{ "<key>": value }` per field |

`undo` reverses the patch; `redo` re-applies it. For `subtree_replace`, the implementation re-parses `before_xml` / `after_xml` and swaps the parent's child at `target_xpath`'s position.

### 1.4 Element status snapshot

`elements[<id>].set_params` is a denormalized list of which `inkstitch:*` attributes are *currently* present on the element. This is rebuilt by `element list --refresh` (a single `lxml` walk). Agents should treat it as a hint; the SVG is authoritative.

`elements[<id>].stitch_type` is one of:

| Value | Detection rule (matches `lib/elements/utils/nodes.py:node_to_elements`) |
|---|---|
| `auto_fill` | has fill color, fill-opacity > 0, `inkstitch:auto_fill="True"` (or unset — default is True) |
| `legacy_fill` | has fill color, `inkstitch:fill_method="legacy_fill"` (a pre-v4 `inkstitch:auto_fill="False"` is still recognised; the engine converts it only in documents stamped older than svg version 4) |
| `satin_column` | has stroke color AND (`inkstitch:satin_column="True"` OR stroke-width > satin_threshold) |
| `running_stitch` | has stroke color, no satin attr, `inkstitch:stroke_method` unset or `"running_stitch"` |
| `manual_stitch` | `inkstitch:stroke_method="manual_stitch"` (legacy `inkstitch:manual_stitch="True"` still recognised) |
| `ripple_stitch` / `zigzag_stitch` | `inkstitch:stroke_method=<value>` |
| `bean_stitch` | a running stitch with a non-zero `inkstitch:bean_stitch_repeats` (`--stitch-type bean_stitch` writes `1`; there is no `bean_stitch` stroke_method) |
| `ignore` | `<svg:use xlink:href="#inkstitch_ignore">` attached |
| `unassigned` | none of the above (will be skipped during stitch) |

---

## 2. Command Surface

### 2.1 Global conventions

- Binary name: **`cli-anything-inkstitch`** (entry point; `inkstitch-cli` as a short alias).
- Subcommand syntax: `cli-anything-inkstitch <group> <action> [flags]`.
- Mandatory on every stateful command: `--project <abs-path>` (alias `-p`).
- `--json` on every command → machine-readable JSON to stdout.
- Without `--json` → human-readable text to stdout.
- Exit codes: `0` success, `1` user error (bad flag, missing element id), `2` SVG/project error (unparseable, sha mismatch), `3` binary invocation error or engine output that fails its content check (`EngineOutputError`), `4` validation error (when `--strict` is set).
- All error messages go to **stderr**; stdout stays clean for piping.
- File paths may be absolute or relative. A relative path (and `~`) resolves against the working directory at the time of the command (`project.require_absolute`, `os.path.abspath` — collapses `..`, does not follow symlinks); an empty path is exit 1 `error: <label>: empty path`. Everything the project stores (`svg_path`, outputs reported in payloads) is absolute, so a project works from any directory. (Before P1-13 relative paths were refused with exit 1.)
- All commands that mutate write a history entry before returning. `--no-history` suppresses (used internally by `session redo`).

### 2.2 REPL mode

`cli-anything-inkstitch --project /abs/path/foo.inkstitch-cli.json` (no subcommand) enters a REPL. State is held in memory; every command runs against the same loaded SVG; `:save` flushes to disk; `:exit` saves and quits. REPL prompt is `inkstitch> `. REPL preserves the same flag syntax (so transcripts are copy-pasteable).

### 2.3 Command groups

Eight groups, mirroring the inkscape skill's structure where applicable.

| Group | Purpose |
|---|---|
| `document` | open/save/info; document-wide settings (hoop, units, target machine, palette) |
| `element` | enumerate, inspect, identify SVG elements; clear params |
| `params` | **the core group** — set stitch type, set/get individual params, copy params |
| `commands` | attach/detach visual commands (`starting_point`, `ending_point`, `trim`, `stop`, ... — engine names; `fill_start`/`fill_end` accepted as legacy aliases) |
| `tools` | invoke binary-side rewrites: auto-satin, stroke↔satin, flip-satin, auto-route, break-apart |
| `validate` | run troubleshoot extension; static checks (missing required params, unsupported attrs) |
| `preview` | invoke `stitch_plan_preview`; return stats + path to rendered SVG |
| `export` | invoke `output` / `zip` extensions; produce DST/PES/JEF/VP3/EXP/SVG/ZIP |
| `schema` | introspect the param schema (extracted from INX/Jinja templates) |
| `session` | undo / redo / history / status |
| `mcp` | serve every command as an MCP tool (§2.20) |

Total: 10 groups. Detailed surface follows.

---

### 2.4 `document` group

```
document new        --project <abs>  --svg <abs>  [--hoop <name>|--hoop-mm WxH]
document open       --project <abs>  --svg <abs>  [--force]      # creates project pointing at existing SVG
document import-image --project <abs> --image <path> (--width-mm <f>|--height-mm <f>) [--colors N] [--background auto|none|#rrggbb] [--overlap-mm <f>] [--sew-first <#rrggbb,...>] [--min-area-mm2 <f>] [--min-width-mm <f>] [--simplify-mm <f>] [--palette <name>] [--preview <png>] [--svg-out <abs>] [--force]   # raster → traced color layers (P5-1)
document save       --project <abs>  [--svg-out <abs>]           # flushes SVG; --svg-out copies to new path
document info       --project <abs>                              # prints SVG dims, hoop, units, palette, element count, stitch_type histogram
document set-hoop   --project <abs>  --name <preset> | --width-mm <f> --height-mm <f>
document set-units  --project <abs>  --units mm|in
document set-machine-target --project <abs>  --format dst|pes|jef|vp3|exp
document set-palette --project <abs>  --palette <name>           # writes inkstitch:thread-palette in <metadata>
document apply-palette --project <abs> --palette <name> [--ids a,b] [--dry-run]   # snap colors to nearest threads (P5-2)
document list-palettes                                            # palette names the engine ships
document set-collapse-len   --project <abs>  --mm <f>            # default 3.0
document set-min-stitch-len --project <abs>  --mm <f>            # default 0.1
document json       --project <abs>                              # dump raw project JSON
document set-fabric [FABRIC] --project <abs> [--from <fabric>] [--thread-weight 30|40|60|100] [--percent <f>] [--overwrite] [--dry-run] [--list]   # Auto Fabric: apply a fabric to every element (P7-1)
document set-thread-weight [auto|30|40|60] --project <abs> [--dry-run]   # thread weight per colour, spacing to match, needle size (T-1)
document resize     --project <abs>  (--scale <f>|--width-mm <f>|--height-mm <f>|--fit WxH) [--fabric auto|standard|twill|knit|fleece|towel|cap] [--thread-weight 30|40|60|100] [--percent <f>] [--no-recalc] [--overwrite] [--dry-run]   # scale + recalc size-made settings (P6-6)
document import-machine --project <abs> --file <machine file> [--svg-out <abs>] [--exact] [--no-check] [--force]   # DST/PES/... back into editable satins, fills, runs; `check` = re-sew vs file (P8-10, see docs/evidence/P8-10)
document import-design --project <abs> --design <file.tatami.json> [--svg-out <abs>] [--no-finish] [--allow-missing] [--force]   # a browser-editor design as engine elements, sewing order and settings kept (ED-1)
```

**Reads**: project JSON, SVG.
**Writes**: project JSON; for `set-*` also writes inkstitch metadata into SVG `<metadata>`.

---

### 2.5 `element` group

```
element list       --project <abs>  [--refresh]  [--filter <stitch_type>]  [--with-params]
element get        --project <abs>  --id <svg-id>                # full attr dump for one element
element identify   --project <abs>  --id <svg-id>                # echoes the dispatch (FillStitch / SatinColumn / Stroke / …)
element delete     --project <abs>  --id <svg-id>                # removes the SVG node entirely
element clear-params --project <abs>  --id <svg-id> [--keep-commands]
element clear-commands --project <abs>  --id <svg-id>            # removes <use> children pointing at inkstitch_*
element ensure-id  --project <abs>  --xpath <expr>               # assigns an @id if missing; returns the id (used by AI to address freshly-created shapes)
```

**`element list` JSON output** (representative):

```json
{
  "elements": [
    {
      "id": "logo_outline",
      "tag": "path",
      "label": "Logo Outline",
      "fill": "#000000",
      "stroke": null,
      "stroke_width_mm": 0.0,
      "stitch_type": "auto_fill",
      "set_params": ["auto_fill", "angle", "row_spacing_mm"],
      "commands": [],
      "warnings": []
    }
  ],
  "count": 1
}
```

`--refresh` walks the SVG and rebuilds the `elements` map in the project JSON; otherwise the cached snapshot is used.

---

### 2.6 `params` group — the core

```
params set         --project <abs>  --id <svg-id>  --stitch-type <type>  [--<param>=<value> …]
params unset       --project <abs>  --id <svg-id>  --param <name> [--param <name> …]
params get         --project <abs>  --id <svg-id>  [--param <name>]      # all if --param omitted
params copy        --project <abs>  --from <id> --to <id> [--to <id> …]  [--only <p1,p2>]  [--except <p1,p2>]
params apply-preset --project <abs>  --id <svg-id>  --preset <name>      # presets are JSON files in ~/.config/cli-anything-inkstitch/presets/, then the built-ins in src/cli_anything_inkstitch/presets/ (user wins); --preset cap = cap-<style family>-<satin|fill> from context cap_style
params save-preset  --project <abs>  --id <svg-id>  --preset <name>
params list-presets [--json]
params save-style   --project <abs>  --name <n>  [--ids a,b] [--skip p1,p2] [--description s] [--brand <brand>] [--force]   # per stitch type, the params all its elements share (P6-4); ~/.config/cli-anything-inkstitch/styles/<slug>.json
params apply-style  --project <abs>  --style <name|path.json>  [--ids a,b] [--dry-run]   # each element gets its own type's params, never re-typed; one undo step (P6-4)
params list-styles  [--brand <brand>]  ·  params show-style --style <n>  ·  params delete-style --style <n>   # built-ins: cap-structured, cap-unstructured, cap-beanie (composed from the cap presets)
```

**Allowed `--stitch-type` values** (each maps to a default attribute set; see §3.2):

`auto_fill`, `legacy_fill`, `contour_fill`, `guided_fill`, `meander_fill`, `circular_fill`, `linear_gradient_fill`, `tartan_fill`, `running_stitch`, `bean_stitch`, `ripple_stitch`, `zigzag_stitch`, `manual_stitch`, `satin_column`, `e_stitch`, `cross_stitch` (half crosses: `cross_stitch_method half_cross`).

When `--stitch-type` is set, the implementation:
1. Validates the element's geometry is compatible with that type (e.g., satin requires a stroke; auto_fill requires a closed filled path). On mismatch returns exit 1 with a clear message; `--force` overrides.
2. Sets the *defining* attribute (`inkstitch:satin_column`, or `inkstitch:stroke_method`/`inkstitch:fill_method` as appropriate), and removes the pre-v4 definers `auto_fill="False"`/`manual_stitch="True"` that `lib/update.py` would otherwise apply to an older document.
3. Sets any other attributes given in the same call.
4. Records one `attr_diff` history entry covering all changes.

**`--<param>` flag naming**: kebab-case maps 1:1 to underscore_case attribute names. `--row-spacing-mm 0.3` ⇒ `inkstitch:row_spacing_mm="0.3"`. Booleans accept `true|false|yes|no|1|0` (lowercase, written as `True`/`False` per inkstitch convention).

**Validation**: every value is checked against the schema (§3) for type and enum membership, and against the engine's own clamps (`engine_min` / `engine_max`, mined from the reading property — e.g. `lib/elements/fill_stitch.py FillStitch.row_spacing` clamps to 0.1 mm — by `schema/extract.py _engine_clamps`, cited in `engine_clamp_source`). A value past an engine clamp would be silently stitched as the bound, so it is refused. Failures return exit 1 with `error: <param>: <reason>`. The schema's plain `min` / `max` are hand-picked usual ranges (`schema/bootstrap.py`, reviewed against the digitization skill's starting numbers and measured engine output in P1-21; the reason for each bound sits beside it), not engine limits: a value outside them is written, and the payload carries `range_warnings: [{id, param, value, message}]`. The bootstrap fallback schema (no engine source available) carries the same clamps from the packaged table `schema/engine_clamps.json`, so a binary-only install refuses the same values; its `source` names the release they were mined from (`engine_clamps_from`). Params the bootstrap schema does not list are refused as unknown, so they need no clamp.

**`params get` JSON output**:

```json
{
  "id": "logo_outline",
  "stitch_type": "satin_column",
  "params": {
    "satin_column": { "value": true,  "default": false, "type": "boolean" },
    "pull_compensation_mm": { "value": 0.4, "default": 0.0, "type": "float", "unit": "mm" },
    "zigzag_spacing_mm":    { "value": 0.4, "default": 0.4, "type": "float", "unit": "mm", "is_default": true }
  }
}
```

---

### 2.7 `commands` group

Visual commands use the structure Ink/Stitch's `find_commands` actually reads: a marker `<use xlink:href="#inkstitch_<command>">` plus a **connector path** whose `inkscape:connection-start`/`inkscape:connection-end` link the marker to the target element, with the symbol present under `<defs>`. Command names come from the engine's registry (`starting_point`, `ending_point`, `target_point`, `stop`, `trim`, `ignore_object`, `satin_cut_point`, ...), mined into the schema. A bare `<use>` child without a connector is silently ignored by the engine — the gate flags these as `inert_command` and `commands migrate` upgrades them.

```
commands list     --project <abs>  [--id <svg-id>]               # all visual commands; or just on one element
commands attach   --project <abs>  --id <svg-id>  --command <name>  [--at-x <mm> --at-y <mm>]
commands detach   --project <abs>  --id <svg-id>  --command <name>  # detach all matching
commands list-types
```

`commands attach` ensures the symbol definition exists under `<defs>` (insert if missing) and creates the `<use>` element parented to the SVG element's group.

---

### 2.8 `tools` group — binary-backed geometry rewrites

```
tools auto-satin            --project <abs>  --ids <id,id,…>  [--trim] [--preserve-order] [--keep-originals]
tools convert-to-satin      --project <abs>  --ids <id,id,…>
tools convert-satin-to-stroke --project <abs>  --ids <id,id,…>
tools flip-satin            --project <abs>  --id <svg-id>
tools auto-run              --project <abs>  --ids <id,id,…>     # auto-route running stitches
tools break-apart           --project <abs>  --id <svg-id>       # for compound paths
tools cleanup               --project <abs>  [--fill-threshold-mm2 5] [--stroke-threshold-mm 1.35] [--satin-threshold-mm 1.35]
                            [--keep-fills] [--keep-strokes] [--keep-satins] [--keep-empty-groups] [--dry-run]
                            # engine Cleanup (lib/extensions/cleanup.py); payload `removed` / dry-run `would_remove` (ids)
tools laydown               --project <abs>  [--style open|grid] [--spacing-mm <f>] [--margin-mm <f>] [--bridge-mm <f>] [--angle <deg>] [--shape contour|smooth|hull] [--edge/--no-edge] [--color <hex>] [--remove] [--dry-run]   # open fill under the design, sewn first: the design's contour grown by the margin (hull/smooth optional) with a running edge, trimmed; colour = garment colour from context else first thread (P7-5, P7-9)
tools optimize-trims        --project <abs>  [--min-jump-mm 2] [--lettering [--max-connector-mm 3]] [--dry-run]   # --lettering: untrimmed connectors between same-colour letters, next letter starts at its nearest point (P7-9b)
tools letter-spacing        --project <abs>  --add-mm <f> [--id <line-group>…] [--dry-run]   # spread letters of each text line about its centre (P7-9a)
tools puff                  --project <abs>  --ids <id,…> [--foam-mm 3] [--spacing-mm 0.18] [--cap-depth-mm 1.5] [--no-caps] [--no-stop] [--keep-rungs] [--fills] [--dry-run]   # satins over 3D foam: puff settings, feathered end caps, sew last after a stop (P8-1)
tools puff-check            --project <abs>  [--ids <id,…>] [--no-stitches]   # is the foam cut, covered and free of loose thread? reads only
tools raise-lettering       --project <abs>  [--id <line>…] [--ids <id,…>] [--style padded|puff] [--layers 3] [--foam-mm 3] [--dry-run]   # raised satin lettering: domed satin padding (Wilcom raised satin) or puff (P8-4)
tools carve                 --project <abs>  --ids <id,…> [--angle 45] [--spacing-mm 3] [--interval "1"] [--emboss <id,…>] [--no-lines] [--split-floats] [--no-measure] [--remove] [--dry-run]   # carving lines / emboss areas via the engine's pattern markers (P8-5)
tools hand-stitch           --project <abs>  --ids <id,…> [--length-mm 4] [--length-jitter 25] [--angle 6] [--spacing-jitter 30] [--seed <s>] [--dry-run]   # hand-stitched look: random length and angle (P8-5)
tools trapunto              --project <abs>  --ids <id,…> [--row-spacing-mm <mm>] [--keep-underlay] [--off] [--dry-run]   # open fills: travel on the outline (G-2)
tools ripple-fill           --project <abs>  --ids <id,…> [--center X%,Y%|X,Y] [--spacing-mm 2] [--stitch-length-mm <mm>] [--bean 0-4] [--keep-fill] [--dry-run]   # rings to a point (G-3)
tools cutwork               --project <abs>  --ids <id,…> [--needle N:START-END[:#RRGGBB] …] [--gaps 0] [--gap-mm 1.5] [--keep]   # cut lines per cutwork needle (G-6)
tools sequence              --project <abs>  [--cap] [--branch [--keep-order] [--same-color-only] [--inset-mm 0.5] [--max-travel-mm 60]] [--dry-run]
```

Each invokes the inkstitch binary with `--extension=<name>` and an `--id=…` for each target. The binary rewrites the SVG; the harness diffs the affected subtree and records a `subtree_replace` history entry.

When the engine has something to say, the payload carries it as `engine_message`: the engine's stderr, joined into one line (`engine_output.engine_message`). An extension that finds nothing to work on calls `inkex.errormsg` and exits 0 with no output, so a `changed: false` payload's `note` quotes that reason (`"no changes — Ink/Stitch says: Please select at least one satin column."`). With no reason given, the note stays `"no changes — selection may not match tool requirements"` (P1-17). `changed` is judged by the art, not by non-empty output (P1-30): the engine returns the whole document whenever it touched anything, including only `<metadata>` (its version stamp, its settings' defaults). When the document outside `<metadata>` is unchanged the payload says `changed: false`; metadata the engine wrote is listed as `engine_metadata_written`.

`document open` takes apostrophes out of ids (`svg/document.py rename_quoted_ids`; `lib/commands.py find_commands` puts the id in single quotes and the engine stops) and lists them in `renamed_ids`.

`document open` stamps a missing `inkstitch_svg_version` the way the engine treats the file (`lib/update.py update_inkstitch_document`): a document with no Ink/Stitch params is new and gets the engine's current version (4, pinned to the source by `tests/test_svg_version.py`), written as `inkstitch:inkstitch_svg_version` like the engine's own (`lib/metadata.py`). A document that already has params but no version is legacy: it gets 3, so the engine still runs its 3 → 4 update. Before P1-30 every document got 3, and the engine's update then wrote `max_stitch_length_mm="3"` onto every fill (fills sewed at 3 mm, not the 4 mm default).

#### Overlaps and knockouts (P7-2, P7-3)

```
tools auto-overlap   --project <abs> [--id <svg-id>…] [--fabric <preset>] [--margin-mm M] [--touch-mm 0.2] [--dry-run]
tools auto-knockout  --project <abs> [--id <svg-id>…] [--fabric <preset>] [--margin-mm M] [--min-area-mm2 4] [--min-width-mm W]
tools thicken        --project <abs> --ids a,b,… [--min-mm 0.9] [--max-grow-mm 0.2] [--dry-run]
                     [--verify/--no-verify] [--dry-run]
```

Pure geometry in `embroidery/overlap.py` (no engine extension); one `document_replace` history entry each. Document order is stitch order (`lib/elements/utils/nodes.py iterate_nodes`), so "under" means "sewn earlier". The margin is `max(fabric joint_overlap_mm, 2 × pull_compensation_mm)`, the element's own pull compensation or the preset's, whichever is larger; `--fabric` defaults to `session.context.fabric`, else `standard`.

* `auto-overlap` grows each fill under every later element of another colour within `--touch-mm` of it: `A ∪ (A ⊕ m ∩ B)`, never outside B. Payload `changes[]` (`id`, `action: grow`, `margin_mm`, `neighbours`, `area_before_mm2`, `area_after_mm2`); satins and clipped or multi-piece fills that touch are listed in `skipped` with a reason.
* `thicken` grows the named fills, all by one amount, until the middle one's stroke (2 × area / perimeter) is `--min-mm` wide, at most `--max-grow-mm` a side: under 0.8 mm `shapes-to-satin` sews a stroke as one running line. Payload `{stroke_mm, grow_mm, changed, skipped}`.
* `auto-knockout` cuts each fill back to what shows under later covering elements plus the margin band beside it (`A ∩ (visible ⊕ m)`); with nothing in view it is removed (`action: remove`). Covering = row fills at `row_spacing_mm ≤ 0.6` and satins at `zigzag_spacing_mm ≤ 0.6`; meander, tartan, cross-stitch and e-stitch hide nothing. With `--verify` (default) each cut is kept only if the engine then plans fewer stitches for that element (`stitches_before`/`stitches_after`); the rest are under `not_worth_it`. A result in several pieces is written as several paths (`<id>`, `<id>_part1`, …): the engine reads a fill's largest subpath as its shell and the rest as holes (`lib/elements/fill_stitch.py original_shape`).

#### Wide satins without a seam (P7-9d)

```
tools wide-satins --project <abs> [--ids <id,…>] [--max-mm 7] [--to auto|split|fill] [--dry-run]
```

A satin column that sews stitches longer than `--max-mm`, or whose split lines its cuts up into a seam (`split_method` default without random phase, or `simple`, or under 20 % jitter: `embroidery/spacing.py has_seam`), becomes a jittered split (`split_method=default`, `random_split_jitter_percent=40`, `max_stitch_length_mm` = widest / (n − 0.5) for the fewest n parts whose longest jittered piece stays within `--max-mm`; the zigzag underlay split too; `split_staggers` and `random_split_phase` cleared). A staggered split is not used: its cuts can land right at a rail (pieces down to 0.11 mm measured) or, when `element describe` would call it a fill (`--to auto`, width at least doubles), a guided fill: the area between its rails with the column's own centre line as guide, marked by the engine's `selection_to_guide_line` as `tools guide-fill` does. Columns that already sew short stitches without a seam are left alone. Payload `elements[]` (`id`, `widest_mm`, `narrowest_mm`, `action: split|fill|null`, `reason`, `set`, `clear`, `guide`), `split`, `filled`, `next` (run `params auto-spacing` after a split). One history entry. `params auto-split --method staggered` now writes `split_staggers=1.618` unless `--staggers` is given (no line-up, but short edge pieces).


#### 3D puff (P8-1)

```
tools puff --project <abs> --ids <id,…> [--foam-mm 3] [--spacing-mm 0.18] [--cap-depth-mm 1.5] [--no-caps] [--no-stop] [--keep-rungs] [--fills] [--dry-run]
```

Review of PR #44 (P8-1b, P8-1c): each cap is built in the column's own frame: its inner rail is the centre-line normal at the cap depth (clamped to a third of the column), full column width; its outer rail is the column's end moved 0.5 mm out along the column, and only that rail is feathered (the first review's `random_width_decrease_percent="0 25"`; Ruky's 2nd review removed it: caps are a clean 0.28 mm satin with no feather, inserted just before their column). Joins: an end whose probe lies on another puff column is extended 0.8 mm (`JOIN_OVERLAP_MM`) along its outward direction (a straight segment added to each rail, curves kept) and the column sews before the other inside their group (`_bars_before_stems`; auto_satin travel runs of a re-ordered group are removed), unless it sits on the other's end edge running the same way within 35° (`continues`: the router's cut of one stroke). Over 10 mm: `wide_shapes.split_settings` (jittered split, 40 %). Unless `--keep-rungs`, the column's rungs are replaced by rungs every 1 mm square to the centre line (`embroidery/puff.py even_rungs`; a rung is kept only where it meets each rail once and crosses no kept rung), and the rails are written back as drawn (their own curves).

Turns satin columns into puff columns (rules and sources: `embroidery/puff.py`, `skills/3d-puff/SKILL.md`). Each column gets `zigzag_spacing_mm=0.18`, contour and zigzag underlay off, one centre-walk run at 4 mm (`center_walk_underlay_repeats=1`) as the foam tack-down, pull compensation 0, no split (`max_stitch_length_mm` removed), `short_stitch_distance_mm` = 2/3 of the spacing (the 0.25 default pulls every other stitch of a straight 0.18 column in). Each open end gets a cap satin `<id>_puff_cap_start|end` sewn right after the column: its rails run across the column, the outer one 0.5 mm past the end, the inner one `--cap-depth-mm` in and tapered 20 % each side, feathered with `random_width_decrease_percent="0 40"` (second rail only); ends that run into another puff column, closed columns and pointed ends (< 0.8 mm) get none. Puff columns move after every other stitchable element (transform recomputed so they stay in place) and the last flat element gets `stop_after=True` (`lib/elements/element.py stop_after`) so the operator can lay the foam. `--fills` turns each filled shape in `--ids` into a fill, satin rays and a 3 mm satin border first (`embroidery/puff_fill.py`; payload `fills`). Runs, and fills without it, are skipped; columns under 2 mm or over 12 mm are refused, 2-3 mm and 7-12 mm warned. Re-running rebuilds the caps. Payload `columns[]` (`id`, `narrowest_mm`, `widest_mm`, `caps[]` with `end`, `cap`, `reason`), `skipped`, `findings`, `reordered`, `stop_after`, `warnings`. Design context `puff` records foam, spacing, ids, caps and the stop. One SVG history entry plus one context entry.


#### Raised satin lettering (P8-4)

```
tools raise-lettering --project <abs> [--id <line>…] [--ids <id,…>] [--style padded|puff] [--layers 3] [--foam-mm 3] [--dry-run]
```

Raises the satin columns of lettering lines (groups of letter groups, as `tools letter-spacing` finds them; default every line) and of `--ids`. `padded` (rules and sources: `embroidery/raised.py`): each column gets `--layers − 1` padding satins `<id>_raise_pad<k>` sewn before it, copies with `pull_compensation_percent` −10 % a side per layer below the top (a domed stack; the engine narrows a column on a negative value, measured), 0.4 mm spacing, no underlay but a centre walk on the base pad, no split, trim/stop removed; the top gets 0.3 mm spacing and no underlay. A column's padding stops 0.5 mm short of an earlier column of the same letter (cut across the column where the middle of its stitch lies on that column, never along one rail), so junctions don't stack (measured: densest cell 28 → 36/mm² unclipped, 28 clipped, on DejaVu Sans Bold "PUFF"); a column wholly on an earlier one gets no pads (`junction: true`, `pads: []`). Columns over 7 mm, split columns and columns under 1.5 mm stay flat (`flat[]`). `puff`: `tools puff` on those columns, `strict` off (columns it refuses stay flat). Payload `raised[]` (`id`, `narrowest_mm`, `widest_mm`, `pads`, `junction`), `flat`, `lines`. Re-running replaces the pads. One history entry (puff: as `tools puff`). `tools puff` keeps auto_satin travel (`inkstitch:path_type="satin-underpath"`) in a puff column's group with the puff (`travel_with_puff`).


#### Texture effects (P8-5)

```
tools carve --project <abs> --ids <id,…> [--angle 45] [--spacing-mm 3] [--interval "1"] [--emboss <id,…>] [--no-lines] [--split-floats] [--no-measure] [--remove] [--dry-run]
tools hand-stitch --project <abs> --ids <id,…> [--length-mm 4] [--length-jitter 25] [--angle 6] [--spacing-jitter 30] [--seed <s>] [--dry-run]
```

`carve` writes the engine's pattern markers (readers `lib/marker.py get_marker_elements`, `lib/patterns.py apply_patterns`; rules in `embroidery/texture.py`). Carving: parallel lines at `--angle` (counter-clockwise on screen), `--spacing-mm` apart over the target's bbox, one path `<id>_carve` styled `marker-start:url(#inkstitch-pattern-marker)` with `inkstitch:pattern_interval` / `pattern_offset`: the engine adds a penetration wherever a stitch crosses a line (every n-th crossing by the interval). Emboss: `--emboss` closed shapes (one target) get the same marker without interval and become a fill pattern: inside them the target's split points go (row ends, underlay, travel and unsplit satin stitches stay), so rows float; a shape over 7 mm across is warned. Patterns apply to every element of their `svg:g`, so a target that shares its group is wrapped in `<id>_texture` first; marked elements are not sewn. Fills and satins only. `--remove` deletes the lines and un-marks emboss shapes. Payload `targets[]` (`id`, `kind`, `group`, `lines`, `emboss`, `removed_lines`, `unmarked`), `skipped`, `warnings`. One history entry.

Emboss float guard (P8-5a, Ruky's review of PR #44): with `--emboss`, the target alone is planned by the engine (`stitch_plan_preview` with its id, on the edited document) and the longest stitch running at least 1 mm inside the emboss areas (∩ the target, for fills) is the float, `float.longest_mm` (`measured_by: engine`; control: without the emboss it is the fill's 4.0 mm `max_stitch_length_mm`). Over 8.0 mm the warning is "Embossed float exceeds 8.0 mm max safe satin length; risk of machine auto-split or snagging"; under 3.0 mm a `note`. `--split-floats` (fills; needs the binary) writes `<id>_emboss_split`, a stroke pattern (interval 1) of lines square to the rows (`inkstitch:angle`, rows along (cos a, −sin a)) clipped to the areas grown 0.5 mm, 5 mm apart, re-measuring and closing up 1 mm a step (to 2 mm) until the float is ≤ 7.5 mm; it works because `lib/patterns.py apply_patterns` applies fill patterns before stroke patterns. `--no-measure`: estimate step × (⌊chord/step⌋ + 2) from the longest chord along the rows (`measured_by: estimate (upper bound)`; 16 mm on the 10 mm dot, as the engine). `--remove` also takes the split lines away.

`hand-stitch`: running stitches get `running_stitch_length_mm` (default 4, Wilcom's hand-made run), `enable_random_stitch_length`, `random_stitch_length_jitter_percent`; with `--angle` > 0 the line is rewritten as `stroke_method=manual_stitch` with our own points (length ± jitter, each point off the line by up to tan(angle) × stitch, max 0.4 mm), `force_lock_stitches=True` (manual stitches drop locks otherwise), and the original `d` kept in `data-cli-hand-source` (re-used on a re-run; `--angle 0` restores it). Satins: `random_width_increase_percent` = `random_width_decrease_percent` = jitter/2, `random_zigzag_spacing_percent`, no split. Row fills: `enable_random_stitch_length` + jitter. `--seed` sets `random_seed`. Payload `elements[]` (`id`, `as`), `skipped`. One history entry.

---

### 2.9 `validate` group

```
validate run         --project <abs>  [--strict]                 # invokes inkstitch troubleshoot, parses validation_layer
validate static      --project <abs>                             # harness-side checks only (no binary)
validate fix         --project <abs>  [--auto-only]              # apply auto-fixable suggestions
validate decode      <machine file> [--format <ext>]             # decode an exported file (no project, no binary)
validate lint        --project <abs>  [--strict]                 # physical-constraint checks (lint.py)
validate pull-risk   --project <abs>  [--fabric F] [--strict]    # likely causes of pull and puckering (embroidery/pucker.py)
```

`validate pull-risk` returns `{level: low|medium|high, fabric, fabric_known, findings, counts}`; a finding is `{level, object, check, message, fix}` with the checks `no_underlay`, `pull_comp_low`, `too_close`, `long_satin`, `one_direction`, `big_fill` and `dense_spot`. It lists causes measured against the fabric's own settings. It cannot predict a sew-out.

`validate lint` returns `{ok, errors, warnings, checked_objects, hoop}`. Its findings are `{severity, object, check, message, …}`, with these checks: `width_min`/`width_narrow`/`width_wide`/`width_max` (satin width, using the gate's thresholds; a satin that sets `max_stitch_length_mm` is judged by its split length, because the engine splits its stitches there; the gate does the same and notes such a column as a `width_split` warning), `stitch_long` (needle drop to needle drop inside a plan section: > 8 mm warning, > 12 mm error), `stitch_short` (4+ consecutive stitches under 0.3 mm), `not_sewn` (visible text or a picture: the engine sews neither), `clone_color` (a `<use>` copy whose colour is an attribute or a class, which the engine does not read), `sewn_twice` (shapes in a `<symbol>`, `<marker>` or `<pattern>` outside `<defs>`: sewn in place as well as in every copy), `tiny_object` (stroke/satin under 1 mm), `text_small` (text-to-satin lettering whose capitals are under 4 mm), `hoop` (plan extent larger than the project hoop, rotation allowed), and, when the project context sets `cap_style` or `cap_frame`, `cap_height` / `cap_width` / `cap_bill_gap` warnings against `cap.py`'s sourced, tunable limits (context overrides `cap_max_height_mm`, `cap_max_width_mm`, `cap_min_bill_gap_mm`; the planned gap is `cap_bill_gap_mm`). Cap lettering adds `cap_text_small`, `cap_text_underlay` and `cap_text_narrow` (one finding per lettering group; `ids` / `columns` list the columns, each narrow column with `suggest_pull_compensation_mm`). The payload also carries `cap`: the limits in force, or null. `ok` is false only on errors.

`validate decode` reads a machine file with pyembroidery and reports `{format, stitches, jumps, trims, color_changes, stops, threads, longest_stitch_mm, longest_jump_mm, longest_thread_mm, bounding_box{min/max x/y, width_mm, height_mm}}`. `longest_stitch_mm` is between consecutive stitch records only. `longest_thread_mm` runs from one needle drop to the next unless a trim, colour change or stop cuts the thread. It is the same in every format, even where the format splits a long stitch into jump + stitch (DST > ~12.1 mm, JEF > 12.7 mm), and it also catches untrimmed travel. JEF is read with `{trims: True, trim_at: 3, trim_distance: None}` (`engine_output.JEF_READ_SETTINGS`), because the default reader loses JEF trims and invents others (P1-5).

`validate run` invokes `inkstitch --extension=troubleshoot` with arguments to suppress the visual layer (or generates it then strips it from the working SVG before commit), parses the warnings/errors out of the layer's `<text>` nodes, returns:

```json
{
  "errors":   [{ "id": "logo_outline", "type": "InvalidShapeError",   "message": "…" }],
  "warnings": [{ "id": "logo_outline", "type": "SmallShapeWarning",   "message": "…" }],
  "type_warnings": [{ "id": "frame", "type": "ObjectTypeWarning", "message": "…" }],
  "ok": false
}
```

Each issue's `id` names the element it belongs to. The engine reports only a position and the element's `inkscape:label` (`lib/extensions/troubleshoot.py insert_pointer`), so `svg/issue_owner.py` maps the position to element geometry in the engine's px space (ancestor transforms and the viewBox transform). Where several elements qualify (a letter on a fill: the point lies in the fill's area too) it re-runs troubleshoot on each of them alone and keeps the one that reports the same issue there; one extra engine run per tied element. An issue it cannot place has `id: null`, plus `id_candidates` when several elements stayed tied. Checked against per-element runs on every reference design (21/21, `docs/evidence/P1-23/`).

`validate static` runs without the binary: checks that every element with a stitch_type has its required params set; flags unknown `inkstitch:*` attribute names; runs the same per-value checks as `params set` on every stored `inkstitch:*` value — unparseable or past an engine clamp → `error` issue `invalid_param_value`; outside the usual range → `warning` issue `unusual_param_value` (both carry `param` and `value`). The attribute that classified the element (e.g. legacy `fill_method="auto_fill"`, which the engine renames on load in `lib/update.py _update_to_four`) is not judged.

Exit code with `--strict`: 4 if any error, 0 otherwise.

#### `artwork` and `learn` groups

```
artwork check   [--project <abs>] [--file <machine file>] [--art <svg|png|jpg>] [--out <png>] [--align auto|page|fit]
                [--tolerance-mm F] [--min-spot-mm2 F] [--background auto|none|#rrggbb] [--strict]
artwork fix     --project <abs> [--art ...] [--fabric F] [--target 8] [--tries 4] [--out <png>] [--log <jsonl>] [--dry-run] [--strict]
artwork batch   FOLDER --out DIR [--fabric F] [--width-mm 100] [--colors 6] [--format dst] [--limit N] [--jobs N] [--timeout S]
artwork redraw  --redraw <svg> --art <png|jpg> --out <svg> [--fonts-dir DIR] [--details <json>] [--render <png>] [--strict]
learn mistakes | propose | approve N [--by NAME] | list | rollback ID [--reason TEXT]
```

`artwork check` (embroidery/artwork_check.py) draws the thread at the engine's 0.37 mm render width and lays it over the original artwork. Payload: `{score (1-10), passed (score >= 8), shape_match, edge_match, color_match, edge_error_mm, spots, counts, placement, background, backdrop_sewn_mm2, tolerance_mm}`; a spot is `{n, kind: missing|extra|color, area_mm2, bbox_mm, of_shape, closed_hole?, short_thread?, thin?, art_color?, thread_color?, elements?}`. With `--file` and `--art` it needs no project and no binary. Needs the `artwork` extra; no Inkscape, network or GPU. Calibration: docs/evidence/A-1.

`artwork fix` (embroidery/artwork_fix.py) works on a private copy: plan, score, fix, score again, until `--target` or `--tries`. A round is kept only when the score rises and no high pull risk is added. The best version is written to the project as one undo step, `--fabric` included. `status` is `passed` or `needs_review` with the reasons in `review`: a score under the target, a high pull risk, or an error from an outside check. It never deletes a shape. Outside checks are named in `OUTSIDE_CHECKS`; each takes the project file, writes nothing, and can veto a pass without changing the score.

`artwork batch` runs import-image, set-fabric, shapes-to-satin, artwork fix and export on every PNG, JPG and SVG of a folder, each design in processes of its own, and writes `report.html` and `report.json`. An optional `designs.csv` (`file,width_mm,fabric,colors`) sets those per design. Nothing schedules it.

`artwork redraw` (trace/redraw.py) takes the SVG an AI model such as Unlimited-SVG drew of a picture, and the picture. It writes a copy to sew: cropped to the picture, gradients as one colour, no shadows, `<text>` as outlines in the closest font of `--fonts-dir`, no page, page-coloured shapes cut out, one plain path per shape. It then compares the result with the picture. Payload: `{accepted, reason, match, worst_patch_miss, limits, svg, size, colors, fabric, shaded, dropped, lettering [{text, font, match, recolored, ids, straight, style}]}`. Under 0.90 `match` or over 0.25 `worst_patch_miss` it is refused: exit 0 (`--strict`: 4), `accepted: false`, nothing written to `--out`. `--details` lists each line of lettering with the picture's own letters as a 1-bit PNG (`letters_png`, base64) of `region`. The model is not part of this package and nothing here calls it. Needs the `artwork` and `satin` extras.

`artwork fix` logs mistakes and fixes to `$XDG_CONFIG_HOME/cli-anything-inkstitch/mistakes.jsonl` (`INKSTITCH_CLI_MISTAKES`: another file, or `off`). `learn propose` reads it: a spacing or pull compensation that a fix set on at least 3 designs, and that worked in 80% of the tries, on the same fabric, kind and width band. Only `learn approve` writes `data/learned_defaults.json` (`INKSTITCH_CLI_LEARNED`: another file), one entry per change with reason and scores; `document set-fabric` lays the active ones over the fabric's settings and `learn rollback` switches one off. The shipped file is empty.

---

### 2.10 `preview` group

```
preview generate   --project <abs>  --out <abs.svg>  [--ids <id,id,…>]
                                    [--render-mode simple|realistic-300|realistic-600|realistic-vector]
                                    [--needle-points] [--visual-commands] [--render-jumps]
                                    [--insensitive]
preview stats      --project <abs>  [--ids <id,id,…>]            # JSON: stitch count, jump count, color stops, est. time
preview density    --project <abs>  [--cell-mm 1.0] [--warn 20] [--error 35] [--out <png>]  # low/ok/high heat map
preview realistic  --project <abs>  --out <abs.png>  [--dpi 300] [--fabric-color #RRGGBB] [--raised] [--id <id> …]
preview cap-mockup --project <abs>  --out <abs.png>  [--cap-style structured|unstructured|trucker|beanie]
                                    [--cap-color #RRGGBB] [--bill-gap-mm 12.7] [--show-limits/--no-show-limits]
                                    [--elevation 12] [--px-per-mm 4] [--raised/--flat] [--dpi 254] [--id <id> …]
```

`preview realistic` (P7-7) runs `inkstitch --extension=png_realistic --dpi=N` on a temporary copy of the SVG. The fabric colour goes in as `sodipodi:namedview/@pagecolor`, which the engine passes to Inkscape as `export-background` (`lib/extensions/png_simple.py generate_png`, reader `lib/utils/svg_data.py get_pagecolor`); without one the document's own page colour (default white) is used. Output that is not a PNG (nothing stitchable; Inkscape missing) is a `UserError` and no file is written.

`preview cap-mockup` (P7-7) renders the same way twice, with page colour black and white, and recovers alpha per pixel as a = 1 − (white − black)/255. It wraps the result onto a surface of revolution (crown radius 92 mm, an upright front then a superellipse shoulder to the button; proportions per style in `embroidery/mockup.py CAP_MODELS`) by arc length: design x is arc length across the crown from the centre seam, design y is arc length up the front from `bill_gap_mm`. View is orthographic from `elevation` degrees above. The sewable box is `cap.py limits()` (frame width × style height), drawn when cap context is set. Payload: `design_mm`, `bottom_above_seam_mm`, `cap_model`, `size_px`, `limit_box_mm`, `findings` (`cap.py findings` on the rendered size).

#### `tools sequence --branch` (P7-4)

Branching: between consecutive units of one colour, a running-stitch travel is inserted wherever every fill and satin sewn from the next unit to the end of the document (shrunk by `--inset-mm`) covers the whole route, and the departing unit's `trim_after` goes. Travels are plain strokes in the run's colour, placed in document order between the units they join, marked `data-branch-travel="trim|none"` (the trim they replaced). They are not written as `inkstitch:path_type="autorun-underpath"` because `tools auto-run` strips every such element. Each `--branch` run strips the earlier travels first and restores their trims, so it is repeatable. Alone, each run is ordered greedily (nearest hidden-reachable unit, smaller covers first, every start tried for runs of up to 12); with `--cap` the cap order is kept; with `--keep-order` nothing moves. Routes over `--max-travel-mm` keep their trim. Payload: `branch {travels[{from,to,travel,length_mm,replaced_trim}], not_branched[{from,to,reason,trimmed}], replaced_trims, stripped_old_travels, runs_reordered}`. Engine readers are cited in `embroidery/branching.py`.

`preview density` judges the engine's plan two ways. **Low** marks art (filled shapes, satin columns) that the thread covers less than 0.37 mm / 0.6 mm = 0.617 of. It draws each stitch 0.37 mm wide, the engine's render thread (`lib/svg/rendering.py stitch_height`), and 0.6 mm is where rows of that thread start to show fabric (the reviewed row-spacing range). Only cells at least 75% inside the art are judged. **High** marks needle-penetration hotspots, as in `tools density-map`. The payload has `coverage {judged_cells, low_cells, low_share, median_coverage}`, `low` regions (`area_mm2`, `coverage`, `bbox_mm`), `high` regions and `heatmap` (a PNG: blue low, green ok, red high, grey edge cells). Running stitches have no area and are not judged.

`preview generate` invokes `inkstitch --extension=stitch_plan_preview` and writes the resulting SVG (which contains the `__inkstitch_stitch_plan__` layer; output without that layer — what the engine echoes when nothing is stitchable — is refused with `EngineOutputError`, and `preview stats` refuses it too instead of reporting 0 stitches). `preview stats` runs the same extension to a temp file, then parses the layer to extract counts and color-change positions; returns:

```json
{
  "stitch_count": 12340,
  "jump_count": 18,
  "trim_count": 4,
  "color_stops": [
    { "index": 0, "thread": "Madeira Polyneon 1701", "rgb": "#000000", "stitches": 5400 },
    { "index": 1, "thread": "Madeira Polyneon 1801", "rgb": "#ffffff", "stitches": 6940 }
  ],
  "estimated_time_seconds": 412,
  "bounding_box_mm": { "x": 12.4, "y": 8.1, "width": 78.0, "height": 62.5 }
}
```

Estimated time uses a configurable stitches-per-minute constant (default 800) — exposed via `--spm`.

---

### 2.11 `export` group

```
export formats     [--json]                                      # what the engine can write: pyembroidery.supported_formats() with a writer
export file        --project <abs>  --format <fmt>  --out <abs>  [--id <id> …]  [--no-engine-check]  [--knockout true|false] [--overlay]
export zip         --project <abs>  --formats <f1,f2,…>  --out <abs.zip>  [--no-engine-check]  [--knockout true|false] [--overlay]
                                    [--png-realistic] [--png-simple] [--png-simple-line-width-mm <f>]
                                    [--dpi-realistic <n>] [--dpi-simple <n>] [--svg] [--threadlist]
                                    [--x-repeats <n>] [--y-repeats <n>] [--x-spacing-mm <f>] [--y-spacing-mm <f>]
```

**Automatic knockout (P8-5b; Ruky's rule, run at export on a copy by Ruky's choice).** `export file`, `zip`, `worksheet` and `preview generate`, `stats`, `realistic`, `cap-mockup` hand the engine a copy of the SVG (same file name, temporary directory: `zip` names its files after it) in which `embroidery/overlap.py export_knockouts` has trimmed each editable fill under later covering fills (fills only: `ROW_FILLS` at row spacing ≤ 0.6 mm) to what shows plus a band of `margin_for` held to 0.5-0.8 mm; a fill with nothing showing is removed; a cut whose result has more holes than before is not made (`left`). `data-cli-overlay="true"` (ours, not read by the engine) takes a fill out both ways. Payload `knockout: {changes, left, fabric}` or `"off"` (`--knockout false`, `--overlay`). The design file is not changed.

`export file` invokes `inkstitch --extension=output --format=<fmt>`; `export zip` invokes `inkstitch --extension=zip --format-<fmt>=true …` for each requested format. Both write the binary's stdout to `--out` **only after checking it** (the engine exits 0 on many failures, see §4.7): `export file` requires non-empty output that decodes with pyembroidery as `<fmt>` and has ≥1 stitch (formats pyembroidery can't read — png, svg, txt — only need to be non-empty) and adds the decoded `stitches` to its payload; `export zip` requires a zip archive holding a file for every requested format and lists them as `files`. A failed check writes nothing and raises `EngineOutputError`. When the format can be read back, both add `long_stitches: {count, longest_mm, over_max}` (`engine_output.long_stitches`: stitches over 8 mm in the written file, and how many exceed the limits file's `longest_stitch`; a stitch the format stored as jumps + stitch counts as one), and without `--json` print one `warning:` line when there are any. After writing, both run the engine's own validation (`troubleshoot`, over the same `--id` selection; `engine_output.engine_check`) and add `engine_check: {checked, errors, warnings, type_warnings, harmless, issues: [{category, name, id, label, x_mm, y_mm, harmless?}]}` to the payload (`id` as in `validate run`, below). `harmless: true` marks a missing-rung warning on a satin whose rails the engine pairs square by itself (`svg/validation.py mark_harmless`); `harmless` counts them, `warnings` still includes them, and the one-line warning leaves them out. It never blocks or changes the exit code — these are the problems the engine stitches through silently ("Too narrow satin" for a one-rail satin that became a straight run, "Border crosses itself" for a fill that vanished). If troubleshoot itself fails, `engine_check` is `{checked: false, reason}` and the export still succeeds. Without `--json` one `warning:` line goes to stderr when there is something to report. `--no-engine-check` skips the extra engine run (~1 s, plus one per element an issue could not be placed on by geometry alone). `--require-gate` is the blocking alternative.

`export zip --png-realistic` sends the engine's `--format-png-realistic=true` (`lib/extensions/zip.py`), and the archive must hold `<name>_realistic.png`: the realistic thread render. (Before P1-16 it sent `--format-png`, which is pyembroidery's flat line PNG.) Ink/Stitch shells out to Inkscape to rasterize it (`lib/extensions/png_simple.py generate_png`). Without `inkscape` on PATH, the command fails with a `UserError` that says so. `--png-simple` adds the engine's simple line render (`--format-png-simple`, archive must hold `<name>_simple.png`), also through Inkscape; `--png-simple-line-width-mm` sets its line width (engine `--png-simple-line-width`, default 0.3). `--dpi-realistic` / `--dpi-simple` set each render's resolution (engine default 300). `--x-repeats` / `--y-repeats` lay out a grid of copies, `--x-spacing-mm` / `--y-spacing-mm` apart (engine `--x-spacing`/`--y-spacing`, mm, default 100). `--y-spacing-mm` only has an effect with `--y-repeats` > 1. All names and defaults are `lib/extensions/zip.py Zip.__init__`'s.

`--format` accepts whatever `pyembroidery.EmbPattern.supported_formats()` returns as a writer (anything else is a `UserError` before the engine starts; a zip takes only the categories `lib/extensions/zip.py` offers): dst, pes, jef, vp3, exp, u01, pec, xxx, tbf, gcode, csv, json, svg, png, txt.

#### `export worksheet` (P7-6)

```
export worksheet   --project <abs>  --out <abs.pdf>  [--format <fmt>] [--title <name>] [--spm <n>]
```

A one-page production worksheet PDF (reportlab). Two engine runs, nothing computed from the SVG: `inkstitch --extension=thread_list` (stdout is `lib/extensions/thread_list.py get_threadlist`: sewn size, plan stitch count, one numbered line per colour block `"<i> <name> #<number> - <manufacturer> (#<hex>)"` after `ThreadCatalog.match_and_apply_palette` against the `thread-palette` metadata; parsed by line shape because the labels are translated, and the literal `None` an unmatched thread prints is read as empty), and `inkstitch --extension=output --format=<fmt>` (checked as `export file` does, decoded with pyembroidery: stitches, trims, jumps, stops, and stitches per colour block). `<fmt>` defaults to `session.machine_target`. Per-thread stitches are attached only when the file's colour-block count equals the thread list's; otherwise a `notes` entry says so. Frame: `cap.limits(context)` when `cap_frame` is `standard`/`wide-angle`, else `session.hoop`; `frame.fits` compares the engine's size (either orientation for a hoop). Fabric rows: `context.fabric` (preset), `material`, `stretch`, `thread`, `hoop_tension`, `cap_style`; backing: `context.stabilizer`; absent ones land in `missing` and print as blank lines. An empty design (thread_list writes nothing) is a `UserError`. Payload as in SKILL.md.

Thread weight (T-1, `embroidery/thread_weight.py`) is the one thing on the sheet that is read from the SVG: Ink/Stitch has no notion of it. `threads[].weight` and `thread_use` (`text`, `needle`, `density_planned`, `reasons`, `warnings`) follow `session.thread_plan` (`{choice, spacing: {id: {base, new}}}`, written by `document set-thread-weight`), else a weight in `context.thread`, else the automatic pick.

---

### 2.12 `schema` group — introspection

```
schema list-stitch-types    [--json]
schema get-stitch-type      --type <name>  [--json]              # all params for a stitch type with type/default/min/max/enum
schema get-extension        --extension <name>  [--json]         # full INX-style schema for any inkstitch extension
schema list-commands        [--json]                             # available visual commands
schema list-machine-formats [--json]
```

This is what an agent calls to *discover* what's available. Output for `schema get-stitch-type`:

```json
{
  "stitch_type": "satin_column",
  "defining_attribute": { "name": "inkstitch:satin_column", "value": "True" },
  "geometry_requirements": ["stroke", "two_rails_with_rungs"],
  "params": [
    {
      "name": "pull_compensation_mm",
      "attribute": "inkstitch:pull_compensation_mm",
      "type": "float",
      "unit": "mm",
      "default": 0.0,
      "min": -10.0, "max": 10.0,
      "gui_text": "Pull compensation",
      "description": "Additional pull compensation per side (millimeters)."
    },
    …
  ]
}
```

Cached schema source: §3.

---

### 2.13 `session` group

```
session status     --project <abs>                               # current SVG path, history cursor, dirty flag
session undo       --project <abs>  [--steps <n>]                # default 1
session redo       --project <abs>  [--steps <n>]
session history    --project <abs>  [--limit <n>] [--json]
session reset      --project <abs>                               # drops history; current SVG state retained
```

History depth is **50** (matches inkscape skill).

---

### 2.14 `font` group

Creates, imports, calibrates, and validates Inkstitch-compatible embroidery font packages from per-letter embroidery files (DST, PES, EXP, etc.). Font packages are a directory containing a per-glyph SVG file and a `font.json` metadata file consumed by Ink/Stitch's lettering extension.

```
font init           --name <name>  --output-dir <abs>  [--size-mm <f>]
font import         --name <name>  --source-dir <abs>  --output-dir <abs>
                    [--bx-file <abs>]
                    [--baseline-method bbox-bottom|last-stitch|reference-letter]
                    [--reference-letter <char>]
                    [--script]
                    [--advance-padding <f>]
                    [--baseline-from-bottom-mm <f>]
                    [--size-mm <f>]  [--stitch-length-mm <f>]
                    [--skip-alts]  [--per-char]  [--sortable]
                    [--description <str>]  [--keywords <str>]
                    [--dry-run]
font set-baseline   --font-dir <abs>  --char <char>  --shift-mm <f>
font align          --font-dir <abs>  [--no-baseline]  [--spacing/--no-spacing]  [--gap-mm <f>]  [--kern-closure <0-1>]  [--dry-run]   # baseline by letter shape, even gaps, kerning (P6-7); also `font import --align`
font add-glyph      --font-dir <abs>  --char <char>  --file <abs>
font remove-glyph   --font-dir <abs>  --char <char>
font batch         --font <name|dir>  --names <txt|csv>  [--column <c>]  (--max-width-mm <f>|--max-height-mm <f>)  --out-dir <dir>  [--formats dst,...]  [--align ...]  [--trim ...]  [--suggest N]  [--template <px-unit svg> [--gap-mm 4]]  [--height-by extent|cap]   # one fitted file per name (P6-1); fonts that fit for names that don't (P6-2); each name sewn into a design, under its art (P6-8)
font suggest       --text <t>  (--max-width-mm <f>|--max-height-mm <f>)  [--like <font>]  [--count N]   # shipped fonts that fit inside their scale range (P6-2)
brand create       --name <n>  [--thread NAME=#RRGGBB[@NUM]]...  [--catalog-thread PALETTE:NUM]...  [--font-primary f] [--font-secondary f]  [--max-width-mm f] [--max-height-mm f]  [--context K=V]...  [--force]   # brand profile (P6-3)
brand list | brand show <name>
brand apply        --project <p> --brand <n>  [--ids a,b]  [--dry-run]   # recolor in brand threads (engine palette), set brand context (P6-3)
colorway add       --brand <n>  --name <c>  --thread REF...  [--force]   # REF: brand thread name|number, PALETTE:NUM, NAME=#RRGGBB[@NUM]; one per slot (P6-5)
colorway list | colorway remove  --brand <n>  [--name <c>]
colorway slots     --project <p>   # distinct stitched colors in engine sewing order
colorway apply     --project <p>  --brand <n>  --colorway <c>  [--dry-run]   # recolor the design (one undo step)
colorway export    --project <p>  --brand <n>  [--colorway <c>]...  --formats dst,pes  --out-dir <dir>  [--threadlist]   # <design>_<colorway>.<fmt>, project untouched
font set-advance    --font-dir <abs>  --char <char>  --advance <f>
font set-field      --font-dir <abs>  --field <name>  --value <str>
font info           --font-dir <abs>  [--json]
font preview        --font-dir <abs>  [--out <abs>]
font render-test    --font-dir <abs>  --text <phrase>  --out <abs>  [--dpi <n>]
font validate       --font-dir <abs>  [--json]
font adjust-advances --font-dir <abs>
                    [--add <f>]  [--subtract <f>]  [--min <f>]  [--max <f>]
font import-bx-pack --bx-dir <abs>  --exp-dir <abs>  --output-dir <abs>
                    [--dry-run]  [plus all font import options]
```

**Subcommands:**

| Subcommand | Purpose |
|---|---|
| `init` | Create a blank Inkstitch font directory (→ SVG skeleton + `font.json`) |
| `import` | Import per-letter embroidery files into a complete font package |
| `align` | Baseline by letter shape (heights measured from the font's own letters) and spacing: even box gap, word space, kerning pairs from facing profiles; defaults are medians over the shipped fonts (P6-7, font_format/align.py) |
| `set-baseline` | Per-glyph vertical shift correction; cumulative, stored in `font.json["baseline_overrides"]`. Positive `--shift-mm` moves the glyph up. |
| `add-glyph` | Add or replace a single glyph from an embroidery file |
| `remove-glyph` | Remove a glyph from an existing font |
| `set-advance` | Manually override the advance width for a specific glyph |
| `set-field` | Set any `font.json` top-level field (name, description, keywords, etc.) |
| `info` | Show font metadata, glyph inventory, and advance widths |
| `preview` | Regenerate `preview.png` for an existing font |
| `render-test` | Render a phrase to a large PNG for visual advance-width inspection |
| `validate` | Validate all glyphs: missing characters, advance widths, SVG structure |
| `adjust-advances` | Bulk-adjust advance widths (add/subtract padding, enforce min/max bounds) |
| `import-bx-pack` | Batch-import a whole Embrilliance BX pack + matching EXP/DST directories |

**`font import` key options:**

- `--bx-file PATH` — Embrilliance `.bx` font file for precise per-glyph baseline and connection-Y extraction. The `.bx` format is a metadata-only installer package containing a stripped bzip2 stream with IDMDTL block structure; the parser extracts per-glyph `y_min` values (in BF units = 0.1 mm) that locate each letter's baseline/connection point. Works generically across vendors (TSS, NitkaBonitka, LD Signature, Stitchtopia, Chinoiserie verified). Takes priority over `--baseline-method`.
- `--baseline-method` — How to set baselines when no BX file is available: `bbox-bottom` (default, bottom of bounding box), `last-stitch` (final stitch coordinate), or `reference-letter` (align to a reference glyph via `--reference-letter`).
- `--script` — Enable exit-connector detection for connecting script fonts.
- `--advance-padding FLOAT` — Extra SVG px added to auto-computed advance widths.

**`font.json` fields stored:** `name`, `description`, `keywords`, `units_per_em`, `leading`, `size` (mm), `horiz_adv_x` (per-char advance widths), `glyphs`, `baseline_y`, `baseline_overrides`, and optionally `sortable`, `letter_case`, `kerning_pairs`.

**Does not require a `--project` file** — font commands operate directly on a font directory and are stateless (no undo history).

### 2.15 `artifact` group

The digitizing-artifact correction loop (full design doc: `docs/digitizing-artifact-spec.md`). Opens a browser editor on the project's design; a human corrects the digitization by direct manipulation (satin rail nodes, rungs, fill start/end handles) and chat while the agent long-polls for feedback and edits the same design. A detached stdlib-HTTP server (spawned on first `open`, state under `~/.cli-anything-inkstitch/artifact/`) serves the editor, long-poll, SSE, and edit endpoints. Sessions are keyed by project path.

```
artifact open   [--project <abs>]  [--no-browser]  [--reopen]
artifact poll   [--project <abs>]  [--timeout-s <f>]  [--agent-reply <str>]
artifact reply  [--project <abs>]  --text <str>
artifact gate   [--project <abs>]  [--engine] [--no-cache] [--reference-dst <file>]
artifact end    [--project <abs>]
artifact stop
```

**Subcommands:**

| Subcommand | Purpose |
|---|---|
| `open` | Open or resume the editor session (spawns the server if needed, opens the browser unless `--no-browser`). A session the user ended from the browser refuses a plain reopen; `--reopen` overrides. |
| `poll` | Long-poll for the next feedback batch: `{objects, manipulation, text}` items. `--agent-reply` sends a chat reply before waiting. Queued feedback survives server restarts. |
| `reply` | Send a chat message into the editor without polling |
| `gate` | Stitchability audit (spec §8 of the design doc): error severity = desynced rung pairing, rail count/self-crossing, satin width outside 0.5–12 mm, twist risk (a rung-less satin whose rails differ in node count; an editor `set_path` that produces one gets square pairing rungs added, rails untouched); warning severity = narrow/wide-but-stitchable, satin >150 mm, fill handle >10 mm off its boundary, `fill_method_not_checked` (the fill-method measurement could not render the element; carries the engine's `reason`, P1-18; with no Ink/Stitch binary at all, one design-level warning, `object: "design"`, listing the unmeasured `ids` and `fill_methods`, P1-31). Errors should be fixed before handback. `--engine` also runs the real Ink/Stitch binary (under the host-wide render lock `/tmp/inkstitch-render.lock`, result cached per SVG sha256) and judges the stitches it produces: top-layer passes per satin column (error if >1: a visible seam), untrimmed travel moves (warning >=3 mm, error >=15 mm), longest stitch (warning >8 mm), plus stitch/trim totals; `--reference-dst` adds a side-by-side with a machine file. Off by default (a cold run takes tens of seconds); `export file --require-gate` runs it and refuses to export on errors. |
| `end` | End the session as the agent (plain `open` can revive it) |
| `stop` | Shut down the background server |

**Editor semantics:** direct manipulations POST to the server's `/edit` endpoint and are applied through the project layer (filelock, SHA-256 update, one history patch per edit batch — undoable via `session undo`). Human chat + annotations queue locally and flush as one feedback send. The editor's End button re-runs the gate: errors show a persistent banner, notify the agent via the feedback path (`[gate] end blocked: …`), and require an explicit "stitch anyway" override to end.

**Server endpoints (loopback only):** `POST /api/sessions`, `GET /api/poll?project=…&timeout_s=…`, `GET /session/<key>` (editor page), `GET /api/<key>/design`, `POST /api/<key>/edit`, `POST /api/<key>/feedback`, `POST /api/<key>/agent-reply`, `GET /api/<key>/preview` (Tier-2 stitch plan via the binary), `GET /api/<key>/gate`, `POST /api/<key>/end`, `GET /events/<key>` (SSE: chat-sync, agent-reply, agent-presence, reload, ended), `POST /shutdown`.

---

### 2.16 `multihoop` group

`multihoop split` writes one SVG (and with `--format`, one machine file) per hooping of a design larger than the sewing field, plus `hoops.json`; the project is not changed. Engine contract: one global `origin` command per hooping at the frame centre (`lib/output.py get_origin`, `lib/commands.py global_command`), satin pieces from the engine's `cut_satin` (`lib/extensions/cut_satin.py`), tatami fills cut on a staggered seam with 2 mm overlap (P7-9c; row direction from `lib/elements/fill_stitch.py FillStitch.angle`, flags `--fill-seam-overlap-mm`, `--seam-stagger-mm`, `--stagger-band-mm`, `--parallel-band-mm`), alignment marks as running-stitch strokes (`lib/elements/stroke.py running_stitch_length`). Logic in `embroidery/multihoop.py`; flags and behaviour in `skills/cli-anything-inkstitch/SKILL.md` "Multihoop".

`multihoop positions` (G-5) is the same split at places the hoop dictates: `split(tiles=…)` with the positions of `--hoop-size`/`--positions` or `--offsets`, no marks, the fewest positions that reach the design, one `position_<letter>.svg` each with the origin at that position's centre.

### 2.17 `gradient` group

`gradient set|info|clear|blocks` (P8-3) write and read a linear gradient on a fill's `fill` paint and wrap the engine's `gradient_blocks` extension. Engine contract: the gradient is found through the computed `fill` (`lib/elements/element.py _get_color`, `lib/elements/fill_stitch.py FillStitch.gradient`); one stop reads as a flat swatch; stop colour and `stop-opacity` 0 = `none` (`lib/stitches/linear_gradient_fill.py _get_gradient_info`); `x1..y2` mapped through the node transform as user-space coordinates (`gradient_start_end`), so we always write `gradientUnits="userSpaceOnUse"`; `fill_method=linear_gradient_fill` checked against the mined schema options. `blocks` drops that fill method before running `gradient_blocks`, whose blocks copy it (`lib/extensions/gradient_blocks.py`, `duplicate_params.get_inkstitch_attributes`). Logic in `embroidery/gradient.py`; flags in `skills/cli-anything-inkstitch/SKILL.md` "Gradient".

### 2.18 `motif` and `fishbone` groups

`motif list|run|fill` (P8-6) and `fishbone apply` (P8-7) compute every needle point themselves and write the element as a manual stitch path, because the engine has neither stitch. Engine contract: `stroke_method=manual_stitch` sews each node of each subpath as one needle drop with no resampling (`lib/elements/stroke.py Stroke._get_paths`, `to_stitch_groups`); `force_lock_stitches=true` because manual stitch otherwise drops ties (same function); motif fill chains carry `trim_after` (`lib/elements/element.py`); fill shapes built like `lib/elements/fill_stitch.py original_shape`; satin rails, rungs and rail reversal paired like `lib/elements/satin_column.py rail_indices`, `_synthesize_rungs`, `_get_rails_to_reverse`. The replaced geometry is kept in a `data-cli-source` attribute for re-runs. Logic in `embroidery/motif.py`, `embroidery/fishbone.py`; flags in `skills/cli-anything-inkstitch/SKILL.md` "Motif and fishbone".

`knots run|fill|place` (G-4) write French knots the same way, one manual stitch path per knot (`embroidery/knots.py`).

### 2.19 `photo` group

`photo stitch` (P8-8) and `photo paint` (P8-9) turn a photo into tatami fills whose row spacing carries the tone: the photo is resampled to 0.25 mm/px and blurred, each pixel takes the nearest fabric/thread mix (`stitch`: one thread at one of `--levels` coverage levels; `paint`: up to two threads stacked, each thread at its own angle 180/N apart, optionally following the photo's strokes), regions too small to sew join their most similar neighbour, and the engine's Jump to Trim runs over the result (`--no-trims` skips it). Engine contract: `fill_method`, `row_spacing_mm`, `angle`, `fill_underlay`, `underpath` as read by `lib/elements/fill_stitch.py FillStitch`; coverage per spacing measured on the engine's plan (`docs/evidence/P8-8/calibrate.py`); trims from `lib/extensions/jump_to_trim.py`. `--check PNG` renders the engine's plan as thread on fabric and reports measured coverage per level and Delta-E against the prediction. Logic in `trace/photo_stitch.py`.


`photo engrave` (P9-2m) sews one thread in parallel rows (`--pitch-mm`, `--angle`) as a single manual-stitch path (`inkstitch:stroke_method="manual_stitch"`, `force_lock_stitches="true"`: the engine sews every node as given, with a tie-in and tie-off). Along each row the stitch follows the photo's tone: a satin whose swing gives the coverage, then below `--min-swing-mm` an open zigzag of that swing with longer steps, then a running stitch once a zigzag stitch would pass `--run-mm`. Rows alternate direction and are joined along the frame's edge with running stitches: no jumps, no trims. Coverage per (swing, step) is exact geometry (each stitch a 0.37 mm line, round joins, `trace/engrave.py band_coverage`), checked on the engine's plan (`docs/evidence/P9-2m/calibrate.py`); the photo's 1st-99th percentile luminance is mapped linearly in light onto the reachable range (running stitch .. solid). `--pull-comp-mm` widens satins after the model. Payload: `rows`, `row_pitch_mm`, `needle_points`, `longest_stitch_mm`, `row_share`, `coverage_range`, and with `--check` `{render, stitches, color_blocks, fidelity, pull_comp_mm}`. `--join trim` (P9-2m-a) sews each row as its own piece, all the same way, so every move to the next row is a jump the engine trims (no edge border). `--remove-background` sews the subject only (`subject_mask`: alpha, else the plain surround the border is in, at least 70 % of the border within `--background-tolerance` Delta-E of its median, connected to the edge); rows are cut where it ends, the next row's overlapping run reached along a row's own line (no thread over bare fabric), pieces of the subject sewn as separate manual-stitch paths and trimmed apart by the engine's Jump to Trim (3 mm, `trims_added`). Payload adds `pieces`, `join`, `background`, `subject_share`, and a `warning` when no background was found. The `--check` render (all `photo` commands) draws each block in the thread the design sews, not the engine's display colour (`lib/threads/color.py visible_on_white` caps lightness at 0.85, so white thread came back #D8D8D8).
`photo sfumato` (G-7) splits the photo into a share per thread (least squares in linear light) and lays each as meandering manual-stitch lines whose length per area gives that share (`trace/sfumato.py`).

### 2.21 `doctor`

`doctor [--smoke]` (P9-2b): one payload `{ok, checks: [{check, status ok|warning|error, detail, fix}]}` for engine (binary + VERSION), schema (extracted vs bootstrap, `schema_warning`), debug_files (`DEBUG.toml` / `DEBUG.ini` beside the engine's `inkstitch.py`, `inkstitch.py` SCRIPTDIR), inkscape, mcp, and with `--smoke` smoke_export (a 20 × 10 mm fill through `export file`, judged by the decoded DST). Exit 1 when any check is an error.

### 2.20 `mcp` group — MCP server mode (P9-1)

`mcp serve` runs the CLI as a Model Context Protocol server on stdio (extra `[mcp]`, `mcp>=2.3`); `mcp tools` prints the tool list it would expose. Every leaf command is one tool named `<group>_<command>` with `-` as `_` (`tools auto-satin` → `tools_auto_satin`), mined from the Click tree by `mcp_server.build_tool_specs` — no hand-kept list; `mcp_server.EXCLUDED` names the few that cannot be request/response tools (`artifact serve`, the `mcp` group itself), each with a reason. Input schemas come from each command's Click parameters: keys are the option as typed (`--width` → `width`, `--no-engine-check` → `no_engine_check: true`), with Click's choices, ranges, defaults, `multiple` (arrays) and help; positional arguments by their own names; `project` stands for both the global and a command's own `--project` (server default: the global `--project` given to `mcp serve`); `params_set` takes `extra_options` (`{"row_spacing_mm": 0.3}` → `--row_spacing_mm=0.3`). Unknown keys are refused with the accepted list. A call runs `python -m cli_anything_inkstitch --json …` in a child process with stdin closed (the server's stdin is the protocol stream; `binary.py` and `inkscape.py` close it for engine children too), so a tool call and the typed command share one code path, lock, history entry and error model. Results: the `--json` body as text and `structuredContent`; non-zero exit → `isError` with stderr tail and exit code; image files named in a successful payload (`preview stitch-sim`, `--raster` PNGs, …) are attached as MCP image content (at most 4, ≤ 4 MB each; `--no-images` to skip). Resources: each `skills/*/SKILL.md` as `skill://<name>` and its `references/*.md` as `skill://<name>/references/<file>` (not `evals/`) (shipped in the wheel as `cli_anything_inkstitch/_skills`). Options: `--groups`, `--exclude`, `--timeout` (default 600 s), `--cwd`.

Tool annotations (P9-1a): every tool carries `readOnlyHint`, `destructiveHint` and `openWorldHint: false`, mined by `mcp_effects.command_effects` from what the command's code does, never its name. A static walk of the callback's call graph (this package's functions only) looks for project writes (history `make_entry`/`push`/`record`, `open_project(mutate=True)`, `proj.save()`, `save_svg`) and file writes (`open(.., "w")`, `write_text`/`write_bytes`, `os.replace`, `unlink`, `json.dump`, `shutil`, `Popen`, an HTTP POST). A write under `if <param>:` counts only where the caller passes that argument true (`open_project`'s `mutate`). Project write → not read-only, destructive. Other file write → not read-only; destructive unless the command has an output option (`--out`, `--output`, `--out-dir`, `-o` …), which makes it additive. Nothing reached → read-only. Not counted: scratch files in a function's own `tempfile` dir, directory creation, the schema cache fill. A command that writes only with a flag (`element list --refresh`) is not read-only. `mcp tools` shows each tool's `annotations` and the `effect` that decided it. tests/test_mcp_effects.py runs read-only and writing commands on a real project and compares every file before and after.

`batch` (P9-1b, the one tool not mined from Click): `{"project": P, "calls": [{"tool": name, "arguments": {...}}, ...]}` (1-50 calls) runs the calls in order on one project, all or nothing, as one undo step. Every call's arguments are checked before any runs. Before the first call the project JSON and its SVG are snapshotted; if a call fails both are restored byte for byte and the error names the failing call (`failed_call`, `rolled_back: true`). On success `history.fold_new_entries` replaces the entries the calls pushed with one `multi` entry labelled `batch: <first tool> (+n more)`; a multi may hold `metadata_diff` parts (`document_set_hoop`), which `session undo`/`redo` now walk part by part, and the artifact editor's undo refuses like a top-level metadata entry. Allowed: read-only tools and tools that write only the project; refused: tools whose other file writes a rollback cannot restore (exports, font and library writes), `session_*` (they move the history cursor or checkpoint index), and `document_open`/`new`/`import_*`, `artifact_gate`. Calls run one after another without a lock held across them. tests/test_mcp_batch.py: one-by-one control needs two undos, the batch one; a failing third call leaves both files identical.

HTTP transport (P9-1c): `mcp serve --transport http [--host 127.0.0.1] [--port 8765] [--path /mcp] [--token T | env INKSTITCH_MCP_TOKEN]` serves the same server over the SDK's Streamable HTTP (`Server.streamable_http_app`, run by uvicorn, which `mcp` already depends on). Tools read and write files on the serving machine, so a non-loopback `--host` without a token is refused at start. With a token every HTTP request needs `Authorization: Bearer T` (constant-time compare, 401 otherwise; `mcp_server._bearer_guard`, a pure-ASGI wrapper that lets lifespan through). On loopback the SDK's DNS-rebinding protection stays on; on another host it is off and the token is the guard. Tool paths are paths on the serving machine. tests/test_mcp_http.py: a real client over HTTP opens a design and sets a param; without the token, or with a wrong one, initialize gets 401, with it 200 (control: a tokenless server answers 200).

## 3. INX / Param Schema Strategy

### 3.1 Source of truth

The repo's `inx/` directory is **not** checked in — INX files are generated from Jinja2 templates in `inkstitch/templates/` by `bin/generate-inx-files`. The actual canonical schema is the `@param(...)` decorator usage in `lib/elements/{fill_stitch,satin_column,stroke,…}.py` and in the extension classes.

### 3.2 Build-time schema extraction

The harness ships a `bin/extract-schema` script run at install time. It does, in order:

1. If the target inkstitch install has pre-generated INX files, parse those (lxml: each `<param name=… type=… min=… max=…>` plus `<option value=…>` children) into a normalized dict.
2. If not, run inkstitch's own `bin/generate-inx-files` against a temp directory and parse the result.
3. Independently, import `inkstitch.lib.elements` and walk the `@param(...)` decorators on `FillStitch`, `SatinColumn`, `Stroke`, etc. (introspect via `inspect.getsource` or by importing the param decorator module and reading its registry). Use this to fill in fields the INX doesn't expose: `unit`, `select_items` (conditional visibility), `sort_index`.
4. Cross-reference (1)+(3); flag any params present in code but not INX as `gui_hidden=true`.
5. Write the merged schema to `~/.cache/cli-anything-inkstitch/schema-<inkstitch-version>.json`.

`schema extract --write-clamp-table` also regenerates the packaged `src/cli_anything_inkstitch/schema/engine_clamps.json` (just the mined `engine_min` / `engine_max` / `engine_clamp_source` per stitch type and param) that the bootstrap fallback merges in. `tests/test_clamp_table.py` fails when the shipped table differs from a fresh extraction, so re-run it when moving to a new Ink/Stitch release.

### 3.3 Cache file shape

```jsonc
{
  "inkstitch_version": "3.1.0",
  "extracted_at": "2026-04-26T18:00:00Z",
  "namespace": "http://inkstitch.org/namespace",
  "stitch_types": {
    "satin_column": {
      "defining_attribute": { "name": "satin_column", "value": "True" },
      "geometry_requirements": ["stroke"],
      "params": {
        "pull_compensation_mm": {
          "attribute": "pull_compensation_mm",
          "type": "float", "unit": "mm",
          "default": 0.0, "min": -10.0, "max": 10.0,
          "gui_text": "Pull compensation",
          "description": "…",
          "sort_index": 10
        }
      }
    }
  },
  "extensions": { /* full INX dump per extension, keyed by extension name */ },
  "commands": [
    { "id": "inkstitch_stop", "label": "Stop", "scope": "element" },
    { "id": "inkstitch_trim", "label": "Trim", "scope": "element" },
    …
  ],
  "machine_formats": [
    { "ext": "dst", "writer": true,  "reader": true,  "description": "Tajima" },
    …
  ]
}
```

### 3.4 Runtime schema lookup

All `params` and `schema` commands consult the cache. If missing, they auto-trigger extraction. `--refresh-schema` forces re-extraction. Schema is keyed by inkstitch binary version (resolved via `inkstitch --version`); upgrading inkstitch invalidates the cache automatically.

### 3.5 Param naming convention

- Schema attribute names are stored *without* the `inkstitch:` prefix.
- CLI flags are kebab-case versions of the attribute name: `inkstitch:row_spacing_mm` ⇒ `--row-spacing-mm`.
- The `_mm` / `_percent` / `_deg` suffix is preserved in both (no implicit unit conversion at the CLI level).

---

## 4. Implementation Notes

### 4.0 `editor` group

```
editor install --out <dir> [--base /studio/] [--site <file.json>] [--force]   # the shared browser editor, with a site's own look (ED-1)
```

### 4.1 Language and dependencies

- **Python 3.10+** (matches inkstitch's modern minimum).
- **Click 8.x** for the CLI tree (preferred over argparse — group/subgroup ergonomics, automatic `--json` flag inheritance via a custom `Group` subclass).
- **lxml ≥ 4.9** for SVG manipulation (must register the inkstitch namespace in the `nsmap`).
- **pyembroidery ≥ 1.5** for format introspection.
- **rich** for human-readable output (tables, color, indented dumps). Disabled when `--json`.
- **filelock** for project JSON write safety (REPL + concurrent CLI calls).
- No dependency on inkex at runtime — the harness must be installable without the full inkstitch Python environment.

### 4.2 Repo layout

```
cli-anything-inkstitch/
├── pyproject.toml
├── README.md
├── SPEC.md                          # this document
├── skills/
│   └── cli-anything-inkstitch/
│       └── SKILL.md
├── src/
│   └── cli_anything_inkstitch/
│       ├── __init__.py
│       ├── __main__.py              # entry point
│       ├── cli.py                   # Click root + global flags
│       ├── project.py               # ProjectFile dataclass + load/save + locking
│       ├── history.py               # patch types, apply/reverse, ring buffer
│       ├── svg/
│       │   ├── document.py          # lxml wrapper, namespace registration
│       │   ├── elements.py          # element type dispatch (mirror inkstitch logic)
│       │   ├── attrs.py             # qname helpers, get/set inkstitch:* attrs
│       │   └── commands.py          # visual command insert/remove
│       ├── schema/
│       │   ├── extract.py           # bin/extract-schema implementation
│       │   ├── cache.py             # load/save the cache JSON
│       │   └── validate.py          # schema-driven param validation
│       ├── commands/                # one module per command group
│       │   ├── document.py
│       │   ├── element.py
│       │   ├── params.py
│       │   ├── commands_group.py
│       │   ├── tools.py
│       │   ├── validate.py
│       │   ├── preview.py
│       │   ├── export.py
│       │   ├── schema_group.py
│       │   ├── session.py
│       │   ├── font.py              # font command group (2200+ lines)
│       │   └── artifact.py          # artifact command group (§2.15)
│       ├── artifact/                # digitizing-artifact correction loop
│       │   ├── sessions.py          # session store (project-path identity, feedback queue)
│       │   ├── server.py            # stdlib HTTP server: long-poll, SSE, live reload
│       │   ├── design_model.py      # design→editor JSON; edits via the project layer
│       │   ├── gate.py              # stitchability audit
│       │   └── editor/editor.html   # self-contained browser editor
│       ├── binary.py                # inkstitch binary discovery + invocation
│       └── repl.py                  # REPL loop
├── bin/
│   └── extract-schema               # thin wrapper over schema/extract.py
└── tests/
    ├── fixtures/
    │   ├── empty.svg
    │   ├── one_path.svg
    │   ├── multi_element.svg
    │   └── bx/                      # *.bx files NOT committed (licensed commercial fonts)
    ├── test_project.py
    ├── test_history.py
    ├── test_params.py
    ├── test_schema_extraction.py
    ├── test_font.py                 # font group tests; BX tests skipif fixtures absent
    ├── test_artifact_sessions.py    # session store: identity, queue, end semantics
    ├── test_artifact_server.py      # HTTP server: lifecycle, long-poll, SSE, gate endpoint
    ├── test_artifact_design_model.py # design JSON + edit ops
    ├── test_artifact_gate.py        # stitchability gate geometry + CLI
    └── test_e2e_export.py           # requires inkstitch installed
```

### 4.3 Namespace handling

```python
# svg/attrs.py
INKSTITCH_NS = "http://inkstitch.org/namespace"
INKSCAPE_NS  = "http://www.inkscape.org/namespaces/inkscape"
SVG_NS       = "http://www.w3.org/2000/svg"
XLINK_NS     = "http://www.w3.org/1999/xlink"

NSMAP = {
    None:        SVG_NS,
    "inkstitch": INKSTITCH_NS,
    "inkscape":  INKSCAPE_NS,
    "xlink":     XLINK_NS,
}

def qname(local: str, ns: str = INKSTITCH_NS) -> str:
    return f"{{{ns}}}{local}"

def get_inkstitch(node, name: str, default=None):
    return node.get(qname(name), default)

def set_inkstitch(node, name: str, value):
    node.set(qname(name), str(value))
```

When loading an SVG, ensure the root element has `xmlns:inkstitch="http://inkstitch.org/namespace"`. lxml will preserve this if it was already declared; if not, the harness adds it on first `set_inkstitch` call by re-creating the root with an extended `nsmap` (lxml gotcha: `nsmap` is immutable once a node is created, so this requires a tree rebuild — implement once in `svg/document.py`).

### 4.4 Boolean encoding

Ink/Stitch uses Python-cased `True`/`False` (capital first letter), not XML `true`/`false`. The harness must write `"True"` / `"False"` strings and accept both casings on read.

### 4.5 Binary discovery

```python
# binary.py
SEARCH_PATHS = {
    "darwin":  ["/Applications/Ink Stitch.app/Contents/MacOS/inkstitch",
                "~/Applications/Ink Stitch.app/Contents/MacOS/inkstitch"],
    "linux":   ["/opt/inkstitch/bin/inkstitch",
                "/usr/local/bin/inkstitch"],
    "win32":   [r"C:\Program Files\Ink Stitch\inkstitch.exe",
                r"C:\Program Files (x86)\Ink Stitch\inkstitch.exe"],
}
```

Resolution order:
1. `--inkstitch-binary` flag (any command)
2. `INKSTITCH_BINARY` env var
3. Project JSON `session.inkstitch_binary`
4. `which inkstitch` / `where inkstitch`
5. Platform default search paths

If not found, exit 3 with an install pointer (`https://inkstitch.org/docs/install/`).

### 4.6 Binary invocation pattern

```python
# binary.py
def run_extension(binary, extension, svg_path, args=None, ids=None, capture_stdout=False):
    cmd = [binary, f"--extension={extension}"]
    for k, v in (args or {}).items():
        cmd.append(f"--{k}={v}")
    for ident in (ids or []):
        cmd.append(f"--id={ident}")
    cmd.append(svg_path)
    env = {**os.environ, "INKSTITCH_OFFLINE_SCRIPT": "true"}
    result = subprocess.run(cmd, env=env, capture_output=True, check=False, timeout=300)
    if result.returncode != 0:
        raise BinaryError(extension, result.returncode, result.stderr.decode("utf-8"))
    return result.stdout if capture_stdout else None
```

`INKSTITCH_OFFLINE_SCRIPT=true` is critical — it disables Inkscape-specific GUI code paths (verified in `inkstitch.py:74`). Without it, the binary may try to initialize wxPython on macOS and crash.

For extensions that *modify* the SVG in place (auto-satin, convert-to-satin, troubleshoot, stitch_plan_preview), the binary writes to stdout the full modified SVG. The harness:
1. Snapshots the affected subtree (`subtree_replace` patch).
2. Captures stdout into a temp file.
3. Diffs to confirm the change matches the expected scope.
4. Writes the new SVG and records the patch.

### 4.7 Error model

| Exception | Exit | When |
|---|---|---|
| `UserError` | 1 | Bad flag, unknown id, invalid stitch_type for geometry. Every id given to `export`, `preview` or an engine `tools` command must exist in the SVG — Ink/Stitch would treat a missing one as no selection and act on the whole document — so all missing ids are named and nothing runs. |
| `ProjectError` | 2 | Project JSON missing/corrupt, SVG parse fail, sha256 mismatch |
| `BinaryError` | 3 | inkstitch binary not found, returns non-zero, times out |
| `EngineOutputError` | 3 | binary exited 0 but its output is missing or wrong: empty machine file, not decodable / 0 stitches, zip missing a requested format, preview without a stitch plan, troubleshoot returned nothing. The message ends with the engine's own stderr text (`Ink/Stitch says: …`) — Ink/Stitch reports these failures with `inkex.errormsg` and still exits 0 (`inkstitch.py`, `lib/extensions/base.py no_elements_error`). Subclass of `BinaryError`. |
| `ValidationError` | 4 | Only raised under `--strict`; otherwise warnings go to stderr |

All exceptions render as `error: <message>` on stderr; `--json` mode wraps them as `{"error": {"type": "...", "message": "..."}}` on stdout *and* still uses the exit code. This includes Click's own usage errors (missing required option, a path that must exist but doesn't, unknown option or command, a value of the wrong type): under `--json` they are `{"error": {"type": "UsageError", "message": "…", "usage": "Usage: …"}}` with exit **1**. Without `--json`, Click's usage text and exit 2 are unchanged (`cli.py GroupedCLI.main`). Any other exception (a bug, or an input nobody foresaw) is `{"error": {"type": "InternalError", …}}` with exit **1** under `--json`, with the traceback on stderr.

### 4.8 SVG mutation safety

- Always re-parse the SVG from disk at command start; never trust an in-memory cache between CLI invocations (REPL excepted).
- After mutating, write to a sibling temp file then `os.replace()` for atomicity.
- Compute and store the SHA-256 in project JSON; on next invocation, if it disagrees with the on-disk file, refuse to mutate without `--force` and emit `error: SVG modified outside cli-anything-inkstitch since last command (use --force to proceed)`.

### 4.9 Concurrency

`filelock` on the project JSON path. Held for the entire command duration. REPL holds it for the session.

### 4.10 Logging

Default WARNING to stderr. `--verbose` ⇒ INFO. `--debug` ⇒ DEBUG with subprocess command lines logged. Never log to stdout.

### 4.11 Testing strategy

- **Unit tests**: schema extraction (with a fixture inkstitch checkout), patch apply/reverse round-trip, namespace handling, binary discovery (mocked).
- **Integration tests**: full command runs against fixture SVGs, asserting attribute writes match expected.
- **End-to-end tests** (gated on `INKSTITCH_BINARY` env var, skipped in CI by default): `params set` → `validate run` → `preview stats` → `export file --format dst`, asserting non-empty output and exit 0.
- Schema cache versioning: tests must pass against at least the two latest released inkstitch versions.

### 4.12 What is explicitly out of scope for v1.0

- No bitmap/PNG-to-SVG tracing (use cli-anything-inkscape upstream).
- Wrapping Ink/Stitch's `lettering` extension for rendering text-to-stitch in-design is out of scope; importing pre-digitized per-letter embroidery files into Inkstitch-compatible font packages is implemented via the `font` command group.
- No live machine output (no USB/serial transport).
- No fill ordering optimization beyond what `auto-satin` / `auto-run` provide.
- No multi-hooping or hoop splitting (cleanly out of scope for the CLI; users should use Ink/Stitch's own `auto_split_satin` if needed and we'll wrap it in v1.1).

---

## 5. Worked End-to-End Flow

A full agent-driven digitization, illustrating how the surface composes:

```bash
PROJ=/tmp/logo.inkstitch-cli.json

# 0. Open
cli-anything-inkstitch document open --project $PROJ --svg /tmp/logo.svg
cli-anything-inkstitch document set-hoop --project $PROJ --name 100x100
cli-anything-inkstitch document set-machine-target --project $PROJ --format dst

# 1. Inspect
cli-anything-inkstitch --json element list --project $PROJ --refresh
# → JSON enumerates "logo_outline" (path, has fill+stroke), "logo_text" (path, fill only)

# 2. Discover what's possible
cli-anything-inkstitch --json schema list-stitch-types
cli-anything-inkstitch --json schema get-stitch-type --type satin_column

# 3. Assign stitch types + params
cli-anything-inkstitch params set --project $PROJ --id logo_outline \
    --stitch-type satin_column --pull-compensation-mm 0.4 --zigzag-spacing-mm 0.35 \
    --contour-underlay true --contour-underlay-inset-mm 0.4

cli-anything-inkstitch params set --project $PROJ --id logo_text \
    --stitch-type auto_fill --angle 45 --row-spacing-mm 0.25 --fill-underlay true

# 4. Add a thread trim before the text starts
cli-anything-inkstitch commands attach --project $PROJ --id logo_text --command trim

# 5. Validate
cli-anything-inkstitch --json validate run --project $PROJ --strict || \
    cli-anything-inkstitch validate run --project $PROJ   # show human-readable on failure

# 6. Preview
cli-anything-inkstitch preview generate --project $PROJ --out /tmp/logo-preview.svg
cli-anything-inkstitch --json preview stats --project $PROJ
# → { "stitch_count": 4820, "color_stops": [...], "estimated_time_seconds": 195, ... }

# 7. Export
cli-anything-inkstitch export file --project $PROJ --format dst --out /tmp/logo.dst
cli-anything-inkstitch export zip  --project $PROJ --formats dst,pes,jef --out /tmp/logo.zip

# 8. Iterate (oops, density too high)
cli-anything-inkstitch params set --project $PROJ --id logo_outline --zigzag-spacing-mm 0.4
cli-anything-inkstitch session history --project $PROJ
cli-anything-inkstitch session undo --project $PROJ           # roll back last density tweak
cli-anything-inkstitch document save --project $PROJ
```

This sequence is what the SKILL.md surfaces directly to the agent.

---

## 6. Open Items (to confirm before implementation)

These are *very small* loose ends, not blocking design choices:

1. **Preset directory location on Windows** — proposed `%APPDATA%\cli-anything-inkstitch\presets\`; confirm matches inkscape skill's convention.
2. **REPL command prefix** — `:` for meta-commands (`:save`, `:exit`, `:help`) seems right; confirm against inkscape skill's choice.
3. **`element list` field `label`** — read from `inkscape:label` attribute or fall back to `<title>` child or `@id`?  Recommend: prefer `inkscape:label`, then `<title>`, then `@id`.
4. **Schema cache invalidation when inkstitch is reinstalled in place** — version string can be identical; recommend hashing the binary too. Cheap (4 KB read).
