"""A fix on every lint and gate finding (P9-2f).

Each finding gets three keys:

* ``fix`` — one CLI command line that addresses it, ready to run (``&&``
  joins several when one id each is needed), or None;
* ``by_hand`` — True when no command fixes it: the geometry has to be redrawn,
  or the finding is information that may need nothing at all;
* ``fix_note`` — one line on what the fix does or what to do by hand.

The idea is zigzag's (``src/checks.rs Fix`` / ``fixes_for``): an agent or the
MCP server can act on a finding without a lookup table of its own.

A fix is only a suggestion; nothing here runs it. Every command named here is
a real command of this CLI with real options:
tests/test_fixes.py resolves each one through the Click tree, and the
controls in tests/test_lint_p92.py run the fixes and lint again.

`FIXES` must name every check any of lint.py, artifact/gate.py,
artifact/engine_gate.py, cap.py and embroidery/machines.py can emit; tests/test_fixes.py reads the
check names out of their source and fails on one that is missing.
"""

from __future__ import annotations

import shlex
from collections.abc import Callable
from typing import Any

# smallest first, so the first that fits is the smallest
from cli_anything_inkstitch.limits import HOOP_PRESETS


def _q(v: Any) -> str:
    return shlex.quote(str(v))


class _Ctx:
    def __init__(self, project_file, design, limits, hoop):
        self.project = project_file
        self.design = design or {}
        self.limits = limits or {}
        self.hoop = hoop or {}

    def cmd(self, *parts: str, project: bool = True) -> str:
        p = f" --project {_q(self.project)}" if self.project and project else ""
        return f"cli-anything-inkstitch {parts[0]}{p}" + "".join(f" {x}" for x in parts[1:])


Fix = tuple[str | None, str]          # (command or None, note)
Builder = Callable[[dict, _Ctx], Fix]


def _hand(note: str) -> Builder:
    return lambda f, c: (None, note)


def _cmd(*parts: str, note: str, id_key: str = "object") -> Builder:
    """A command on the finding's object: {id} in parts is replaced."""
    def build(f, c):
        oid = f.get(id_key)
        if not oid or oid == "design":
            return None, note
        return c.cmd(*[p.replace("{id}", _q(oid)) for p in parts]), note
    return build


def _hoop_fix(f, c) -> Fix:
    w, h = f.get("design_mm") or [0, 0]
    room = float(f.get("room_mm") or 0)
    need = (w + 2 * room, h + 2 * room)
    fit = f.get("smallest_machine_hoop_mm")
    if fit:
        return (c.cmd("document set-hoop", f"--width-mm {fit[0]:g}", f"--height-mm {fit[1]:g}"),
                "use the smallest of the machine's hoops the design fits")
    fits = sorted(((v["width_mm"] * v["height_mm"], k) for k, v in HOOP_PRESETS.items()
                   if (need[0] <= v["width_mm"] and need[1] <= v["height_mm"])
                   or (need[0] <= v["height_mm"] and need[1] <= v["width_mm"])))
    if fits:
        return (c.cmd("document set-hoop", f"--name {fits[0][1]}"),
                ("use the smallest standard hoop the design fits, or resize the design "
                 "to the hoop (document resize --fit)"))
    hw, hh = (f.get("hoop_mm") or [0, 0])
    return (c.cmd("document resize", f"--fit {hw - 2 * room:g}x{hh - 2 * room:g}"),
            ("no standard hoop holds it: scale the design into the hoop (or split it, "
             "multihoop)"))


def _hoop_machine_fix(f, c) -> Fix:
    hoops = f.get("hoops_mm") or []
    if not hoops:
        return None, "no machine hoop given"
    room = float(f.get("room_mm") or 0)
    w, h = max(hoops, key=lambda x: x[0] * x[1])
    return (c.cmd("document resize", f"--fit {w - 2 * room:g}x{h - 2 * room:g}"),
            "scale the design into the machine's largest hoop, or split it (multihoop)")


def _cap_size_fix(axis: str) -> Builder:
    def build(f, c):
        lim = f.get("limit_mm")
        if not lim:
            return None, "resize the design to the cap's limits"
        return (c.cmd("document resize", f"--{axis}-mm {lim:g}"),
                (f"scale the design to the cap's {'height' if axis == 'height' else 'width'} "
                 "limit (settings are recalculated for the new size)"))
    return build


