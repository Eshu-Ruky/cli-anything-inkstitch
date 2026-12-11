# P6-8 gate: five personalized cap files from a name list

`run_gate.py` rebuilds everything here from the P5-4 SUMMIT logo
(`docs/evidence/P5-4/out/summit.svg`) and `names.txt`, in scratch config
dirs (brands and palettes don't touch the real ones). About 2 minutes.

## The chain

| Step | Phase 6 feature | What happened |
|---|---|---|
| 1 | P6-4 `params apply-style cap-structured` | 14 logo elements get the cap satin/fill params |
| 2 | P6-6 `document resize --height-mm 37 --fabric cap` | 80.2 x 49.7 -> 59.8 x 37.0 mm; 8 settings recalculated (spacing 0.45 on the narrowed letters, zigzag underlay off on two thin columns). SUMMIT letters measure 7.2-8.1 mm, over the 6.35 mm cap minimum |
| 3 | P6-3 `brand create` + `brand apply` | Summit Outfitters: navy/orange/snow threads, TT Directors primary, Bluenesia Satin secondary, 80 x 12 mm name box, structured cap context |
| 4 | P6-1 `font batch --brand --template logo.svg --gap-mm 3` | the engine's Batch Lettering sews each name INTO the logo, centred 3 mm under it, before the art (cap order: bottom up) |
| 5 | P6-2 suggestion | "Maximiliano Rodriguez" needs 48 % of TT Directors (minimum 50 %). Suggested and measured: Bluenesia Satin at 36 %, 79.6 x 8.6 mm. Both renders are linted as cap files; see below for the pick |
| 6 | cap lettering rule | name columns under 2 mm get center-walk underlay (`cap-small-text-satin`): 0 / 11 / 3 / 0 / 42 columns |
| 7 | P6-5 `colorway export` | each name in two colorways, DST + PES + engine threadlist |

P6-7 (own letters as a font) is not in the chain because the brand fonts are shipped ones. Its import is shown in docs/evidence/P6-7.

## Result (`out/`, `sheet.png`)

| # | Name | Font, scale | Name mm | Design mm (DST) | Stitches | Trims | Colour changes |
|---|---|---|---|---|---|---|---|
| 1 | Bo | TT Directors 64 % | 10.8 x 11.8 | 59.6 x 51.6 | 4417 | 16 | 3 |
| 2 | Jo Ann | TT Directors 51 % | 22.6 x 11.8 | 59.6 x 51.8 | 4716 | 16 | 3 |
| 3 | McKenzie | TT Directors 64 % | 41.2 x 11.8 | 59.6 x 51.6 | 5289 | 16 | 3 |
| 4 | Alexander | TT Directors 64 % | 46.8 x 12.0 | 59.6 x 52.0 | 5474 | 16 | 3 |
| 5 | Maximiliano Rodriguez | TT Directors 50 % (min) | 83.0 x 9.4 | 83.4 x 49.6 | 6655 | 17 | 3 |

Every design fits a structured cap front (53.3 mm tall, 114 mm wide on a
standard frame). Both colorways sew the same stitches, and the engine's
threadlists name the brand threads (navy, orange, navy, snow; on a navy cap:
white 1801, orange, white, sky).

`sheet.png` shows each DST drawn in its threadlist colours on a cap colour:
the Original colorway in the top row, On navy cap below. I looked at the whole
sheet. The names are centred under the logo with the gap even, nothing
overlaps, and no letter wraps.

## What lint still reports, and why it is accepted

* **Alexander (1) and Maximiliano Rodriguez (2): `satin narrows to
  0.28 / 0.21 mm`.** All three are TT Directors' **R**. Its satin has one
  rail that runs up the stem and around the counter, and lint measures width
  as the distance to the nearest point on the other rail. Where the bowl
  meets the leg, that point sits on another part of the letter. The R also
  fails at 100 %, inside the font's own scale range. The engine's stitches
  are normal: every zigzag of the R spans its full column, and I looked at
  the stitches of that letter to check. Follow-up P6-8a.
* `satin narrows to 0.85 mm`: a tapered stroke in the logo, present since P5-4.
* `only 0.x mm long`: small details inside the fonts' glyphs (Jo Ann, Alexander, Maximiliano).

## Choosing between the brand font and the suggestion for the long name

The script keeps the brand font sewn at its minimum unless lint fails it
and passes the suggestion. Here both have lint errors, but different kinds:

* TT Directors at 50 %: 83.0 x 9.4 mm, 3.0 mm wider than the box and well
  inside the cap width. Its only error is the R false positive above.
* Bluenesia Satin at 36 %: 6 real narrow-satin errors (0.01-0.32 mm, the
  script hairlines at that scale) and 10 columns under 1 mm sewn.

So the set stays in one font. The suggestion fits the box, but it would not
sew well on a cap.

## Gaps the gate found (fixed in this change)

1. `font batch` could only letter on a blank page: there was no way to put a name into a logo. It now takes `--template`.
2. The engine's text-along-path wraps a name that is longer than its path from the far end, silently ("McKenzie" came out as "cKenzie" with the M on top of the logo). Now the line is sized to the box, and a name longer than the line is an error.
3. The engine's SVG output keeps glyph scale and placement as transforms. Lint read the raw `d` and reported 20 mm satin stitches where the decoded file's longest stitch is 3.1 mm. The output is now baked (`scale_design` at 1.0). A test checks that the baked plan matches the engine's own DST within the 0.1 mm grid.
4. The name sewed last, so it added a 5th navy colour block after the snow block. It now sews first: 4 colour changes became 3, and the order follows the cap rule.
5. `brand create --font-primary "TT Directors"` failed because only directory names resolved. Display names (font.json "name", which the engine's Batch Lettering takes) now resolve everywhere.
6. The cap small-text check skipped the engine's own lettering groups (`inkstitch:lettering`). It now checks them. The control: with `cap_min_text_mm=20`, it fires on the 12.2 mm name.
