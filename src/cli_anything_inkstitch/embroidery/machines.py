"""Machine profiles (P9-2i): hoops, file format and stitch limits per machine.

The profile list is zigzag's `src/machine/profiles.json` (simpsoka/zigzag
89012b5, Apache-2.0, vendored unmodified as `data/machine_profiles.json`;
notice in THIRD_PARTY_NOTICES.md). It is NOT an Ink/Stitch fact: each entry
names its own source (a maker's manual or product page) and says whether
zigzag sewed on it (`tested`). Only 5 of 91 are tested; we pass `source` and
`tested` through so nobody mistakes a product page for a sew-out.

What we derive, and where each fact comes from:

* hoop sizes: the profile's "WxH" strings, width first (Tajima SAI "300 wide
  x 200 deep" is "300x200"). A design may be hooped either way round, as
  lint's own hoop check already allows; `rotated` says when only the turned
  fit works.
* longest stitch the FILE can store: mined from the writer modules of
  pyembroidery, the library the engine writes through (`lib/output.py
  write_embroidery_file` -> `pystitch.write`; pystitch is the engine's fork of
  pyembroidery and is frozen inside the binary). Each writer declares
  `MAX_STITCH_DISTANCE` in 0.1 mm; the encoder splits a longer stitch into
  several records. DST 121 -> 12.1 mm, PES 2047 -> 204.7 mm. Proven against
  the engine in tests/test_machines.py (a 15 mm satin keeps 15 mm stitches in
  PES and none over 12.1 mm in DST, same thread length).
* shortest stitch the MACHINE sews: the profile's `min_stitch_mm` (3 of 91
  have one). The engine reads its own floor from the SVG metadata
  `min_stitch_len_mm` (`lib/extensions/output.py` -> `stitch_groups_to_stitch_plan`
  -> `lib/stitch_plan/color_block.py filter_duplicate_stitches`, which drops
  every stitch of that length or less), so `document set-machine` writes it
  there.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

PROFILES_PATH = Path(__file__).resolve().parent.parent / "data" / "machine_profiles.json"
PROFILES_SOURCE = "simpsoka/zigzag 89012b5 src/machine/profiles.json (Apache-2.0)"

_HOOP_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*[xX×]\s*(\d+(?:\.\d+)?)\s*$")


@lru_cache(maxsize=1)
def profiles() -> list[dict]:
    with open(PROFILES_PATH, encoding="utf-8") as fh:
        return json.load(fh)["machines"]


def parse_hoop(text: str) -> dict:
    m = _HOOP_RE.match(text)
    if not m:
        raise ValueError(f"not a hoop size: {text!r} (want WIDTHxHEIGHT in mm)")
    return {"name": text.strip(), "width_mm": float(m.group(1)),
            "height_mm": float(m.group(2))}


def find(name: str) -> dict:
    """A profile by id, or by a case-insensitive piece of its id or name.

    Raises LookupError listing the candidates when nothing or more than one
    matches (an exact id always wins).
    """
    q = name.strip().lower()
    all_ = profiles()
    for p in all_:
        if p["id"].lower() == q:
            return p
    hits = [p for p in all_ if q in p["id"].lower() or q in p["name"].lower()]
    if len(hits) == 1:
        return hits[0]
    if not hits:
        raise LookupError(f"no machine profile matches {name!r} "
                          "(`document list-machines` lists them)")
    raise LookupError(f"{len(hits)} machine profiles match {name!r}: "
                      + ", ".join(p["id"] for p in hits[:12])
                      + (" ..." if len(hits) > 12 else ""))


def writer_limits(fmt: str | None) -> dict | None:
    """Longest stitch and jump one record of `fmt` can hold, in mm.

    Read from pyembroidery's writer module for the format (MAX_STITCH_DISTANCE,
    MAX_JUMP_DISTANCE, in 0.1 mm). None when there is no writer: the engine's
    output extension cannot write that format either.
    """
    if not fmt:
        return None
    fmt = fmt.lower().lstrip(".")
    from pyembroidery.PyEmbroidery import supported_formats
    entry = next((f for f in supported_formats()
                  if f.get("extension") == fmt and "writer" in f), None)
    if entry is None:
        return None
    mod = entry["writer"]          # the writer module itself
    stitch = getattr(mod, "MAX_STITCH_DISTANCE", None)
    jump = getattr(mod, "MAX_JUMP_DISTANCE", None)
    return {"format": fmt,
            "max_stitch_mm": None if stitch is None else round(stitch / 10, 1),
            "max_jump_mm": None if jump is None else round(jump / 10, 1)}


def machine_record(profile: dict) -> dict:
    """The session's `machine` entry: what a later lint or export needs."""
    hoops = [parse_hoop(h) for h in profile["hoops"]]
    limits = writer_limits(profile.get("format"))
    return {
        "id": profile["id"],
        "name": profile["name"],
        "brand": profile["brand"],
        "hoops": hoops,
        "default_hoop": profile["default_hoop"],
        "format": profile.get("format"),
        "format_writable": limits is not None,
        "max_stitch_mm": limits and limits["max_stitch_mm"],
        "min_stitch_mm": profile.get("min_stitch_mm"),
        "source": profile["source"],
        "tested": bool(profile.get("tested")),
        "profiles_source": PROFILES_SOURCE,
    }