def _cap_underlay_fix(f, c) -> Fix:
    ids = f.get("ids") or []
    if not ids:
        return None, "apply the cap-small-text-satin preset to the narrow columns"
    return (" && ".join(c.cmd("params apply-preset", f"--id {_q(i)}",
                              "--preset cap-small-text-satin") for i in ids),
            "center-walk underlay only on these columns (cap small-text preset)")


def _cap_narrow_fix(f, c) -> Fix:
    cols = f.get("columns") or []
    if not cols:
        return None, "widen the columns or enlarge the text"
    return (" && ".join(c.cmd("params set", f"--id {_q(col['id'])}",
                              f"--pull_compensation_mm {col['suggest_pull_compensation_mm']:g}")
                        for col in cols),
            "widen each column by the suggested pull compensation")


def _jump_fix(f, c) -> Fix:
    after = f.get("after")
    if not after:
        return None, ("add a trim after the element sewn before this move (params set "
                      "--trim_after True), or reorder so the next element is closer")
    return (c.cmd("params set", f"--id {_q(after)}", "--trim_after True"),
            f"cut the thread after {after} so the move is a trimmed jump")


def _travel_fix(f, c) -> Fix:
    after = f.get("after")
    if after:
        return (c.cmd("params set", f"--id {_q(after)}", "--trim_after True"),
                (f"trim after {after} instead of stitching across: the engine then jumps "
                 "(no thread on the fabric); or reorder so a later element covers the path "
                 "(tools sequence --branch)"))
    oid = f.get("object")
    if oid and oid != "design":
        return (c.cmd("element delete", f"--id {_q(oid)}"),
                ("drop this travel run (the elements either side then jump or trim), or "
                 "re-run tools sequence --branch so the travel goes under later stitching"))
    return None, "reorder so later stitching covers the travel"


