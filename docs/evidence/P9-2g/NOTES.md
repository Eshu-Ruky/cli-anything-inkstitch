# P9-2g: Explain each trim

Done 2026-12-13, branch `claude/project-thread-7i0wtm`. Built on the P9-2h
engine trace (`../P9-2h/NOTES.md`): the elements either side of a trim come
from the trace, never from guessing by position.

## Command

`preview trims --project P [--format dst] [--id ...] [--min-jump-mm N]`

One event per place the needle leaves the fabric between two stitches (a trim,
a stop, a colour change, or a jump). Each event has: `at_mm` / `next_mm`
(document mm, top-left origin), `gap_mm` (straight line to the next stitch),
`before` / `after` element ids, `within_element`, `plan_commands`,
`machine_commands` (what the encoder wrote there for `--format`), `trimmed`,
`reasons[]` and `avoid`. Totals: `trims`, `untrimmed_jumps`, `by_reason`.

## Reasons, and where the engine decides them

| reason | engine source |
|---|---|
| `color_change` | `lib/stitch_plan/stitch_plan.py stitch_groups_to_stitch_plan` (new colour block) |
| `trim_after`, `trim_command` | `lib/elements/element.py embroider`: `trim_after |= has_command("trim") or self.trim_after` |
| `stop_after`, `stop_command` | same line, for stop |
| `force_lock_stitches` | `stitch_groups_to_stitch_plan`, first branch of the jump decision |
| `min_jump_stitch_length` | second branch: the element's own value overrides collapse_len |
| `collapse_len` | third branch: gap over metadata `collapse_len_mm` (default 3.0) |
| `unknown` | a TRIM/STOP/jump no rule above explains: reported, not guessed |

`avoid`: for a trim whose gap is within collapse_len (or the element's
min_jump_stitch_length), "remove it and the engine stitches through"; for a
longer one, "travel of at least gap_mm", since without the trim it becomes an
untrimmed jump. For an untrimmed jump, the stitched travel it needs (e.g.
`tools sequence --branch`). The straight gap is a lower bound on that travel.

## Evidence (rule 3)

`tests/test_engine_trace.py::TestTrimReasonsDriveThePlan`, each reason driven
two ways through the engine:

* trim_after on → trimmed event, reason trim_after, TRIM in the machine
  stream; off → the same 31.8 mm gap is an untrimmed jump, reason
  collapse_len; the 1.3 mm gap B→C has no event at all (stitched through);
* min_jump_stitch_length_mm=60 on A → the 31.8 mm jump disappears;
* force_lock_stitches on B → the 1.3 mm gap B→C becomes a jump, reason
  force_lock_stitches;
* a `trim` command (attached with `commands attach`) → reason trim_command;
* stop_after → reason stop_after, STOP in the plan.

Real design: on the P8-1 puff demo (`docs/evidence/P8-1/puff_demo.svg`, made
before P9-3c) it lists the six untrimmed 7-27 mm jumps between puff caps and
columns, the bug P9-3c fixed, each with reason collapse_len; SUMMIT gives 16
trim_after + 3 colour changes and 0 untrimmed jumps. Counts for all four
designs are in `parity_output.txt`.

## Text for ROADMAP / AGENT_LOG (for the coordinating thread)

ROADMAP P9-2g: `- [x] **P9-2g** Explain each trim. *Needs: P9-2* — done 2026-12-13 (PR #NN): `preview trims` lists every trim, stop, colour change and jump with its position, the elements either side (engine trace, P9-2h), the gap, the machine commands written there, and the engine rule behind it (color_change, trim_after, trim_command, stop_after/command, force_lock_stitches, min_jump_stitch_length, collapse_len, in stitch_plan.py's order) plus what would avoid it. Each reason driven two ways in tests/test_engine_trace.py.`

AGENT_LOG: what changed = `preview trims` (`embroidery/plan_trace.py
explain_trims`). Why = P9-2 (zigzag `get_cuts`); feeds `tools optimize-trims`
decisions and trim reviews (P7-9b). Evidence = above.

Lesson for the auto-digitizer file: "Ask the engine why a trim is there
(`preview trims`) before removing it: a trim whose gap is within collapse_len
can go (the engine stitches through), a longer one becomes an untrimmed jump
unless a stitched travel replaces it."

Skill reference (`references/commands.md`, preview section) — suggested entry:

> `preview trims --project <p> [--format dst] [--id ...] [--min-jump-mm N]` (P9-2g): every trim, stop, colour change and jump in the plan, with `at_mm`, `gap_mm`, `before`/`after` element ids, `trimmed`, `reasons` (color_change, trim_after, trim_command, stop_after, stop_command, force_lock_stitches, min_jump_stitch_length, collapse_len, or unknown) and `avoid`. Needs the engine from source, like `export stitch-map`.
