"""stitch_stream: the one command-stream decoder (M-4 B1). Known-answer
controls (CLAUDE.md 4a): each pattern below has an answer worked out by hand,
and every projection (worksheet.machine_summary, needle_path.thread_blocks,
design_model._cut_from_commands, engine_gate.stream_stats) must agree with it."""
from __future__ import annotations

import pyembroidery as pe
import pytest

from cli_anything_inkstitch import stitch_stream as ss


def _pattern(*recs):
    p = pe.EmbPattern()
    p.add_thread("#ff0000")
    p.add_thread("#00ff00")
    p.add_thread("#0000ff")
    for cmd, x, y in recs:
        p.add_stitch_absolute(cmd, x, y)
    return p


def test_needle_set_is_a_colour_change_and_stop_keeps_its_name():
    p = _pattern((pe.NEEDLE_SET, 0, 0), (pe.STITCH, 0, 0), (pe.STOP, 0, 0),
                 (pe.STITCH, 10, 0), (pe.END, 10, 0))
    assert [r[0] for r in ss.from_pattern(p)] == [
        "COLOR_CHANGE", "STITCH", "STOP", "STITCH", "END"]


def test_flags_above_the_command_byte_are_masked():
    p = _pattern((pe.STITCH | 0x1000, 0, 0), (pe.JUMP | 0x2000, 5, 0))
    assert [r[0] for r in ss.from_pattern(p)] == ["STITCH", "JUMP"]


def test_leading_needle_set_and_doubled_change_open_no_block():
    p = _pattern((pe.NEEDLE_SET, 0, 0), (pe.STITCH, 0, 0), (pe.STITCH, 10, 0),
                 (pe.COLOR_CHANGE, 10, 0), (pe.COLOR_CHANGE, 10, 0),
                 (pe.STITCH, 20, 0), (pe.END, 20, 0))
    blocks = ss.color_blocks(ss.from_pattern(p))
    assert [sum(r[0] == "STITCH" for r in b) for b in blocks] == [2, 1]
    from cli_anything_inkstitch.embroidery.worksheet import machine_summary
    s = machine_summary(p)
    assert s["color_changes"] == 1
    assert [b["stitches"] for b in s["blocks"]] == [2, 1]
    from cli_anything_inkstitch.embroidery.needle_path import thread_blocks
    assert len(thread_blocks(p, "dst")) == 2


def test_stop_trim_jump_is_a_cut_move():
    # the engine writes a stop as TRIM, STOP, JUMP (P9-3c)
    recs = [("STITCH", 0, 0), ("TRIM", 0, 0), ("STOP", 0, 0), ("JUMP", 20, 0),
            ("STITCH", 20, 0), ("JUMP", 40, 0), ("STITCH", 40, 0)]
    assert ss.jump_cut_flags(recs) == [True, False]
    from cli_anything_inkstitch.artifact.engine_gate import stream_stats
    st = stream_stats(recs)
    assert [m["mm"] for m in st["untrimmed_moves"]] == [20.0]
    csv = "\n".join(f'"*","{i}","{c}","{x * 10}","{y * 10}"' for i, (c, x, y) in enumerate(recs))
    from cli_anything_inkstitch.artifact.design_model import _cut_from_commands
    assert _cut_from_commands(csv.encode()) == [True, False]
    assert ss.from_csv(csv) == [(c, float(x), float(y)) for c, x, y in recs]


def test_a_stop_starts_no_colour_block():
    p = _pattern((pe.STITCH, 0, 0), (pe.STOP, 0, 0), (pe.STITCH, 10, 0), (pe.END, 0, 0))
    assert len(ss.color_blocks(ss.from_pattern(p))) == 1
    from cli_anything_inkstitch.embroidery.worksheet import machine_summary
    assert machine_summary(p)["stops"] == 1


def test_split_dst_stitch_is_one_thread():
    # DST stores a 15 mm stitch as jump + stitch; thread_blocks calls it "split"
    p = _pattern((pe.STITCH, 0, 0), (pe.JUMP, 75, 0), (pe.STITCH, 150, 0), (pe.END, 150, 0))
    from cli_anything_inkstitch.embroidery.needle_path import thread_blocks
    kinds = [k for *_ab, k in thread_blocks(p, "dst")[0]["segments"]]
    assert kinds == ["split"]


@pytest.mark.parametrize("fmt", ["dst", "jef"])
def test_from_file_reads_through_the_one_reader(tmp_path, fmt):
    p = _pattern((pe.STITCH, 0, 0), (pe.STITCH, 30, 0), (pe.TRIM, 30, 0),
                 (pe.JUMP, 100, 0), (pe.STITCH, 100, 0), (pe.END, 100, 0))
    path = tmp_path / f"t.{fmt}"
    pe.write(p, str(path), {"trims": True})   # the engine writes JEF trims (three zero jumps)
    cmds = [c for c, _x, _y in ss.from_file(str(path))]
    assert cmds.count("STITCH") >= 3
    assert "TRIM" in cmds
