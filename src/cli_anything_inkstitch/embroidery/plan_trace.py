"""Read an engine trace (engine_trace.py): trims explained (P9-2g), stitches
mapped to elements (P9-2h). Pure logic, no engine.

Plan rows are the engine's stitch plan, numbered as the simulator and the
engine's CSV export number them (`lib/output.py write_embroidery_file`: the
CSV gets no pystitch post-processing "so stitch numbers seen in the simulator
match"). Machine rows are the encoded stream pystitch writes into the file; for
DST they match pyembroidery's read of that file record for record
(tests/test_engine_trace.py checks it, and `export stitch-map` re-checks it on
every file it writes).
"""
from __future__ import annotations

import math

NEEDLE_DOWN = ("stitch", "lock")
CUT_CMDS = ("TRIM", "STOP", "COLOR_CHANGE")


def _eid(trace: dict, index) -> str | None:
    if index is None:
        return None
    el = trace["elements"][index]
    return el.get("id")


def _dist(a: dict, b: dict) -> float:
    return math.hypot(a["x_mm"] - b["x_mm"], a["y_mm"] - b["y_mm"])


def _jump_reason(before: dict, gap: float, collapse: float) -> tuple[str, str]:
    """Why the engine put a jump here, in the order it decides
    (`lib/stitch_plan/stitch_plan.py stitch_groups_to_stitch_plan`):
    the previous group's force_lock_stitches, else its element's
    min_jump_stitch_length (it overrides collapse_len), else collapse_len."""
    if before.get("force_lock_stitches"):
        return "force_lock_stitches", "the element before forces lock stitches, so every move off it is a jump"
    mj = before.get("min_jump_stitch_length_mm")
    if mj:
        return "min_jump_stitch_length", (f"gap {gap:.1f} mm is over the element's own "
                                          f"min_jump_stitch_length ({mj:g} mm)")
    if gap > collapse:
        return "collapse_len", f"gap {gap:.1f} mm is over collapse_len ({collapse:g} mm)"
    return "unknown", f"gap {gap:.1f} mm is under collapse_len ({collapse:g} mm); no engine rule explains it"


def explain_trims(trace: dict, long_jump_mm: float | None = None) -> dict:
    """One event per place the needle leaves the fabric between two stitches:
    a trim, a stop, a colour change, or a jump. Each says where, between which
    elements, why, and how far the next stitch is."""
    collapse = float(trace.get("collapse_len_mm") or 3.0)
    plan = trace["plan"]
    machine = trace.get("machine") or []
    elements = trace["elements"]
    by_plan: dict[int, list[str]] = {}
    for m in machine:
        if m.get("plan_i") is not None:
            by_plan.setdefault(m["plan_i"], []).append(m["cmd"])

    events = []
    last = None            # last needle-down plan row
    pending: list[dict] = []
    for row in plan:
        if row["role"] in NEEDLE_DOWN:
            if pending and last is not None:
                events.append(_event(trace, elements, last, row, pending, by_plan, collapse))
            pending = []
            last = row
        elif row["cmd"] != "STITCH":
            pending.append(row)
    if pending and last is not None:
        cuts = [p for p in pending if p["cmd"] in CUT_CMDS]
        if cuts:
            events.append(_event(trace, elements, last, None, pending, by_plan, collapse))

    if long_jump_mm is not None:
        events = [e for e in events if e["trimmed"] or e["gap_mm"] is None or e["gap_mm"] >= long_jump_mm]
    for n, e in enumerate(events):
        e["n"] = n + 1
    summary: dict[str, int] = {}
    for e in events:
        for r in e["reasons"]:
            summary[r["reason"]] = summary.get(r["reason"], 0) + 1
    return {
        "collapse_len_mm": collapse,
        "trims": sum(1 for e in events if e["trimmed"]),
        "untrimmed_jumps": sum(1 for e in events if not e["trimmed"]),
        "by_reason": summary,
        "events": events,
    }


