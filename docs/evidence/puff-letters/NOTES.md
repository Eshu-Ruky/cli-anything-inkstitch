# V-1g: cleaner heavy letters, for 3D puff and flat

Before: `main` at 7785da8. Five fonts, A-Z 0-9 &, 25 mm, `text-to-satin` → `raise-lettering --style puff` →
`puff-check`. Simulated, not sewn.

| Font | No puff error before | after | Fixed | Worse | Still failing |
|---|---|---|---|---|---|
| Archivo Black | 29 / 37 | 35 / 37 | 3 8 B E J R | none | W (sews now, 1 spot) Z |
| DejaVu Sans Bold | 37 | 37 | | none | |
| Lato Black | 36 | 37 | 3 | none | |
| Anton | 31 | 33 | G Y | none | 8 N Q W |
| DejaVu Serif Bold | 27 | 26 | F | 4 W | 0 6 9 A D G R X Y |
| All | 160 / 185 | 168 / 185 | | | |

`before_after.png`: main above, this change below; red line = the font's outline, red ring = error, yellow = warning.
Serif "4" (foam_perforated 0.86, limit 0.8) and "W" (1.2 mm of foam not cut) fail one check each now, though
less of the letter is bare than before (W 11.6 to 3.2 mm2).

## Causes

1. A heavy bowl round a small counter turns its centreline as sharply as a corner does, so `_split_corners` cut it
   ("P", "J", "S", "R"). `_bend_kind` asks the outline.
2. The pieces' overlap and bare allowances grow with the stroke's width: at 8 mm a "W" could sew 60 mm2 twice and
   a "V" leave 10 mm2 bare and still pass. `unstack_heavy` / `close_heavy_wedges` / `v_feet=False`.
3. `ease_end` cast rungs past a round foot: an Anton "C", "J" or "e" was sewn as a point. No check saw it (the
   letter's outline check runs before the easing). Found by looking at the whole alphabet.
4. `width_profile` lost the far rail round a small counter and read a 9 mm "S" as 21 mm, so puff refused it.

## Why the old plan stays first

The first version used the new rules for every letter: X, V and Anton "6" got worse and serif "D" crossed itself. Now
only letters with a column 3 mm wide or more are looked at again, and another plan replaces the old one only if the
old one failed, or the new costs clearly less (`_heavy_cost`: bare mm2 + half the mm2 sewn outside the letter + a fifth of the mm2 sewn twice), or as little
in fewer pieces; one that crosses itself never does.

## Flat lettering

30 letters each, main against this change. 8 mm: DejaVu Serif Bold all the same; Archivo Black 3 & m and Lato
Black g changed, all four failed to plan before. Archivo Black 15 mm: 4 letters that fell back to fill (3 8 W &) are satin. DejaVu Sans Bold 25 mm:
18 changed, e.g. "B" 8.9 to 0.4 mm2 bare, "W" 50 to 5 mm2 sewn twice. Heavy letters take about 1 s more each to plan.

Letter census (13 fonts, 8 and 15 mm): about 50
letters better. Ten differ for the worse in one fault and were taken into the baseline after looking at them:
DejaVu Sans Bold 15 mm R 3 8 and Inter Bold m have more "fans" because a bowl is one column that turns, not pieces;
DejaVu Sans Bold 5 sews 0.9 % more outside the outline and far less twice.
C059 Bold 15 mm Q W k and Nimbus Sans Bold 15 mm M R close a bare wedge and pay with a little more overlap, one seam,
1.2 mm more travel (k) or 0.6 % more bare (M, whose legs no longer cross at the foot).
