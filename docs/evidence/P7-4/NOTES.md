# P7-4: branching (`tools sequence --branch`)

## Agent log entry (for the main thread to put into docs/AGENT_LOG.md)

**P7-4: Branching, hidden travel runs instead of trims, combined with cap sequencing.**
Added `embroidery/branching.py` and `tools sequence --branch` (with
`--keep-order`, `--same-color-only`, `--inset-mm`, `--max-travel-mm`).
`--cap --branch` keeps the cap order and adds travels. `sequence.plan` is
refactored into `sequence.runs()` with no change in behaviour, and runs that
hold a branch travel are now left alone by `--cap` on its own.
Tests: `tests/test_branching.py` (13, two of them use the engine). PR: pending.

What the engine reads (cited in the module):
* stitch order = document order (`lib/elements/utils/nodes.py iterate_nodes`);
* a Stroke is a running stitch by default (`lib/elements/stroke.py stroke_method`)
  and its `first_stitch` is its first coordinate;
* a fill ends nearest the next element's first stitch and starts nearest the
  previous stitch (`lib/elements/fill_stitch.py get_ending_point / get_starting_point`);
  satins do the same with `end_at_nearest_point` / `start_at_nearest_point`, both
  on by default (`lib/elements/satin_column.py`). So the travel picks the exit and
  entry, and the engine follows it;
* there are no lock stitches at a join shorter than collapse_len
  (`lib/stitch_plan/stitch_plan.py stitch_groups_to_stitch_plan`);
* a command's target is the `<use>` x/y through the use's transforms
  (`lib/commands.py target_point`).

## Results (whole design, from the engine's own plan)

| Design | Trims before → after | Colour-1 jumps | Thread on open fabric |
|---|---|---|---|
| Flower (6 red petals, yellow centre sewn later), `--keep-order` | 6 → 1 | 5 → 0 | 0 mm (15.6 mm of travel buried under the centre) |
| Sun drawn disc first, 8 satin rays, all one colour, `--branch` | 9 → 1 | 8 → 0 | 0 mm; reordered so the rays sew first and the disc last |
| Same flower in an mm-unit document inside a `translate+scale` group | same travel lengths (3.72 mm) | 5 → 0 | 0 mm |
| Reference designs (cap_logo, small_lettering, round_patch, tight_curves, wide_shape), `--cap --branch` | unchanged | unchanged | nothing is sewn later under the gaps, so every pair keeps its trim, and `not_branched` says why |
| SUMMIT cap logo (cap-test), `--cap --branch` | unchanged | unchanged | letters sit 2 to 12 mm apart on bare cap |

`viz_flower.png`: before, after, and a control. Grey is the art, blue is
colour 1's needle path, orange is a jump, green is a travel under later
stitching, and red is a travel on open fabric. The control is a straight red
travel drawn across bare fabric, and the same measurement reports it at
15.6 mm exposed. `viz_sun.png` and `sun_compare.png` show the sun
(`tools/evidence_compare.py`: 1598 → 1545 stitches, 12 fewer jumps, 8 fewer trims).

## Lessons for the auto-digitizer (for §16)

1. **Branching only pays where something is sewn later on top.** On lettering
   and badge designs, where the letters are sewn last over bare fabric, there is
   nothing to hide travel under and every trim stays. That is the correct
   answer. Expect gains on layered art (petals under a centre, rays under a
   disc, details under a later outline), not on text.
2. **Order decides whether branching is possible.** A cover sewn first cannot
   hide anything. The auto order puts large covers last (it picks the smaller
   cover first when it can reach several, and tries every starting unit on runs
   of up to 12), which turned a disc-first sun from 8 trims into 0.
3. **Let the engine pick its own entry and exit points.** Fills and satins
   already end nearest the next element's first stitch, so the travel decides
   both points. Don't add start/end commands for this.
4. **Don't mark generated travel as `autorun-underpath`.** `tools auto-run`
   deletes every such element in the document. A deleted branch travel would
   leave an untrimmed jump with no warning. Use our own marker, and record the
   trim it replaced so that it can be put back.
5. **When units overlap, a zero-length travel isn't enough.** It leaves the
   join to the engine's defaults, so the travel steps 1.5 mm into the next unit
   on purpose.
6. **Cap order and branching can pull against each other.** Centre-out crosses
   a row from its left end to its right end. Under the 60 mm limit those
   crossings keep their trim. A long hidden travel still costs stitches and
   puckering on a cap.
7. **Different-colour covers are allowed by default.** A dark travel under a
   light fill can show through. Use `--same-color-only` for light covers.
