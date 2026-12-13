# P9-1 — MCP server mode for the CLI

Status: done (Phase 9 thread, branch `claude/project-thread-u9rvhz`, PR pending).

## What it is

`cli-anything-inkstitch mcp serve` runs the whole CLI as an MCP server on
stdio; `mcp tools` lists what it exposes. Code: `src/cli_anything_inkstitch/mcp_server.py`,
`commands/mcp_group.py`. Spec: SPEC.md §2.20. Install: `pip install 'cli-anything-inkstitch[mcp]'`
(`mcp>=2.3`, the 2.x low-level `Server(on_list_tools=…, on_call_tool=…)` API; also in `[dev]`
so CI runs the client tests).

Design decisions:

* **Tools are mined from the Click tree, not listed by hand** (the CLAUDE.md
  rule-2 discipline applied to our own CLI). 162 tools today, one per leaf
  command; a new command or option shows up with no edit. `EXCLUDED` holds the
  two that cannot be request/response tools (`artifact serve`, the `mcp` group),
  and a test fails if an entry stops naming a real command.
* **Keys are the option as typed** (`--width` → `width`, `--id` → `id`), so the
  SKILL docs and `--help` read straight across; Click's internal dest names
  (`img_width`, `svg_id`) would not. A flag that stores a value
  (`--no-engine-check` sets `engine_check_on=False`) is keyed by the flag, so
  `true` always means "pass this flag".
* **One `project` key** stands for the global `--project` and a command's own
  `--project` (several commands declare theirs `required`, which the global
  flag does not satisfy — found by the stdio test). The server's own
  `--project` is the default.
* **A call is the CLI in a child process** with `--json`: same code path, project
  lock, history entry (so `session_undo` undoes one tool call) and exit codes.
  Child stdin is DEVNULL — on stdio our stdin *is* the protocol stream.
  `binary.py run_extension` and `inkscape.py` now close stdin for engine
  children too (P9-2's review of InkStitchMCP: they saw this deadlock).
* **Unknown keys are refused** with the accepted list (fail-silent rule; also
  zigzag's practice, via P9-2). `params_set` alone takes free options
  (`extra_options: {"row_spacing_mm": 0.3}`), because it is the one command with
  `allow_extra_args`.
* **Images come back as MCP image content**: any existing .png/.jpg named in a
  successful payload, ≤ 4 images, ≤ 4 MB each (CLAUDE.md rule 4: the agent
  should look, not count). `--no-images` turns it off.
* **Skills are resources** (`skill://cli-anything-inkstitch`, …, plus each
  skill's `references/*.md` as `skill://<name>/references/<file>`, which P9-3
  split the command reference into; `evals/` are not served), and the
  server's `instructions` give the typical flow and point at them. The skills
  ship in the wheel (`[tool.hatch.build.targets.wheel.force-include]`) so this
  works outside a checkout.

## Verification

`tests/test_mcp_server.py` (181 tests):

* every leaf command is a tool; every option and argument is in its schema;
  names unique and ≤ 64 chars;
* **argv round trip for all 162 tools**: sample values for every parameter →
  `build_argv` → the command's own Click parser → the same values back;
* real MCP client in-process (list, call, bad key, failing command, resource read)
  and **over stdio** (open → list → `params_set` with an engine param → undo: the
  SVG gains then loses `row_spacing_mm`);
* **engine differential** (CLAUDE.md rule 3): the same design exported by typed
  CLI commands and by MCP tool calls gives identical DST stitches; the control
  (MCP `params_set` row spacing 0.6 → 0.3 mm) gives a different plan with > 1.5×
  the stitches, so `extra_options` reaches the engine.

Evidence: `demo_session.py` drives open → params → export → stitch-sim over
stdio like Claude Desktop would; `stitch_sim_via_mcp.png` is the image the
server returned (looked at: whole design, both fills, travel visible).

## Follow-ups (proposed roadmap tasks)

* **P9-1a** `readOnlyHint`/`destructiveHint` annotations per tool. Needs a
  per-command fact (does it write the project/SVG?); derive it from whether a
  command records history rather than from its name.
* **P9-1b** atomic `batch` tool: several calls, all or nothing, one undo step
  (zigzag's idea via P9-2).
* **P9-1c** engine children with `LANGUAGE=en_US`: we parse engine stderr /
  troubleshoot text, which gettext translates (InkStitchMCP's practice via P9-2).
  Affects the CLI too, not only MCP.
* **P9-1d** HTTP transport (`--transport http`) for remote agents; stdio only
  for now.

## SKILL.md text to fold in (after P9-3 merges)

Add under "For AI Agents" in `skills/cli-anything-inkstitch/SKILL.md`:

```markdown
### MCP server mode

`cli-anything-inkstitch mcp serve` exposes every command as an MCP tool
(`pip install 'cli-anything-inkstitch[mcp]'`). Claude Desktop / Claude Code:

    {"mcpServers": {"inkstitch": {"command": "cli-anything-inkstitch",
                                  "args": ["mcp", "serve"]}}}

Tool `<group>_<command>` (`tools auto-satin` → `tools_auto_satin`); arguments
are the flags without dashes (`--width` → `width`, `--no-engine-check` →
`no_engine_check: true`), plus `project` (the project file; default the
server's `--project`). `params_set` takes Ink/Stitch params as
`extra_options: {"row_spacing_mm": 0.3}`. A call returns the command's `--json`
body; a failing command returns isError with stderr and exit code; images named
in a result (stitch-sim, raster previews) come back as images. Each call is one
history entry (`session_undo` reverts it). `mcp tools` prints the schemas;
`--groups document,params,export` exposes a subset. Skills are `skill://<name>`
resources.
```

And in the command-group list: `### MCP` — `mcp serve [--groups] [--exclude]
[--timeout 600] [--no-images] [--cwd]`, `mcp tools [--names-only]`.
