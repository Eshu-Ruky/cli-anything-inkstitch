# P9-2k: stitch settings from layer names (Illustrator handoff)

Branch `claude/project-thread-kk885t`, commit 8f07bde.

## What shipped

`document apply-name-tokens [--dry-run]`. Code: `embroidery/name_tokens.py`
(token table with the engine reader for every non-param write),
`commands/name_tokens.py`. Token set is zigzag's (README "Illustrator"); no
zigzag code used.

Names come from `inkscape:label`, else the `id` (Illustrator "Object IDs:
Layer Names"); `_xHH_` escapes decoded, `_` and spaces split tokens. Group
tokens apply to children, the child's own win.

| token | engine |
|---|---|
| fill / contour / satin / run / manual | auto_fill / contour_fill / satin_column / running_stitch / manual_stitch |
| skip | `ignore_object` command (connector structure find_commands reads) |
| a= | angle (fills) |
| s= | row_spacing_mm (fills), zigzag_spacing_mm (satin) |
| l= | max_stitch_length_mm (fills), running_stitch_length_mm (run) |
| pc= | pull_compensation_mm (fills, satin) |
| w= | satin width = stroke-width (single-path satin, satin_column.py convert_path_to_satin), converted through the full transform + viewBox the engine applies |
| u=0/1 | fill_underlay; u=0 turns all satin underlays off |
| ul=center+contour+zigzag / none | the three satin underlay flags |
| fu=rows / none | fill_underlay (fu=walk refused: engine fill underlay is rows only) |
| ss=0 | short_stitch_distance_mm 0 |
| r=1, 2, odd≥3 | repeats 1, repeats 2, bean_stitch_repeats (r-1)/2 |
| split=N / 0 | satin max_stitch_length_mm / removed |
| t=hex | fill or stroke colour in the style |
| stroke.X | the same for the stroke of a filled object |

Refused, and then NOTHING is written: unknown `key=`, `o=` (use `tools
sequence`), `border`, `blanket`, `applique`, `fu=walk`, `r=4`, `u=1` on a satin,
a token that does not apply to the stitch type (e.g. `a=` on a satin), and a
bare word one letter off a type word (`satn`). Other bare words are the
object's name and are reported as `name_words`. Every translated param goes
through the mined schema's `validate_param` (rule 2); a test runs every
translation through it.

## Proofs against the engine (tests/test_name_tokens.py, 29 tests)

* `fill a=45 s=0.4 u=0` sews byte-identical (DST past the header) to
  `params set --angle=45 --row-spacing-mm=0.4 --fill-underlay=False`; `a=0`
  differs (control).
* `satin w=3` / `w=6` on a single path sew 3.0 / 6.0 mm wide (decoded DST,
  ±0.5).
* `skip` leaves the object out: same stitch count as the design without it.
* `fill stroke.run stroke.r=3` beans the outline of a filled square (>60 more
  stitches than `stroke.run`).

## Not done

* `o=` sewing order and `border` / `blanket` / `applique` are refused, not
  implemented. Illustrator's exact escaping of `.` (`_x2E_` or literal) was
  not checked against a real Illustrator export: both are accepted.

## Text for the shared docs

ROADMAP:

  - [x] **P9-2k** Stitch settings from layer names (Illustrator handoff).
    *Needs: P9-2* — done 2026-12-13 (PR #__): `document apply-name-tokens`
    reads zigzag-style tokens from layer/object names (`logo fill a=45
    s=0.35`, `title satin w=3`, `outline stroke.run stroke.r=3`, `skip`),
    group tokens inherited, Illustrator `_xHH_` escapes decoded; every token
    becomes a schema-checked engine param (w= via stroke width, skip via
    ignore_object, t= via the style colour); any refused token writes nothing;
    one undo step. Engine-proven: token route sews byte-identical to `params
    set`. docs/evidence/P9-2k.

SKILL references/commands.md, under `document`:
`document apply-name-tokens [--dry-run]` with the table above (short form).
