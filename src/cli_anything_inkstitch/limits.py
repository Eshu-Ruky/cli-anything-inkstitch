"""Shop limits files for `validate lint` (P9-2c).

A shop's thresholds — narrowest and widest satin, smallest letters, longest
untrimmed jump and so on — and the machine they go with, read from the
"stitch-limits" JSON format, version 1, defined by simpsoka/zigzag
(``docs/stitch-limits.md``, Apache-2.0; see THIRD_PARTY_NOTICES.md). Reading
the same format means one shop file works in both tools.

Reader rules, as that page sets them:

* refuse a file whose ``format`` is not ``"stitch-limits"`` or whose
  ``units`` is not ``"mm"`` (a file in other units is refused, not misread);
* a missing limit takes its usual value; a value outside its range is brought
  to the nearest end of the range (reported in ``clamped``);
* keys it does not know are ignored (reported in ``ignored``), so a later
  version's file still reads.

Limits change only what is reported, never a stitch. None of this is an
Ink/Stitch fact: the engine reads no limits file, so nothing here is written
to the SVG.

Usual values. Where we already had a constant, our constant stays the
default (P9-2 task: "our current constants become the defaults"), so a
project with no limits file lints exactly as before. Where zigzag's usual
value differs, both are listed below. Checks that are new with P9-2d take
zigzag's usual value.

==================  =======  =========  =====================================
key                 ours     zigzag     where ours comes from
==================  =======  =========  =====================================
narrowest_satin     1.0      1          gate.py SATIN_NARROW_WARN_MM
widest_satin        8.0      7          gate.py SATIN_WIDE_WARN_MM
smallest_fill       1.5      1.5        new (fill_small)
narrowest_fill      2.5      2.5        new (fill_narrow)
smallest_letters    4.0      4          lint.py TEXT_MIN_MM
narrowest_gap       1.0      1          new (gap_narrow)
longest_jump        12.1     12.1       new (jump_untrimmed)
shortest_piece      2.0      2          new (piece_short)
thickest_thread     20       20         read, not checked (see NOT_CHECKED)
hoop_room           0.0      3          lint.py _hoop_findings had no margin
==================  =======  =========  =====================================

machine.longest_stitch defaults to 12.0 (gate.py SATIN_MAX_WIDTH_MM, the
stitch_long error line); zigzag's default is 12.1, the DST limit.
"""

from __future__ import annotations

import json
from pathlib import Path

from cli_anything_inkstitch.errors import UserError

FORMAT = "stitch-limits"
VERSION = 1

# Satin width limits, mm (zigzag physics: too narrow = perforation, too wide =
# loose loops that snag). The gate's error/warning lines and the lint
# defaults below are these same numbers; they live here, not in the gate, so
# pure modules (embroidery/, trace/) need not import the editor package.
SATIN_MIN_WIDTH_MM = 0.5
SATIN_MAX_WIDTH_MM = 12.0
SATIN_NARROW_WARN_MM = 1.0
SATIN_WIDE_WARN_MM = 8.0
SATIN_LONG_WARN_MM = 150.0

# key -> (our usual value, (low, high)) — ranges from zigzag docs/stitch-limits.md
LIMITS: dict[str, tuple[float, tuple[float, float]]] = {
    "narrowest_satin": (SATIN_NARROW_WARN_MM, (0.0, 3.0)),
    "widest_satin": (SATIN_WIDE_WARN_MM, (3.0, 15.0)),
    "smallest_fill": (1.5, (0.0, 10.0)),
    "narrowest_fill": (2.5, (0.0, 10.0)),
    "smallest_letters": (4.0, (0.0, 15.0)),
    "narrowest_gap": (1.0, (0.0, 5.0)),
    "longest_jump": (12.1, (1.0, 50.0)),
    "shortest_piece": (2.0, (0.0, 20.0)),
    "thickest_thread": (20.0, (5.0, 60.0)),
    "hoop_room": (0.0, (0.0, 20.0)),
}
# zigzag gives no ranges for the machine block; these keep a typo from
# turning a check off (a 0 mm longest stitch would flag every stitch)
MACHINE: dict[str, tuple[float, tuple[float, float]]] = {
    "longest_stitch": (12.0, (1.0, 50.0)),
    "shortest_stitch": (0.0, (0.0, 3.0)),
}
MACHINE_TEXT = ("name", "format")
TOP_KEYS = {"format", "version", "name", "units", "limits", "machine"}

# Read and kept, but no lint check uses them yet. Listed in the payload so a
# shop does not assume a limit it set was enforced.
NOT_CHECKED = {
    "thickest_thread": "thread density: see `tools density-map`",
    "machine.shortest_stitch": "the engine drops stitches under min_stitch_len_mm "
                               "(`document set-min-stitch-len`); not linted",
    "machine.format": "the export format is `document set-machine-target`",
}


