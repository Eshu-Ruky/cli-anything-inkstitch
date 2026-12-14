"""THE stitch command stream: one decoder, one cut rule, one colour-block rule.

Every reader of engine output used to decode the command stream itself (the
CSV export, a pyembroidery pattern, a machine file), and the copies disagreed:
STOP and NEEDLE_SET came back "OTHER" in one, a needle change was a colour
change in another, a one-stitch block was kept by one counter and dropped by
the next. Everything here works on one shape, a list of
``(command, x_mm, y_mm)`` -- the CSV's own rows -- and the rules live once:

* ``from_csv``      -- the engine's CSV export (``lib/output.py`` via
                       pyembroidery's CsvWriter; units 1/10 mm)
* ``from_pattern``  -- a decoded pyembroidery pattern (the engine writes machine
                       files with pyembroidery, ``lib/output.py
                       write_embroidery_file``); NEEDLE_SET is a colour change,
                       as the CSV writes it
* ``from_file``     -- a machine file, read by engine_output.read_machine_file
                       (the JEF read settings)
* ``CUT_COMMANDS``  -- what cuts the thread between two needle drops (P9-3c:
                       TRIM, COLOR_CHANGE or STOP; the engine writes a stop as
                       TRIM, STOP, JUMP)
* ``jump_cut_flags`` -- per JUMP: was the thread cut since the last STITCH
* ``color_blocks``  -- stitch-holding colour blocks: a colour change starts a
                       new block only after stitching (NEEDLE_SET formats
                       announce the first needle), a STOP does not start one
"""
from __future__ import annotations

import re
from collections.abc import Iterable

Record = tuple[str, float, float]

CUT_COMMANDS = frozenset({"TRIM", "COLOR_CHANGE", "STOP"})
# rows that carry a needle position (colour-change / end rows do not)
POSITIONED = frozenset({"STITCH", "JUMP", "TRIM"})

_CSV_STITCH = re.compile(r'^"\*","\d+","(\w+)[^"]*","(-?[\d.eE+-]+)","(-?[\d.eE+-]+)"', re.M)


def from_csv(text: str) -> list[Record]:
    """(command, x_mm, y_mm) per CSV stitch row. CSV units are 1/10 mm."""
    return [(m.group(1), float(m.group(2)) / 10.0, float(m.group(3)) / 10.0)
            for m in _CSV_STITCH.finditer(text)]


def _names() -> dict[int, str]:
    import pyembroidery as pe
    return {pe.STITCH: "STITCH", pe.JUMP: "JUMP", pe.TRIM: "TRIM", pe.STOP: "STOP",
            pe.COLOR_CHANGE: "COLOR_CHANGE", pe.NEEDLE_SET: "COLOR_CHANGE",
            pe.END: "END"}


def from_pattern(pattern) -> list[Record]:
    """The stream of a decoded pyembroidery pattern, in mm. Flags above the
    command bits are masked (COMMAND_MASK); an unknown command is "OTHER"."""
    import pyembroidery as pe
    names = _names()
    return [(names.get(c & pe.COMMAND_MASK, "OTHER"), x / 10.0, y / 10.0)
            for x, y, c in pattern.stitches]


def from_file(path: str) -> list[Record]:
    """The stream of a machine file (JEF read settings included)."""
    from cli_anything_inkstitch.engine_output import read_machine_file
    return from_pattern(read_machine_file(path))


def jump_cut_flags(commands: Iterable[str | Record]) -> list[bool]:
    """One flag per JUMP record: was the thread cut (CUT_COMMANDS) since the
    last STITCH? Takes command names or stream records."""
    cut: list[bool] = []
    since_stitch = False
    for rec in commands:
        cmd = rec if isinstance(rec, str) else rec[0]
        if cmd == "STITCH":
            since_stitch = False
        elif cmd in CUT_COMMANDS:
            since_stitch = True
        elif cmd == "JUMP":
            cut.append(since_stitch)
    return cut


def color_blocks(stream: list[Record]) -> list[list[Record]]:
    """The stream cut into colour blocks, each holding at least one STITCH.

    A COLOR_CHANGE starts a new block only once the current one has stitched,
    so a leading needle announcement or a doubled change opens no empty
    block; a STOP pauses on the same thread and starts none. Records up to
    END are kept, the change record itself is dropped.
    """
    blocks: list[list[Record]] = [[]]
    stitched = [False]
    for rec in stream:
        cmd = rec[0]
        if cmd == "END":
            break
        if cmd == "COLOR_CHANGE":
            if stitched[-1]:
                blocks.append([])
                stitched.append(False)
            continue
        blocks[-1].append(rec)
        if cmd == "STITCH":
            stitched[-1] = True
    return [b for b, s in zip(blocks, stitched) if s]