def fit_hoops(width_mm: float, height_mm: float, hoops: list[dict]) -> list[dict]:
    """Hoops the design fits, smallest area first. `rotated` marks a fit
    that needs the design turned 90 degrees."""
    out = []
    for h in hoops:
        hw, hh = h["width_mm"], h["height_mm"]
        straight = width_mm <= hw and height_mm <= hh
        turned = width_mm <= hh and height_mm <= hw
        if straight or turned:
            out.append({**h, "rotated": not straight})
    return sorted(out, key=lambda h: (h["width_mm"] * h["height_mm"], h["rotated"]))


def lint_findings(machine: dict | None, design_w: float | None, design_h: float | None,
                  stitch_lengths_mm, finding) -> tuple[list[dict], dict | None]:
    """Machine checks for `validate lint`: the smallest hoop of the machine
    the design fits, and stitches longer than one record of its format.

    No short-stitch check: the machine's floor goes into the engine's own
    `min_stitch_len_mm` (set-machine), which drops those stitches from the
    plan, and the stitches it keeps that short are lock stitches (exempt in
    color_block.py), which would only make noise (CLAUDE.md 4a).

    `stitch_lengths_mm` are the plan's needle-to-needle lengths inside each
    continuous section (lint.py _plan_findings measures the same ones).
    Returns (findings, summary); summary is None without a machine.
    """
    if not machine:
        return [], None
    out: list[dict] = []
    summary: dict = {"id": machine["id"], "name": machine["name"],
                     "format": machine.get("format"), "tested": machine.get("tested")}
    if design_w is not None and design_h is not None:
        fits = fit_hoops(design_w, design_h, machine["hoops"])
        summary["smallest_hoop"] = fits[0] if fits else None
        if not fits:
            biggest = max(machine["hoops"], key=lambda h: h["width_mm"] * h["height_mm"])
            out.append(finding(
                "error", "design", "machine_hoop",
                f"design is {design_w:.1f} × {design_h:.1f} mm; no hoop of "
                f"{machine['name']} holds it (largest {biggest['name']} mm) — "
                "resize, or split it with `multihoop`",
                design_mm=[round(design_w, 1), round(design_h, 1)],
                hoops=[h["name"] for h in machine["hoops"]],
                largest_hoop_mm=[biggest["width_mm"], biggest["height_mm"]]))
    cap = machine.get("max_stitch_mm")
    if cap:
        over = [d for d in stitch_lengths_mm if d > cap]
        if over:
            out.append(finding(
                "warning", "design", "machine_stitch_record",
                f"{len(over)} stitch(es) longer than one {machine['format'].upper()} "
                f"record holds ({cap:g} mm), the longest {max(over):.1f} mm: the file "
                "stores each as a jump plus a stitch, which some machines sew as two "
                "needle drops or trim",
                count=len(over), longest_mm=round(max(over), 2), record_max_mm=cap))
    return out, summary