FIXES: dict[str, Builder] = {
    # -- satin geometry (gate.check_satin)
    "rail_count": _hand("a satin needs exactly two rails: redraw it or split it into satins"),
    "rail_geometry": _hand("a rail has no usable geometry: redraw it"),
    "rail_self_cross": _hand("redraw the rail so it does not cross itself"),
    "rail_direction": _hand("reverse one rail (Path > Reverse) so both run the same way"),
    "rung_pairing": _hand("drag the rung's ends back onto both rails, or delete and re-add it"),
    "twist_risk": _hand("add rungs across the column so the engine pairs the rails"),
    "width_min": _hand("widen the column to at least the minimum, or redraw it as a "
                       "running stitch"),
    "width_taper_ends": _hand("nothing needed for a pointed end; widen the tip if it is "
                              "not meant to taper"),
    "width_narrow": _hand("widen the column, or redraw it as a running stitch if it must "
                          "stay this thin"),
    "width_max": _cmd("params auto-split", "--ids {id}",
                      note="split the long satin stitches (split satin), or convert the "
                           "column to a fill"),
    "width_wide": _cmd("params auto-split", "--ids {id}",
                       note="split the long satin stitches so none is loose"),
    "width_split": _hand("nothing needed: the engine already splits these stitches"),
    "satin_long": _hand("cut the column into shorter satins where a trim or colour change "
                        "can go"),
    # -- fill handles, methods, commands (gate)
    "start_handle_far": _hand("drag the start handle onto the fill's outline"),
    "end_handle_far": _hand("drag the end handle onto the fill's outline"),
    "fill_method_not_checked": lambda f, c: (c.cmd("doctor", project=False),
                                             "check that the engine is installed and runs"),
    "ignored_fill_method": _hand("upgrade Ink/Stitch, or give the method what it needs "
                                 "(a guided fill needs a guide line)"),
    "inert_command": lambda f, c: (c.cmd("commands migrate"),
                                   "upgrade the marker to the structure the engine reads"),
    # -- engine gate (engine_gate.findings_from)
    "satin_multi_pass": _cmd("params set", "--id {id}", "--end_at_nearest_point False",
                             note="sew the column in one pass (or set an explicit ending "
                                  "point)"),
    "satin_pass_unmeasured": _hand("look at the column in the stitch preview"),
    "untrimmed_travel": _hand("add a trim after the element sewn before this move "
                              "(params set --trim_after True), or reorder"),
    "long_stitch": _hand("find the element in the preview: split its stitches "
                         "(params auto-split) or set a shorter max stitch length"),
    "engine_unavailable": lambda f, c: (c.cmd("doctor", project=False),
                                        "check the engine install"),
    "reference_unreadable": _hand("check the reference machine file's path and format"),
    # -- lint
    "not_sewn": _hand("text: set it as stitches (tools text-to-satin or font compose) or convert "
                      "it to paths; a picture: trace it (document import-image); then delete it"),
    "clone_color": _hand("set the copy's colour in its style (style=\"fill:#rrggbb\") or turn the "
                         "copy into a shape of its own"),
    "sewn_twice": _hand("move the template into <defs>, so only its copies are sewn"),
    "stitch_long": _hand("find the element in the preview: split its stitches "
                         "(params auto-split) or set a shorter max stitch length"),
    "stitch_short": _hand("find the element in the preview: lengthen its stitches or "
                          "enable short-stitch handling (params auto-short-stitch for satins)"),
    "tiny_object": _cmd("element delete", "--id {id}",
                        note="delete it, or enlarge it until it is worth sewing"),
    "text_small": _hand("set the lettering again at a larger height (tools text-to-satin "
                        "--height-mm), or use a font made for small text"),
    "hoop": _hoop_fix,
    "hoop_machine": _hoop_machine_fix,
    # -- machine profile (embroidery/machines.py lint_findings, P9-2i)
    "machine_hoop": lambda f, c: (
        c.cmd("document resize", "--fit {:g}x{:g}".format(*f["largest_hoop_mm"]))
        if f.get("largest_hoop_mm")
        else None,
        "scale the design into the machine's largest hoop, or split it (multihoop)"),
    "machine_stitch_record": _hand("nothing to change if the machine sews split records; "
                                   "else split the long stitches (params auto-split) or "
                                   "export another format"),
    "fill_small": _cmd("element delete", "--id {id}",
                       note="delete it, or redraw it as a satin or a run"),
    "fill_narrow": _cmd("tools shapes-to-satin", "--ids {id}",
                        note="sew the strip as a satin column"),
    "gap_narrow": _hand("widen the hole or slot to at least the limit, or close it in the art"),
    "covered": _cmd("element delete", "--id {id}",
                    note="delete it (or tools auto-knockout --id to cut fills to what shows)"),
    "jump_untrimmed": _jump_fix,
    "piece_short": _hand("join the piece to its neighbours (drop a trim) or delete the tiny "
                         "element"),
    "travel_in_sight": _travel_fix,
    "travel_unmeasured": _hand("check the travel between elements in the stitch preview"),
    # -- cap (cap.py)
    "cap_height": _cap_size_fix("height"),
    "cap_width": _cap_size_fix("width"),
    "cap_bill_gap": _hand("move the design up from the bill seam "
                          "(document set-context --set cap_bill_gap_mm=...)"),
    "cap_text_small": _hand("set the lettering at least the cap minimum, or use a font "
                            "made small (font compose)"),
    "cap_text_underlay": _cap_underlay_fix,
    "cap_text_narrow": _cap_narrow_fix,
}


def fix_for(finding: dict, ctx: _Ctx) -> dict:
    build = FIXES.get(finding.get("check"))
    if build is None:
        return {"fix": None, "by_hand": True,
                "fix_note": "no fix known for this check; see the message"}
    cmd, note = build(finding, ctx)
    return {"fix": cmd, "by_hand": cmd is None, "fix_note": note}


def attach_fixes(findings: list[dict], *, project_file: str | None = None,
                 design: dict | None = None, limits: dict | None = None,
                 hoop: dict | None = None) -> list[dict]:
    """Add fix / by_hand / fix_note to every finding, in place."""
    ctx = _Ctx(project_file, design, limits, hoop)
    for f in findings:
        f.update(fix_for(f, ctx))
    return findings
