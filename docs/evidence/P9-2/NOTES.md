# P9-2: ideas from GreerBK/InkStitchMCP and simpsoka/zigzag

Reviewed 2026-12-13, read only, against main a008a5f.

| Project | Commit read | License | What it is |
|---|---|---|---|
| [GreerBK/InkStitchMCP](https://github.com/GreerBK/InkStitchMCP) | 89b96b6 (2026-07-28), v0.1.0 | MIT | Python FastMCP server, 21 tools, drives a vendored Ink/Stitch checkout by subprocess |
| [simpsoka/zigzag](https://github.com/simpsoka/zigzag) | 89012b5 (2026-12-12), v0.1.22 | Apache-2.0 (NOTICE credits Respira, Apache-2.0, and Ember Bridge, MIT) | Rust embroidery editor with its own stitch engine, a CLI and an MCP server |

Both licenses are compatible with ours (Apache-2.0). **No code was copied.**
Every task below is a proposal written from their docs and our own code. If a
task ends up reusing data or code from either project (for example zigzag's
`src/machine/profiles.json`), credit it in `THIRD_PARTY_NOTICES.md`. MIT needs
the copyright notice kept. Apache-2.0 needs the notice kept, changes marked, and
zigzag's NOTICE carried over.

zigzag does **not** use Ink/Stitch. Its stitch logic is its own, so none of its
geometry decisions are engine facts for us (CLAUDE.md rule 1). Use it for
product and tool-design ideas only, never as a source for `inkstitch:*` values.

InkStitchMCP wraps the same engine we do. Most of its "hard-won" design notes
(README "Design notes") match what we already learned: exit codes lie, so it
judges by payload (`engine_output.py`); version-stamping on write
(`svg/document.py _ensure_inkstitch_version`); the `PK` check on
`batch_lettering` (`engine_output.check_zip`). The two it has that we lack are
P9-2a and P9-2b.

## Proposed roadmap tasks

### P9-2a: Pin the engine's message language (bug, proven)

The engine translates troubleshoot problem names by locale.
`lib/i18n.py get_languages` reads `LANGUAGE`, `LC_ALL`, `LC_MESSAGES`, `LANG`,
and names are `_()` strings (`lib/elements/fill_stitch.py` `SmallFillWarning.name
= _("Small Fill")`). The compiled 3.3.0 binary ships the `.mo` files
(`bin/locales/de_DE`, ...). `commands/validate.py AUTO_FIX_NAMES` matches the
English names, and `binary.py run_extension_full` passes the user's environment
through. On a German or French machine `validate fix` sorts every auto-fixable
issue as manual. It fails silently.

Control (`locale_control.sh`, `locale_control.svg`: one 2 px square fill):

```
default  [('Small Fill', True)]
de_DE:de [('Kleines Füllobjekt', False)]
fr_FR:fr [('Petit remplissage', False)]
```

Task: set `LANGUAGE=en_US` in the child environment in `binary.py` (and the
warm worker, `warm_worker.py`), as InkStitchMCP's `runner._env` does. Add
`PYTHONUTF8=1` and drop an inherited `PYTHONIOENCODING`. Differential test:
troubleshoot the control under `LANGUAGE=de_DE:de` through our wrapper and
assert the name is `Small Fill` (binary-backed, `discover() is None` skip).
Also audit other places that match engine label text. Small; do it first.

### P9-2b: Headless-safety for the MCP server (hand to P9-1)

Sent to the P9-1 thread already. From InkStitchMCP's design notes:

* `stdin=subprocess.DEVNULL` on every engine call. Under a stdio MCP server the
  child inherits the JSON-RPC pipe. They saw it deadlock (Windows, py-spy).
  `binary.py` calls `subprocess.run(capture_output=True)` with no `stdin`.
* Slow tools off the event loop: `anyio.to_thread.run_sync` behind
  `functools.wraps`. Sync FastMCP tools freeze all protocol traffic.
* `health_check`: report a `DEBUG.toml`/`DEBUG.ini` left in the engine
  directory, since debugger hooks can block a headless run. Offer an optional
  end-to-end smoke export.

### P9-2c: Shop limits file for `validate lint`

zigzag's `docs/stitch-limits.md` defines a small JSON format,
`"format": "stitch-limits"`, version 1. It holds a shop's thresholds (narrowest
or widest satin, smallest fill, smallest letters, longest jump, shortest piece,
thickest thread, hoop room) and its machine (format, longest and shortest
stitch, hoops). `zigzag check --limits shop.json design.svg` exits 1 on any
error or warning. Limits change only what is reported, never a stitch.

Our thresholds are constants: `lint.py` (`TEXT_MIN_MM`, `SHORT_MM`, `TINY_MM`),
`artifact/gate.py` (satin widths) and `cap.py`. Task: `validate lint --limits
FILE` (and a `document set-limits` that stores it in the project). Read the same
v1 format so a shop's file works in both tools. Follow its reader rules: refuse
the wrong `format` or `units`, clamp out-of-range values, ignore unknown keys.
Our current constants become the defaults. Test: the same design passes under
loose limits and fails under tight ones.

### P9-2d: Lint checks we lack

zigzag checks these and we don't. Each one measures engine output, so each
needs a control with a known answer before its numbers are trusted (CLAUDE.md
rule 4a):

* **fill_narrow**: a fill narrower than ~2.5 mm would sew cleaner as satin.
  Suggest `tools shapes-to-satin`.
* **gap_narrow**: a hole or gap in a fill under ~1 mm closes up when sewn.
* **jump_untrimmed**: a jump longer than ~12 mm with no trim leaves loose
  thread. Measure on the engine's plan, with the jump/stitch caveats in 4a.
* **piece_short**: thread between two trims shorter than ~2 mm, which a
  trimmer can miss.
* **covered**: an object entirely hidden under later ones (wasted stitches).
  This overlaps with our knockout work, P8-5b.

### P9-2e: "Travel in sight" check

zigzag's `src/checks.rs exposed_travel` and `travel_seen` report travel that
its own planner laid across stitches already sewn and visible. We route travel
under later stitches (`tools sequence --branch`, P7-4), but nothing checks the
result. Task: a lint finding for travel stitches (runs between elements that
the engine stitched through, shorter than `collapse_len`) that lie on top of
earlier visible stitching and are not covered later. Rule 4a's first two bullets
are exactly how this goes wrong. Build the control first: one design with
known hidden travel and one with known exposed travel.

### P9-2f: A fix suggestion on every finding

zigzag maps each issue to its fixes (`src/checks.rs Fix` and `fixes_for`:
change kind, auto-split, widen, scale, bigger hoop, remove, connect, and so on).
An issue that can't be fixed automatically is marked by hand (`by_hand`). Task:
every `validate lint` and gate finding carries `fix`, the CLI command that
addresses it (for example `params set --id X split_method=...`,
`tools shapes-to-satin --id X`, `document set-hoop 130x180`), or
`"fix": null, "by_hand": true`. This is the bridge an agent and the MCP server
need. It extends `validate fix`, which today covers only the engine's Empty
Path and Small Fill.

### P9-2g: Explain each trim

zigzag's MCP `get_cuts` and CLI `ZIGZAG_TRIMS=1` list where the thread is cut
and why. Task: `preview trims` reports each trim and long jump in the plan: its
position (mm), the elements before and after, and the reason. Reasons: color
change, a `trim` command or `trim_after`, or a gap over `collapse_len`. Add the
distance that would have to be travelled to avoid it. This feeds
`tools optimize-trims` decisions and Ruky's trim reviews (P7-9b).

### P9-2h: Which element each stitch came from

zigzag `convert --objects` writes `FILE.objects.json`: the object behind each
stitch, jump and trim in the machine file. A checker can then name the shape
behind a fault, which today we do by per-element troubleshoot reruns
(`engine_output.py` id attribution). The engine's `StitchGroup`
(`lib/stitch_plan/stitch_group.py`) carries no element reference. A reader-side
route has to be found first, likely per-element `embroider()` in the warm
worker, before `stitch_groups_to_stitch_plan` adds ties and jumps. **Rule 1
applies: find and cite that path before writing anything.** If none exists, say
so and drop the task.

### P9-2i: Machine profiles

zigzag ships `src/machine/profiles.json`: 91 machines with brand, hoops,
default hoop, file format and a source note per entry. Ours has six hoop sizes
(`commands/document.py HOOP_PRESETS`) and no machine notion. Task: `document
set-machine NAME` sets the hoop list, export format and min/max stitch from a
profile. Lint then checks the smallest hoop the design fits and the machine's
longest stitch (DST's 12.1 mm). The data is Apache-2.0 and may be reused with
attribution. Check its sources before trusting any entry, since none of it is
an Ink/Stitch fact.

### P9-2j: Letter census with a per-letter ratchet

zigzag's `tools/census/census.sh` sets every letter and digit of about 50 fonts
as satin at 8 mm and 15 mm. It counts per-letter faults: filled parts, stitches
off the letter, extra cuts, travel in sight, bare cloth, seams, piled satin.
The test `letters_in_faces_of_your_own` (`src/design.rs`) records each letter's
results once and then fails any letter that gets worse. `tools/census/sheet.py`
draws letters side by side over their outlines to judge by eye.
`judged.txt` and `judge.py` check the automatic faults against
human-judged ones. Task: extend `regress` with a census of `tools
text-to-satin` over a fixed list of fonts × A–Z, a–z, 0–9 at 8 and 15 mm, with
a per-letter ratchet file and a contact sheet. P1-26-style junction
regressions would then show up as named letters, not totals. Calibrate each
fault measure against hand-judged letters first (rule 4a).

### P9-2k: Stitch settings from layer names (Illustrator handoff)

zigzag reads stitch settings from Illustrator layer and object names
(`logo fill a=45 s=0.35`, `title satin`, `outline stroke.satin stroke.w=1.5`).
Group tokens apply to children, and Illustrator's `_x3D_` escapes are decoded.
Task: `document apply-name-tokens` maps a token table to our params. Every
token resolves to a schema-mined param and value encoding (rule 2), and an
unknown token is refused, not ignored. Useful when artwork comes from a
designer who never opens Ink/Stitch.

### P9-2l: Simplify-design report

zigzag's Simplify Design merges the most alike threads down to N (each pair
becomes the thread that sews more), drops details too small to sew, and turns
short gaps into connections. It shows threads, color changes, trims, stitches
and sewing time before and after, live. We have the pieces: `apply-palette`,
cleanup, `optimize-trims`, and the worksheet's run time. Task: `tools simplify
--threads N --dry-run`, a before/after table, one undo step.

### P9-2m (low): Engraving-style photo stitch

zigzag's `src/photo.rs` "Flash": one thread in parallel rows across the
picture. Dark areas get a satin as wide as the row pitch, which narrows into an
opening zigzag and then a running stitch as the photo lightens. All rows are one
line joined at the edge, with no jumps or trims. Ours (P8-8/P8-9) is
region-based. This would be a second style for `photo-stitch`, in Phase 8
territory, so it is listed for completeness.

## MCP tool-design ideas (sent to the P9-1 thread)

From zigzag README "Agents (MCP)" and InkStitchMCP `server.py`:

1. Refuse unknown arguments and list the accepted ones (pydantic ignores extras
   by default, so use `extra="forbid"` or an explicit check).
2. Mark each tool read-only or not (`readOnlyHint`).
3. Make each mutating call one undo step, plus an atomic `batch` tool whose later
   steps can reference earlier results (`"$0.added.0.name"`).
4. Add `terse: true`: return ok, ids added, and only new problems.
5. Return previews as MCP image content, not only a path.
6. Add `review_design` (the embroiderer's checklist), `get_cuts` (P9-2g) and
   `measure_stitching` with a `before` argument that says what moved and
   whether it improved.
7. Default destructive tools to `dry_run=True`. Give `export` an objects map
   (P9-2h).
8. Add `offer_choices`: a trade-off the person must decide comes back as a
   choice card.
9. Put the typical workflow in FastMCP's `instructions=`.
10. Add a `health_check` with an optional smoke export.

## Looked at, not proposed

* **Sending to machines** (zigzag: Brother Skitch over Bluetooth, Brother/Baby
  Lock Wireless LAN, USB mass storage). This is hardware-specific, and Ruky's
  machine workflow hasn't asked for it. Revisit if direct send is wanted. USB
  copy would be the cheap one.
* **GUI editor features** (pen tools, smart guides, stitch editing). Our
  artifact editor is a correction loop, not a drawing tool.
* **Procedural cloth preview** (`src/cloth.rs`). We already have realistic
  preview and cap mockups.
* **Satin `lean` and even zigzag, multicolor satin, tartan.** These are zigzag
  engine features. Adopting them means engine work (an upstream Ink/Stitch PR),
  not CLI work.
* **Atomic writes** (`src/safe_write.rs`). We already write by temp file and
  `os.replace` (`project.py`, `svg/document.py`).
