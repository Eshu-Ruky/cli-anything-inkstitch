"""What the CLI learns from its own mistakes, and how to take it back.

Three steps, each one visible:

1. `artwork fix` and `artwork batch` log every mistake the artwork comparison
   caught: the shape, the fabric, its settings, and which fix made it go away
   (`log_path`, one JSON object per line, on this machine only).
2. `learn propose` looks for a setting that the same fix kept changing, on
   several designs, and proposes the value as a new starting default.
3. Nothing changes until `learn approve`. Approved defaults live in one file,
   data/learned_defaults.json, one entry each with its reason and its
   before-and-after scores. `learn rollback` switches one entry off and leaves
   every other in force; the entry stays in the file as history.

The approval is the point. The comparison sees shapes and colours, not cloth:
closer rows always look better to it and can still sew out stiff. A learned
default is applied by `document set-fabric`, on top of the fabric's settings.
"""

from __future__ import annotations

import json
import os
import statistics
import uuid
from datetime import datetime, timezone
from pathlib import Path

DEFAULTS_ENV = "INKSTITCH_CLI_LEARNED"      # another defaults file
LOG_ENV = "INKSTITCH_CLI_MISTAKES"          # another log file, or "off"
MIN_DESIGNS = 3                             # a habit, not one design's quirk
MIN_WORKED = 0.8                            # share of the tries where the fix worked
# the settings a default can be learned for, per kind of element. Everything
# here is read by the engine for that kind (embroidery/fabric.py cites the readers).
# trim_after is not among them: the log only holds the shapes that needed a cut,
# and as a default it would cut the thread after every shape.
LEARNABLE = {
    "satin": ("zigzag_spacing_mm", "pull_compensation_mm"),
    "fill": ("row_spacing_mm", "pull_compensation_mm"),
}
# satins are grouped by width: a setting right for lettering is wrong for a border
WIDTH_BANDS = ((0.0, 2.0), (2.0, 5.0), (5.0, None))


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def defaults_path() -> Path:
    return Path(os.environ.get(DEFAULTS_ENV)
                or Path(__file__).resolve().parent.parent / "data" / "learned_defaults.json")


def log_path() -> Path | None:
    env = os.environ.get(LOG_ENV)
    if env == "off":
        return None
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(env or Path(base) / "cli-anything-inkstitch" / "mistakes.jsonl")


# ---- the log -----------------------------------------------------------------

def log(entry: dict, path: Path | str | None = None) -> str | None:
    """Append one design's record. Never fails the work it describes."""
    target = Path(path) if path else log_path()
    if target is None:
        return None
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": _now(), **entry}) + "\n")
    except OSError:
        return None
    return str(target)


def read_log(path: Path | str | None = None) -> list[dict]:
    target = Path(path) if path else log_path()
    if target is None or not target.exists():
        return []
    out = []
    for line in target.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:            # a line cut short by a killed run
            continue
    return out


# ---- the defaults file -------------------------------------------------------

def load(path: Path | None = None) -> list[dict]:
    p = path or defaults_path()
    if not p.exists():
        return []
    return json.loads(p.read_text(encoding="utf-8"))["changes"]


def _save(changes: list[dict]) -> None:
    p = defaults_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps({"changes": changes}, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, p)


def _matches(change: dict, fabric: str, kind: str, width_mm: float | None) -> bool:
    if change["fabric"] != fabric or change["kind"] != kind:
        return False
    lo, hi = change.get("width_mm") or (None, None)
    if lo is None and hi is None:
        return True
    return width_mm is not None and width_mm >= (lo or 0) and (hi is None or width_mm < hi)


def params_for(fabric: str, kind: str, width_mm: float | None = None,
               changes: list[dict] | None = None) -> dict:
    """{param: value} of the defaults in force; the latest approval wins."""
    out = {}
    for c in load() if changes is None else changes:
        if c["status"] == "active" and _matches(c, fabric, kind, width_mm):
            out[c["param"]] = c["value"]
    return out


def is_ours(param: str, value, changes: list[dict]) -> bool:
    """Was this value put there by a learned default (even one rolled back
    since)? Then it is not hand-set, and set-fabric may move it."""
    return any(c["param"] == param and str(c["value"]) == str(value) for c in changes)


