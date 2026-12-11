# P7-7 — Realistic preview and cap-front mockup

For the gate thread to fold into docs/AGENT_LOG.md, docs/ROADMAP.md and the
auto-digitizer lessons (skills/embroidery-digitization/SKILL.md §16).

## Agent log entry

- Item: P7-7 Realistic preview and cap-front mockup. Branch
  `claude/project-thread-zm8z6h`, from main fdf9a5d. PR: (number when opened).
- What changed:
  - `preview realistic`: the engine's `png_realistic` render (same picture as
    `export zip --png-realistic`, thread palette applied) on a fabric colour.
    The colour goes in as `sodipodi:namedview/@pagecolor` on a temp copy; the
    engine reads it as Inkscape's `export-background`
    (`lib/extensions/png_simple.py generate_png`, `lib/utils/svg_data.py get_pagecolor`).
  - `preview cap-mockup`: two engine renders (page black, page white) give
    alpha by difference matting; the result is wrapped onto a drawn cap
    (structured / unstructured / trucker / beanie) by arc length, with the
    sewable box from `cap.py limits()` and the `cap.py findings()` size checks
    in the payload.
  - Pure logic in `embroidery/mockup.py`; commands appended to `commands/preview.py`.
  - SKILL.md (cli doc) and SPEC.md §2.10 subsections.
- Tests: `tests/test_preview_mockup.py`, 20 tests.
  - Controls with known answers: matting a synthetic composite returns the
    original alpha (< 1%) and colour (≤ 3/255); a solid 60 × 20 mm block on
    the cap measures 58.9 mm (= 2R sin(30/R), R = 92) × 20 mm in the image;
    raising the bill gap 10 mm moves the design 10 mm.
  - Engine differentials (skip without the binary or Inkscape): fabric
    colour black vs white changes only background pixels (thread pixels
    identical); `--id sq` drops the blue square from the mockup entirely;
    an empty design fails instead of writing a PNG; the real-engine matte is
    alpha 0 in the gap and opaque red on the square.
- Measured: realistic render size vs. stitch extent on cap_logo.svg — render
  50.2 mm, DST extent 50.0 mm (render includes the thread's own width).
- Evidence: `sheet.png` (realistic render on navy; CAPS on navy structured
  cap; lettering on a trucker; wide shape on an unstructured cap),
  `cap_styles.png` (all four styles), `trucker_lettering.png`.
- Needs Ruky to test on a machine?: no. It is a picture; nothing sews from it.
  Worth a look at whether the cap proportions read right to a customer.

## Lessons for the auto-digitizer

- A mockup only needs the engine's own render plus geometry; it never needs
  our own stitch renderer. Render twice on black and white to get alpha; the
  engine has no transparent-background option (pagecolor `#RRGGBB00` and
  `none` both come out white, measured).
- Put design distances on the cap as arc length (that is how a cap frame
  sews them). A design wider than ~60 mm visibly compresses at the sides, and
  anything above the upright front (~36 mm on a structured cap) rounds away
  from the viewer: show the customer that, not a flat paste.
- Default the mockup to the cap context (`cap_style`, `cap_color`,
  `cap_bill_gap_mm`), so the picture and the size checks agree.
- Inkscape must be on PATH for any engine PNG; without it the engine exits 0
  with no image. Judge by the PNG magic bytes, not the exit code.

## Follow-ups (not done)

- A flat-garment mockup (left chest on a shirt) would reuse the same matte
  and a plane instead of the crown.
- The cap proportions are drawing proportions; if Ruky has a reference photo
  of a cap they sell, the constants in `CAP_MODELS` can be tuned to match.
