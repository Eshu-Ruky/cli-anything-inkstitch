# cli-anything-inkstitch

Stateful CLI for machine-embroidery digitization with Ink/Stitch — built so an LLM (or a human at a terminal) can take a vector design from raw SVG to stitchable DST/PES/JEF without leaving the command line.

See [SPEC.md](SPEC.md) for the full technical specification, [skills/cli-anything-inkstitch/SKILL.md](skills/cli-anything-inkstitch/SKILL.md) for agent-facing CLI usage, and [skills/embroidery-digitization/SKILL.md](skills/embroidery-digitization/SKILL.md) for the parameter-decision wisdom that informs *which* settings to pick.

## Install (dev)

```bash
pip install -e '.[dev]'          # add ,satin for text-to-satin / shapes-to-satin
```

The CLI itself is pure Python (lxml + click + pyembroidery). For binary-backed commands (`tools`, `preview generate`, `export`, `validate run/fix`) install [Ink/Stitch](https://inkstitch.org/docs/install/). For raster previews (`preview generate --raster`, `preview rasterize`) install Inkscape 1.0+.

**Linux:** the Ink/Stitch release binary bundles `libgbm.so.1`, which links against the system's
`libwayland-server.so.0` — not shipped in the release. Without it every engine call fails (an
`ImportError` from the bundled wx, reported by the CLI as `BinaryError`). On Debian/Ubuntu:

```bash
sudo apt-get install -y libwayland-server0
```

Headless Linux install of the release used for development (v3.3.0), into the user extension
directory the CLI's binary discovery checks:

```bash
mkdir -p ~/.config/inkscape/extensions
curl -sSL https://github.com/inkstitch/inkstitch/releases/download/v3.3.0/inkstitch-3.3.0-linux-x86_64.tar.xz \
  | tar -xJ -C ~/.config/inkscape/extensions
```

Optional, for exact param schemas (engine clamps, dropdown values): check out the matching engine
source beside the repo and extract once —
`git clone --depth 1 --branch v3.3.0 https://github.com/inkstitch/inkstitch ./inkstitch` then
`INKSTITCH_SOURCE=$PWD/inkstitch cli-anything-inkstitch schema extract`. Without it the CLI falls
back to a bootstrap schema and says so (`schema_warning`).

## Quick start

```bash
PROJ=/tmp/logo.inkstitch-cli.json

# Open an SVG into a project, prep it (assigns IDs, inlines CSS-class fills,
# detects Illustrator stroke-to-outline rings)
cli-anything-inkstitch document open --project $PROJ --svg /tmp/logo.svg
cli-anything-inkstitch document prep --project $PROJ --illustrator-rings satin

# Capture material/intent so subsequent param decisions are grounded
cli-anything-inkstitch document set-context --project $PROJ \
    --material "knit cotton t-shirt" --stretch high \
    --thread "40wt polyester" --stabilizer "medium cut-away" \
    --intent "wash-durable team logo"

# Get rich per-element context (size, position, neighbors, color name)
cli-anything-inkstitch --json element describe --project $PROJ

# Set stitch type and parameters
cli-anything-inkstitch params set --project $PROJ --id logo_outline \
    --stitch-type satin_column --pull-compensation-mm 0.4

# Validate and auto-fix what can be fixed
cli-anything-inkstitch --json validate fix --project $PROJ

# Compare with the original artwork and fix what differs (pip install -e '.[artwork]')
cli-anything-inkstitch --json artwork fix --project $PROJ --art /abs/logo.png --out /tmp/check.png

# Preview the stitch plan as PNG so the LLM (or you) can visually evaluate
cli-anything-inkstitch preview generate --project $PROJ \
    --out /tmp/logo-preview.svg --raster --dpi 200

# Export
cli-anything-inkstitch export file --project $PROJ --format dst --out /tmp/logo.dst
```

## MCP server

```bash
pip install -e '.[mcp]'
cli-anything-inkstitch mcp tools --names-only     # the 160-odd tools it exposes
```

Claude Desktop / Claude Code config:

```json
{"mcpServers": {"inkstitch": {"command": "cli-anything-inkstitch", "args": ["mcp", "serve"]}}}
```

Each tool is one CLI command (`tools auto-satin` → `tools_auto_satin`) and returns its `--json` body; previews come back as images and the skills as `skill://` resources. Details: SPEC.md §2.20.

For an agent on another machine, serve Streamable HTTP with a bearer token (required for any non-loopback address):

```bash
INKSTITCH_MCP_TOKEN=... cli-anything-inkstitch mcp serve --transport http --host 0.0.0.0 --port 8765
# clients connect to http://HOST:8765/mcp with "Authorization: Bearer ..."
```

## What's in here

**Core CLI** (Python):
- `document` — project & SVG management, prep for Illustrator-exported SVGs, design-intent context capture, palette + thread color enumeration
- `element` — list, get, describe (with bbox/position/color/neighbors), classify, delete, clear-params
- `params` — set, get, copy, presets — with full inkstitch param-schema validation
- `commands` — attach/detach Ink/Stitch visual commands (stops, trims, fill markers)
- `validate` — static schema checks, binary-backed troubleshoot run, fix dispatcher (auto + manual suggestions)
- `tools` — binary-backed geometry rewrites (auto-satin, auto-run, convert satin↔stroke, cleanup)
- `preview` — stitch-plan SVG generation, raster (PNG) output via Inkscape, parsed stats
- `export` — single-format file, multi-format ZIP with optional threadlist
- `schema` — introspect the inkstitch param schema (extracted from inkstitch source)
- `session` — undo / redo / history (50 levels)
- `font` — create, import, calibrate, and validate Inkstitch-compatible embroidery fonts from per-letter DST/PES files, with optional Embrilliance BX file for precise baseline calibration
- `mcp` — `mcp serve` runs every command above as an MCP tool for Claude Desktop, Claude Code or any MCP client (see "MCP server" below)
- `artifact` — the digitizing-artifact correction loop: a browser editor for human correction of satin rails, rungs, and fill start/end handles, bidirectional with the agent (long-poll feedback, chat, live reload, stitchability gate) — see [docs/digitizing-artifact-spec.md](docs/digitizing-artifact-spec.md)

**Two skills**:
- [`cli-anything-inkstitch`](skills/cli-anything-inkstitch/SKILL.md) — agent-facing CLI usage: every command, every flag, every output format, agent gotchas.
- [`embroidery-digitization`](skills/embroidery-digitization/SKILL.md) — the wisdom layer: per-element decision flow, fabric-specific push/pull comp tables, satin width thresholds, underlay strategies, color/needle ordering, visual failure-mode diagnosis, three full starting recipes.

## Using the CLI in another project

[docs/auto-update](docs/auto-update/README.md) keeps a project on the newest CLI: it runs the project's own
sample tests on each new version and opens an update pull request.

## Status

v0.1 — core surface complete. ~430 tests (428 passing, 2 xfailed) cover both pure-Python paths and binary-mocked integrations; the binary-backed commands are also live-verified against Ink/Stitch v3.2.2 on macOS.

Out of scope (per [SPEC.md §4.12](SPEC.md)): GUI, Inkscape extension wrapping, lettering UI, real-time machine control.

## Tests

```bash
pytest -n auto          # full suite, on every core
pytest -n auto --fast   # everyday run: no engine-backed or slow tests
pytest -k fix           # one area
```

## License

Apache-2.0 — see [LICENSE](LICENSE).
