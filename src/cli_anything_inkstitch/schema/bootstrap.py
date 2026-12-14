"""The schema used when no extracted schema cache exists (no engine source).

Built from the tables mined from the Ink/Stitch source and shipped with the
package (engine_params.json, engine_clamps.json, engine_commands.json;
regenerate with `schema extract --write-clamp-table`) plus the two things
that are ours: the stitch-type vocabulary (STITCH_TYPE_DEFS) and the usual
ranges (USUAL_RANGES). No engine fact is hand-written here (CLAUDE.md rule 2;
M-4 B6 removed the 131 hand-written params the mined table already shadowed).
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

# Our stitch-type names: which inkstitch:* attribute marks each one (None:
# any unmarked element of matching geometry) and what geometry it needs. These
# are this tool's vocabulary, not engine facts; every PARAM a type takes, with
# its type, default, unit, value kind and options, is mined
# (engine_params.json, schema/extract.py param_table; CLAUDE.md rule 2).
STITCH_TYPE_DEFS: dict[str, dict] = {
    "auto_fill": {"defining_attribute": {"name": "auto_fill", "value": "True"},
                  "geometry_requirements": ["closed_filled_path"]},
    "legacy_fill": {"defining_attribute": {"name": "fill_method", "value": "legacy_fill"},
                    "geometry_requirements": ["closed_filled_path"]},
    "running_stitch": {"defining_attribute": None,
                       "geometry_requirements": ["stroke"]},
    "bean_stitch": {"defining_attribute": {"name": "bean_stitch_repeats", "value": "1"},
                    "geometry_requirements": ["stroke"]},
    "zigzag_stitch": {"defining_attribute": {"name": "stroke_method", "value": "zigzag_stitch"},
                      "geometry_requirements": ["stroke"]},
    "ripple_stitch": {"defining_attribute": {"name": "stroke_method", "value": "ripple_stitch"},
                      "geometry_requirements": ["stroke"]},
    "manual_stitch": {"defining_attribute": {"name": "stroke_method", "value": "manual_stitch"},
                      "geometry_requirements": ["path"]},
    "satin_column": {"defining_attribute": {"name": "satin_column", "value": "True"},
                     "geometry_requirements": ["stroke", "two_rails_with_rungs"]},
    "e_stitch": {"defining_attribute": {"name": "satin_method", "value": "e_stitch"},
                 "geometry_requirements": ["stroke", "two_rails_with_rungs"]},
    "contour_fill": {"defining_attribute": {"name": "fill_method", "value": "contour_fill"},
                     "geometry_requirements": ["closed_filled_path"]},
    "guided_fill": {"defining_attribute": {"name": "fill_method", "value": "guided_fill"},
                    "geometry_requirements": ["closed_filled_path", "guide_line"]},
    "meander_fill": {"defining_attribute": {"name": "fill_method", "value": "meander_fill"},
                     "geometry_requirements": ["closed_filled_path"]},
    "circular_fill": {"defining_attribute": {"name": "fill_method", "value": "circular_fill"},
                      "geometry_requirements": ["closed_filled_path"]},
    "tartan_fill": {"defining_attribute": {"name": "fill_method", "value": "tartan_fill"},
                    "geometry_requirements": ["closed_filled_path"]},
    "linear_gradient_fill": {"defining_attribute": {"name": "fill_method", "value": "linear_gradient_fill"},
                             "geometry_requirements": ["closed_filled_path", "linear_gradient"]},
    "cross_stitch": {"defining_attribute": {"name": "fill_method", "value": "cross_stitch"},
                     "geometry_requirements": ["closed_filled_path"]},
}


# Usual ranges ("min"/"max") — reviewed in P1-21, evidence in
# docs/evidence/P1-21/ (measure.py: engine stitch output at each value).
# They are NOT engine limits (those are the mined engine_min/engine_max, which
# refuse): a value outside one is written with a range_warning meaning
# "double-check this". Every bound is a tunable starting point with its
# reason beside it; "skill" = skills/embroidery-digitization/SKILL.md. This
# is the only per-param information of our own.
USUAL_RANGES: dict[str, dict[str, dict]] = {
    "auto_fill": {
        # 1.5–7.0: on a 30 mm square the engine default (4 mm) sews 1531
        # stitches; 1.5 mm sews 3571 (2.3x), 1 mm 5131, 0.1 mm 24388 (16x,
        # all needle holes). Above ~7 mm a stitch is a loose float that
        # snags (the skill's satin "ropes" from 8 mm for the same reason).
        "max_stitch_length_mm": {"min": 1.5, "max": 7.0},
        # 0.2–0.6: the skill's span from heavy coverage (0.20–0.25) to
        # light/show-through (0.4–0.6). Measured: 0.15 mm sews 1.6x the
        # stitches of 0.25; past 0.6 the fabric shows between rows.
        "row_spacing_mm": {"min": 0.2, "max": 0.6},
        # 3–8: skill — default 4, raise to 5–8 for dense fabric; 2–3
        # "almost never useful" (visible slots). 3 is kept usual so only
        # the clearly slotting 1–2 and past-advice >8 warn.
        "staggers": {"min": 3, "max": 8},
    },
    "legacy_fill": {
        "staggers": {"min": 3, "max": 8},
    },
    "running_stitch": {
        # 0.8–5.0: the skill beans small lettering at ~0.9 mm, so 0.8 is
        # the shortest deliberate use; at 0.5 mm a 30 mm line sews 3.3x
        # the stitches of 2.5 and the engine floors stitches near 0.2 mm.
        # Long values only lengthen straight runs — on a 5 mm-radius curve
        # the engine's tolerance holds stitches to 2.8 mm whatever is set
        # — and a single thread over 5 mm lies loose on the fabric.
        "running_stitch_length_mm": {"min": 0.8, "max": 5.0},
        # 1–4: every repeat sews back into the same needle holes; past 4
        # passes the stacked thread is better done as bean/satin. No
        # sew-out behind the 4 yet.
        "repeats": {"min": 1, "max": 4},
        # 0–2: 1 = the skill's "3-pass" bean, 2 = 5 threads per hole;
        # 3+ puts 7+ threads through each hole.
        "bean_stitch_repeats": {"min": 0, "max": 2},
    },
    "bean_stitch": {
        "bean_stitch_repeats": {"min": 1, "max": 2},
        "repeats": {"min": 1, "max": 4},
    },
    "zigzag_stitch": {
        # 0.3–5.0: below 0.3 thread builds up (skill, satin spacing). A
        # stroke zigzag is often a deliberately open decorative line, so
        # the satin "gaps above 0.6" rule does not apply; 5 is unreviewed.
        "zigzag_spacing_mm": {"min": 0.3, "max": 5.0},
        "repeats": {"min": 1, "max": 4},
    },
    "ripple_stitch": {
        # 0.5–2.0: at 0.3 one gap is 5 mm (half the radius bare); at 3
        # adjacent lines cross (negative gap) and pile up on one side.
        "exponent": {"min": 0.5, "max": 2.0},
        # min 0: the engine reads abs() (lib/elements/stroke.py
        # Stroke.skip_start), so -3 sews as 3. No max: the limit is
        # relative — skip_start + skip_end >= line_count makes the engine
        # drop both skips, which params set warns about
        # (schema/validate.py ripple_skip_warning).
        "skip_start": {"min": 0},
        "skip_end": {"min": 0},
    },
    "satin_column": {
        # 0–1.0: skill fabric table runs 0 (leather) to 0.6 (fleece;
        # towel "0.5+"), plus 0.1–0.2 for 5–10 mm satins. Negative is
        # legal on satin (narrows the column) but no skill starting point
        # asks for it, so it warns.
        "pull_compensation_mm": {"min": 0.0, "max": 1.0},
        # 0.3–0.6: skill — below 0.3 thread builds up at the edges and
        # can damage fabric, above 0.6 visible gaps. Measured on a 4 mm x
        # 20 mm column: 0.4 sews 109 stitches, 0.2 sews 209, 0.1 sews 409.
        "zigzag_spacing_mm": {"min": 0.3, "max": 0.6},
    },
}


# Params every element has (lib/elements/element.py EmbroideryElement.trim_after / stop_after,
# get_boolean_param). The mined table lists them on every type; kept here too so a type the
# table does not know still takes them (P1-38: routed lettering lost its trims without them).
_ELEMENT_PARAMS = {
    "trim_after": {"type": "boolean", "default": False},
    "stop_after": {"type": "boolean", "default": False},
}


def _stitch_types(ptable: dict | None = None) -> dict[str, dict]:
    """STITCH_TYPE_DEFS with each type's mined params and our usual ranges
    (on the params the table has: a range on a param nobody mined would be a
    typeless stub)."""
    if ptable is None:
        ptable = load_param_table()
    mined = (ptable.get("stitch_types") or {})
    out: dict[str, dict] = {}
    for st, spec in STITCH_TYPE_DEFS.items():
        params = {n: copy.deepcopy(c) for n, c in (mined.get(st) or {}).items()}
        for name, elem in _ELEMENT_PARAMS.items():
            params.setdefault(name, dict(elem))
        for name, rng in (USUAL_RANGES.get(st) or {}).items():
            if name in params:
                params[name].update(rng)
        out[st] = {**copy.deepcopy(spec), "params": params}
    return out


# The engine's visual commands (lib/commands.py COMMANDS and the OBJECT/LAYER/
# GLOBAL_COMMANDS scope lists), mined by schema/extract.py extract_commands and
# shipped like the clamp table. A hand-written list stood here and held names
# the engine never had (fill_start/fill_end/satin_start...), so on an install
# with no source checkout `commands attach` refused the real names and wrote
# markers the engine ignores. Regenerate with `schema extract
# --write-clamp-table`; never edit by hand (CLAUDE.md rule 2).
COMMAND_TABLE_PATH = Path(__file__).with_name("engine_commands.json")


def load_command_table() -> list[dict]:
    try:
        data = json.loads(COMMAND_TABLE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return list(data.get("commands") or [])


# Engine clamps mined from the Ink/Stitch source (schema/extract.py
# _engine_clamps, e.g. lib/elements/fill_stitch.py FillStitch.row_spacing
# `max(..., 0.1 * PIXELS_PER_MM)`) and shipped with the package, so an install
# with no source checkout still refuses values the engine silently replaces
# (schema/validate.py _check_range). Regenerate with
# `schema extract --write-clamp-table`; never edit by hand (CLAUDE.md rule 2).
CLAMP_TABLE_PATH = Path(__file__).with_name("engine_clamps.json")


def load_clamp_table() -> dict:
    try:
        return json.loads(CLAMP_TABLE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _with_engine_clamps(types: dict, table: dict) -> dict:
    """Copy of `types` with the table's clamps on the params it already has.

    Params the bootstrap schema does not list stay absent: validate_param
    refuses those as unknown, so they need no clamp to be safe.
    """
    out = copy.deepcopy(types)
    for st, clamps in (table.get("stitch_types") or {}).items():
        params = (out.get(st) or {}).get("params")
        if not params:
            continue
        for name, clamp in clamps.items():
            if name in params:
                params[name].update(clamp)
    return out


# The mined read contract (type, default, unit, value_kind, options) of every
# param listed above, shipped like the clamp table (P1-32). It wins over the
# hand-written values above, which are only a fallback should the file be
# missing: several were wrong (CLAUDE.md rule 2). Regenerate with
# `schema extract --write-clamp-table`; never edit by hand.
PARAM_TABLE_PATH = Path(__file__).with_name("engine_params.json")
PARAM_TABLE_KEYS = ("type", "default", "unit", "value_kind", "options", "enum",
                    "option_labels", "gui_text")


# Which engine element classes can raise each troubleshoot message, mined
# from lib/elements/*.py (schema/extract.py extract_warning_owners) and
# shipped for svg/issue_owner.py (P1-34). Regenerate with
# `schema extract --write-clamp-table`; never edit by hand.
WARNING_OWNERS_PATH = Path(__file__).with_name("engine_warnings.json")


def load_warning_owners() -> dict[str, list[str]]:
    try:
        return json.loads(WARNING_OWNERS_PATH.read_text(encoding="utf-8")).get("messages") or {}
    except (OSError, ValueError, AttributeError):
        return {}


def load_param_table() -> dict:
    try:
        return json.loads(PARAM_TABLE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


STITCH_TYPES: dict[str, dict] = _stitch_types()


def usual_range(spec: dict, default) -> tuple:
    """`spec`'s hand-picked usual (min, max), or (None, None) when that range
    excludes the engine's own default — then it is simply wrong (e.g.
    cross_stitch fill_coverage 0.1–1.0 vs the engine's int default 50,
    lib/elements/fill_stitch.py FillStitch.fill_coverage)."""
    lo, hi = spec.get("min"), spec.get("max")
    if isinstance(default, (int, float)) and not isinstance(default, bool) \
            and ((lo is not None and default < lo) or (hi is not None and default > hi)):
        return None, None
    return lo, hi


def bootstrap_schema(version: str = "bootstrap") -> dict:
    table = load_clamp_table()
    ptable = load_param_table()
    source = {"kind": "bootstrap"}
    if table.get("stitch_types"):
        source["engine_clamps_from"] = table.get("inkstitch_version")
    if ptable.get("stitch_types"):
        source["engine_params_from"] = ptable.get("inkstitch_version")
    if COMMAND_TABLE_PATH.is_file():
        source["engine_commands_from"] = "schema/engine_commands.json"
    out = {
        "inkstitch_version": version,
        "extracted_at": None,
        "namespace": "http://inkstitch.org/namespace",
        "stitch_types": _with_engine_clamps(_stitch_types(ptable), table),
        "extensions": {},  # populated only by full extractor
        "commands": load_command_table(),
        "machine_formats": [],  # populated by export.formats at runtime
        "source": source,
    }
    # mined by schema/extract.py param_table (schema/probe.py default_fill_method)
    if ptable.get("fill_method_default"):
        out["fill_method_default"] = ptable["fill_method_default"]
    return out