def _event(trace, elements, last, nxt, pending, by_plan, collapse) -> dict:
    cmds = [p["cmd"] for p in pending]
    before_i = last["element"]
    after_i = nxt["element"] if nxt else None
    before = elements[before_i] if before_i is not None else {}
    gap = round(_dist(last, nxt), 2) if nxt else None
    machine_cmds = []
    lo = last["i"] + 1
    hi = nxt["i"] if nxt else (pending[-1]["i"] + 1)
    for i in range(lo, hi):
        machine_cmds += [c for c in by_plan.get(i, []) if c != "STITCH"]
    reasons = []
    if "COLOR_CHANGE" in cmds:
        to = nxt["color"] if nxt else None
        reasons.append({"reason": "color_change",
                        "detail": f"thread {last['color']} -> {to}" if to else f"thread {last['color']} ends"})
    if "TRIM" in cmds:
        found = False
        if before.get("trim_after"):
            reasons.append({"reason": "trim_after", "detail": "the element before has trim_after"})
            found = True
        if before.get("trim_command"):
            reasons.append({"reason": "trim_command", "detail": "the element before has a trim command"})
            found = True
        if not found:
            reasons.append({"reason": "unknown",
                            "detail": "a TRIM with neither trim_after nor a trim command on the element before"})
    if "STOP" in cmds:
        if before.get("stop_after"):
            reasons.append({"reason": "stop_after", "detail": "the element before has stop_after"})
        if before.get("stop_command"):
            reasons.append({"reason": "stop_command", "detail": "the element before has a stop command"})
        if not (before.get("stop_after") or before.get("stop_command")):
            reasons.append({"reason": "unknown", "detail": "a STOP with no stop_after or stop command"})
    trimmed = any(c in cmds for c in ("TRIM", "COLOR_CHANGE")) or "TRIM" in machine_cmds
    if not any(c in cmds for c in CUT_CMDS) and "JUMP" in cmds and gap is not None:
        reason, detail = _jump_reason(before, gap, collapse)
        reasons.append({"reason": reason, "detail": detail})
    ev = {
        "plan_i": last["i"],
        "at_mm": [last["x_mm"], last["y_mm"]],
        "next_mm": [nxt["x_mm"], nxt["y_mm"]] if nxt else None,
        "gap_mm": gap,
        "before": _eid(trace, before_i),
        "after": _eid(trace, after_i),
        "within_element": before_i is not None and before_i == after_i,
        "plan_commands": cmds,
        "machine_commands": machine_cmds,
        "trimmed": trimmed,
        "reasons": reasons,
    }
    ev["avoid"] = _avoid(ev, before, collapse)
    return ev


def _avoid(ev: dict, before: dict, collapse: float) -> str | None:
    """What it would take to not have this cut, in engine terms."""
    names = {r["reason"] for r in ev["reasons"]}
    gap = ev["gap_mm"]
    if "color_change" in names or "stop_after" in names or "stop_command" in names or gap is None:
        return None
    if names & {"trim_after", "trim_command"}:
        what = " and ".join(sorted(names & {"trim_after", "trim_command"})).replace("_", " ")
        if before.get("min_jump_stitch_length_mm"):
            limit, name = float(before["min_jump_stitch_length_mm"]), "min_jump_stitch_length"
        else:
            limit, name = collapse, "collapse_len"
        if gap <= limit:
            return (f"remove the {what}: the {gap:.1f} mm gap is within {name} ({limit:g} mm), "
                    "so the engine would stitch through it with no jump")
        return (f"travel of at least {gap:.1f} mm: without the {what} it becomes an untrimmed "
                f"jump over {name} ({limit:g} mm) unless a stitched travel joins the two")
    if names & {"collapse_len", "min_jump_stitch_length", "force_lock_stitches"}:
        return f"travel of at least {gap:.1f} mm stitched between the two (e.g. tools sequence --branch)"
    return None


def element_summary(trace: dict) -> list[dict]:
    """Per element: its stitches in the plan and in the machine file."""
    out = []
    for el in trace["elements"]:
        out.append({"index": el["index"], "id": el["id"], "label": el.get("label"),
                    "type": el.get("type"), "plan_stitches": 0, "machine_stitches": 0,
                    "first_machine_i": None, "last_machine_i": None,
                    "bbox_mm": None})
    for row in trace["plan"]:
        e = row["element"]
        if e is None or row["role"] not in NEEDLE_DOWN:
            continue
        s = out[e]
        s["plan_stitches"] += 1
        b = s["bbox_mm"]
        x, y = row["x_mm"], row["y_mm"]
        s["bbox_mm"] = [x, y, x, y] if b is None else [min(b[0], x), min(b[1], y), max(b[2], x), max(b[3], y)]
    for m in trace.get("machine") or []:
        e = m["element"]
        if e is None:
            continue
        s = out[e]
        if m["cmd"] == "STITCH":
            s["machine_stitches"] += 1
        if s["first_machine_i"] is None:
            s["first_machine_i"] = m["i"]
        s["last_machine_i"] = m["i"]
    for s in out:
        if s["bbox_mm"]:
            s["bbox_mm"] = [round(v, 2) for v in s["bbox_mm"]]
    return out


