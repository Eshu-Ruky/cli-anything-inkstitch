"""P9-2g/h control: the traced export must be the binary's export, byte for byte,
and the traced machine stream must match pyembroidery's read of that file.

  INKSTITCH_SRC_PYTHON=... INKSTITCH_SRC=... python parity.py SVG [FMT ...]
"""
import sys
import tempfile
from pathlib import Path

import pyembroidery

from cli_anything_inkstitch.binary import discover, run_extension_full, run_trace
from cli_anything_inkstitch.embroidery.plan_trace import align_records, explain_trims

svg = sys.argv[1]
for fmt in sys.argv[2:] or ["dst"]:
    t = run_trace(svg, fmt)
    traced = bytes.fromhex(t["file_hex"])
    binary, _ = run_extension_full(discover(), "output", svg, args={"format": fmt}, capture_stdout=True)
    names = pyembroidery.get_common_name_dictionary()
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / f"x.{fmt}"
        p.write_bytes(traced)
        pat = pyembroidery.read(str(p))
    rec = [(x, y, names.get(c & 255)) for x, y, c in pat.stitches]
    chk = align_records(t, rec)
    els = chk.pop("elements")
    # control: per element, the read file's stitch count must equal the encoded stream's
    from collections import Counter
    enc_n = Counter(m["element"] for m in t["machine"] if m["cmd"] == "STITCH")
    read_n = Counter(e for r, e in zip(rec, els) if r[2] == "STITCH")
    unknown = sum(1 for r in t["plan"] if r["role"] == "unknown")
    ex = explain_trims(t)
    diff = [i for i in range(min(len(traced), len(binary))) if traced[i] != binary[i]]
    where = "" if not diff else f" differ at bytes {diff[0]}..{diff[-1]}"
    print(f"{Path(svg).name} {fmt}: identical={traced == binary} ({len(traced)} B{where}) aligned={chk['aligned']} "
          f"records={len(rec)}/{len(t['machine'])} skipped={chk['skipped_encoded_stitches']} "
          f"added={chk['added_read_records']} unmatched={chk['first_unmatched']} "
          f"per_element_stitches_equal={enc_n == read_n} "
          f"elements={len(t['elements'])} unattributed={unknown} trims={ex['trims']} "
          f"untrimmed_jumps={ex['untrimmed_jumps']} by_reason={ex['by_reason']}")