def _num(v, key: str) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise UserError(f"limits: {key} must be a number, got {v!r}")
    return float(v)


def parse(data: dict, source: str = "limits file") -> dict:
    """A validated, clamped limits dict from parsed JSON (reader rules above)."""
    if not isinstance(data, dict):
        raise UserError(f"{source}: not a JSON object")
    if data.get("format") != FORMAT:
        raise UserError(f"{source}: format is {data.get('format')!r}, not {FORMAT!r}")
    units = data.get("units", "mm")
    if units != "mm":
        raise UserError(f"{source}: units is {units!r}; only \"mm\" is read "
                        "(a file in other units is refused rather than misread)")
    clamped, ignored = [], sorted(k for k in data if k not in TOP_KEYS)
    out_limits: dict[str, float] = {}
    given = data.get("limits") or {}
    if not isinstance(given, dict):
        raise UserError(f"{source}: limits must be an object")
    for k, v in given.items():
        if k not in LIMITS:
            ignored.append(f"limits.{k}")
            continue
        val = _num(v, f"limits.{k}")
        lo, hi = LIMITS[k][1]
        if not lo <= val <= hi:
            clamped.append({"key": f"limits.{k}", "given": val,
                            "used": min(max(val, lo), hi)})
            val = min(max(val, lo), hi)
        out_limits[k] = val
    machine: dict = {}
    m = data.get("machine") or {}
    if not isinstance(m, dict):
        raise UserError(f"{source}: machine must be an object")
    for k, v in m.items():
        if k in MACHINE:
            val = _num(v, f"machine.{k}")
            lo, hi = MACHINE[k][1]
            if not lo <= val <= hi:
                clamped.append({"key": f"machine.{k}", "given": val,
                                "used": min(max(val, lo), hi)})
                val = min(max(val, lo), hi)
            machine[k] = val
        elif k in MACHINE_TEXT:
            machine[k] = str(v)
        elif k == "hoops":
            hoops = []
            for h in v or []:
                if (not isinstance(h, (list, tuple)) or len(h) != 2
                        or not all(isinstance(x, (int, float)) and x > 0 for x in h)):
                    raise UserError(f"{source}: machine.hoops entries are [width, height] in mm")
                hoops.append([float(h[0]), float(h[1])])
            machine["hoops"] = hoops
        else:
            ignored.append(f"machine.{k}")
    return {"format": FORMAT, "version": data.get("version", VERSION),
            "name": data.get("name"), "units": "mm",
            "limits": out_limits, "machine": machine,
            "clamped": clamped, "ignored": sorted(ignored)}


def load(path: str) -> dict:
    p = Path(path)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except OSError as e:
        raise UserError(f"cannot read limits file {path}: {e}") from e
    except ValueError as e:
        raise UserError(f"limits file {path} is not JSON: {e}") from e
    out = parse(data, source=str(path))
    out["source"] = str(p)
    return out


def effective(parsed: dict | None) -> dict:
    """Every limit and machine value in use: the file's, else the usual value."""
    parsed = parsed or {}
    lim = {k: (parsed.get("limits") or {}).get(k, v[0]) for k, v in LIMITS.items()}
    mach = {k: (parsed.get("machine") or {}).get(k, v[0]) for k, v in MACHINE.items()}
    mach["hoops"] = (parsed.get("machine") or {}).get("hoops")
    for k in MACHINE_TEXT:
        mach[k] = (parsed.get("machine") or {}).get(k)
    return {"limits": lim, "machine": mach}


def not_checked(parsed: dict | None) -> list[dict]:
    """Keys the file sets that no check reads yet."""
    if not parsed:
        return []
    out = []
    if "thickest_thread" in (parsed.get("limits") or {}):
        out.append({"key": "limits.thickest_thread", "why": NOT_CHECKED["thickest_thread"]})
    m = parsed.get("machine") or {}
    for k in ("shortest_stitch", "format"):
        if k in m:
            out.append({"key": f"machine.{k}", "why": NOT_CHECKED[f"machine.{k}"]})
    return out


# Hoop sizes `document set-hoop --preset` offers (mm).
HOOP_PRESETS = {
    "100x100": {"width_mm": 100.0, "height_mm": 100.0},
    "130x180": {"width_mm": 130.0, "height_mm": 180.0},
    "150x240": {"width_mm": 150.0, "height_mm": 240.0},
    "200x300": {"width_mm": 200.0, "height_mm": 300.0},
    "260x160": {"width_mm": 260.0, "height_mm": 160.0},
    "360x200": {"width_mm": 360.0, "height_mm": 200.0},
}