def align_records(trace: dict, records: list, lookahead: int = 12) -> dict:
    """Map each record of the file as pyembroidery reads it back to a record
    of the encoded stream the engine wrote, and so to an element.

    Readers do not give back what the encoder wrote: the DST reader turns a
    STOP into a COLOR_CHANGE and folds a zero-length JUMP into the stitch after
    it, the JEF reader merges TRIM+JUMP, the PES reader re-centres the design
    and adds a leading JUMP. Records are matched in order by needle position
    (0.1 mm grid, after removing a constant offset taken from the first
    stitch); an encoded record the reader dropped is skipped, a record the
    reader added takes the element of the next match. `records` is
    [(x, y, command_name), ...] in 0.1 mm.

    Returns {"elements": [element index or None per read record],
    "aligned": bool, "skipped_encoded_stitches": n, "added_read_records": n,
    "first_unmatched": i or None}. aligned is false when an encoded STITCH has
    no read counterpart or a read record matches nothing within lookahead."""
    enc = trace.get("machine") or []

    def first_stitch(rows, get):
        for r in rows:
            if get(r)[2] == "STITCH":
                return get(r)
        return None
    fe = first_stitch(enc, lambda m: (m["x_mm"] * 10, m["y_mm"] * 10, m["cmd"]))
    fr = first_stitch(records, lambda r: r)
    dx, dy = (fr[0] - fe[0], fr[1] - fe[1]) if fe and fr else (0.0, 0.0)

    def same(r, m) -> bool:
        return abs(r[0] - dx - m["x_mm"] * 10) <= 1.1 and abs(r[1] - dy - m["y_mm"] * 10) <= 1.1

    out: list = [None] * len(records)
    i = j = 0
    skipped = added = 0
    pending: list[int] = []
    first_unmatched = None
    while i < len(records):
        r = records[i]
        if j < len(enc) and same(r, enc[j]):
            k = j
            # prefer the record with the same command among equal positions just ahead
            for q in range(j, min(j + 3, len(enc))):
                if not same(r, enc[q]):
                    break
                if enc[q]["cmd"] == r[2]:
                    k = q
                    break
            if r[2] != "STITCH" and enc[k]["cmd"] == "STITCH":
                # a command the reader added on top of a stitch (PES: TRIM+JUMP after a
                # colour change): never let it take the stitch's place
                pending.append(i)
                added += 1
                i += 1
                continue
            skipped += sum(1 for m in enc[j:k] if m["cmd"] == "STITCH")
            for p in pending:
                out[p] = enc[k]["element"]
            pending = []
            out[i] = enc[k]["element"]
            i += 1
            j = k + 1
            continue
        ahead = next((k for k in range(j + 1, min(j + 1 + lookahead, len(enc))) if same(r, enc[k])), None)
        if ahead is not None:
            skipped += sum(1 for m in enc[j:ahead] if m["cmd"] == "STITCH")
            j = ahead
            continue
        if r[2] != "STITCH" and i + 1 < len(records):
            pending.append(i)       # a record the reader added: it takes the next match's element
            added += 1
            i += 1
            continue
        first_unmatched = i
        break
    if pending and first_unmatched is None:
        last = enc[-1]["element"] if enc else None
        for p in pending:
            out[p] = last
    skipped += sum(1 for m in enc[j:] if m["cmd"] == "STITCH")
    aligned = first_unmatched is None and skipped == 0
    return {"elements": out, "aligned": aligned, "skipped_encoded_stitches": skipped,
            "added_read_records": added, "first_unmatched": first_unmatched,
            "offset_mm": [round(dx / 10, 3), round(dy / 10, 3)]}
