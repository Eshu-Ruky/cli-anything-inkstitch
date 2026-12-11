"""P7-9c evidence: fill seams on round_patch at 150 mm in a 100x100 hoop.

Usage: python docs/evidence/P7-9c/run_seams.py OUT_DIR

Builds round_patch (tests/fixtures/reference) resized to 150 mm, splits it
2 x 2 four ways, exports every hooping's stitch plan as engine CSV (no DST
stitch splitting) and measures, on the reassembled plan:

* row ends at the vertical seam (rows run across it): where hooping 1's
  rows end and hooping 2's begin, per row, between y 20 and 80 mm;
* the share of those rows that open a gap when hooping 2 lands d mm off
  (d = 0.5 .. 2.5), i.e. the overlap budget;
* travel lying on top of the fill in every hooping (exposed_travel; its
  control is in tests/test_multihoop.py::TestExposedTravel);
* stitches, trims, and fill travel per variant.

Variants: old (straight, 1 mm: the P7-8 behaviour), straight_2mm,
vertical_only (the first P7-9c cut: only the seam the rows cross is
staggered), staggered (the default: both). The horizontal seam (rows run
along it) is read with edge_ends between hoopings 1 and 3, x 20 to 80 mm.

Then the same patch with its rows at 20 degrees (inkstitch:angle 20: they
cross the vertical seam at 70 and the horizontal one at 20), split by
default (the 20-degree seam in 10 mm bands stepped across) and with the
short 2 mm along-the-rows bands forced on every seam (a20_short_bands), to
show why seams the rows run along get long bands. render_parallel.py draws
that pair.
"""
from __future__ import annotations

import json
import shutil
import statistics
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "tests"))
from multihoop_measure import (
    block_of,
    edge_ends,
    exposed_travel,
    read_csv_plan,
    row_ends,
    segments,
)

VARIANTS = {
    "old": ["--fill-seam-overlap-mm", "1", "--seam-stagger-mm", "0"],
    "straight_2mm": ["--fill-seam-overlap-mm", "2", "--seam-stagger-mm", "0"],
    "vertical_only": ["--parallel-band-mm", "0"],     # the first P7-9c cut
    "staggered": [],
}
FILL = "#2e7d32"


def cli(*args):
    """In-process, so staggered_all can lower the module's crossing rule."""
    from click.testing import CliRunner

    from cli_anything_inkstitch.cli import root
    res = CliRunner().invoke(root, ["--json", *args], catch_exceptions=False)
    if res.exit_code:
        raise SystemExit(res.output)
    return json.loads(res.output)


def csv_of(svg: Path) -> Path:
    from cli_anything_inkstitch.binary import discover, run_extension_full
    data, _ = run_extension_full(discover(), "output", str(svg), args={"format": "csv"},
                                 capture_stdout=True)
    p = svg.with_suffix(".csv")
    p.write_bytes(data)
    return p


