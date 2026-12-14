# P1-26g: auto_satin's cut drops a column's tip or sews a rung as a rail; repaired

Roadmap: after P1-26f, text-to-satin still failed on five census letters (Lora "Y" 8, C059 Bold "f" 8,
C059 Bold "A" 8, Caladea "v" 15, Inter Bold "t" 15 mm): the drift check saw auto_satin change the
letter's extent by more than 5 %. It was right each time.

## Cause: two silent faults in the engine's satin cut

`trace_route.py` runs the engine's auto_satin pipeline from source (v3.3.0, `./inkstitch`) and prints
each routed operation with what `SatinSegment.to_satin()` returns. auto_satin dices every satin into
~1 mm graph edges (`lib/stitches/auto_satin.py build_graph`) and cuts each column where the route
enters and leaves it (`SatinColumn.split`, `lib/elements/satin_column.py`). The cut fails two ways:

1. **A piece is dropped** (Lora "Y", Caladea "v"). `split` sets a piece to None when either rail is
   shorter than the column's `zigzag_spacing` ("prevent error when split points lies at the start or
   end"), and `operations_to_elements_and_trims` skips a None. At a slanted end the short rail of the
   last 1 mm piece is under 0.4 mm: the "Y" route sews `c2 0.889-1.000` first, it comes back None, and
   the left arm's last 0.6 mm (rails past the last rung) is never sewn.
2. **A rung is read as a rail** (C059 "f" and "A", Inter "t"). A piece left with 0 or 2 rungs gets
   rungs from `_add_rungs_if_necessary` / `_add_rung`, which scales a rung under 5 px by 3 "so that it
   definitely intersects". Near the cut it crosses an original rung, crosses three paths, and
   `rail_indices` (rails = subpaths crossing more than two others, else the two longest) takes it for
   a rail: C059 "A" 8 mm's left-foot piece reads a 3.4 mm vertical line as a rail reaching 1.1 mm
   below the baseline; the "f" hook sews to a line 0.8 mm above the letter.

The drift check only fires when the extent moves 5 %. `repair_sweep.py` + `engine_check.py` show the
same faults silently in 16 more census letters (21 of the 723 routed): `engine_check.py` reads every
routed piece with the engine's own `SatinColumn.rails` and finds 14 letters with a piece sewn between a
rail and a rung, and 21 with 0.5-9.3 mm of rail no piece covers (`engine_check.txt`).

## Fix: keep the engine's route, rewrite the pieces it cut wrongly

`svg/route_repair.py repair_routed_satins`, run by `tools.run_tool_core` on every auto_satin output
(so `tools auto-satin` gets it too), before the drift check:

* matches each output satin to the source column whose two rails its subpaths lie on (0.1 mm);
* a piece the engine's rail rule would misread (mirror: `svg/units.satin_rail_indices`) is rebuilt
  from the source: the same rails cut at the same places, the source rungs that cross both (as
  `_assign_rungs_to_split_rails`), lengthened by 0.1 mm, one of any rungs that cross each other, and
  where the piece has 0 or 2 rungs, rungs of its own that cross the two rails and nothing else;
* where no piece covers part of a source rail, the neighbouring piece is stretched over it, so the
  route, its order and its travel are unchanged;
* each rebuilt piece is checked with the rail rule before it's kept (`unrepaired` in the payload if not).

Rail pairing mirrors `SatinColumn._get_rails_to_reverse` (ten samples, reversed vs not): the C059
"g" bowl is a ring whose rails run opposite ways, where an endpoint test paired them wrong.

`svg/units._polylines_intersect` now counts a touch as a crossing, as shapely's `intersects` (the
engine's) does: a C059 Bold "r" 8 mm rung passes through a rail vertex, and the old test read it as
missing the rail.

## Found on the way: 7 planned columns the engine read with a rung for a rail

`planner_svgs.py` + `rung_check.py`: of 4,757 columns text-to-satin writes for the census (unrouted),
the engine read 7 with a rung for a rail (C059 Bold "J" 8 and 15, "r" 8; Inter Bold "j" 15 and "t"
15; Liberation Sans Bold "j" 15; Nimbus Sans Bold "j" 15), and 105 rungs missed a rail. Two causes:
fan rungs crossing each other (each crosses three paths), and a rung that only just reaches a curved
rail in our flattening and misses it in the engine's (the "r", by 0.0002 mm).
`glyph_columns._rails_read_first` (called by `satin_d_curves`) lengthens a rung end within the fit
tolerance (0.05 mm) of its rail by that much, drops crossing rungs only where the column would
otherwise be misread, and falls back to `satin_d` (node pairs, no rungs) if it still would be. After:
0 misread, 11 rungs missing a rail (ignored by the engine; none changes which subpaths are rails).

The lengthening rewrites 1,013 letters' SVG. `rung_noop.py` plans 100 of them both ways with the
binary: same stitch count every time, 97 identical to 0.003 mm, the largest move 0.08 px (0.02 mm,
Lora "Z" 15). The 7 change, as intended (`images/misread_columns.png`): Inter "t" and the four "j"s
sew their foot hooks as a satin instead of a fan converging outside the letter; the C059 "r" shoulder
sews between its rails; the C059 "J" ball no longer throws stitches out of its bottom left. The "J"
ball is still a fan to a one-node rail (the planner's column, sewn as written now): a drop pile at
the stub, left as a planner question.

## Results

* All five P1-26f letters route: `images/five_letters.png` (engine's cut | repaired, whole letters,
  source rails in red). "Y" and "v": arm tips sewn to the end. "f": no stitch above the hook. "A":
  the left foot's right half sewn, nothing below the baseline. "t": its hook column was one of the 7
  the engine misread before routing (below); written rails-first, the engine's own cut is right and
  both tiles match.
* Sweep (`repair_sweep.json`): 723 routed letters, 14 pieces rebuilt, 8 extended, 0 unrepaired, 0 over
  the drift tolerance, 0 errors. `engine_check.txt`: every repaired letter 0 misread, 0 mm bare.
* Tests: `tests/test_route_repair.py`: piece-level (dropped tip, rung as rail, opposite rails with
  crossing rungs), the touch rule, the writer (crossing rungs, a rung just reaching, a sound column
  untouched), and engine-backed differentials: crossing rungs sew the X, thinned they sew the rails;
  Lora "Y" 8 mm sews 0.4 mm further left repaired; C059 Bold "f" 8 mm stays 0.5 mm lower.

## Scripts

`trace_route.py` (engine pipeline from source, per operation), `repair_sweep.py` (census through
text-to-satin, what the repair did; `REPAIR_SVGS=DIR` keeps before / engine / repaired SVGs),
`engine_check.py` (judge those with the engine's reader), `planner_svgs.py` + `rung_check.py` (planned
columns, engine's reading), `rung_noop.py` (plans before / after the writer change), `draw_compare.py`,
`draw_plans.py`. The source-run scripts need `scripts/setup_engine_source.sh`'s venv.

## Lessons (auto-digitizer)

* The engine's router cuts satins with no check that the pieces survive: a piece can vanish (a rail
  under `zigzag_spacing`) or come back with a rung for a rail. Judge a routed design against its
  source columns: every source rail covered, every piece read with its own rails.
* A rung must cross its rails with margin: shapely's `intersects` decides, on the engine's own
  flattening of the curve. A rung that only just touches in yours can miss in the engine's, and a
  rung that misses (or crosses another rung) can be read as a rail.
* A check with a tolerance (5 % extent) finds the worst cases of a fault; sweep for the fault itself.
  Here the drift check saw 5 letters, the fault was in 21.