# ---- proposals ---------------------------------------------------------------

def _band(kind: str, width_mm: float | None):
    if kind != "satin" or width_mm is None:
        return None
    return next([lo, hi] for lo, hi in WIDTH_BANDS if width_mm >= lo and (hi is None or width_mm < hi))


def _preset(fabric: str, kind: str, param: str, width_mm: float | None) -> float | None:
    """The fabric's own value: putting that back is a repair, not a lesson."""
    from cli_anything_inkstitch.embroidery.fabric import FILL_FABRICS
    from cli_anything_inkstitch.embroidery.fabric_presets import FABRICS
    from cli_anything_inkstitch.embroidery.resize import pull_comp_for
    if kind == "fill":
        value = FILL_FABRICS.get(fabric, {}).get(param)
    elif param == "zigzag_spacing_mm":
        value = FABRICS[fabric]["spacing_mm"] or 0.4        # satin_column.py zigzag_spacing
    else:
        value = pull_comp_for(width_mm or 3.0, FABRICS[fabric]["pull_comp_mm"], fabric)
    return None if value is None else float(value)


def propose(entries: list[dict], *, min_designs: int = MIN_DESIGNS,
            min_worked: float = MIN_WORKED) -> list[dict]:
    """Defaults the log speaks for. Each fixed element is one vote; a group is
    (fabric, kind, width band, setting) and needs `min_designs` designs."""
    groups: dict[tuple, list[tuple[dict, dict]]] = {}
    for e in entries:
        for m in e.get("mistakes", []):
            for param, value in (m.get("set") or {}).items():
                if param in LEARNABLE.get(m.get("element_kind"), ()):
                    band = _band(m["element_kind"], m.get("width_mm"))
                    key = (e.get("fabric") or "standard", m["element_kind"],
                           tuple(band) if band else None, param)
                    groups.setdefault(key, []).append((e, m))
    changes = load()
    out = []
    for (fabric, kind, band, param), votes in sorted(groups.items(), key=lambda kv: str(kv[0])):
        good = [(e, m) for e, m in votes if m.get("worked")]
        designs = sorted({e.get("design") for e, _m in good})
        if len(designs) < min_designs or len(good) < min_worked * len(votes):
            continue
        values = [m["set"][param] for _e, m in good]
        value = f"{round(statistics.median(float(v) for v in values), 2):g}"
        width = statistics.mean(band) if band and band[1] is not None else (band[0] if band else None)
        in_force = params_for(fabric, kind, width, changes).get(param)
        if in_force is None:
            in_force = _preset(fabric, kind, param, width)
        if in_force is not None and abs(float(in_force) - float(value)) < 0.005:
            continue
        runs = list({id(e): e for e, _m in good}.values())
        out.append({
            "fabric": fabric, "kind": kind, "param": param, "value": value,
            "width_mm": list(band) if band else None,
            "reason": f"{len(good)} of {len(votes)} fixes that set {param} on {fabric} {kind}s worked, "
                      f"on {len(designs)} designs",
            "evidence": {"designs": designs[:20], "fixes": len(votes), "worked": len(good),
                         "score_before": round(statistics.mean(e["score_before"] for e in runs), 1),
                         "score_after": round(statistics.mean(e["score_after"] for e in runs), 1)},
        })
    return [{"n": i, **p} for i, p in enumerate(out, start=1)]


def approve(proposal: dict, by: str | None = None) -> dict:
    change = {"id": f"L-{uuid.uuid4().hex[:6]}", "approved": _now(), "status": "active",
              **{k: v for k, v in proposal.items() if k != "n"}}
    if by:
        change["approved_by"] = by
    _save([*load(), change])
    return change


def rollback(change_id: str, reason: str | None = None) -> dict | None:
    """Switch one change off. Returns it, or None when there is no such id."""
    changes = load()
    for c in changes:
        if c["id"] == change_id:
            if c["status"] == "active":
                c.update(status="rolled_back", rolled_back=_now(),
                         **({"rollback_reason": reason} if reason else {}))
                _save(changes)
            return c
    return None