def main(out: Path):
    out.mkdir(parents=True, exist_ok=True)
    base = out / "rp150.svg"
    proj = out / "rp150.json"
    if not base.exists():
        shutil.copy(REPO / "tests/fixtures/reference/round_patch.svg", base)
        cli("document", "open", "--svg", str(base), "--project", str(proj))
        cli("document", "resize", "--project", str(proj), "--width-mm", "150")
        cli("document", "save", "--project", str(proj), "--svg-out", str(base))
    summary = {}
    for name, flags in VARIANTS.items():
        vd = out / name
        res = cli("multihoop", "split", "--project", str(proj), "--hoop", "100x100",
                  "--out-dir", str(vd), "--format", "dst", *flags)
        plans = {}
        for h in res["hoops"]:
            c = csv_of(Path(h["svg"]))
            x0, y0, x1, y1 = h["frame_mm"]
            plans[h["hoop"]] = (read_csv_plan(c), ((x0 + x1) / 2, (y0 + y1) / 2),
                                block_of(c, FILL))
        row = {"stitches": {}, "trims": {}, "fill_travel_mm": {}, "exposed_travel_mm": {}}
        for k, (pl, _c, blk) in plans.items():
            row["stitches"][k] = sum(1 for r in pl if r[2] == "STITCH")
            row["trims"][k] = sum(1 for r in pl if r[2] == "TRIM")
            segs = segments(pl)
            tot, exp, _ = exposed_travel(segs, blk)
            row["fill_travel_mm"][k] = round(tot, 1)
            row["exposed_travel_mm"][k] = round(exp, 1)
        # vertical seam: hooping 1 (left) and 2 (right), rows y 20..80 mm
        ends = row_ends(*plans[1], *plans[2], (20.0, 80.0))
        gaps = [b - a for _y, a, b in ends]      # negative = overlap
        a_ends = [a for _y, a, _b in ends]
        row["rows_measured"] = len(ends)
        row["row_end_spread_mm"] = round(statistics.pstdev(a_ends), 2)
        row["row_end_range_mm"] = round(max(a_ends) - min(a_ends), 2)
        row["overlap_median_mm"] = round(-statistics.median(gaps), 2)
        row["gap_rows_when_off_by"] = {
            str(d): round(sum(1 for g in gaps if g + d > 0) / len(gaps), 3)
            for d in (0.5, 1.0, 1.5, 2.0, 2.5)}
        # horizontal seam: hooping 1 (above) and 3 (below), x 20..80 mm
        hend = edge_ends(*plans[1], *plans[3], (20.0, 80.0))
        hgaps = [b - a for _x, a, b in hend]
        row["h_edge_range_mm"] = round(max(a for _x, a, _b in hend) - min(a for _x, a, _b in hend), 2)
        row["h_overlap_median_mm"] = round(-statistics.median(hgaps), 2)
        row["h_gap_columns_when_off_by"] = {
            str(d): round(sum(1 for g in hgaps if g + d > 0) / len(hgaps), 3)
            for d in (1.5, 2.0, 2.5)}
        row["jumps_and_trims"] = sum(1 for pl, _c, _b in plans.values() for r in pl
                                     if r[2] in ("JUMP", "TRIM"))
        row["fill_seams"] = res["fill_seams"]
        summary[name] = row
        print(name, json.dumps({k: v for k, v in row.items() if k != "fill_seams"}))
    # rows at 20 degrees: default vs stagger forced on every seam
    from cli_anything_inkstitch.embroidery import multihoop as mh
    a20 = out / "rp150_a20.svg"
    a20.write_text(base.read_text().replace('id="patch_fill"', 'id="patch_fill" inkstitch:angle="20"', 1))
    cli("document", "open", "--svg", str(a20), "--project", str(out / "rp150_a20.json"))
    for name, rule in (("a20_default", mh.STAGGER_MIN_CROSS_DEG), ("a20_short_bands", 0.0)):
        keep, mh.STAGGER_MIN_CROSS_DEG = mh.STAGGER_MIN_CROSS_DEG, rule
        try:
            res = cli("multihoop", "split", "--project", str(out / "rp150_a20.json"),
                      "--hoop", "100x100", "--out-dir", str(out / name), "--format", "dst")
        finally:
            mh.STAGGER_MIN_CROSS_DEG = keep
        row = {"stitches": {}, "fill_travel_mm": {}, "exposed_travel_mm": {},
               "seams": [(f["axis"], f["rows_cross_deg"], f["staggered"]) for f in res["fill_seams"]]}
        for h in res["hoops"]:
            c = csv_of(Path(h["svg"]))
            pl = read_csv_plan(c)
            tot, exp, _ = exposed_travel(segments(pl), block_of(c, FILL), row_angle_deg=-20)
            k = h["hoop"]
            row["stitches"][k] = sum(1 for r in pl if r[2] == "STITCH")
            row["fill_travel_mm"][k] = round(tot, 1)
            row["exposed_travel_mm"][k] = round(exp, 1)
        summary[name] = row
        print(name, json.dumps(row))
    (out / "summary.json").write_text(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
